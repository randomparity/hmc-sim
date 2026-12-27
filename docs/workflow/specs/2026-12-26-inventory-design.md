# Coherent inventory

## Problem and scope

Issue #4 requires the unmodified pinned hmcpctl CLI to discover and read a coherent
synthetic topology. The approved charter is issue #4's WORK:SCOPE q4-8a6dd031. It covers
README.md, docs/, hmc_sim/ and tests/, with optional ADR 0003 reserved. Exclusions remain
contract #2, session foundation #3, power #5 and failure scenarios #6; consumer changes
belong to consumer maintainers, live qualification to the lab operator and other features
to the project owner. Narrowed from issue: none.

One per-server Inventory owns three dictionaries: system sys-R1 (operating), client
lpar-L1 (ID 1, AIX/Linux, not activated) and vios-V1 (ID 2, Virtual IO Server, running).
Stable distinct synthetic UUIDs include the current console-linked system UUID.
AssociatedManagedSystem identifies the same system in partition JSON and XML links.
Fresh JSON/XML projections read these dictionaries, leaving a place for #5 to change state
without implementing mutation here. Console discovery uses the shared system identity.
The clean extension moves the existing system ID constant to the inventory owner and
imports it into console generation; no protected compatibility path is removed.

## Success

Implement protocol-contract.md R4–R10 exactly: uppercase quick/All JSON arrays for systems
and client LPARs; one system Atom entry; scoped LPAR and VIOS Atom feeds; one direct LPAR
Atom entry; JSON-quoted PartitionState. Typed UOM media belongs to XML; quick routes
accept JSON/wildcards and reject typed UOM with 406. Lowercase system quick/all is 400,
lowercase LPAR quick/all is 404; unknown UUIDs and wrong resource types are 404. Known
inventory paths support GET only (405 otherwise), require existing sessions (403), and
inherit existing no-body/framing rules. No route changes inventory.

Real pinned CLI systems list, scoped/fleet lpars list, show, state and vios list use
UUIDs discovered from earlier outputs. Assert one resource per inventory, distinct UUIDs,
correct types, names, parent system, matching inactive/running state and console link.
Exact sanitized route traces prove the fleet LPAR read used the bulk path with no scoped
fallback. Fresh processes restore identical seed values. Deliberately inconsistent parent
or state must break a coherence assertion before restoring the correct input.

## Failure model

1. Actors and deployments: local developer or CI launching a disposable loopback process;
   unmodified pinned CLI and protocol-test client. No remote deployment or real HMC.
2. Invariants/assets: R4–R10 identities, parentage, state and inventory separation; existing
   authenticated read boundary, safe diagnostics, bounded process cleanup and TLS trust.
3. Accepted failure classes: multiple systems, arbitrary resource creation, concurrent state
   mutation and physical HMC fidelity are unsupported in this fixed read-only milestone.
4. Covered elsewhere: existing transport/session/TLS rules and tests (#3); future asynchronous
   mutations (#5), failed activation scenarios (#6); hardware qualification by lab operator.

## Threat model

- Boundary inventory: seven new authenticated read routes receive method/path/media/body
  metadata; response serializers emit fixed synthetic state to the existing HTTPS transport.
- Actor model: local callers may supply invalid requests; the operator controls startup and
  certificate trust. This fixture is not deployed as a public multi-tenant service.
- Control per boundary: existing token and framing validation apply before inventory output;
  exact route membership and GET-only methods, media negotiation, XML/JSON standard-library
  encoding and fixed diagnostic route labels. Error text echoes no request input.
- Out of scope: hostile local machine ownership and public-network operation; covered by
  deployment boundary rather than a new security mechanism. No forwarding or live access.

## Validation

Task-specific protocol tests compare seven representations, reject unknown/wrong type,
case/media/method/session errors, check restart, and prove a controlled coherence fault bites.
The existing external-consumer test fixture is reused for real inventory CLI invocations,
with its pinned archive, isolated settings and verified TLS unchanged.
Run focused red/green first, then the assembled full suite, compileall and diff checks.
The full plan provides the command inventory; no new packages, hooks or CI are needed.
