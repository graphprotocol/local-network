#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
exec python3 scripts/dips/docker_local.py compose --project-name local-network-dips-samuel --project-directory "$PWD" -f .dips/compose.json "$@"
