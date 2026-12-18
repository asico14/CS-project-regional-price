<#
  Laptop + GitHub mode (see LAPTOP_AND_GITHUB.md).

  Opens the back office on this laptop with the latest data from GitHub,
  and saves the changes back to GitHub, encrypted. GitHub Actions publishes
  the scheduled posts (.github/workflows/publish.yml), so the laptop only
  has to be on while you work in the back office.

    office.cmd          (double-click) start, wait for Enter, then stop
    office.cmd start    download the latest data, open http://localhost:8000
    office.cmd save     upload the data to GitHub, keep the back office open
    office.cmd stop     upload the data to GitHub, then close the back office
#>
param(
    [ValidateSet('auto', 'start', 'save', 'stop')]
    [string]$Action = 'auto'
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$SyncDir = Join-Path $PSScriptRoot '.sync'
$EnvFile = Join-Path $PSScriptRoot '.env'
$BaseFile = Join-Path $SyncDir 'base'
$Site = 'http://localhost:8000'

function Write-Step([string]$Text) {
    Write-Host "==> $Text" -ForegroundColor Cyan
}

# Runs a program; stops with an error if it fails. Returns its output.
function Invoke-Tool([string]$Exe, [string[]]$Arguments) {
    $output = & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'$Exe $($Arguments -join ' ')' failed (exit code $LASTEXITCODE)."
    }
    return $output
}

function Assert-Tools {
    # Right after installing Docker Desktop, older windows lack it on PATH.
    $dockerBin = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin'
    if (-not (Get-Command docker -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath $dockerBin)) {
        $env:Path = "$dockerBin;$env:Path"
    }
    foreach ($tool in 'git', 'docker') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
            throw "$tool is not installed."
        }
    }
    cmd /c 'docker info >nul 2>&1'
    if ($LASTEXITCODE -eq 0) { return }
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Test-Path -LiteralPath $desktop)) { throw 'Start Docker Desktop, then try again.' }
    Write-Step 'Starting Docker Desktop'
    Start-Process -FilePath $desktop
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 3
        cmd /c 'docker info >nul 2>&1'
        if ($LASTEXITCODE -eq 0) { return }
    }
    throw 'Docker Desktop did not start. Start it by hand, then try again.'
}

# --- the .env file -------------------------------------------------------------

function Get-Setting([string]$Name) {
    if (-not (Test-Path -LiteralPath $EnvFile)) { return '' }
    foreach ($line in [IO.File]::ReadAllLines($EnvFile)) {
        if ($line -match "^\s*$([regex]::Escape($Name))=(.*)$") { return $Matches[1].Trim() }
    }
    return ''
}

function Set-Setting([string]$Name, [string]$Value) {
    $pattern = "^\s*$([regex]::Escape($Name))="
    $lines = @([IO.File]::ReadAllLines($EnvFile) | Where-Object { $_ -notmatch $pattern })
    $lines += "$Name=$Value"
    [IO.File]::WriteAllLines($EnvFile, [string[]]$lines, (New-Object Text.UTF8Encoding $false))
}

function New-RandomText([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    # URL-safe base64, the format of a Fernet key.
    return [Convert]::ToBase64String($buffer).Replace('+', '-').Replace('/', '_')
}

function Initialize-EnvFile {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot '.env.example') -Destination $EnvFile
    }
    if ((Get-Setting 'DJANGO_SECRET_KEY') -match '^(change-me.*)?$') {
        Set-Setting 'DJANGO_SECRET_KEY' (New-RandomText 48)
    }
    # GitHub Actions publishes; a worker on this laptop must not.
    if ((Get-Setting 'PUBLISH_WITH_GITHUB') -ne '1') { Set-Setting 'PUBLISH_WITH_GITHUB' '1' }
    # The back office reads GitHub's public publish log to show what was sent.
    $remote = (& git remote get-url origin)
    if ($remote -match 'github\.com[:/](.+?)(\.git)?$') {
        $logUrl = "https://raw.githubusercontent.com/$($Matches[1])/publish-log/ledger.json"
        if ((Get-Setting 'PUBLISH_LOG_URL') -ne $logUrl) { Set-Setting 'PUBLISH_LOG_URL' $logUrl }
    }
    # The public website (Cloudflare Worker), linked from the back office.
    if (-not (Get-Setting 'SITE_URL')) { Set-Setting 'SITE_URL' 'https://narxlarim-bot.narxlarim-bot.workers.dev/' }
}

# --- GitHub ----------------------------------------------------------------------

# The current commit of the data and publish-log branches on GitHub.
function Get-RemoteHeads {
    $heads = @{}
    $lines = & git ls-remote --heads origin data publish-log
    if ($LASTEXITCODE -ne 0) { throw 'Cannot reach GitHub. Check the internet connection.' }
    foreach ($line in @($lines)) {
        if (-not $line) { continue }
        $sha, $ref = $line -split '\s+'
        $heads[$ref -replace '^refs/heads/', ''] = $sha
    }
    return $heads
}

function Update-Branch([string]$Name) {
    Invoke-Tool 'git' @('fetch', '--no-tags', '--quiet', 'origin', "+refs/heads/${Name}:refs/remotes/origin/$Name") | Out-Null
}

# Both files are plain ASCII (the encrypted data is base64 text).
function Save-GitFile([string]$Spec, [string]$Target) {
    $lines = Invoke-Tool 'git' @('show', $Spec)
    [IO.File]::WriteAllText($Target, (@($lines) -join "`n"), [Text.Encoding]::ASCII)
}

function Invoke-Sync([string[]]$Arguments) {
    $command = @('compose', 'run', '--rm', '--no-deps', '-v', "${SyncDir}:/sync",
                 'worker', 'python', 'datasync.py') + $Arguments
    Invoke-Tool 'docker' $command | Out-Host
}

function Import-PublishLog($Heads) {
    if (-not $Heads['publish-log']) { return }
    Update-Branch 'publish-log'
    Save-GitFile 'refs/remotes/origin/publish-log:ledger.json' (Join-Path $SyncDir 'in\ledger.json')
    Invoke-Sync @('apply-ledger', '/sync/in/ledger.json')
}

function Wait-Site {
    for ($i = 0; $i -lt 60; $i++) {
        try {
            Invoke-WebRequest "$Site/health/" -UseBasicParsing -TimeoutSec 3 | Out-Null
            return
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    throw 'The back office did not start. See: docker compose logs web'
}

# --- the three actions ----------------------------------------------------------------

function Start-Office {
    Assert-Tools
    Initialize-EnvFile
    $heads = Get-RemoteHeads
    New-Item -ItemType Directory -Force -Path (Join-Path $SyncDir 'in') | Out-Null

    Write-Step 'Preparing the back office'
    Invoke-Tool 'docker' @('compose', 'stop', 'worker') | Out-Null
    Invoke-Tool 'docker' @('compose', 'build', '--quiet', 'web', 'worker') | Out-Null

    if ($heads['data']) {
        if (-not (Get-Setting 'DATA_KEY')) {
            throw ('The data on GitHub is encrypted. Put the key into the .env file ' +
                   'as DATA_KEY=... (it is the DATA_KEY secret you saved on GitHub), then try again.')
        }
        Write-Step 'Downloading the latest data from GitHub'
        Update-Branch 'data'
        Save-GitFile 'refs/remotes/origin/data:bundle.enc' (Join-Path $SyncDir 'in\bundle.enc')
        Invoke-Tool 'docker' @('compose', 'stop', 'web') | Out-Null
        Invoke-Sync @('unpack', '/sync/in/bundle.enc')
        Import-PublishLog $heads
        Set-Content -LiteralPath $BaseFile -Value $heads['data'] -Encoding Ascii
    } else {
        if (-not (Get-Setting 'DATA_KEY')) {
            Set-Setting 'DATA_KEY' (New-RandomText 32)
            Write-Host ('A new DATA_KEY was written to the .env file. Add it to GitHub as the ' +
                        'DATA_KEY secret (see LAPTOP_AND_GITHUB.md).') -ForegroundColor Yellow
        }
        Write-Host 'No data on GitHub yet: using the data on this laptop.'
        Set-Content -LiteralPath $BaseFile -Value '' -Encoding Ascii
    }

    Write-Step 'Starting the back office'
    Invoke-Tool 'docker' @('compose', 'up', '-d', 'web') | Out-Null
    Wait-Site
    Start-Process $Site
    Write-Host "The back office is open at $Site" -ForegroundColor Green
}

function Save-Office {
    Assert-Tools
    Initialize-EnvFile
    if (-not (Get-Setting 'DATA_KEY')) { throw 'There is no DATA_KEY in .env yet. Run "office.cmd start" first.' }
    $heads = Get-RemoteHeads
    $base = ''
    if (Test-Path -LiteralPath $BaseFile) { $base = "$(Get-Content -LiteralPath $BaseFile -Raw)".Trim() }
    if ($heads['data'] -and $heads['data'] -ne $base) {
        throw ('Newer data was saved to GitHub after this laptop downloaded it (from another ' +
               'laptop?). Nothing was uploaded, so that data is not overwritten. Your changes ' +
               'are still on this laptop; ask for help before going on.')
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $SyncDir 'in'), (Join-Path $SyncDir 'out') | Out-Null

    Write-Step 'Getting the publishing results from GitHub'
    Import-PublishLog $heads

    Write-Step 'Packing and encrypting the data'
    $bundle = Join-Path $SyncDir 'out\bundle.enc'
    Invoke-Sync @('pack', '/sync/out/bundle.enc')

    Write-Step 'Uploading to GitHub'
    # One commit on the "data" branch with the new file and the one before
    # it (bundle.previous.enc), and no older history: the files do not pile up.
    $blob = Invoke-Tool 'git' @('hash-object', '-w', '--no-filters', $bundle)
    $index = Join-Path $SyncDir 'index'
    Remove-Item -LiteralPath $index -ErrorAction SilentlyContinue
    $env:GIT_INDEX_FILE = $index
    try {
        Invoke-Tool 'git' @('update-index', '--add', '--cacheinfo', "100644,$blob,bundle.enc") | Out-Null
        if ($heads['data']) {
            Update-Branch 'data'
            $previous = Invoke-Tool 'git' @('rev-parse', "$($heads['data']):bundle.enc")
            Invoke-Tool 'git' @('update-index', '--add', '--cacheinfo', "100644,$previous,bundle.previous.enc") | Out-Null
        }
        $tree = Invoke-Tool 'git' @('write-tree')
    } finally {
        Remove-Item Env:GIT_INDEX_FILE
    }
    $message = "Back office data (encrypted), saved $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
    $commit = Invoke-Tool 'git' @('commit-tree', $tree, '-m', $message)
    # Fails instead of overwriting if someone else saved in the meantime.
    Invoke-Tool 'git' @('push', "--force-with-lease=refs/heads/data:$($heads['data'])",
                        'origin', "${commit}:refs/heads/data") | Out-Null
    Invoke-Tool 'git' @('update-ref', 'refs/remotes/origin/data', $commit) | Out-Null
    Set-Content -LiteralPath $BaseFile -Value $commit -Encoding Ascii
    Write-Host 'Saved to GitHub. Scheduled posts are published from there.' -ForegroundColor Green
    Start-Publisher
}

# Ask GitHub to start the publisher now (it waits for each scheduled post and
# publishes it on time). Uses the GitHub sign-in git already has on this
# laptop; the token is never shown or stored anywhere else.
function Start-Publisher {
    try {
        $remote = (& git remote get-url origin)
        if ($remote -notmatch 'github\.com[:/](.+?)(\.git)?$') { return }
        $repo = $Matches[1]
        # Plain ASCII: a byte-order mark would hide the "protocol" line from git.
        $OutputEncoding = New-Object System.Text.ASCIIEncoding
        $answer = "protocol=https`nhost=github.com`n`n" | git credential fill 2>$null
        $token = ($answer | Where-Object { $_ -like 'password=*' } | Select-Object -First 1) -replace '^password=', ''
        if (-not $token) { throw 'no GitHub sign-in' }
        $headers = @{ Authorization = "Bearer $token"; Accept = 'application/vnd.github+json' }
        Invoke-RestMethod -Method Post -Headers $headers -ContentType 'application/json' `
            -Uri "https://api.github.com/repos/$repo/actions/workflows/publish.yml/dispatches" `
            -Body '{"ref":"main"}' | Out-Null
        Write-Host 'The publisher on GitHub was started: posts go out at their time.' -ForegroundColor Green
    } catch {
        Write-Host ('Could not start the publisher right now; GitHub starts it on its own ' +
                    "later (posts may then be late). Reason: $($_.Exception.Message)") -ForegroundColor Yellow
    }
}

function Stop-Office {
    Save-Office
    Write-Step 'Closing the back office'
    Invoke-Tool 'docker' @('compose', 'stop', 'web') | Out-Null
    Write-Host 'Done. You can turn the laptop off.' -ForegroundColor Green
}

try {
    switch ($Action) {
        'start' { Start-Office }
        'save' { Save-Office }
        'stop' { Stop-Office }
        'auto' {
            Start-Office
            Write-Host ''
            Read-Host 'Work in the back office. When you are done, press Enter here to save to GitHub and close it'
            Stop-Office
            Read-Host 'Press Enter to close this window'
        }
    }
} catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    if ($Action -eq 'auto') { Read-Host 'Press Enter to close this window' }
    exit 1
}
