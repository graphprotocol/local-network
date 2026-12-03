#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 scripts/dips/docker_local.py --check
python3 scripts/dips/prepare.py
# Build branch-only components from the locked source, never from a floating image tag.
python3 scripts/dips/docker_local.py build -t local-network-dips-dipper:local .dips/sources/dipper
python3 scripts/dips/docker_local.py build -f .dips/sources/indexer/Dockerfile.indexer-agent -t local-network-dips-indexer-agent:base .dips/sources/indexer
python3 scripts/dips/docker_local.py build -f .dips/sources/indexer-rs/Dockerfile.indexer-service-rs -t local-network-dips-indexer-service:base .dips/sources/indexer-rs
python3 scripts/dips/docker_local.py build -f .dips/sources/indexer-rs/Dockerfile.indexer-tap-agent -t local-network-dips-tap-agent:base .dips/sources/indexer-rs
python3 scripts/dips/docker_local.py build -t local-network-dips-iisa:local .dips/sources/subgraph-dips-indexer-selection
# The upstream scoring image explicitly supports degraded mode without GeoIP.
DIPS_MAXMIND_SKIP=skip python3 scripts/dips/docker_local.py build --secret id=maxmind,env=DIPS_MAXMIND_SKIP -t local-network-dips-iisa-scoring:local .dips/sources/subgraph-dips-indexer-selection/cronjobs/compute_scores
python3 scripts/dips/docker_local.py build --target base -t local-network-dips-studio:base .dips/sources/subgraph-studio
python3 scripts/dips/render.py
scripts/dips/compose.sh build
