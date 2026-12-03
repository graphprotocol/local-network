#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 scripts/dips/render.py
scripts/dips/compose.sh up -d postgres studio-redis redpanda graph-node iisa victorialogs
# Generate addresses and runtime config before building Studio with local settings.
scripts/dips/compose.sh run --rm dips-config
scripts/dips/build-studio.sh
scripts/dips/compose.sh up -d
printf '%s\n' 'Local services started. Run the smoke tests; startup alone does not prove DIPS support.'
