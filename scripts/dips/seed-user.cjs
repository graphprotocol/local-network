// Run through seed-user.sh in the isolated local Studio container.
const { createRequire } = require("node:module");
const studioRequire = createRequire("/app/package.json");

async function main() {
  if (
    process.env.ENVIRONMENT !== "local" ||
    process.env.DB_HOST !== "postgres" ||
    process.env.DB_NAME !== "studio"
  ) {
    throw new Error(
      "Seed requires the local Studio database (postgres/studio).",
    );
  }
  const args = process.argv.slice(2);
  if (args.length !== 1 || !/^0x[0-9a-fA-F]{40}$/.test(args[0])) {
    throw new Error(
      "Supply one public wallet address (0x plus 40 hex characters).",
    );
  }
  const { toAddress } = studioRequire("@graphprotocol/common-ts");
  const ethAddress = toAddress(args[0]);
  if (/^0x0{40}$/.test(ethAddress))
    throw new Error("The zero address cannot sign in.");
  const { User } = studioRequire(
    "./packages/shared/lib/models/objection/User.js",
  );
  const db = User.knex();
  try {
    const result = await db.transaction(async (trx) => {
      // Serialize repeated seed calls for this address. Studio's unique constraint remains in force.
      await trx.raw("SELECT pg_advisory_xact_lock(hashtext(?))", [
        ethAddress.toLowerCase(),
      ]);
      const existing = await User.query(trx)
        .whereRaw('lower("ethAddress") = lower(?)', [ethAddress])
        .first();
      if (existing)
        return {
          status: "exists",
          userId: existing.id,
          address: existing.ethAddress,
        };
      // Model hooks create the deploy key, channel, and default notification settings.
      const user = await User.query(trx).insert({ ethAddress });
      return { status: "created", userId: user.id, address: user.ethAddress };
    });
    console.log(JSON.stringify(result));
  } finally {
    await db.destroy();
  }
}

main().catch((error) => {
  console.error(`Local Studio seed failed: ${error.message}`);
  process.exitCode = 1;
});
