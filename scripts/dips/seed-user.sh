#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ $# != 1 || ! $1 =~ ^0x[[:xdigit:]]{40}$ ]]; then
  echo 'Usage: scripts/dips/seed-user.sh 0x<40 hex characters>' >&2
  exit 2
fi
# Reuse the local image and configuration. Do not start dependencies or provision contracts.
exec scripts/dips/compose.sh run --rm --no-deps -T studio-api seed-user "$1"
