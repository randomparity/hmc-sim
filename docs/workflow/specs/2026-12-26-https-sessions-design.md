# HTTPS sessions and console discovery — issue #3

## Scope and authority

Implement the complete Expected and Proposed approach of #3 under frozen scope
q3-340eb284. P1 approved its unchanged exclusions; A1 and accepted ADR 0001 select
Python 3.11+ standard library and verified disposable OpenSSL TLS. Contract R1–R3 and
applicable E1–E5 govern behavior. Inventory #4, jobs #5, activation failures #6,
consumer edits, live qualification and features outside epic #1 retain their named owners.
[ADR 0002](../../adr/0002-session-boundary.md) records the selected session boundary.
No runtime exists to migrate; the new module owns this criterion-linked boundary.

## Components and flow

`python -m hmc_sim --port PORT --cert FILE --key FILE --credentials FILE` starts a
loopback-IP-only HTTPS listener. Port 0 explicitly requests an ephemeral port. Credentials
are a private JSON file with nonempty `user` and `password`; TLS provisioning stays outside
runtime. Only Python is needed by the process. Readiness is one flushed JSON line with
`event=ready` and selected `port`; startup failures exit 2 with a static actionable message.
`server.py` owns TLS transport, session membership and console XML. `__main__.py` owns
startup validation. There are no upstream connections or consumer imports.

Handlers run sequentially, use HTTP/1.0 connection close, a three-second absolute accepted
connection budget, 16,384-byte body bound and 128-session cap. Logon requires typed web
LogonRequest, UTF-8 namespaced XML, exactly one nonempty UserID and Password; optional
Metadata and client XML attributes are tolerated. Reject declarations, wrong root/fields,
nested credentials, malformed framing and unsupported media before session allocation.
Return 200 typed LogonResponse with a fresh opaque body token; bad credentials return 403.
Other requests require exactly one live X-API-Session header. DELETE invalidates only that
token and returns empty 204. Unknown paths return 404; known unsupported methods 405;
unacceptable Accept returns 406; unsupported Content-Type 415; oversized bodies 413.
Overflow logon returns 503 without changing existing sessions. Error XML uses typed web HttpErrorResponse media and static messages.

The console Atom feed uses typed UOM ManagementConsole media and has one synthetic console, `console-M1`, VersionInfo Version=10,
Release=3, ServicePack=0, an empty NetworkInterfaces and a rooted synthetic system link.
It contains no system inventory implementation. Logs contain method vocabulary, route class
and status only; base request logging and exception tracebacks are suppressed.

## Success and validation

Tests start the separate simulator with disposable keys/credentials and real verified TLS.
They prove logon/logoff, independent tokens, console fields/link, rejects, finite resources,
startup errors, wrong trust, a stalled handshake, clean restart and safe diagnostics.
An unmodified consumer zip archived from commit 65db2d3f782fe48074b32210c5839ea3fee66981
runs `console info --json` twice with a verified matching CA and once with bad credentials.
Its loaded module location is asserted. Cwd, HOME, XDG configuration/data/state/cache,
audit destination and env are disposable; env starts from an allowlist with explicit
loopback HMC_HOST/HMC_PORT and no inherited profiles, proxies or credentials.
Every wait is bounded and subprocesses/keys/temp state are cleaned in finally contexts.
Full proof uses unittest discovery plus compileall; controlled implementation faults must
break the intended protocol and console assertions. Human prose has manual review evidence.

## Failure model

- Actors/deployments: local operator and offline test runner; untrusted loopback HTTP peers.
- Invariants/assets: authenticated independent sessions, bounded process resources, synthetic
  console shape, no accidental external CLI target, no secrets/request data in diagnostics.
- Accepted classes: sequential availability delay up to three seconds per connection; sustained
  hostile local traffic and privileged local file/process access are outside this disposable fixture.
- Covered elsewhere: inventory #4, jobs #5, activation failures #6; live HMC lab operator.

## Threat model

- Added boundaries: operator files/arguments into startup; loopback TLS/HTTP/XML into session
  state; external pinned CLI into the test target. Existing boundaries widened: none.
- Trust: operator controls private credentials/key and pinned source/interpreter; a local peer
  may send hostile input. This is not an internet or multi-tenant service.
- Controls: literal loopback binding, verified TLS, exact token/credential checks, finite
  body/session/time limits, UTF-8 declaration rejection, XML generation, static safe logs;
  harness uses clean env, local archive, explicit loopback target, bounded cleanup.
- Out of scope: production hardening, privileged local adversaries and hardware qualification;
  they are outside the named deployment and have the owners above.
