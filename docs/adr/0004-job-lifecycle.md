# ADR 0004: Time-driven jobs share partition state

## Status

Accepted under the issue #5 frozen charter (`q5-48d35a42`).

## Context

Issue #5 requires successful power jobs to survive logoff, complete without polling,
and publish consistent state through the existing inventory representations. The pinned
consumer polls the web JobResponse using JobID, which differs from Atom identity.

## Decision

A process-local Jobs owner retains operation, elapsed-time deadlines, status and two Atom
UUIDs per JobID. The sequential server advances due jobs in `service_actions` and before
routing requests; a completion publishes partition state before its terminal response.
Submission returns NOT_STARTED, the synthetic schedule reaches RUNNING after 0.2 seconds
and COMPLETED_OK after 1.5 seconds. Delayed service advances directly to the due status.
The existing shared inventory remains the partition owner; only Jobs writes its power state.
No session owns a job. Restart discards jobs and restores the seed.

Submission/read Atom UUIDs differ and remain separate from the opaque JobID; the read UUID
is stable. SELF always addresses JobID. A second power operation while an earlier one is
nonterminal receives 409, as does deletion of a nonterminal job. These timing and conflict
choices are simulator assumptions pending authorized comparison, not hardware measurements.

## Consequences

Single-threaded dispatch and advancement serialize overlap decisions and publication without
locks, timers or worker threads. A slow request can delay background advancement by the
existing bounded request budget; the next request advances deadlines before reading state.
Terminal jobs remain until explicit deletion or process exit. Time is injectable for unit
proof; it is not a user setting. No persistent state or new runtime configuration is added.

## Considered & rejected

- Poll-count progression. verified: issue #5 Expected requires completion without a poll;
  counting GET requests cannot satisfy that criterion.
- Timer threads per job. judgment: locks and shutdown cancellation add machinery when the
  existing sequential server already has a periodic `service_actions` hook.
- No jobs. verified: issue #5 Expected requires real CLI waited power-on and power-off,
  distinct jobs, cross-session retrieval and cleanup.
