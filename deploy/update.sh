#!/usr/bin/env bash
# Brings the server up to date with the newest code on GitHub and restarts
# what changed. GitHub Actions runs it after every push to main (see
# .github/workflows/deploy.yml); setup-server.sh runs it once.
#
#   bash deploy/update.sh                        # as the "deploy" user
#   bash deploy/update.sh --settings-from-stdin  # also read KEY=value lines
#
# With --settings-from-stdin, the Telegram settings that are kept as GitHub
# secrets are written into .env (empty values are ignored).
#
# Everything runs inside main(), so bash has read the whole script before
# "git reset" may replace this file with a newer version.
set -euo pipefail

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
SECRET_SETTINGS="TELEGRAM_BOT_TOKEN TELEGRAM_CHANNEL_ID TELEGRAM_DISCUSSION_GROUP_ID"

set_env() {
  # set_env KEY VALUE: replace or add one line of .env.
  grep -v "^$1=" .env > .env.tmp || true
  printf '%s=%s\n' "$1" "$2" >> .env.tmp
  mv .env.tmp .env
  chmod 600 .env
}

main() {
  cd "$(dirname "$0")/.."

  echo "--> Code"
  git fetch --quiet origin main
  # The server copy is never edited by hand; .env is not tracked by git.
  git reset --hard --quiet origin/main
  git log -1 --format='    %h %s'

  echo "--> Settings"
  [ -f .env ] || cp .env.example .env
  if grep -qE '^DJANGO_SECRET_KEY=(change-me.*)?$' .env; then
    set_env DJANGO_SECRET_KEY "$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n')"
    echo "    new DJANGO_SECRET_KEY generated"
  fi
  if [ "${1:-}" = "--settings-from-stdin" ]; then
    local key value
    while IFS='=' read -r key value; do
      case " $SECRET_SETTINGS " in
        *" $key "*)
          if [ -n "$value" ]; then
            set_env "$key" "$value"
            echo "    $key updated"
          fi
          ;;
      esac
    done
  fi

  # The site address comes from the VM's public IP, e.g. 34.56.78.90 ->
  # https://34-56-78-90.sslip.io (sslip.io is a free DNS name for any IP,
  # so Caddy can get an HTTPS certificate without buying a domain).
  local ip domain
  ip=$(curl -fs --max-time 5 -H "Metadata-Flavor: Google" \
    "http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip" || true)
  if [ -n "$ip" ]; then
    domain="${ip//./-}.sslip.io"
    set_env SITE_DOMAIN "$domain"
  else
    domain=$(grep '^SITE_DOMAIN=' .env | cut -d= -f2 || true)
    [ -n "$domain" ] || { echo "No public IP found; set SITE_DOMAIN in .env" >&2; exit 1; }
  fi
  set_env DJANGO_DEBUG 0
  set_env DJANGO_ALLOWED_HOSTS "$domain,localhost,127.0.0.1"
  set_env DJANGO_CSRF_TRUSTED_ORIGINS "https://$domain"

  echo "--> Build and restart"
  "${COMPOSE[@]}" up -d --build --remove-orphans
  docker image prune -f >/dev/null

  echo "--> Health check"
  local state=""
  for _ in $(seq 60); do
    state=$("${COMPOSE[@]}" ps web --format '{{.Health}}' 2>/dev/null || true)
    [ "$state" = "healthy" ] && break
    sleep 5
  done
  "${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.State}}\t{{.Status}}'
  if [ "$state" != "healthy" ]; then
    echo "The web service did not become healthy. Logs:" >&2
    "${COMPOSE[@]}" logs --tail 40 web >&2
    exit 1
  fi
  echo "Site: https://$domain"
}

main "$@"
