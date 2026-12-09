#!/usr/bin/env bash
# One-time setup of a fresh Google Cloud VM (Debian 12) for the platform.
# See deploy/GOOGLE_CLOUD.md. Run it in the VM's "SSH" browser window:
#
#   curl -fsSL https://raw.githubusercontent.com/asico14/CS-project-regional-price/main/deploy/setup-server.sh | sudo bash
#
# It is safe to run again: every step skips what is already done.
set -euo pipefail

REPO_URL="https://github.com/asico14/CS-project-regional-price.git"
APP_DIR="/opt/regional-price"
DEPLOY_USER="deploy"

main() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Please run with sudo." >&2
    exit 1
  fi

  echo "==> 1/5 Swap file (the e2-micro VM has only 1 GB of memory)"
  if ! grep -q '^/swapfile ' /proc/swaps; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab
  fi

  echo "==> 2/5 Docker and git"
  if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    apt-get update -q
    apt-get install -y -q ca-certificates curl git
    install -m 0755 -d /etc/apt/keyrings
    # shellcheck disable=SC1091
    . /etc/os-release
    curl -fsSL "https://download.docker.com/linux/${ID}/gpg" -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${ID} ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  fi
  command -v git >/dev/null || apt-get install -y -q git
  systemctl enable --now docker >/dev/null

  echo "==> 3/5 '$DEPLOY_USER' user with an SSH key for GitHub Actions"
  id "$DEPLOY_USER" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$DEPLOY_USER"
  usermod -aG docker "$DEPLOY_USER"
  local home="/home/$DEPLOY_USER"
  local key="$home/.ssh/github_actions"
  install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$home/.ssh"
  if [ ! -f "$key" ]; then
    sudo -u "$DEPLOY_USER" ssh-keygen -q -t ed25519 -N "" -C "github-actions-deploy" -f "$key"
  fi
  touch "$home/.ssh/authorized_keys"
  grep -qF "$(cat "$key.pub")" "$home/.ssh/authorized_keys" || cat "$key.pub" >> "$home/.ssh/authorized_keys"
  chown "$DEPLOY_USER:$DEPLOY_USER" "$home/.ssh/authorized_keys"
  chmod 600 "$home/.ssh/authorized_keys"

  echo "==> 4/5 Code from GitHub"
  if [ ! -d "$APP_DIR/.git" ]; then
    git clone --quiet "$REPO_URL" "$APP_DIR"
  fi
  chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"

  echo "==> 5/5 First start (builds the images: takes 3-6 minutes on e2-micro)"
  sudo -u "$DEPLOY_USER" bash "$APP_DIR/deploy/update.sh" < /dev/null

  local ip
  ip=$(grep '^SITE_DOMAIN=' "$APP_DIR/.env" | cut -d= -f2 | sed 's/\.sslip\.io$//; s/-/./g')
  cat <<EOF

=====================================================================
 Done. Next steps (see deploy/GOOGLE_CLOUD.md):

 1. Create your admin login:
      sudo bash $APP_DIR/deploy/manage.sh createsuperuser

 2. In GitHub: repo -> Settings -> Secrets and variables -> Actions ->
    "New repository secret", add these three:

    SERVER_HOST     $ip
    SERVER_USER     $DEPLOY_USER
    SERVER_SSH_KEY  everything between the two lines below,
                    including the BEGIN and END lines:
---------------------------------------------------------------------
$(cat "$key")
---------------------------------------------------------------------
=====================================================================
EOF
}

main "$@"
