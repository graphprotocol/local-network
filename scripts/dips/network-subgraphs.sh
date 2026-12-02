#!/bin/bash
set -euo pipefail
# Keep the baseline deploy flow, replacing only its incomplete local address generator.
grep -q 'npx ts-node config/localNetworkAddressScript.ts' /opt/run.sh
sed 's@npx ts-node config/localNetworkAddressScript.ts@node /opt/dips/network-addresses.cjs@' /opt/run.sh > /tmp/deploy-dips-subgraphs.sh
timeout 300 bash /tmp/deploy-dips-subgraphs.sh
