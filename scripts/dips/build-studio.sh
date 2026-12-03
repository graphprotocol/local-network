#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Private package access stays outside the image and source checkout.
args=()
if [[ -n "${STUDIO_NPMRC_PATH:-}" ]]; then
  args+=(--volume "${STUDIO_NPMRC_PATH}:/run/secrets/npmrc:ro" -e NPM_CONFIG_USERCONFIG=/run/secrets/npmrc)
fi
scripts/dips/compose.sh run --rm --no-deps "${args[@]}" --entrypoint bash studio-api -ec '
  source /opt/config/dips-studio.env
  cd /app
  bun install --frozen-lockfile
  bun run build --filter api --filter cron --filter dips-agreement-consumer --filter deployment-router --filter query-proxy --filter "subgraph-studio^..." --concurrency=4 --env-mode=loose
'
