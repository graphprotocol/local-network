#!/bin/bash
set -euo pipefail
# Reuse the locked payments-subgraph toolchain. Never deploy directly to graph-node.
cp -R /opt/fixture /opt/indexing-payments-subgraph/local-fixture
cd /opt/indexing-payments-subgraph
# A new manifest CID prevents a previous successful run from hiding a broken request flow.
node --input-type=module -e 'import {appendFileSync} from "node:fs"; appendFileSync("local-fixture/subgraph.yaml", "description: DIPS smoke " + process.env.DIPS_TEST_VERSION + "\n")'
npx graph codegen local-fixture/subgraph.yaml --output-dir local-fixture/generated
npx graph deploy dips-local-smoke local-fixture/subgraph.yaml \
  --node http://studio-deployment-router:4001/deploy \
  --ipfs http://ipfs:5001 --deploy-key local-dips-smoke-key \
  --version-label "${DIPS_TEST_VERSION:-v1}"
