#!/bin/bash
set -euo pipefail
source /opt/config/dips-studio.env
cd /app
case "${1:?Studio component required}" in
  migrate)
    # The API requires ES256 keys. Reuse a valid pair across restarts.
    node /opt/dips/studio-keys.cjs
    cd packages/shared; exec bun run db:setup ;;
  seed-user) shift; exec bun /opt/dips/seed-user.cjs "$@" ;;
  api) cd packages/api; exec node . ;;
  deployment-router) cd packages/deployment-router; exec node . ;;
  query-proxy) cd packages/query-proxy; exec node dist/server.mjs ;;
  consumer) cd packages/dips-agreement-consumer; exec node . ;;
  cron) cd packages/cron; exec node . ;;
  ui) cd packages/ui; exec bun run dev ;;
  *) echo 'Unknown Studio component' >&2; exit 1 ;;
esac
