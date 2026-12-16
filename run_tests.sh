#!/bin/sh
# Run every test of the prototype with the project's own environment.
# Each service is tested with its own settings and its own database.
set -e
cd "$(dirname "$0")"
PY=.venv/bin/python
export DJANGO_DEBUG=1
# The suites assert the Spanish messages; the demonstration defaults to English.
export DEFAULT_LANGUAGE=es
# TEST_DATABASE_URL runs the three Django suites on another database (for
# example the PostgreSQL of compose.services.yaml, with a role that may create
# databases). Without it they run on SQLite, which hides some locking errors.
if [ -n "$TEST_DATABASE_URL" ]; then
  export NODE_DATABASE_URL="$TEST_DATABASE_URL" SIGNING_DATABASE_URL="$TEST_DATABASE_URL" MANAGER_DATABASE_URL="$TEST_DATABASE_URL"
fi
$PY -m pytest format/tests connector/tests -q -p no:cacheprovider
$PY -m pytest central/tests/node --ds=central.settings_node --rootdir=central -q -p no:cacheprovider -W ignore
CENTRAL_SERVICE=signing $PY -m pytest central/tests/signing --ds=central.settings_signing --rootdir=central -q -p no:cacheprovider -W ignore
(cd manager && ../$PY -m pytest tests -q -p no:cacheprovider)
if [ "$1" != "--fast" ]; then $PY -m pytest tests -q -p no:cacheprovider; fi
# The screens in a real browser, against the whole demonstration. The browser
# is downloaded into web/node_modules, not into the user's cache.
if [ "$1" = "--browser" ]; then
  (cd web && npm run build && PLAYWRIGHT_BROWSERS_PATH=0 npx playwright install chromium \
    && PLAYWRIGHT_BROWSERS_PATH=0 npx playwright test)
fi
