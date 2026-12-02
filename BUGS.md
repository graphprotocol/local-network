# DIPs Local Testing - Bug Tracker

Open (not merged) bugs only.

## Bug 1: indexer-agent reconciliation races operator allocation changes, then blocklists the deployment

**PR.** graphprotocol/indexer #1242 and #1243 (open, CI green), plus #1244 stacked on
#1242, which cancels a stale queued close at execution time and lets deliberate closes
stick.

## Bug 3: dipper offers collection terms the contract rejects, then retries the revert forever

**PR.** edgeandnode/dipper #664 (startup validation of the window and its sibling duration
bounds) and #665 (decode the revert, fail the job, let expiry reassign), both open and CI
green.

## Local Studio integration fixes (feature branch)

Owner: `local-network`. No new PR submitted. These fixes apply to the combined Samuel/Studio setup.

| Problem                                                  | Cause                                                                                | Fix and validation                                                                                                                 |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------- |
| IISA can exit before it discovers an indexer.            | Readiness checked only the payments subgraph. The scorer reads the network subgraph. | Wait for the expected indexer URL in both subgraphs. Fresh scoring and agreement acceptance passed.                                |
| Local indexer URLs fail IISA validation.                 | The current scorer rejects private addresses by default.                             | Enable its existing private-address option only in the isolated local setup. Fresh scoring passed.                                 |
| The network subgraph misses issuance allocation updates. | The address generator supplied a zero issuance-allocator address.                    | Read the deployed allocator from `issuance.json`. Reject a missing address. Fresh subgraph deployment and indexing payment passed. |
| Saved chain history fails to reload.                     | The inherited 1 GB container limit causes an OOM kill during reload.                 | Set a 4 GB limit in the isolated renderer. The same chain data reloaded. A second restart passed without intervention.             |
| Operator authorization used the wrong parameter order.   | The shared launcher reversed the verifier and operator parameters.                   | Match the Horizon ABI. Fresh agreement acceptance passed with the pinned contracts.                                                |

Studio router/proxy shutdown and full browser/lifecycle tests remain separate checks. See `dips/test-evidence.md` for current results and limits.

## Local Studio sign-in follow-up

Owner: `local-network`. Fix is on `feat/dips-studio-local-integration`.

- Seeded wallet sign-in failed because setup generated RSA keys. Studio requires ES256.
- Generate P-256 keys and preserve valid matching pairs. Replace incompatible local test keys.
- Four key regressions passed. Seeded-wallet sign-in, session restore, and logout passed through the local HTTP routes.
- The notification router is absent. An unseeded account's first login still fails during its welcome notification. Seeding avoids that onboarding path. Notification reads also fail.

## Extended local session recovery

Owner: `local-network`. Fixes are on `feat/dips-studio-local-integration`.

- The chain reached the 4 GB limit during a longer UI session and exited with OOM status. Offers then used stale chain time and expired.
- Raise the local limit to 16 GB and mine every five seconds. History still grows. Stop the stack when idle.
- Dipper also lacked the token for IISA's authenticated `/dips-indexers` route. Its retry worker received HTTP 401.
- Set Dipper's existing `iisa.push_token` to the local scoring token. A regression checks both ends.
- The saved chain recovered without a reset. The request retried automatically after its rejection delay.

The existing `test` deployment then reached on-chain acceptance, healthy sync, and advancing gateway results. All 65 Python regressions passed.
