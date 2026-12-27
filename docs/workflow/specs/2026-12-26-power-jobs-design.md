# Successful asynchronous power jobs

Scope: [issue #5](https://github.com/randomparity/hmc-sim/issues/5), frozen charter
`q5-48d35a42`. Outcome and criteria come from #5 Expected, epic #1, the accepted protocol
matrix R11–R14/E1–E6 and pinned consumer `65db2d3f782fe48074b32210c5839ea3fee66981`.
The operator approved the exact exclusions through the campaign. [ADR 0004](../../adr/0004-job-lifecycle.md)
records the lifecycle ownership and synthetic schedule.

## Global Constraints

Python 3.11+ standard library, `python -m hmc_sim`, disposable OpenSSL certificate with verified
trust. No new dependencies or runtime configuration. Synthetic offline fixtures only; never
real hardware. Keep the consumer checkout unchanged and archive its pinned revision for proof.

## Scope and architecture

Add `hmc_sim/jobs.py` for the bounded ordinary job request grammar, process-local lifecycle,
and Atom/web rendering. Extend the existing sequential server with known power and job routes,
retaining authentication, body bounds, method and media checks before allocation. Existing
Inventory dictionaries and projections stay the shared state owner; Jobs writes only LPAR
PartitionState on successful completion. Existing direct inventory callers need no migration.
No prior power path exists to preserve or remove. Session logoff does not touch jobs.

Use elapsed monotonic time, never a poll counter. `service_actions` advances deadlines while
idle and dispatch advances them before reading. NOT_STARTED lasts 0.2 seconds; RUNNING lasts
until 1.5 seconds from submission; then set state to running for PowerOn or not activated for
PowerOff and status COMPLETED_OK, in the same serialized advance. Submission always returns
NOT_STARTED. If servicing is delayed, advance directly to the elapsed-time status. A bounded
slow request can delay idle publication; subsequent reads first reconcile the deadline.

Validate only LPAR L, PowerOn/PowerOff, web JobRequest media, Atom Accept, root namespace and
schemaVersion V1_0, exact requested operation/group and default parameters. PowerOn requires
force=false, novsi=true, bootmode=norm. PowerOff requires immediate=false, restart=false,
operation=shutdown. Accept the pinned Metadata/Atom annotations and ProgressType=DISCRETE;
reject malformed/nested/duplicate/missing/unknown semantic fields and unsupported values.
Reuse the existing 16,384-byte bound and DTD/entity markup rejection before parsing; allow the XML prolog. Unsupported
paths return 404, known methods 405, media 415/406 and bad bodies 400, without allocation.

Retain each job until terminal DELETE204 or restart. Distinct opaque JobIDs and submission/read
Atom UUIDs are generated per accepted request; the read UUID stays stable while differing from
submission. Both entries use canonical JobID SELF paths. GET JobID returns web+xml Atom entry;
terminal Results contain returnCode=0 and a synthetic result. An entry UUID is rejected with
406 to web Accept and 400 to wildcard; an unknown/deleted job gives404 REST0005/No such Job.
A second nonterminal power request or active DELETE receives409. Timing/conflict are synthetic
assumptions. No failure outcome or scenario-selection setting is introduced (#6 owns those).

## Success

1. Validated default requests alone create jobs; rejected requests create none or change state.
2. Controlled time proves NOT_STARTED/RUNNING/COMPLETED_OK, stable JobID, distinct Atom IDs,
   overlap409, terminal deletion and completion with no intervening job read.
3. Terminal state appears in quick, detail, scoped and fleet views from a new session; logoff
   preserves jobs and state, restart restores the seed with no jobs or old sessions.
4. The unmodified pinned CLI with its default ownership setting and verified trust executes
   ordinary power-on and power-off with --wait --yes, polls both JobIDs, sees independent state
   in four representations, skips repeated default PowerOn, and retrieves each via jobs show.

## Failure model

- Actors and deployments: one local operator/test runner; external unmodified CLI and direct
  protocol tests against one disposable loopback HTTPS process with synthetic resources.
- Invariants and assets: validated allocation; stable identity; deadline-driven progress; no
  overlapping mutation; coherent terminal job/partition state across named four read views.
- Accepted failure classes: no promise to show RUNNING to a caller arriving after completion;
  no hardware timing equivalence; process crash discards disposable state; explicit deletion
  or restart reclaims retained terminal jobs; bounded request handling may delay idle advance.
- Covered elsewhere: session/TLS transport #3; seed inventory #4; activation failures and two
  repeatable scenario runs #6; consumer changes its maintainers; live qualification lab operator;
  features outside epic #1 project owner. narrowed from issue: none.

## Input boundaries

The existing authenticated HTTP boundary gains two operation routes and job GET/DELETE.
Reuse session checks, bounded framing and static error envelopes; parse only bounded UTF-8
JobRequest text without DTD/entity markup; allow the XML prolog. Validate the closed ordinary grammar before Jobs.submit.
Only synthetic identifiers/state/results leave this boundary. Local operator provisioning and
TLS remain governed by ADR0001/0002. Separate step6 security review is waived by the operator;
no security scan or verdict is claimed. This design records functional validation requirements.

## Validation

Controlled-clock unit tests assert deadlines, overlap, identity and deletion. HTTPS protocol
tests assert supported grammar/rejections, error/media/method behavior, wrong-ID rejection,
cross-session visibility, completion without polls, four-view consistency and restart cleanup.
Pinned real CLI proof asserts waited jobs, actual poll trace, distinct JobIDs, fresh read views,
repeat activation skip and jobs show after logoff. New behavioral tests first fail against the
base, then pass; a controlled broken terminal publication must make the coherence proof fail.
Full offline unittest discovery, compileall and diff check close the assembled branch.
