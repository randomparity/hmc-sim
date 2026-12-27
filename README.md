# HMC Simulator

A disposable offline HTTPS fixture for testing an unmodified external hmcpctl CLI.
The implemented boundary is verified TLS, independent sessions, console discovery and coherent
synthetic inventory. Power jobs and activation scenarios remain tracked in issues #5–#6.
The [protocol contract](docs/protocol-contract.md) distinguishes simulator assumptions from
IBM documentation and historical observations; simulator passes do not qualify hardware.

Requires Python 3.11+; OpenSSL provisions disposable test certificates. Runtime uses only the
Python standard library. From the repository root, run this in a shell with OpenSSL available:

```sh
(
  set -e
  unset TMPDIR
  umask 077
  runtime=$(mktemp -d)
  trap 'rm -r -- "$runtime"' EXIT
  openssl req -x509 -newkey rsa:2048 -nodes -days 1 \
    -keyout "$runtime/key.pem" -out "$runtime/cert.pem" \
    -subj /CN=fixture.invalid -addext 'subjectAltName=IP:127.0.0.1,IP:::1'
  python3 -c 'import json,secrets,sys; json.dump({"user":"fixture-user", "password":secrets.token_hex(16)}, open(sys.argv[1],"w"))' \
    "$runtime/credentials.json"
  python3 -m hmc_sim --host 127.0.0.1 --port 18443 \
    --cert "$runtime/cert.pem" --key "$runtime/key.pem" \
    --credentials "$runtime/credentials.json"
)
```

A flushed `{"event": "ready", "port": 18443}` line announces readiness. Ctrl-C stops the
foreground process and removes its temporary material. Startup errors exit 2 with an actionable
message. `--port` is required; `--port 0` explicitly requests an available ephemeral port,
reported in readiness. Hosts must be loopback IP literals; names and non-loopback addresses
are refused. Credential files contain exactly nonempty `user` and `password` strings.
Keep credentials, private keys and certificates in disposable private directories.

The process serves typed XML PUT/DELETE `/rest/api/web/Logon` and typed UOM
GET `/rest/api/uom/ManagementConsole` with an Atom body. Missing, invalid or logged-off
session tokens receive 403. DELETE returns empty 204 and invalidates only its supplied token.
The console is `console-M1`, version 10 release 3, with a link to operating system `sys-R1`.
Its inventory contains inactive client `lpar-L1` (ID 1, AIX/Linux) and running VIOS `vios-V1`
(ID 2, Virtual IO Server), with distinct stable synthetic UUIDs and the same system parent.
One in-memory owner generates JSON and Atom/UOM XML on each inventory read. Restart discards
sessions and restores the same inventory seed.

Inventory supports authenticated GET on the case-sensitive paths below, relative to
`/rest/api/uom/`; discover S and L from the bulk arrays:

- `ManagedSystem/quick/All` and `LogicalPartition/quick/All`: JSON arrays.
- `ManagedSystem/{S}` and `LogicalPartition/{L}`: Atom entries.
- `ManagedSystem/{S}/LogicalPartition` and `ManagedSystem/{S}/VirtualIOServer`: Atom feeds.
- `LogicalPartition/{L}/quick/PartitionState`: JSON-quoted state.

Unknown UUIDs and wrong resource types return 404; unsupported methods on known paths return
405. Lowercase system `quick/all` returns 400; lowercase LPAR `quick/all` returns 404.

A connection has a three-second absolute budget, request bodies at most 16,384 bytes and
at most 128 sessions; overflow logon receives 503. Handlers run sequentially and close each
HTTP connection. Malformed/unsafe XML, unsupported media/method/path and oversized bodies
receive static typed errors. Diagnostics contain only sanitized method/route/status observations,
not request bodies, credentials or tokens. This local fixture is not a production HMC service.

Protocol-only verification requires no consumer installation:

```sh
unset TMPDIR
python3 -m unittest discover -s tests -p test_protocol.py -v
python3 -m unittest discover -s tests -p test_inventory.py -v
python3 -m compileall -q hmc_sim tests
git diff --check
```

For the full offline proof, point to a local hmcpctl repository containing commit
`65db2d3f782fe48074b32210c5839ea3fee66981` and its existing Python environment with the
consumer's dependencies installed. Substitute these two local paths:

```sh
unset TMPDIR
HMC_SIM_CLIENT_REPO=/path/to/hmcpctl \
HMC_SIM_CLIENT_PYTHON=/path/to/hmcpctl/.venv/bin/python \
  python3 -m unittest discover -s tests -v
```

The test archives that exact revision without changing the consumer checkout, verifies the
loaded module path, then invokes its Python with `-m hmcpctl console info --json` twice.
The consumer runs in temporary cwd/HOME/XDG settings and audit destinations with a clean
environment, explicit loopback HMC_HOST/HMC_PORT, synthetic credentials and verified matching
CA trust. No inherited profiles, proxies or credentials enter its environment. The proof asserts
parsed name/version and separate logon/logoff traces, then rejects a bad logon. It also runs
`systems list`, scoped and fleet `lpars list`, `lpars show`, `lpars state` and `vios list`,
using discovered UUIDs and comparing names, counts, types, parent links and state. An exact
fleet request trace proves bulk inventory use without scoped fallback. Protocol tests
compare all seven inventory routes, console/system linkage, rejection behavior and restart;
a controlled parent fault must break the coherence assertion. Existing transport tests
cover wrong trust, malformed/oversized input, token replay, independent sessions, limits,
readiness/startup failures and restart. Waits and cleanup are bounded on success and failure.
The full suite fails with setup guidance when the two consumer paths are absent.
