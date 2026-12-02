# DIPS local test evidence

Date: 2026-12-02. Branch: `feat/dips-studio-local-integration`. Base: `600a127`.

This report replaces the older run. It uses the source pins in [versions.json](versions.json), including Studio `b324f359`.
No staging or production changes occurred. No changes were pushed.

## Current run

- Run: `49d01963-8430-4472-b2ef-25166151b826`.
- Deployment: `QmS51rpijoF9gmQQpcw2u4Us3Rsr35FyoRhnss9fEghoPQ`.
- Agreement: `0x0aba7e4f2411a13daff298236d717b00`.
- Collection transaction: `0x3e062368957fb89da4f4d684276db2e53e76f8a2ebed30e3eb9bb8f5601bb01e`.

| Check                                                                            | Result                                                                               |
| -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Configuration, Docker isolation, source validation, and verification regressions | 58 tests passed                                                                      |
| Python parsing, shell syntax, JavaScript syntax, and Compose validation          | Passed                                                                               |
| Studio deployment → cron → Kafka → Dipper → IISA → indexer                       | Passed                                                                               |
| Accepted agreement, indexing, and active unpublished allocation                  | Passed                                                                               |
| Gateway query                                                                    | Passed. returned data advanced beyond the live check boundary                        |
| Indexing payment                                                                 | Passed. receipt and collection log match the current canonical chain                 |
| Studio RPC observation and Kafka event feedback                                  | Passed. fresh observation matches this agreement, without observation errors         |
| Indexer status through Studio and directly                                       | Passed. healthy, synced, and unpaused                                                |
| Controlled chain restart                                                         | Passed. historical hashes, balance, contract code, and collection receipt survived   |
| Indexing after restart                                                           | Passed. indexed blocks advanced beyond the post-restart boundary and match the chain |
| Full-stack runtime resume                                                        | Passed. 22 services resumed and ten initialization start times stayed unchanged      |
| Independent review                                                               | Two reviewers inspected the code and cross-reviewed the fixes                        |
| Final state                                                                      | Stack stopped. containers, volumes, and isolated sources preserved                   |

[The JSON evidence](test-evidence.json) records source revisions, stage times, query results, observations, receipt proofs, restart checks, and shutdown exit codes.
The payment check proves an existing collection on the current chain. It does not prove continued collection scheduling.

## Review and execution fixes

- Reject remote Docker endpoints and remote build overrides.
- Reject unexpected source files before builds and checks. Permit only known build outputs and generated Studio test keys.
- Remove the local gateway's external x402 route.
- Use Docker init, explicit `exec`, SIGTERM, and shutdown grace periods.
- Wait for runtime dependencies during resume. Completed initialization jobs cannot establish current dependency health.
- Keep failed or interrupted checks from retaining successful stage evidence.
- Require fresh Studio observations and the expected agreement identity.
- Verify query advancement, canonical payment logs, and indexing after the restart boundary.

The first runtime update exposed an indexer startup race. Direct health dependencies and ordered resume fixed it.
The earlier stop recorded forced exits. Docker init and launcher fixes were applied before the final stop.
Final stop still required SIGKILL for: `studio-deployment-router`, `studio-query-proxy`. These services do not have proven graceful shutdown. Other nonzero shutdown results: `graph-tally-escrow-manager` exited 1.

## Recovery limits

The initial recovered deployment also passed the original three checks. This report records the fresh run after stricter verification was added.
No contract provisioning or database initialization job was rerun. Existing runtime images and built Studio artifacts were reused.
A clean bootstrap was reported in the earlier session. It was not repeated after these review fixes.

One indexer and synthetic IISA scores cannot prove a published target of three or production indexer selection.
The static gateway key does not test Studio API-key distribution. Browser login, publication, archive, delete, and shared-target workflows remain untested.
Billing, Safe, Infura, and production issuance funding remain outside this test.

A controlled restart is not a power-loss test. Pre-crash database and cache records are not proof of current on-chain state.
The checks now bind evidence to the run's chain checkpoint and canonical collection receipt.

## Earlier Studio validation

The earlier session reported 86 focused Studio tests, package type checks, lint, formatting, dependency installation, and selected backend builds passing.
This recovery session did not repeat those checks or run the full Studio gate.
Studio commit `b324f359` remains local and unpushed. No further Studio patch was needed.

## Resume

From the local-network repository, run `scripts/dips/resume.sh`. It starts existing runtime containers and waits for health. It does not provision contracts.
Stop the stack with `scripts/dips/compose.sh stop` when idle. Keep the volumes. The chain mines continuously while active.
