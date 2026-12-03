#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 scripts/dips/docker_local.py --check
exec python3 scripts/dips/resume.py
