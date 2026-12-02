// Test the local HTTP sign-in flow with a temporary wallet, never a user's key.
const assert = require("node:assert/strict");
const { createRequire } = require("node:module");
const { resolve } = require("node:path");
const { writeFileSync } = require("node:fs");
const { execFileSync } = require("node:child_process");
const root = resolve(__dirname, "../..");
const studioRequire = createRequire(
  resolve(root, ".dips/sources/subgraph-studio/package.json"),
);
const { Wallet } = studioRequire("ethers");
const { createSiweMessage } = studioRequire("viem/siwe");
const origin = "http://localhost:5000";
const cookies = new Map();
async function post(route, body) {
  const response = await fetch(`${origin}/studio/api/auth/${route}/`, {
    method: "POST",
    headers: {
      origin,
      "x-studio-csrf": "1",
      "content-type": "application/json",
      cookie: [...cookies].map(([k, v]) => `${k}=${v}`).join("; "),
    },
    body: JSON.stringify(body ?? {}),
    signal: AbortSignal.timeout(90_000),
  });
  for (const cookie of response.headers.getSetCookie()) {
    const pair = cookie.split(";", 1)[0];
    const i = pair.indexOf("=");
    if (/max-age=-?0|Max-Age=-1/i.test(cookie) || !pair.slice(i + 1))
      cookies.delete(pair.slice(0, i));
    else cookies.set(pair.slice(0, i), pair.slice(i + 1));
  }
  assert.equal(
    response.status,
    200,
    `${route} returned HTTP ${response.status}`,
  );
  return response.json();
}
async function main() {
  execFileSync("python3", [
    resolve(root, "scripts/dips/docker_local.py"),
    "--check",
  ]);
  const wallet = Wallet.createRandom();
  const resultPath = resolve(root, ".dips/login-result.json");
  writeFileSync(
    resultPath,
    JSON.stringify({ status: "running", testedAt: new Date().toISOString() }) +
      "\n",
  );
  let result;
  try {
    execFileSync(resolve(root, "scripts/dips/seed-user.sh"), [wallet.address], {
      stdio: "ignore",
    });
    const { nonce } = await post("nonce");
    assert.equal(typeof nonce, "string");
    const message = createSiweMessage({
      domain: "localhost:5000",
      address: wallet.address,
      statement: "This won't cost you any Ether",
      uri: origin,
      version: "1",
      chainId: 1,
      nonce,
    });
    const { session } = await post("login", {
      ethAddress: wallet.address,
      message,
      signature: await wallet.signMessage(message),
    });
    assert.equal(
      session.ethAddress.toLowerCase(),
      wallet.address.toLowerCase(),
    );
    const restored = await post("session");
    assert.equal(restored.session.id, session.id);
    await post("logout");
    assert.equal((await post("session")).session, null);
    result = {
      status: "pass",
      testedAt: new Date().toISOString(),
      nonce: "pass",
      signedLogin: "pass",
      sessionRestore: "pass",
      logout: "pass",
      browserWalletUi: "not tested",
    };
  } finally {
    // The generated address belongs only to this check. Do not retain its account.
    assert.match(wallet.address, /^0x[0-9a-fA-F]{40}$/);
    execFileSync(
      resolve(root, "scripts/dips/compose.sh"),
      [
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        "postgres",
        "-d",
        "studio",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        `BEGIN; DELETE FROM seed_run WHERE metadata->>'ethAddress'='${wallet.address}'; DELETE FROM "Users" WHERE "ethAddress"='${wallet.address}'; COMMIT;`,
      ],
      { stdio: "ignore" },
    );
  }
  writeFileSync(resultPath, JSON.stringify(result, null, 2) + "\n");
  console.log("PASS: local seeded-wallet login, session restore, and logout.");
}
main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
