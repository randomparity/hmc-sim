# Initial protocol contract design

## Problem

[Issue #2](https://github.com/randomparity/hmc-sim/issues/2) requires a source-backed boundary
before the standalone simulator in epic #1 is implemented. IBM documentation, historical
observations and client requirements have different authority and must remain distinguishable.

## Scope

Publish one canonical [protocol contract](../../protocol-contract.md) covering the initial
endpoint set, CLI request mapping, schemas, errors, minimal synthetic topology and three
outcome sequences. Each matrix row names a falsifying assertion and classifies its evidence.
Record the owner's runtime, packaging and TLS decision in [ADR 0001](../../adr/0001-runtime-and-tls.md).
README links to the contract; there is no existing contract owner to move or duplicate.

Global constraints: Python 3.11+ standard library; `python -m hmc_sim`; disposable OpenSSL
certificate with verified trust. These are future implementation decisions, not runnable features
in this documentation change. No runtime, consumer, dependency, CI or hardware changes.

## Success

- C1: Matrix covers the methods, exact paths, media, fields, responses, errors and state effects
  for the initial requests in epic #1, including both session methods and both job methods.
- C2: Each row has documented/previously observed/client-expected/simulator-assumed provenance,
  source revision or firmware when known, contradictions and one named falsifying assertion.
- C3: One system, one LPAR and one VIOS support the full success sequence and both distinct
  failed activation outcomes; A1 decisions are recorded without implying implementation exists.
- C4: A future authorized comparison procedure keeps private captures and identifiers untracked
  and distinguishes simulator evidence from hardware qualification.

## Failure model

- Actors and deployments: maintainers reading the contract; later implementers and external CLI
  consumers of an offline loopback process; an authorized operator planning future lab comparison.
- Invariants and assets: honest provenance, coherent identity/state across representations,
  first post-job failure detection, private source data, and the bounded public contract.
- Accepted failure classes: no runnable server or executable compatibility proof in #2, because
  #3–#6 own implementation; firmware generality and exact device timing remain unverified because
  #2 requires no hardware access. Missing contract rows and false source claims are not accepted.
- Covered elsewhere: transport/session validation #3; coherent inventory #4; jobs #5;
  live CLI failure/isolation proof #6; consumer changes its maintainers; hardware authorized operator.

## Threat model

- Boundary inventory: no executable boundary changes here. The contract describes future
  request/XML/session and TLS boundaries and the publication boundary for lab observations.
- Actor model: future local callers may send malformed requests or invalid sessions; source
  captures may contain private identifiers. The authorized lab operator controls live access.
- Control per boundary: describe fail-without-mutation behavior for bad sessions, unsafe/oversized
  XML, malformed and unsupported requests; verified TLS; synthetic resources; sanitized logs;
  consistent anonymization before sharing. Implementation and proof remain with #3–#6.
- Explicitly out of scope: internet exposure, multi-tenant security and hardware qualification;
  the deployment is offline loopback and the issue delivers a contract, not a server.

## Validation

C1–C4 use `Mode: task-test-not-applicable`: the deliverable is a human-readable contract with
no executable consumer or machine schema. Source comparison and named future behavioral
assertions can expose false claims; a test matching prose cannot prove protocol fidelity.
Manually compare the pinned consumer and IBM snapshots, verify Markdown source/relative links,
scan public text for private identifiers and run `git diff --check`. Do not run a full suite.
