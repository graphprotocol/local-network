// Offline checks: node scripts/dips/test_seed_user.cjs
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { createRequire } = require("node:module");
const { resolve } = require("node:path");
const { seedUser, validateInput } = require("./seed-user.cjs");
const studioRequire = createRequire(
  resolve(__dirname, "../../.dips/sources/subgraph-studio/package.json"),
);
const { toAddress } = studioRequire("@graphprotocol/common-ts");
const address = "0xabcdefabcdefabcdefabcdefabcdefabcdefabcd";
const checksum = toAddress(address);
const localEnv = () => ({
  ENVIRONMENT: "local",
  STUDIO_API_ENVIRONMENT: "local",
  DB_HOST: "postgres",
  DB_NAME: "studio",
  DATABASE_URL: "postgresql://postgres:postgres@postgres:5432/studio",
});

// Stub only the adapter boundary. Canonical seed behavior belongs to Studio.
function fixture(caseVariant, failure) {
  const env = localEnv();
  const calls = [];
  const db = {
    client: {
      config: {
        connection: { host: "postgres", port: 5432, database: "studio" },
      },
    },
    destroy: async () => calls.push("destroy"),
  };
  const query = {
    whereRaw(sql, values) {
      assert.equal(sql, 'lower("ethAddress") = lower(?)');
      assert.deepEqual(values, [checksum]);
      return this;
    },
    whereNot(column, value) {
      assert.equal(column, "ethAddress");
      assert.equal(value, checksum);
      return this;
    },
    first: async () => caseVariant,
  };
  function load(name) {
    if (name === "@graphprotocol/common-ts") return { toAddress };
    if (name === "./packages/shared/src/models/objection")
      return { User: { knex: () => db, query: () => query } };
    assert.equal(
      name,
      "./packages/shared/src/database/seeds/seed-local-user.ts",
    );
    return {
      seed: async () => {
        calls.push(env.ETH_ADDRESS);
        if (failure) throw failure;
      },
    };
  }
  return { env, calls, db, load };
}

test("rejects non-local environment and database overrides", () => {
  for (const override of [
    { ENVIRONMENT: "production" },
    { STUDIO_API_ENVIRONMENT: "staging" },
    { DB_HOST: "remote" },
    { DB_NAME: "production" },
    { DB_PORT: "5433" },
    ...[
      "postgresql://remote/studio",
      "postgresql://postgres/production",
      "postgresql://postgres:5433/studio",
      "postgresql://postgres/studio?host=remote",
      "https://postgres/studio",
      "",
    ].map((DATABASE_URL) => ({ DATABASE_URL })),
  ])
    assert.throws(() =>
      validateInput([address], { ...localEnv(), ...override }),
    );
  validateInput([address], localEnv());
});

test("rejects invalid arguments and checksum before loading models", async () => {
  for (const args of [
    [],
    [address, "extra"],
    ["0x" + "0".repeat(40)],
    [address + "\n"],
    ["$(id)"],
    [address.replace("a", "A")],
  ]) {
    const loads = [];
    await assert.rejects(
      seedUser(args, localEnv(), (name) => {
        loads.push(name);
        return { toAddress };
      }),
    );
    assert.ok(loads.every((name) => name === "@graphprotocol/common-ts"));
  }
});

test("calls canonical seed with the same checksum for repeated input case variants", async () => {
  const f = fixture();
  for (const input of [address, "0x" + address.slice(2).toUpperCase()]) {
    await seedUser([input], f.env, f.load);
  }
  assert.deepEqual(f.calls, [checksum, "destroy", checksum, "destroy"]);
  assert.equal(f.env.ETH_ADDRESS, undefined);
});

test("refuses an existing case-variant row before invoking the canonical seed", async () => {
  const f = fixture({ ethAddress: address });
  await assert.rejects(
    seedUser([address], f.env, f.load),
    /non-checksum address casing/,
  );
  assert.deepEqual(f.calls, ["destroy"]);
});

test("cleans up and restores environment after canonical failure", async () => {
  const f = fixture(undefined, new Error("seed failed"));
  f.env.ETH_ADDRESS = "previous";
  await assert.rejects(seedUser([address], f.env, f.load), /seed failed/);
  assert.deepEqual(f.calls, [checksum, "destroy"]);
  assert.equal(f.env.ETH_ADDRESS, "previous");
});

test("refuses a resolved non-local model connection", async () => {
  const f = fixture();
  f.db.client.config.connection.host = "remote";
  await assert.rejects(seedUser([address], f.env, f.load), /non-local/);
  assert.deepEqual(f.calls, ["destroy"]);
});
