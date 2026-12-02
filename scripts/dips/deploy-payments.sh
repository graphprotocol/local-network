#!/bin/bash
set -euo pipefail
cd /opt/indexing-payments-subgraph
cp /opt/config/indexing-payments.json config/hardhat.json
npm run prepare:hardhat
npm run build
if ! curl -sf http://graph-node:8000/subgraphs/name/indexing-payments -H 'Content-Type: application/json' --data '{"query":"{_meta{deployment}}"}' | grep -q '"deployment"'; then
  npx graph create --node http://graph-node:8020 indexing-payments
fi
npx graph deploy --node http://graph-node:8020 --ipfs http://ipfs:5001 --version-label local-dips indexing-payments
