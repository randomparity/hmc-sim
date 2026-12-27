# ADR 0005: Startup outcomes reuse the power job owner

## Status

Accepted under issue #6's approved charter (`q6-7cc9c79c`).

## Context

The pinned consumer distinguishes a failed job from a successful job whose first partition
read is `error`. Both must cross the real HTTPS/session boundary from fresh processes.

## Decision

Select `--scenario success|job-error|activation-error` at startup, defaulting to `success`.
Pass that fixed choice through Server to Jobs. Preserve the existing elapsed-time schedule,
request validation and shared Inventory. Only PowerOn's terminal outcome varies: job-error
publishes `error` and COMPLETED_WITH_ERROR with synthetic ErrorData and returnCode 0;
activation-error publishes `error` and COMPLETED_OK with returnCode 0 and no ErrorData.
Publish state before exposing terminal status. PowerOff remains successful in these scenarios.
Recognize both terminal statuses for advancement, overlap and deletion.

## Consequences

The selector has no runtime override or external configuration. Restart discards process state
and restores the seed. Failed jobs remain readable across sessions and deletable when terminal.
These deterministic outcomes exercise the accepted contract; they do not qualify hardware.

## Considered & rejected

- Separate failure server or canned route handlers. judgment: duplicates the transport and
  lifecycle that issue #6 explicitly asks to exercise.
- Runtime outcome switching. judgment: unnecessary for fresh-process startup selection.
- Exit status as the only oracle. verified: pinned consumer activation.py:130–150 skips
  successful-job readback for a failed job; protocol-contract F-JOB-FAIL requires job inspection.
- Leave failure outcomes absent. verified: issue #6 Expected requires both outcomes and a
  stale first-read control.
