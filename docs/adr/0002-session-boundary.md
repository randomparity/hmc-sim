# 0002: Disposable session boundary

## Status

Proposed for issue #3, governed by the approved campaign scope and ADR 0001.

## Context

Each pinned CLI command logs on and off. The process must keep independent sessions,
serve a synthetic console, and reject invalid input without disclosing credentials.

## Decision

Keep a bounded set of opaque tokens in one process; DELETE removes only its supplied token.
Use a standard-library HTTPS server with sequential handlers and an absolute connection
budget. Close each HTTP connection after its response. The console seed outlives sessions.
Use file-supplied synthetic credentials and certificate/key material, with no upstream calls.

## Consequences

No persistent state or background job machinery is introduced. A stalled connection delays
another caller for at most three seconds; this fixture is for disposable local tests.
Restart discards tokens. At most 128 sessions coexist; a valid overflow logon receives 503.

## Considered & rejected

- Thread per connection. judgment: unnecessary concurrent state and unbounded worker growth
  for the small sequential CLI trace; independent sessions need independent tokens.
- One fixed token or a global logged-in flag. verified: issue #3 explicitly requires that
  closing one session leave another usable, which a shared token cannot establish.
- Skip the process boundary. verified: issue #3 requires a standalone TLS process and an
  unmodified CLI, so an in-process client mock cannot satisfy the acceptance path.
