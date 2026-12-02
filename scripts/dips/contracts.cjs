// Local-only RAM setup. Horizon deploys the collector and escrow first.
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const req = createRequire(
  "/opt/contracts/packages/subgraph-service/package.json",
);
const { ethers } = req("ethers");
const root = "/opt/config";
function book(name) {
  return JSON.parse(fs.readFileSync(`${root}/${name}.json`));
}
function addr(b, key) {
  const v = b["1337"][key];
  return typeof v === "string" ? v : v.address;
}
function artifact(dir, name) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const file = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      const found = artifact(file, name);
      if (found) return found;
    } else if (entry.name === name + ".json") {
      const a = JSON.parse(fs.readFileSync(file));
      if (a.bytecode && a.abi) return a;
    }
  }
}
async function main() {
  const provider = new ethers.JsonRpcProvider("http://chain:8545");
  if ((await provider.getNetwork()).chainId !== 1337n)
    throw Error("Refusing non-local chain");
  const wallet = new ethers.NonceManager(
    new ethers.Wallet(process.env.ACCOUNT0_SECRET, provider),
  );
  const governor = await wallet.getAddress();
  const h = book("horizon"),
    s = book("subgraph-service");
  const collector = addr(h, "RecurringCollector"),
    escrow = addr(h, "PaymentsEscrow"),
    token = addr(h, "L2GraphToken");
  const service = addr(s, "SubgraphService");
  const ramArtifact = artifact(
    "/opt/contracts/packages/issuance/artifacts/contracts",
    "RecurringAgreementManager",
  );
  const proxyArtifact = artifact(
    "/opt/contracts/packages/horizon/build/contracts",
    "TransparentUpgradeableProxy",
  );
  if (!ramArtifact || !proxyArtifact)
    throw Error("Missing compiled contract artifacts");
  let i = fs.existsSync(`${root}/issuance.json`) ? book("issuance") : {};
  let ramAddress = i["1337"]?.RecurringAgreementManager?.address;
  if (!ramAddress || (await provider.getCode(ramAddress)) === "0x") {
    const impl = await new ethers.ContractFactory(
      ramArtifact.abi,
      ramArtifact.bytecode,
      wallet,
    ).deploy(token, escrow);
    await impl.waitForDeployment();
    const init = new ethers.Interface(ramArtifact.abi).encodeFunctionData(
      "initialize",
      [governor],
    );
    const proxy = await new ethers.ContractFactory(
      proxyArtifact.abi,
      proxyArtifact.bytecode,
      wallet,
    ).deploy(await impl.getAddress(), governor, init);
    await proxy.waitForDeployment();
    ramAddress = await proxy.getAddress();
    i["1337"] = {
      ...i["1337"],
      RecurringAgreementManager: { address: ramAddress },
    };
    fs.writeFileSync(`${root}/issuance.json`, JSON.stringify(i, null, 2));
  }
  // Use a separate local signer. Other fixture services use account 0.
  const dipperSigner = ethers.HDNodeWallet.fromPhrase(
    process.env.MNEMONIC,
    undefined,
    "m/44'/60'/0'/0/2",
  );
  i["1337"].DipperSigner = {
    address: dipperSigner.address,
    secretKey: dipperSigner.privateKey,
  };
  fs.writeFileSync(`${root}/issuance.json`, JSON.stringify(i, null, 2));
  const ram = new ethers.Contract(ramAddress, ramArtifact.abi, wallet);
  for (const [role, account] of [
    // The bootstrap account needs this role to grant AGREEMENT_MANAGER_ROLE.
    ["OPERATOR_ROLE", governor],
    ["OPERATOR_ROLE", dipperSigner.address],
    ["AGREEMENT_MANAGER_ROLE", dipperSigner.address],
    ["COLLECTOR_ROLE", collector],
    ["DATA_SERVICE_ROLE", service],
  ]) {
    const hash = ethers.id(role);
    if (!(await ram.hasRole(hash, account)))
      await (await ram.grantRole(hash, account)).wait();
  }
  const grt = new ethers.Contract(
    token,
    [
      "function balanceOf(address) view returns(uint256)",
      "function transfer(address,uint256) returns(bool)",
    ],
    wallet,
  );
  const target = ethers.parseEther("10000");
  const balance = await grt.balanceOf(ramAddress);
  if (balance < target)
    await (await grt.transfer(ramAddress, target - balance)).wait();
  console.log(
    JSON.stringify({
      chainId: 1337,
      recurringCollector: collector,
      recurringAgreementManager: ramAddress,
      funded: true,
    }),
  );
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
