#!/bin/sh
# Start one service. SERVICE is manager, node, signing, second, or demo (all
# four in one container with SQLite, for a quick look).
set -e
PORT="${PORT:-8080}"
# SETUP_FILE, when given, holds what the operator registers at first start
# (members, seals, users). The commands can be run again without harm.
setup() {
  if [ -n "$SETUP_FILE" ] && [ -f "$SETUP_FILE" ]; then python manage.py "$1" < "$SETUP_FILE"; fi
}
case "${SERVICE:-demo}" in
  manager)
    cd manager
    python manage.py migrate --noinput
    python manage.py collectstatic --noinput
    setup manager_setup
    # ASGI: the MCP connector is served next to Django.
    exec uvicorn manager.asgi:application --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips '*'
    ;;
  node|signing)
    cd central
    export CENTRAL_SERVICE="$SERVICE"
    python manage.py migrate --noinput
    setup "${SERVICE}_setup"
    exec gunicorn central.wsgi:application --bind "0.0.0.0:$PORT" --workers 2 --threads 4
    ;;
  second)
    cd examples/second-system
    python manage.py migrate --noinput
    setup second_setup
    exec gunicorn second.wsgi:application --bind "0.0.0.0:$PORT" --workers 2 --threads 4
    ;;
  demo)
    [ -f "$VAR_DIR/secrets.json" ] || python scripts/demo.py setup
    exec python scripts/demo.py run
    ;;
  *)
    echo "SERVICE must be manager, node, signing, second or demo" >&2
    exit 2
    ;;
esac
