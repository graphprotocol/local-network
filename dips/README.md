# Studio DIPS local test

This setup uses a local chain, local contracts, and isolated service data. It does not use staging or production.

Use the `feat/dips-studio-local-integration` branch, based on `samuel/dips-dev-environment` at `7912f31`. The baseline `just up` setup remains separate.

This setup reuses Samuel's contract deployment, payments-subgraph deployment, IISA scoring, and shared service launchers. It adds pinned sources, Studio Kafka wiring, local isolation, and verification checks.

## Scope

The test covers this flow:

```mermaid
sequenceDiagram
    participant CLI as Graph CLI
    participant Studio as Studio router and cron
    participant Kafka as Redpanda
    participant Dipper
    participant IISA
    participant Indexer as Indexer service and agent
    participant Chain as Local contracts
    participant GraphNode as Graph Node
    participant Gateway
    CLI->>Studio: Deploy an unpublished version
    Studio->>Kafka: Propose one indexing agreement
    Kafka->>Dipper: Consume indexing request
    Dipper->>IISA: Select an indexer
    Dipper->>Indexer: Send signed agreement proposal
    Dipper->>Chain: Submit offer through agreement manager
    Indexer->>Chain: Start allocation and accept agreement
    Indexer->>GraphNode: Start indexing
    Gateway->>Indexer: Query deployment with local API key
    Indexer->>Chain: Collect indexing fees
```

IISA runs its selection service and scoring job. With limited local traffic and no GeoIP database, scoring can use its supported degraded mode. This uses real indexer discovery and prices with equal quality scores.

## Requirements

- Docker with Compose and BuildKit.
- Python 3.10 or later and Git.
- Access to the repositories in [versions.json](versions.json).
- Access to Studio's private npm packages. Set `STUDIO_NPMRC_PATH` to an existing npm configuration file.
- Free local service ports. Use `scripts/dips/compose.sh config` to inspect the complete port list. Builds also need substantial free disk space. The chain alone has a 16 GB memory limit for retained history and saved-state reloads.

The scripts create detached source copies in `.dips/sources`. They do not switch or modify sibling checkouts.
Source validation rejects tracked edits and unexpected untracked files. Known build outputs and the generated Studio test keys are allowed.

## Run

Run these commands from the repository root:

```bash
export STUDIO_NPMRC_PATH="$HOME/.npmrc"
scripts/dips/build.sh
scripts/dips/up.sh
python3 scripts/dips/smoke.py
python3 scripts/dips/verify-serving.py
python3 scripts/dips/verify-feedback.py
python3 scripts/dips/verify-restart.py
```

The npm configuration stays in a read-only mount during installation. Do not add private credentials to `.env` or this repository.

`smoke.py` seeds a local Studio project and deploys a new manifest through Studio. It checks DIPS mode, on-chain acceptance, and indexed data.

`verify-serving.py` checks a query through the gateway and an actual indexing payment. The gateway uses the static test key from `.env`. Studio API-key creation is not part of this test. Results go to `.dips/smoke-result.json`.

Run the checks in the order shown. They update the same evidence file. Do not run them concurrently.
Each check records its run ID and status. A failed or interrupted check cannot retain a passing result for that stage.
Run `python3 -B -m unittest discover -s scripts/dips -p 'test_*.py'` for configuration, isolation, and verification regression tests.
Run `node scripts/dips/test_seed_user.cjs` and `node scripts/dips/test_studio_keys.cjs` after Studio dependencies are installed.
Run `node scripts/dips/verify-login.cjs` to test seeded-wallet sign-in, session restore, and logout over HTTP. It removes its temporary account afterward.

The restart check covers a controlled chain restart. It does not prove consistency after a power loss or host crash. After a crash, use a fresh smoke deployment. Old database and cache records can outlive restored chain state.

The smoke test creates a new version and agreement on each run. Reset this test environment when you need clean state.
The chain mines every five seconds and stores historical state. Memory use grows with history. Monitor disk use and stop the stack when idle.

```bash
# Inspect only this test environment.
scripts/dips/compose.sh ps --all
scripts/dips/compose.sh logs --tail=100 dipper indexer-agent studio-dips-consumer

# Stop services when idle. Keep containers and data.
scripts/dips/compose.sh stop

# Resume existing containers without contract provisioning.
scripts/dips/resume.sh

# Remove containers. Keep their data.
scripts/dips/compose.sh down

# Remove only this test environment's data.
scripts/dips/compose.sh down --volumes
```

Do not use the baseline `just reset` command for this setup.

## Seed a wallet account

After the first setup, start the local stack with `scripts/dips/resume.sh`.
Run this command from the repository root. Replace the example with your public wallet address.

```bash
scripts/dips/seed-user.sh 0x1234567890123456789012345678901234567890
```

The command creates a local Studio account with the standard deploy key and notification settings.
The command uses Studio's existing local seed, which also creates a verified test email. Repeated runs keep the account and deploy key. The command does not print the deploy key.
It needs the local database and the built Studio image. It does not start services or provision contracts.

Open `http://localhost:5000` and sign in with that wallet. Seeding does not bypass wallet authentication.
It does not fund the wallet, create projects, or transfer the smoke-test project.
Local session keys use ES256. Setup preserves a valid pair and replaces incompatible test keys. After a key change, restart the API and UI.

## Configuration

| Item                         | Local value                          |
| ---------------------------- | ------------------------------------ |
| Compose project              | `local-network-dips-samuel`          |
| Protocol and source chain    | `eip155:1337` / `hardhat`            |
| Studio UI                    | `http://localhost:5000`              |
| Studio API                   | `http://localhost:14000/graphql`     |
| Deployment router            | `http://localhost:4001/deploy`       |
| Gateway                      | `http://localhost:17700/api`         |
| Graph Node query endpoint    | `http://localhost:18000`             |
| Graph Node status endpoint   | `http://localhost:18030/graphql`     |
| Local chain                  | `http://localhost:8545`              |
| Dipper admin RPC             | `http://localhost:19000`             |
| Development agreement target | `1`                                  |
| Published agreement target   | `3`. this setup has only one indexer |

The previous `local-network-dips` project and its volumes remain separate. Stop that project before this setup uses the same host ports.

All published container ports bind to `127.0.0.1`. Containers use service names and internal ports.
The scripts require a local Unix Docker socket and reject remote Docker endpoints. The local gateway omits the external x402 payment route.
Docker init forwards signals and reaps child processes. Runtime services use SIGTERM. The chain receives 120 seconds to save state. Other services receive 30 seconds.

[versions.json](versions.json) locks the DIPS source commits. Other runtime images and tools use the baseline `.env` and Dockerfiles. The DIPS renderer ignores shell overrides for baseline fixture variables. It also ignores `.env.local` and forces an unforked chain.

[configure.py](../scripts/dips/configure.py) generates Studio and Dipper settings from deployed contract addresses. Dipper uses Samuel's separate local signer. Samuel's deployment connects protocol issuance to the agreement manager. The local allocation is 100 GRT per block: 94 for the rewards manager and 6 for the agreement manager.

The indexer keeps the network, payments, and block-oracle subgraphs active through `--offchain-subgraphs`. No script publishes or directly deploys the smoke subgraph on Graph Node.

The gateway uses the unpublished-only discovery feature branch. That fix is needed for this empty network, even if production already has published subgraphs.

Studio uses its supported local options: `ENVIRONMENT=local`, `DIPS_LOCAL_TESTING_ENABLED=true`, and `DIPS_LOCAL_INDEXER_STATUS_URL=http://indexer-service:7601/status`.
These options permit chain 1337 events and this exact private status URL. Staging and production ignore them.
There is no separate Studio patch. Source preparation can use the sibling checkout or fetch the pinned Studio revision from upstream.

Dipper's local settings permit private indexer URLs and bypass its wall-clock checks. Keep these settings in this local environment.

## Known gaps

- The Studio scenario uses one indexer. Samuel's extra-indexer tools remain available for the baseline stack. Their use with this isolated Studio setup and a target of three still needs validation.
- Browser login, publication, archival, deletion, and shared-target changes need separate tests. Controlled chain restart recovery passed.
- Studio deployment-router and query-proxy still require forced shutdown after the timeout. The escrow manager exits with code 1. Chain and database shutdown passed.
- The notification router is absent. Notification reads and unseeded first-login onboarding fail. Use the seed command before sign-in.
- Billing, Safe, and Infura settings are local placeholders. These integrations are outside this test.
- Independent reviewers inspected the setup and verification scripts. See the evidence report for findings, fixes, and validation limits.

See [test-evidence.md](test-evidence.md) for executed checks and remaining limits.
