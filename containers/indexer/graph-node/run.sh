#!/bin/sh
set -eu
. /opt/config/.env

# Allow env var overrides for multi-indexer support
POSTGRES_HOST="${POSTGRES_HOST:-postgres}"

# graph-node has issues if there isn't at least one block on the chain
curl -sf "http://chain:${CHAIN_RPC_PORT}" \
  -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"anvil_mine","params":[]}'

export ETHEREUM_RPC="hardhat:http://chain:${CHAIN_RPC_PORT}/"
export GRAPH_ALLOW_NON_DETERMINISTIC_FULLTEXT_SEARCH="true"
unset GRAPH_NODE_CONFIG
export IPFS="http://ipfs:${IPFS_RPC_PORT}"
export POSTGRES_URL="postgresql://postgres:@${POSTGRES_HOST}:${POSTGRES_PORT}/graph_node_1"
exec graph-node
