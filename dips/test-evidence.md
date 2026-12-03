# DIPS local test evidence

Date: 2026-12-02. Branch: `feat/dips-studio-local-integration`.
Base: `samuel/dips-dev-environment` at `7912f31`. The results below cover the combined setup.

This report replaces the earlier run on `600a127`. It uses the source pins in [versions.json](versions.json), including Studio `b324f359`.
No staging or production changes occurred.

## Current run

- Run: `79d711ba-eff8-4fa0-90ac-c07358b2a99c`.
- Deployment: `QmWrPFvHAszaq1ZFx7ZERAvefP9nwtFNadJTLHGVeCTZXK`.
- Agreement: `0x39f266c2fd9cb594798f7112ca1a3981`.
- Collection transaction: `0x49ca63b4226b4e0ba099a5e519bf011a1f9cfcd59a487033d887ec52a96d738d`.

| Check                                                           | Result                                                                                                          |
| --------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Fresh contracts, databases, and subgraph deployment             | Passed in the separate `local-network-dips-samuel` project                                                      |
| Samuel's issuance funding                                       | Configured 100 GRT/block: 94 to the rewards manager and 6 to the agreement manager. An indexing payment passed. |
| Real IISA service and scorer                                    | Passed in supported degraded mode. Used real discovery and prices with equal quality scores.                    |
| Studio deployment → cron → Kafka → Dipper → IISA → indexer      | Passed                                                                                                          |
| Accepted agreement, indexing, and active unpublished allocation | Passed                                                                                                          |
| Gateway query                                                   | Passed. Returned data advanced beyond the live check boundary.                                                  |
| Indexing payment                                                | Passed. The receipt and collection log match the canonical local chain.                                         |
| Studio RPC observation and Kafka feedback                       | Passed. A fresh observation matches this agreement and healthy indexer status.                                  |
| Controlled chain restart                                        | Passed after the memory fix. History, balance, contract code, and payment proof survived.                       |
| Indexing after restart                                          | Passed. New indexed blocks match the canonical chain.                                                           |
| Full runtime stop and resume                                    | Passed. All 22 runtime services resumed. Eight initialization jobs kept their original start times.             |
| Serving after full resume                                       | Passed. Gateway data advanced and the Studio UI returned HTTP 200.                                              |
| Wallet seed                                                     | Passed. The canonical Studio seed creates verified test email and preserves account/key on repeat runs.         |
| Regression checks                                               | 64 Python tests and six seed tests passed.                                                                      |
| Syntax and configuration                                        | Python parsing, shell syntax, Compose validation, and diff checks passed.                                       |
| Independent review                                              | Two reviewers inspected source changes and relevant callers. No remaining blocking source finding.              |

[The JSON evidence](test-evidence.json) records source revisions, stage times, observations, receipt proofs, restart checks, and shutdown results.
The test deployed through Studio. It did not directly deploy the fixture on Graph Node.

## Fixes from this run

- Reuse Samuel's contract deployment, subgraph deployment, scoring job, service launchers, and canonical Studio seed.
- Remove duplicate launchers, synthetic score generation, and the separate contract funding script.
- Wait for indexer registration in both discovery subgraphs before scoring.
- Permit private indexer URLs only in the isolated local IISA configuration.
- Supply the deployed issuance-allocator address to the network subgraph.
- Correct the operator-authorization argument order to match the Horizon ABI.
- Build the service and TAP agent from the same pinned Rust source.
- Increase the local chain memory limit from 1 GB to 4 GB. Saved-history reload caused an OOM kill at 1 GB.

The same chain volume recovered with the memory fix and used about 1.3 GB. A second controlled restart passed without intervention.
No contract or database initialization ran during recovery or full runtime resume.

## Limits and remaining checks

- One indexer. Three-indexer publication remains untested.
- No GeoIP database or representative query traffic. Full IISA quality scoring remains untested.
- Static gateway key. User API-key creation remains untested.
- UI HTTP readiness passed. Browser wallet login and publication/archive/delete/transfer/shared-target flows remain untested.
- Controlled restart does not prove consistency after an abrupt crash.
- A canonical collection proves payment. It does not prove long-term collection scheduling.
- Studio deployment-router and query-proxy still need SIGKILL at shutdown. The escrow manager exits with code 1. Full runtime resume passed despite these results.
- Billing, Safe, Infura, and production funding configuration remain outside this local test.
- The isolated setup passed. The separate baseline `just up` path was source-reviewed, not started in this run.

The stack is stopped. Containers, volumes, and isolated sources remain available.
Use `scripts/dips/resume.sh` to resume. Use the ordered checks in [README.md](README.md) to repeat validation.
The earlier project's volumes also remain intact. Do not run both projects on the same host ports.

## Sign-in follow-up

The later UI test found an RSA/ES256 mismatch in the local key generator. The fix now generates the required P-256 pair.
Four key regressions passed. An HTTP test passed nonce issuance, signed login, session restore, and logout for a seeded temporary wallet.
The test removed that wallet's account afterward. This does not test the browser wallet extension.
The local stack remains active for user testing. The earlier shutdown record above describes the integration run.
The notification router is absent. Unseeded first-login onboarding and notification reads still fail.

## Deployment recovery follow-up

The extended UI session reached the 4 GB chain limit. The chain exited, and the first `test` agreement expired.
The local configuration now permits 16 GB and mines every five seconds. Dipper also uses the required token for IISA pool reads.
The saved chain recovered, and Dipper retried automatically. The existing deployment reached on-chain acceptance and healthy sync. Gateway results advanced on the canonical chain.
All 65 Python regressions passed. History still grows, so stop the stack when idle.
