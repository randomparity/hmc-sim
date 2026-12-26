# 0001: Runtime and verified disposable TLS

## Status

Accepted by the project owner, A1, during the campaign for issue #2 (2026-12-26).

## Context

Epic #1 needs a standalone offline loopback HTTPS process that an unmodified external CLI can
trust. The repository currently supplies documentation only; this record governs later work.

## Decision

Use Python 3.11+ and its standard library. The process entry point will be `python -m hmc_sim`.
Provision a disposable certificate using OpenSSL and configure the client to verify its trust
and loopback host identity. Keep the key and synthetic credentials in disposable untracked
runtime state. The exact provisioning commands and executable package belong to issue #3.

## Consequences

The simulator remains independent of hmcpctl internals. Operators will need a compatible
Python and OpenSSL for the future runner. TLS verification is part of the integration boundary;
turning it off is not the acceptance path. No package or runner is implemented by this ADR.

## Considered & rejected

- Leave runtime and TLS undecided. judgment: blocks the explicit pre-implementation owner
  decision required by issue #2.
- Add a web framework or container as a prerequisite. judgment: unnecessary surface for the
  bounded fixture; the owner selected the standard library and a module entry point.
- Disable certificate verification. verified: epic #1 requires a certificate the client can
  verify, and owner decision A1 explicitly requires verified trust.
