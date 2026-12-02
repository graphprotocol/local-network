// The pinned network-subgraph's local script omits issuanceAllocator.
// Generate the complete local address input without changing that checkout.
const fs = require("fs");
const h = JSON.parse(fs.readFileSync("/opt/config/horizon.json"))["1337"];
const s = JSON.parse(fs.readFileSync("/opt/config/subgraph-service.json"))[
  "1337"
];
const i = JSON.parse(fs.readFileSync("/opt/config/issuance.json"))["1337"];
const zero = "0x" + "0".repeat(40);
const get = (book, name) => book[name]?.address || zero;
const result = {
  controller: get(h, "Controller"),
  graphToken: get(h, "L2GraphToken"),
  epochManager: get(h, "EpochManager"),
  disputeManager: zero,
  horizonDisputeManager: get(s, "DisputeManager"),
  staking: get(h, "HorizonStaking"),
  stakingExtension: get(h, "HorizonStaking"),
  curation: get(h, "L2Curation"),
  rewardsManager: get(h, "RewardsManager"),
  serviceRegistry: zero,
  gns: get(h, "L2GNS"),
  ens: zero,
  ensPublicResolver: zero,
  blockNumber: "1",
  bridgeBlockNumber: "1",
  network: "hardhat",
  tokenLockManager: zero,
  subgraphNFT: get(h, "SubgraphNFT"),
  l1GraphTokenGateway: zero,
  l2GraphTokenGateway: get(h, "L2GraphTokenGateway"),
  ethereumDIDRegistry: zero,
  subgraphService: get(s, "SubgraphService"),
  graphPayments: get(h, "GraphPayments"),
  paymentsEscrow: get(h, "PaymentsEscrow"),
  graphTallyCollector: get(h, "GraphTallyCollector"),
  issuanceAllocator: get(i, "IssuanceAllocator"),
  isL1: false,
  useTokenLockManager: false,
};
if (result.issuanceAllocator === zero) {
  throw new Error("Missing local IssuanceAllocator address");
}
fs.writeFileSync(
  "config/generatedAddresses.json",
  JSON.stringify(result, null, 2),
);
