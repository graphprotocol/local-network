// Run with Bun through seed-user.sh in the isolated local Studio container.
const { createRequire } = require("node:module");

function validateInput(args, env) {
  if (
    env.ENVIRONMENT !== "local" ||
    env.STUDIO_API_ENVIRONMENT !== "local" ||
    env.DB_HOST !== "postgres" ||
    env.DB_NAME !== "studio" ||
    (env.DB_PORT !== undefined && env.DB_PORT !== "5432")
  ) {
    throw new Error(
      "Seed requires the local Studio database (postgres:5432/studio).",
    );
  }
  if (env.DATABASE_URL !== undefined) {
    const url = new URL(env.DATABASE_URL);
    if (
      !["postgres:", "postgresql:"].includes(url.protocol) ||
      url.hostname !== "postgres" ||
      (url.port && url.port !== "5432") ||
      url.pathname !== "/studio" ||
      url.search ||
      url.hash
    ) {
      throw new Error(
        "DATABASE_URL must target postgres:5432/studio without overrides.",
      );
    }
  }
  if (
    args.length !== 1 ||
    args[0].length !== 42 ||
    !/^0x[0-9a-fA-F]{40}$/.test(args[0])
  ) {
    throw new Error(
      "Supply one public wallet address (0x plus 40 hex characters).",
    );
  }
  if (/^0x0{40}$/.test(args[0])) {
    throw new Error("The zero address cannot sign in.");
  }
}

async function seedUser(args, env, studioRequire) {
  validateInput(args, env);
  const { toAddress } = studioRequire("@graphprotocol/common-ts");
  const ethAddress = toAddress(args[0]);
  // Load the same source models as the canonical seed. Seeds are excluded from lib/.
  const { User } = studioRequire("./packages/shared/src/models/objection");
  const db = User.knex();
  const previousAddress = env.ETH_ADDRESS;
  try {
    const connection = db.client.config.connection;
    if (
      connection.host !== "postgres" ||
      connection.port !== 5432 ||
      connection.database !== "studio"
    ) {
      throw new Error("Studio resolved a non-local seed database.");
    }
    const caseVariant = await User.query()
      .whereRaw('lower("ethAddress") = lower(?)', [ethAddress])
      .whereNot("ethAddress", ethAddress)
      .first();
    if (caseVariant) {
      throw new Error(
        "Existing wallet account uses non-checksum address casing. Resolve it before seeding.",
      );
    }
    env.ETH_ADDRESS = ethAddress;
    const { seed } = studioRequire(
      "./packages/shared/src/database/seeds/seed-local-user.ts",
    );
    await seed();
  } finally {
    if (previousAddress === undefined) delete env.ETH_ADDRESS;
    else env.ETH_ADDRESS = previousAddress;
    await db.destroy();
  }
}

module.exports = { seedUser, validateInput };

if (require.main === module) {
  seedUser(
    process.argv.slice(2),
    process.env,
    createRequire("/app/package.json"),
  ).catch((error) => {
    console.error(`Local Studio seed failed: ${error.message}`);
    process.exitCode = 1;
  });
}
