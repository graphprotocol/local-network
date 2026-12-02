// Dedicated local session keys. Studio's session JWT contract requires ES256.
const {
  createPrivateKey,
  createPublicKey,
  generateKeyPairSync,
} = require("node:crypto");
const { mkdirSync, readFileSync, writeFileSync } = require("node:fs");
const { join } = require("node:path");

function ensureLocalKeys(directory) {
  mkdirSync(directory, { recursive: true });
  const privatePath = join(directory, "test-private.pem");
  const publicPath = join(directory, "test-public.pem");
  try {
    const key = createPrivateKey(readFileSync(privatePath));
    const publicKey = createPublicKey(readFileSync(publicPath));
    if (
      key.asymmetricKeyType === "ec" &&
      key.asymmetricKeyDetails?.namedCurve === "prime256v1" &&
      createPublicKey(key)
        .export({ type: "spki", format: "der" })
        .equals(publicKey.export({ type: "spki", format: "der" }))
    )
      return false;
  } catch (error) {
    if (error.code === "EACCES" || error.code === "EPERM") throw error;
    // Missing, invalid, or incompatible local test keys need a new pair.
  }
  const { privateKey, publicKey } = generateKeyPairSync("ec", {
    namedCurve: "prime256v1",
    privateKeyEncoding: { type: "pkcs8", format: "pem" },
    publicKeyEncoding: { type: "spki", format: "pem" },
  });
  writeFileSync(privatePath, privateKey, { mode: 0o600 });
  writeFileSync(publicPath, publicKey);
  return true;
}
module.exports = { ensureLocalKeys };
if (require.main === module) {
  if (process.env.ENVIRONMENT !== "local")
    throw new Error("Local Studio keys require ENVIRONMENT=local");
  const replaced = ensureLocalKeys("/app/packages/keys");
  console.log(
    replaced
      ? "Created local ES256 session keys. Restart API and UI if active."
      : "Local ES256 session keys are valid.",
  );
}
