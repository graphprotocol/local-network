const assert = require("node:assert/strict");
const { test } = require("node:test");
const { generateKeyPairSync } = require("node:crypto");
const {
  mkdtempSync,
  readFileSync,
  writeFileSync,
  rmSync,
  statSync,
} = require("node:fs");
const { join, resolve } = require("node:path");
const { tmpdir } = require("node:os");
const { createRequire } = require("node:module");
const { ensureLocalKeys } = require("./studio-keys.cjs");
const jwt = createRequire(
  resolve(__dirname, "../../.dips/sources/subgraph-studio/package.json"),
)("jsonwebtoken");
function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), "dips-jwt-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}
function roundtrip(dir) {
  const token = jwt.sign(
    { sub: "local-test" },
    readFileSync(join(dir, "test-private.pem")),
    { algorithm: "ES256" },
  );
  assert.equal(
    jwt.verify(token, readFileSync(join(dir, "test-public.pem")), {
      algorithms: ["ES256"],
    }).sub,
    "local-test",
  );
}
test("fresh local keys sign and verify Studio ES256 JWTs", (t) => {
  const dir = fixture(t);
  assert.equal(ensureLocalKeys(dir), true);
  assert.equal(statSync(join(dir, "test-private.pem")).mode & 0o777, 0o600);
  roundtrip(dir);
});
test("replaces the old RSA keys that cause login failure", (t) => {
  const dir = fixture(t);
  const pair = generateKeyPairSync("rsa", {
    modulusLength: 2048,
    privateKeyEncoding: { type: "pkcs8", format: "pem" },
    publicKeyEncoding: { type: "spki", format: "pem" },
  });
  writeFileSync(join(dir, "test-private.pem"), pair.privateKey, {
    mode: 0o600,
  });
  writeFileSync(join(dir, "test-public.pem"), pair.publicKey);
  assert.throws(
    () => jwt.sign({}, pair.privateKey, { algorithm: "ES256" }),
    /alg.*rsa/,
  );
  assert.equal(ensureLocalKeys(dir), true);
  roundtrip(dir);
});
test("retains a valid pair on repeat setup", (t) => {
  const dir = fixture(t);
  ensureLocalKeys(dir);
  const previous = readFileSync(join(dir, "test-private.pem"));
  assert.equal(ensureLocalKeys(dir), false);
  assert.deepEqual(readFileSync(join(dir, "test-private.pem")), previous);
  roundtrip(dir);
});
test("repairs a mismatched public key", (t) => {
  const dir = fixture(t),
    other = fixture(t);
  ensureLocalKeys(dir);
  ensureLocalKeys(other);
  writeFileSync(
    join(dir, "test-public.pem"),
    readFileSync(join(other, "test-public.pem")),
  );
  assert.equal(ensureLocalKeys(dir), true);
  roundtrip(dir);
});
