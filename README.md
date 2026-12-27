# HMC Simulator

A disposable offline HTTPS fixture for testing an unmodified external hmcpctl CLI.
The implemented boundary is verified TLS, independent sessions, console discovery, coherent
synthetic inventory, asynchronous power jobs and two failed activation outcomes.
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

Choose one built-in outcome with `--scenario` on that same startup command. The default is
`success`; the choice stays fixed for the process lifetime and only changes PowerOn completion:

| Scenario | Terminal job status | returnCode | Diagnostic | Partition state |
| --- | --- | --- | --- | --- |
| `success` | COMPLETED_OK | 0 | successful result | running |
| `job-error` | COMPLETED_WITH_ERROR | 0 | synthetic ErrorData | error |
| `activation-error` | COMPLETED_OK | 0 | successful job result, no ErrorData | error |

For `job-error`, the pinned waited CLI exits 0 while returning a failed job. Inspect its
Status and ErrorData, then use `jobs show` with the returned JobID and a separate `lpars state`
command. For `activation-error`, waited PowerOn exits 1: its diagnostic names the JobID,
COMPLETED_OK and state `error` from the first post-job read. A later state read alone cannot
prove that first response was correct. `jobs show` still retrieves that completed job after
the submitting CLI logs off. Both failures leave the shared partition state at `error`;
ordinary PowerOff remains successful and restores `not activated`. Unknown scenarios exit 2
before readiness. Start a new process to choose another outcome or reset the inventory.

The process serves typed XML PUT/DELETE `/rest/api/web/Logon` and typed UOM
GET `/rest/api/uom/ManagementConsole` with an Atom body. Missing, invalid or logged-off
session tokens receive 403. DELETE returns empty 204 and invalidates only its supplied token.
The console is `console-M1`, version 10 release 3, with a link to operating system `sys-R1`.
Its inventory contains inactive client `lpar-L1` (ID 1, AIX/Linux) and running VIOS `vios-V1`
(ID 2, Virtual IO Server), with distinct stable synthetic UUIDs and the same system parent.
One in-memory owner generates JSON and Atom/UOM XML on each inventory read. Restart discards
sessions/jobs and restores the same inventory seed.

Inventory supports authenticated GET on the case-sensitive paths below, relative to
`/rest/api/uom/`; discover S and L from the bulk arrays:

- `ManagedSystem/quick/All` and `LogicalPartition/quick/All`: JSON arrays.
- `ManagedSystem/{S}` and `LogicalPartition/{L}`: Atom entries.
- `ManagedSystem/{S}/LogicalPartition` and `ManagedSystem/{S}/VirtualIOServer`: Atom feeds.
- `LogicalPartition/{L}/quick/PartitionState`: JSON-quoted state.

Unknown UUIDs and wrong resource types return 404; unsupported methods on known paths return
405. Lowercase system `quick/all` returns 400; lowercase LPAR `quick/all` returns 404.

Ordinary PowerOn/PowerOff uses PUT `LogicalPartition/{L}/do/PowerOn` or `PowerOff`, with
web+xml JobRequest media and Atom Accept. Only the default parameters in the protocol contract
are supported: PowerOn `force=false`, `novsi=true`, `bootmode=norm`; PowerOff
`immediate=false`, `restart=false`, `operation=shutdown`. Wrong target/operation, mismatched
group, malformed or unsupported parameters and wrong media are rejected before job allocation.

Each accepted request returns HTTP 200 with NOT_STARTED, a stable JobID and a separate Atom
UUID. The synthetic schedule reaches RUNNING at 0.2 seconds and its terminal status at 1.5 seconds,
independent of polling. Completion publishes the selected PowerOn state or `not activated`
for PowerOff into the shared inventory before terminal status can be read. The sequential event
loop advances idle jobs; a bounded slow connection can delay servicing, and the next read
reconciles elapsed deadlines. These timings are simulator assumptions, not hardware latency.

GET `jobs/{JobID}` returns web+xml with an Atom JobResponse, including after logoff. Its entry
UUID differs from submission and stays stable across reads; SELF addresses JobID. Entry UUIDs
are refused as job handles. Overlapping nonterminal power requests and deletion of active jobs
return 409 (synthetic assumptions). Terminal DELETE returns empty 204; later GET/DELETE returns
404 `REST0005` / `No such Job`. Terminal jobs remain in memory until deletion or restart.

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
python3 -m unittest discover -s tests -p test_jobs.py -v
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

Run that complete command twice to reproduce the repeatability proof, leaving the same two
consumer path variables set for each run. Each run creates fresh disposable processes and
client settings for the successful cycle and each failure; no hardware is contacted.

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
a controlled parent fault must break the coherence assertion. The power proof runs ordinary
`lpars power-on` and `lpars power-off` with `--wait --yes`, a one-second polling interval and
a bounded timeout, leaving ownership settings at their default. It asserts distinct JobIDs,
actual polls, matching quick/detail/scoped/fleet state, repeated activation skip and `jobs show`
in a new session. Controlled-clock and HTTPS tests cover elapsed-time progress, overlap,
no-poll completion, cross-session identity, terminal deletion and restart cleanup. A controlled
terminal-publication fault must break the four-view state assertion. Existing transport tests
cover wrong trust, malformed/oversized input, token replay, independent sessions, limits,
readiness/startup failures and restart. Waits and cleanup are bounded on success and failure.
The full suite fails with setup guidance when the two consumer paths are absent.

The failure proof checks the first diagnostic against exactly state `error`, retains the same
JobID through independent `jobs show`, and compares failed quick/direct/scoped/bulk state.
Restart checks reject an old live session and retained job, restore the seven seed inventory
routes and run the successful cycle again. Collected failure diagnostics and sanitized server
observations are checked for synthetic credentials and observed session tokens. A temporary
first-read `not activated` fault must fail the exact diagnostic assertion even though the CLI
also rejects that stale state; the fault is removed before the two complete offline runs.
These synthetic outcomes and timings do not establish live firmware behavior. The authorized
lab comparison in the protocol contract still owns transport/schema differences, hardware
latency, first readback and actual activation diagnostics.
