# Activation outcomes and offline isolation

## Problem

Issue #6 closes epic #1's failure proof using unmodified hmcpctl at
`65db2d3f782fe48074b32210c5839ea3fee66981`. A process exit alone cannot distinguish a
failed job, and a later state read cannot prove the first post-job read was correct.
Authority is the issue #6 frozen charter `q6-7cc9c79c`, operator P1/A1 and the accepted
protocol contract F-JOB-FAIL, F-FIRST-READ and F-ISOLATION.

## Scope

Use [ADR 0005](../../adr/0005-activation-outcomes.md). Add one bounded startup selector to
the existing module entry point; retain the default successful cycle. The selected outcome
belongs to Jobs for the process lifetime. No responsibility moves: Inventory remains the
state owner, Jobs remains the only power-state writer, and Server passes the selected value.
The existing admission, Accept parser, deadlines, polling and resource projections remain
the mechanism under test. Avoid a scenario registry, alternate server or consumer changes.

| Startup selection | PowerOn terminal status | returnCode | ErrorData | LPAR state |
| --- | --- | --- | --- | --- |
| success (default) | COMPLETED_OK | 0 | absent | running |
| job-error | COMPLETED_WITH_ERROR | 0 | synthetic activation failure | error |
| activation-error | COMPLETED_OK | 0 | absent | error |

PowerOff reaches COMPLETED_OK and `not activated` using the existing successful result.
Both terminal statuses stop advancement, admit another job and permit terminal deletion.
State is published before terminal status and stays put on subsequent reads.
Unknown selector values fail before readiness with exit 2, through argparse choices.

Exclusions and owners: contract #2; transport #3; initial inventory #4; ordinary lifecycle
#5; consumer edits its maintainers; live access/qualification the authorized lab operator;
features outside epic #1 the project owner. narrowed from issue: none.

## Success

1. Fresh startup can select each of the three outcomes; omitting the setting preserves success.
2. Real waited PowerOn uses verified TLS, default ownership settings, ordinary parameters,
   HTTP 200 submission and polling, distinct JobID/Atom IDs and independent sessions.
3. In job-error, inspect returned job despite exit 0: COMPLETED_WITH_ERROR, returnCode 0,
   nonempty synthetic ErrorData. A fresh `jobs show` returns that same JobID and diagnostic;
   fresh `lpars state` returns `error`.
4. In activation-error, waited PowerOn exits 1 and its diagnostic identifies the same JobID,
   COMPLETED_OK and exactly state `error`. Its final state-route GET occurs before logoff.
   Independent jobs show proves COMPLETED_OK/returnCode 0/no ErrorData, and fresh state,
   direct, scoped and bulk reads stay `error`.
5. After each failed process ends, a new process rejects the retained old live session (403),
   gives a new session, rejects the retained JobID (404), restores the seven seed inventory
   projections and completes a successful PowerOn/PowerOff using the existing proof.
6. Server observations remain sanitized method/route/status lines. Collected CLI and server
   diagnostics omit configured synthetic credentials and observed session tokens.
7. Temporarily return stale `not activated` only on the first post-terminal quick state read:
   the exact error diagnostic assertion fails even though the CLI exits 1. Restore the source,
   then run the complete offline suite twice with the unmodified pinned consumer.

## Failure model

- Actors and deployments: a local operator or offline CI runs disposable loopback HTTPS
  processes with synthetic credentials, isolated client settings and verified disposable trust.
- Invariants and assets: first post-terminal state, coherent partition projections, stable
  JobID, session/job isolation across restart, diagnostic privacy, preserved successful cycle.
- Accepted failure classes: hardware-specific behavior and latency are unqualified; live
  hardware is outside these deployments. Existing three-second servicing delays are bounded
  by transport; delayed job advancement reconciles deadlines before the next resource read.
- Covered elsewhere: transport and input rejection tests (#3/#5); initial inventory (#4);
  actual client behavior belongs to pinned consumer maintainers; live evidence to lab operator.

## Threat model

- Boundary inventory: new local startup selector; no HTTP/auth/TLS boundary is widened.
  Existing HTTPS requests and client diagnostics cross the same process boundaries as #5.
- Actor model: the operator controls startup and disposable material; authenticated local
  CLI callers select power requests but cannot override the process scenario.
- Controls: argparse limits startup values; existing credentials/session checks, bounded
  request parser, static synthetic ErrorData and route-only server logs govern HTTP. Tests
  scan collected diagnostics for credentials/tokens and validate the existing log vocabulary.
- Out of scope: hostile code executing as the local operator, production exposure and live
  device qualification; this fixture remains disposable and loopback-only.

## Validation

Controlled-clock tests cover both failure transitions at the completion boundary, shared
projections, terminal stability, overlap and deletion; existing successful tests protect default
behavior. Fresh-process tests exercise startup choices, real CLI diagnostics, independent job
and state reads and restart isolation. The stale-first-read fault is temporary uncommitted
test control and is removed before the two complete runs. No test-only production setting is
introduced. Fixture context managers retain bounded startup/shutdown and private cleanup.
README documents the selector, offline suite and hardware comparison limits. No prose snapshot
test is meaningful. No dependencies, consumer edits, persistent data or migration are needed.
