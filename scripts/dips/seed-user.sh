#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ $# != 1 || ! $1 =~ ^0x[0-9a-fA-F]{40}$ ]]; then
  echo 'Usage: scripts/dips/seed-user.sh 0x<40 hex characters>' >&2
  exit 2
fi
if [[ $1 == 0x0000000000000000000000000000000000000000 ]]; then
  echo 'The zero address cannot sign in.' >&2
  exit 2
fi
# Reuse the canonical Studio seed through the guarded local Compose project.
# Reuse the local image and configuration. Do not start dependencies or provision contracts.
exec scripts/dips/compose.sh run --rm --no-deps -T studio-api seed-user "$1"
