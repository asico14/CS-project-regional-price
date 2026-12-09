#!/usr/bin/env bash
# Run a Django management command on the server, e.g.
#
#   sudo bash /opt/regional-price/deploy/manage.sh createsuperuser
#   sudo bash /opt/regional-price/deploy/manage.sh seed_demo
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose -f docker-compose.yml -f docker-compose.prod.yml \
  exec web python manage.py "$@"
