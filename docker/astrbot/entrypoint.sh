#!/bin/sh
set -e
if [ "$1" = "python" ] && [ "$2" = "main.py" ]; then
  python /app/scripts/seed_astrbot_config.py || true
fi
exec "$@"
