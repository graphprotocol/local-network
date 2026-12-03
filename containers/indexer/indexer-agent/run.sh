#!/bin/sh
set -eu
# shellcheck source=/dev/null
. /opt/config/.env

# shellcheck source=/dev/null
. /opt/shared/lib.sh

# Per-indexer overrides. The primary indexer leaves these unset and inherits
# the default identity (RECEIVER_*) and service hostnames; extras inject their
# own values via compose `environment:`. Keep names identical to tap-agent.
INDEXER_ADDRESS="${INDEXER_ADDRESS:-$RECEIVER_ADDRESS}"
INDEXER_SECRET="${INDEXER_SECRET:-$RECEIVER_SECRET}"
INDEXER_OPERATOR_MNEMONIC="${INDEXER_OPERATOR_MNEMONIC:-$INDEXER_MNEMONIC}"
INDEXER_DB_NAME="${INDEXER_DB_NAME:-indexer_components_1}"
POSTGRES_PORT="${POSTGRES_PORT:-5432}"
GRAPH_NODE_HOST="${GRAPH_NODE_HOST:-graph-node}"
PROTOCOL_GRAPH_NODE_HOST="${PROTOCOL_GRAPH_NODE_HOST:-graph-node}"
POSTGRES_HOST="${POSTGRES_HOST:-postgres}"
INDEXER_SVC_HOST="${INDEXER_SVC_HOST:-indexer-service}"

token_address=$(contract_addr L2GraphToken.address horizon)
staking_address=$(contract_addr HorizonStaking.address horizon)
indexer_stake="$(cast call "--rpc-url=http://chain:${CHAIN_RPC_PORT}" \
  "${staking_address}" 'getStake(address) (uint256)' "${INDEXER_ADDRESS}")"
echo "indexer_stake=${indexer_stake}"
if [ "${indexer_stake}" = "0" ]; then
  # transfer ETH to indexer
  cast send "--rpc-url=http://chain:${CHAIN_RPC_PORT}" --confirmations=0 "--mnemonic=${MNEMONIC}" \
    --value=1ether "${INDEXER_ADDRESS}"
  # transfer 100,000 GRT to indexer
  cast send "--rpc-url=http://chain:${CHAIN_RPC_PORT}" --confirmations=0 "--mnemonic=${MNEMONIC}" \
    "${token_address}" 'transfer(address,uint256)' "${INDEXER_ADDRESS}" '100000000000000000000000'
  # stake required GRT for indexer registration
  cast send "--rpc-url=http://chain:${CHAIN_RPC_PORT}" --confirmations=0 "--private-key=${INDEXER_SECRET}" \
    "${token_address}" 'approve(address,uint256)' "${staking_address}" '100000000000000000000000'
  cast send "--rpc-url=http://chain:${CHAIN_RPC_PORT}" --confirmations=0 "--private-key=${INDEXER_SECRET}" \
    "${staking_address}" 'stake(uint256)' '100000000000000000000000'
fi

# Authorize the indexer as its own operator for the SubgraphService
# This is required for attestation verification in Horizon
subgraph_service_address=$(contract_addr SubgraphService.address subgraph-service)
operator_authorized="$(cast call "--rpc-url=http://chain:${CHAIN_RPC_PORT}" \
  "${staking_address}" 'isAuthorized(address,address,address)(bool)' \
  "${INDEXER_ADDRESS}" "${subgraph_service_address}" "${INDEXER_ADDRESS}")"
echo "operator_authorized=${operator_authorized}"
if [ "${operator_authorized}" = "false" ]; then
  echo "Authorizing indexer as operator for SubgraphService..."
  cast send "--rpc-url=http://chain:${CHAIN_RPC_PORT}" --confirmations=0 "--private-key=${INDEXER_SECRET}" \
    "${staking_address}" 'setOperator(address,address,bool)' \
    "${subgraph_service_address}" "${INDEXER_ADDRESS}" "true"
fi

export INDEXER_AGENT_HORIZON_ADDRESS_BOOK=/opt/config/horizon.json
export INDEXER_AGENT_SUBGRAPH_SERVICE_ADDRESS_BOOK=/opt/config/subgraph-service.json
# Stub address book — see graph-contracts/run.sh for shape rationale. Required
# by @semiotic-labs/tap-contracts-bindings, which has no chainId 1337 baked in.
export INDEXER_AGENT_TAP_ADDRESS_BOOK=/opt/config/tap-contracts.json
# Protocol subgraphs (network, epoch, indexing-payments, tap) live on the
# primary's graph-node, so extras query the same endpoints. The agent's own
# graph-node endpoints use GRAPH_NODE_HOST (equals primary for the primary).
export INDEXER_AGENT_EPOCH_SUBGRAPH_ENDPOINT="http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/block-oracle"
export INDEXER_AGENT_GATEWAY_ENDPOINT="http://gateway:${GATEWAY_PORT}"
export INDEXER_AGENT_GRAPH_NODE_QUERY_ENDPOINT="http://${GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}"
export INDEXER_AGENT_GRAPH_NODE_ADMIN_ENDPOINT="http://${GRAPH_NODE_HOST}:${GRAPH_NODE_ADMIN_PORT}"
export INDEXER_AGENT_GRAPH_NODE_STATUS_ENDPOINT="http://${GRAPH_NODE_HOST}:${GRAPH_NODE_STATUS_PORT}/graphql"
export INDEXER_AGENT_IPFS_ENDPOINT="http://ipfs:${IPFS_RPC_PORT}"
export INDEXER_AGENT_INDEXER_ADDRESS="${INDEXER_ADDRESS}"
export INDEXER_AGENT_INDEXER_MANAGEMENT_PORT="${INDEXER_MANAGEMENT_PORT}"
export INDEXER_AGENT_INDEX_NODE_IDS=default
export INDEXER_AGENT_INDEXER_GEO_COORDINATES="1 1"
export INDEXER_AGENT_VOUCHER_REDEMPTION_THRESHOLD=0.01
export INDEXER_AGENT_NETWORK_SUBGRAPH_ENDPOINT="http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/graph-network"
# indexing-payments subgraph is deployed by subgraph-deploy.
export INDEXER_AGENT_INDEXING_PAYMENTS_SUBGRAPH_ENDPOINT="http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/indexing-payments"
# TAP subgraph is no longer deployed on this branch (escrow moved into Horizon),
# but the agent crashes if the TapSubgraph URL is undefined. Point at a stale 404
# endpoint so it starts; TAP query-fee paths error gracefully, DIPs doesn't use it.
export INDEXER_AGENT_TAP_SUBGRAPH_ENDPOINT="http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/semiotic/tap"
export INDEXER_AGENT_NETWORK_PROVIDER="http://chain:${CHAIN_RPC_PORT}"
export INDEXER_AGENT_MNEMONIC="${INDEXER_OPERATOR_MNEMONIC}"
export INDEXER_AGENT_POSTGRES_DATABASE="${INDEXER_DB_NAME}"
export INDEXER_AGENT_POSTGRES_HOST="${POSTGRES_HOST}"
export INDEXER_AGENT_POSTGRES_PORT="${POSTGRES_PORT}"
export INDEXER_AGENT_POSTGRES_USERNAME=postgres
export INDEXER_AGENT_POSTGRES_PASSWORD=
export INDEXER_AGENT_PUBLIC_INDEXER_URL="http://${INDEXER_SVC_HOST}:${INDEXER_SERVICE_PORT}"
export INDEXER_AGENT_MAX_PROVISION_INITIAL_SIZE=200000
export INDEXER_AGENT_CONFIRMATION_BLOCKS=1
export INDEXER_AGENT_LOG_LEVEL="${LOCAL_INDEXER_LOG_LEVEL:-trace}"

# DIPs: enable the agent's on-chain accept path when RecurringCollector is
# deployed (mirrors the [dips] block in indexer-service/run.sh). Without it the
# agent never polls pending_rca_proposals or accepts, so every offer expires.
recurring_collector=$(contract_addr RecurringCollector.address horizon 2>/dev/null) || recurring_collector=""
if [ -n "$recurring_collector" ]; then
  if [ -n "${LOCAL_OFFCHAIN_SUBGRAPH_NAMES:-}" ]; then
    offchain="${INDEXER_AGENT_OFFCHAIN_SUBGRAPHS:-}"
    for name in $LOCAL_OFFCHAIN_SUBGRAPH_NAMES; do
      deployment=$(wait_for_gql \
        "http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/$name" \
        '{ _meta { deployment } }' '.data._meta.deployment' 180)
      offchain="${offchain:+$offchain,}$deployment"
      response=$(curl -fsS "http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_ADMIN_PORT}" \
        -H 'content-type: application/json' \
        -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"subgraph_resume\",\"params\":{\"deployment\":\"$deployment\"}}")
      printf '%s' "$response" | jq -e '.error == null' >/dev/null
    done
    export INDEXER_AGENT_OFFCHAIN_SUBGRAPHS="$offchain"
  else
    # Pin the indexing-payments subgraph as an offchain subgraph so
    # reconcileDeployments doesn't pause it (the indexer has no allocation for it).
    # subgraph-deploy runs in parallel, so poll for it for up to 3 minutes.
    echo "Waiting for indexing-payments subgraph..."
    INDEXING_PAYMENTS_DEPLOYMENT=""
    for _ip_attempt in $(seq 1 36); do
      INDEXING_PAYMENTS_DEPLOYMENT=$(curl -s "http://${PROTOCOL_GRAPH_NODE_HOST}:${GRAPH_NODE_GRAPHQL_PORT}/subgraphs/name/indexing-payments" \
        -H 'content-type: application/json' \
        -d '{"query":"{ _meta { deployment } }"}' 2>/dev/null \
        | python3 -c "import json,sys; print(json.load(sys.stdin)['data']['_meta']['deployment'])" 2>/dev/null || true)
      if [ -n "${INDEXING_PAYMENTS_DEPLOYMENT}" ]; then
        break
      fi
      [ $((_ip_attempt % 6)) -eq 0 ] && echo "  still waiting for indexing-payments subgraph (attempt ${_ip_attempt}/36)..."
      sleep 5
    done
    if [ -n "${INDEXING_PAYMENTS_DEPLOYMENT}" ]; then
      echo "Adding indexing-payments (${INDEXING_PAYMENTS_DEPLOYMENT}) to offchain subgraphs"
      export INDEXER_AGENT_OFFCHAIN_SUBGRAPHS="${INDEXING_PAYMENTS_DEPLOYMENT}"
    else
      echo "WARNING: indexing-payments subgraph not found after 3m — DIPs accept path will stall"
    fi

  fi

  echo "Enabling DIPs (RecurringCollector=${recurring_collector})"
  export INDEXER_AGENT_ENABLE_DIPS=true
  export INDEXER_AGENT_DIPS_EPOCHS_MARGIN=1
  export INDEXER_AGENT_DIPPER_ENDPOINT="http://dipper:${DIPPER_INDEXER_RPC_PORT}"
  export INDEXER_AGENT_DIPS_ALLOCATION_AMOUNT="${LOCAL_DIPS_ALLOCATION_AMOUNT:-1}"
  # Collect near the start of the window. Default 50 aims midway, which on the
  # 1h-to-1day window needs ~12.5h of chain time; 1 collects as soon as the
  # contract's minimum interval passes, which the e2e's time advance reaches.
  export INDEXER_AGENT_DIPS_COLLECTION_TARGET="${LOCAL_DIPS_COLLECTION_TARGET:-1}"
  # Faster reconciliation for local testing (default 120s is too slow).
  export INDEXER_AGENT_POLLING_INTERVAL=15000
fi

exec node ./dist/index.js start
