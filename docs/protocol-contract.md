# Initial protocol contract and evidence matrix

This is the documentation deliverable for [issue #2][issue], preceding implementation in
#3–#6. It specifies the offline, V10R3-oriented boundary of [epic #1][epic]; it does not claim
a runnable simulator, IBM conformance, or hardware qualification. The consumer remains an
unmodified external hmcpctl CLI at `65db2d3f782fe48074b32210c5839ea3fee66981`.

## Evidence and scope

Labels apply to claims, not whole products: **D** documented by IBM; **O** previously observed
on the stated equipment/release; **C** expected by the pinned client; **A** assumed/selected
for the simulator and unverified on hardware. Combined labels retain these separate meanings.
The matrix selects a simulator response even where C accepts additional status codes.
Named assertions below are future acceptance checks, not tests executed by this issue.

IBM sources D1–D9 are retained POWER10/POWER11 snapshots captured 2026-08-22. D1 was updated
2025-03-26; the POWER11 pages were updated 2026-07-14. These are documentation generations,
not evidence that a specific firmware implements a behavior. [The reference inventory][C1]
records snapshot identities and coverage, separately from verification maturity.
The historical observations in [API patterns][C2] are V10R3 managing POWER9; P1–P12 name
capture commit `2281afd2`, N4 names `90c97b5f`, P43/P44 name no capture SHA. They are reported
history, not measurements made here. The separate quick/All observation in [ADR 0138][C3]
was FW950/P10, schema V1_0, 2026-09-15; its later amendments refine the schema-pin diagnosis.

Excluded implementation: transport #3, inventory #4, jobs #5, failure/isolation runs #6.
Consumer changes belong to its maintainers; live access/qualification to the authorized lab
operator; features outside epic #1 to the project owner. No hardware access is needed here.
The runtime/packaging/TLS decisions are resolved in [ADR 0001](adr/0001-runtime-and-tls.md):
Python 3.11+ standard library, future `python -m hmc_sim`, disposable OpenSSL certificate
with verified trust. Executable packaging and provisioning instructions belong to #3.

## Wire vocabulary and shared resource fields

Paths in the matrix are case-sensitive and relative to `/rest/api/`. `{S}`, `{L}`, `{V}`,
`{M}` denote distinct synthetic managed-system, LPAR, VIOS and console UUIDs; `{J}` is an
opaque stable JobID, not an Atom UUID. These symbols are placeholders, not literal routes.
All endpoint rows except logon require `X-API-Session`. A CLI invocation creates and ends
its own session; session deletion does not delete jobs or partition state [C4].

Media abbreviations are exact prefixes: **W** = `application/vnd.ibm.powervm.web+xml`,
**U** = `application/vnd.ibm.powervm.uom+xml`, **Atom** = `application/atom+xml`.
`U(T)` means `U; type=T`; `W(T)` means `W; type=T`. No typed U Accept is sent to quick
endpoints: the client sends `Accept: */*` [C5], [C6]. The ordinary scenario leaves
`X-HMC-Schema-Version` unset; XML JobRequest still carries `schemaVersion="V1_0"` [C7].

**C/A XML projection:** Atom feeds contain entries; instance reads contain one entry.
Use Atom namespace `http://www.w3.org/2005/Atom`, UOM namespace
`http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/`, and web namespace
`http://www.ibm.com/xmlns/systems/power/firmware/web/mc/2012_10/`. Entry `id` is
`urn:uuid:{resource UUID}`, `link rel="SELF"` is a rooted resource path, and `content`
contains the matching UOM resource or web `JobResponse` [C8]. A JobResponse's entry UUID
is separate from `{J}`. Required seed projections (A, chosen to exercise C readers):

| Projection | Required fields and relationships | Falsifying assertion and source |
| --- | --- | --- |
| ManagementConsole | `ManagementConsoleName`, `VersionInfo`, synthetic managed-system link to S; `NetworkInterfaces` may be empty. | `F-CONSOLE`: `console info --json` parses a nonempty resource; links identify S. C [C5], [C9], D [D3], A values. |
| ManagedSystem XML / bulk JSON | `SystemName`, `State=operating`, `StateDetail`; JSON also has `UUID=S`; XML entry identity is S. | `F-SYSTEM`: systems list's full entry and bulk summary agree on S/name/state. C [C5], [C10], A identity/values. |
| LogicalPartition XML / bulk JSON | `PartitionName`, `PartitionID`, `PartitionType=AIX/Linux`, `PartitionState`; JSON `UUID=L`, `AssociatedManagedSystem=/rest/api/uom/ManagedSystem/{S}`. XML carries the same parent relation as a link. | `F-PARENT`: scoped/fleet listing and direct L read identify the same S/L; no bulk fallback on this seed. C [C11], [C12], D [D4], A values. |
| VirtualIOServer XML | `PartitionName`, distinct `PartitionID`, `PartitionType=Virtual IO Server`, `PartitionState=running`, parent link S; entry identity V. | `F-VIOS`: vios list returns V on S, not a second client LPAR. C [C13], [C21], A values. |
| JobResponse | `JobID=J`, `Status`, `Results/JobParameter` pairs using `ParameterName` and `ParameterValue`; `returnCode` and diagnostic `result` or `ErrorData` at termination. Submission SELF is `/rest/api/uom/jobs/{J}`. | `F-JOB-ID`: J survives logoff and polls; entry UUID never substitutes for J. D [D5], O [C2] P1/P3, C [C15]. |

**A error envelope:** XML `HttpErrorResponse` in the web namespace, Content-Type
`W(HttpErrorResponse)`, with a nonempty `Message` and HTTP status consistent with the
response. Use a synthetic diagnostic, never echo credentials, tokens, raw request bodies
or device identifiers. Exact diagnostic text/codes are unspecified except the job cleanup
observation below. Status/media policy not established by a cited source is labeled A.

## Endpoint and assertion matrix

The result column defines the simulator choice; the error column also inherits E1–E6 below.
A read changes no resource state. S/L/V identity and parentage are shared across representations.

| ID / consumer command | Method and exact path | Request media / required input | Normal response and observable effect | Errors / provenance / named falsifier |
| --- | --- | --- | --- | --- |
| R1: every CLI command, session setup | PUT `web/Logon` | Content-Type W(LogonRequest), Accept W(LogonResponse); namespaced `LogonRequest`, `UserID`, `Password` with synthetic configured values. | 200 W(LogonResponse), XML `X-API-Session` text; create a session. | Invalid credentials 403 (A); malformed XML/fields 400. D [D2], C [C4]. `F-LOGON`: verified TLS CLI parses token; wrong credentials get no session. |
| R2: every CLI command, teardown | DELETE `web/Logon` | Accept W; current token; no body. | 204 empty (A); invalidate only that token. C also accepts 200/202 [C4]. | Missing/invalidated token 403. D [D2], [D7], C [C4]. `F-LOGOFF`: replay old token fails while another token and J remain usable. |
| R3: `console info` | GET `uom/ManagementConsole` | Accept U(ManagementConsole). | 200 U(ManagementConsole), Atom feed with M; no mutation. | Bad session 403. D [D3], C [C5], [C9], A field minimum above. `F-CONSOLE`. |
| R4: `systems list`; selection for scoped/fleet reads | GET `uom/ManagedSystem/quick/All` | Accept `*/*`; no body. | 200 `application/json`, array of system summary objects; no mutation. | Lowercase `quick/all` rejected with 400 (O/A); typed U Accept 406 (C/A). O [C3], C [C5]; D property-discovery distinction [D1]. `F-SYSTEM`, `F-CASE`: uppercase works, lowercase does not alias it. |
| R5: `systems list` detail | GET `uom/ManagedSystem/{S}` | Accept U(ManagedSystem). | 200 U(ManagedSystem), Atom entry S. | Unknown S 404. D [D8], C [C5], [C10], A seed shape. `F-SYSTEM`: direct and summary fields agree. |
| R6: scoped `lpars list` | GET `uom/ManagedSystem/{S}/LogicalPartition` | Accept U(LogicalPartition). | 200 U(LogicalPartition), Atom feed containing L. | Unknown S 404. D [D4], C [C11], [C14], A seed shape. `F-PARENT`: L is on S with the same state as R7/R8/R10. |
| R7: fleet `lpars list` | GET `uom/LogicalPartition/quick/All` | Accept `*/*`; no body. | 200 `application/json`, array including L with placeable `AssociatedManagedSystem`; no mutation. | Typed U Accept 406 (A); unsupported spelling 404 (A). C [C12], A array/seed; D1 generic spelling does not establish this route's implementation. `F-FLEET`: uses bulk path and returns L, with no missing/unreadable parent. |
| R8: UUID-selected `lpars show` | GET `uom/LogicalPartition/{L}` | Accept U(LogicalPartition). | 200 U(LogicalPartition), Atom entry L. | Unknown L 404; V under LogicalPartition also 404 (C [C21]). D [D4], C [C11], [C14]. `F-DIRECT`: UUID-selected show matches scoped/fleet L and its parent S. |
| R9: scoped/fleet `vios list` | GET `uom/ManagedSystem/{S}/VirtualIOServer` | Accept U(VirtualIOServer). | 200 U(VirtualIOServer), Atom feed containing V. | Unknown S 404. C [C13], [C21], A seed. `F-VIOS`: fleet selects S from R4 and reads this path, preserving V/S. |
| R10: `lpars state`, ordinary PowerOn guard/readback | GET `uom/LogicalPartition/{L}/quick/PartitionState` | Accept `*/*`; no body. | 200 `application/json`, JSON-quoted string, e.g. `"not activated"`, `"running"`, `"error"`; no mutation. | Unknown L 404; typed U Accept 406 (C/A). D [D4], O [C2] P10/N4, C [C6], [C16]. `F-STATE`: decoded state matches XML/bulk; quoted bytes are valid JSON. |
| R11: `lpars power-on {L} --wait --yes` | PUT `uom/LogicalPartition/{L}/do/PowerOn` | Content-Type W(JobRequest), Accept Atom; OperationName PowerOn, GroupName LogicalPartition, ordinary parameters below. | 200 Atom, JobResponse NOT_STARTED, stable J and distinct Atom id; allocate job, then asynchronous state transition. C also accepts 201/202 [C17]. | Unknown L 404; bad request 400. D [D6], O [C2] P1, C [C7], [C16], [C17]. `F-ON`: guard, submit, poll, fresh read show activation; repeat ordinary activation while running submits no job. |
| R12: `lpars power-off {L} --wait --yes` | PUT `uom/LogicalPartition/{L}/do/PowerOff` | Content-Type W(JobRequest), Accept Atom; OperationName PowerOff, GroupName LogicalPartition, ordinary parameters below. | 200 Atom, JobResponse NOT_STARTED and a new J; asynchronously restore inactive L. | Unknown L 404; bad request 400. D [D9], C [C7], [C17]. `F-OFF`: terminal COMPLETED_OK followed by independent `not activated` read. |
| R13: waited polling / `jobs show {J}` | GET `uom/jobs/{J}` | Accept W; no body. | 200 W with Atom JobResponse entry; Status NOT_STARTED/RUNNING then chosen terminal result; same J across sessions. | Unknown/deleted J 404. D [D5], O [C2] P2/P3/P7, C [C15], [C17], A schedule/link choice. `F-POLL`: J is stable, entry id differs, terminal failure stays HTTP 200. |
| R14: standalone terminal job cleanup | DELETE `uom/jobs/{J}` | Accept `*/*`; no body; valid token and terminal J. | 204 `text/plain`, empty body; remove J only. | Later GET/DELETE J returns 404 with `REST0005` and `No such Job`. D [D5], O [C2] P11/P12, C [C17]. `F-DELETE`: empty 204 then 404, L state unaffected. |

**C/D ordinary job body:** namespaced `JobRequest schemaVersion="V1_0"`,
`RequestedOperation/{OperationName,GroupName}`, and `JobParameters/JobParameter`
name/value pairs. PowerOn sends `force=false`, `novsi=true`, `bootmode=norm`; it omits
`OperationType`, profile and keylock by default. PowerOff sends `immediate=false`,
`restart=false`, `operation=shutdown`. Values are XML text, not JSON booleans [C7], [D6], [D9].
Profiles, netboot, alternate boot modes and restart operations are outside this first scenario.

## Rejections and contradictions to verify

These rejection rows are part of the proposed contract, without claiming live verification.
A refusal in this table allocates no session/job and changes no LPAR state.

| ID | Request class and chosen result | Evidence | Named falsifying assertion |
| --- | --- | --- | --- |
| E1 | Missing, invalid or logged-off session: 403 error envelope. Logon itself requires credentials instead of a token. | D [D2], [D7]; A envelope. | `F-AUTH`: protected GET/PUT/DELETE fail; sessions/jobs/L state unchanged. |
| E2 | Malformed XML, wrong root, missing/duplicate required fields, path/body operation mismatch, unsupported parameter: 400 envelope. Unsafe XML including DTD/entity declarations: 400 without expansion or external access. | D [D7] general bad input; A exact validation; epic #1 requires unsafe-input rejection. | `F-BAD-REQUEST`: a valid follow-up read proves no mutation or new job; no external fetch occurs. |
| E3 | Oversized body: 413; implementation must select/document a finite limit before accepting traffic. | D [D7], A limit. | `F-BOUND`: request above the documented limit is rejected before XML processing or mutation. |
| E4 | Unknown resource/operation: 404; known path with unsupported method: 405. | D [D7], A dispatch boundary. | `F-UNSUPPORTED`: known GET path with POST is 405; unknown UUID/operation is 404; no mutation. |
| E5 | Unsupported Content-Type: 415; unacceptable Accept: 406. | D [D7] for 415; C [C5], [C6] for quick typed Accept; A remaining negotiation. | `F-MEDIA`: valid-body wrong media fails; R4/R10 typed U Accept does not silently succeed. |
| E6 | Atom entry UUID used as a job handle is refused, never resolves J. | O [C2] P4: 406 with W, 400 with no Accept; C [C15]. A simulator selects those forms. | `F-WRONG-JOB-ID`: compare J read success with entry-UUID rejection, including before deletion. |

Contradictions and distinctions are explicit comparison questions, not interchangeable aliases:

- **D/O/C:** D1 spells `quick/all` for a list of defined quick properties of a type,
  not an array of resource instances. O in ADR 0138 reports an instance array from
  `ManagedSystem/quick/All`, with lowercase returning 400 on that level. C requests the
  uppercase instance array with `Accept: */*`. Compare both case and meaning; D1 does not
  establish an equivalent bulk route or alias on other firmware.
- **D/C/O:** D5's status-resource method table says PUT while its prose says poll by JobID;
  C and O use GET to read, PUT on the `do/` path to submit, DELETE to clean up. Follow C/O
  for these rows and verify the documentation discrepancy during an authorized comparison.
- **O/C:** API patterns P2 says the read entry id stays stable and differs from the
  submission id. `jobs/core.py` describes a changing UUID suffix on the read SELF link,
  a separate field; those claims do not directly contradict one another. Neither Atom id
  nor SELF suffix replaces J. A chooses distinct submission/read entry UUIDs, a stable read
  entry id and a canonical JobID SELF path; malformed `nulljobs` and trailing SELF UUIDs
  are not required output. Compare these three identifier fields separately.
- **O:** P7 reports a failed job with returnCode 1; P43 reports returnCode 0 for a failure.
  The status/diagnostic and post-job state govern assertions; returnCode alone proves nothing.
- **O/C:** the quick reader docstring calls its result plain text; P10/N4 record JSON-quoted
  strings. A selects JSON string bytes. A schema V1_0 header pin can trigger a separate
  null-property serialization failure (ADR 0138); the baseline does not reproduce that variant.

## Minimal synthetic topology and complete sequences

A: one console M, one managed system S named `sys-R1` in `operating`, one client LPAR L
named `lpar-L1` with PartitionID 1 and state `not activated`, and one VIOS V named `vios-V1`
with PartitionID 2 and state `running`. Generate synthetic UUID-shaped S/L/V/M and separate
job entry UUIDs; use no copied device IDs. Both L and V belong to S. JSON and XML project
these same resources; neither a new session nor a representation read reseeds them.

Choose one built-in outcome at process startup: successful cycle, terminal job failure, or
nominal job success with failed partition. The following A deterministic schedules exercise
C/O semantics. Submission
returns NOT_STARTED; subsequent polls expose RUNNING then a terminal result. No hardware
latency is claimed. Job/state transitions continue after a session ends, and the server
process persists across CLI invocations. Restart creates the seed with no jobs/sessions.

For this bounded CLI trace, select L by UUID without `--system` for show, state and power,
and keep the default ownership guard off in isolated settings. Power resolution returns that
UUID locally: ordinary PowerOn next reads R10, while PowerOff proceeds to R12. R8 belongs
to show, not an extra power-resolution read [C22], [C23]. Scoped inventory still uses S.

1. **Successful power cycle, `F-CYCLE`:** verified TLS logon → console info → systems list →
   scoped/fleet lpars list → UUID-selected lpars show/state → vios list. Assert S/L/V, parentage
   and inactive L. Each command logs off. Ordinary waited PowerOn reads inactive state, sends
   R11, polls R13 to COMPLETED_OK with returnCode 0, then first state read is `running`.
   A fresh CLI session confirms `running` in R7/R8/R10. Repeating default PowerOn reports
   already activated and sends no R11 [C22]. `jobs show J` after submitting-session logoff
   still retrieves J. Waited PowerOff uses R12/R13 to COMPLETED_OK, then a fresh session
   confirms `not activated`. Delete terminal jobs explicitly using R14; check subsequent 404.
   Normal CLI success exits 0; a successful job alone is not the independent state proof.
2. **Terminal job failure, `F-JOB-FAIL`:** fresh process seed; ordinary waited PowerOn →
   NOT_STARTED → RUNNING → HTTP 200 COMPLETED_WITH_ERROR with synthetic `ErrorData` and
   returnCode 0 (P43 variant); L is `error` when read independently. Assert rendered J,
   Status and diagnostic. Pinned C returns/renders this failed job without the successful-job
   activation readback, so exit status alone is not a failure oracle [C16], [C18], [C19].
3. **Nominal job success, failed partition, `F-FIRST-READ`:** fresh seed; ordinary waited
   PowerOn → NOT_STARTED → RUNNING → COMPLETED_OK, returnCode 0 and no ErrorData; L is
   already `error` on the first post-terminal R10 response. C raises an activation-failed
   diagnostic containing J, COMPLETED_OK and `error`; waited CLI exits 1 [C16], [C18], [C19].
   An independent read and R7/R8 remain `error`; a later state change cannot rescue a stale
   first read. A controlled first response of `not activated` must break the exact `error`
   response/diagnostic assertion even though C also rejects that state. Never accept a mere
   nonzero exit as proof that the first state response was correct.

**`F-ISOLATION`:** run these offline scenarios twice from fresh processes with isolated client
settings and synthetic credentials. Assert bounded startup/shutdown, no forwarding or live
connections, seed restoration, and no prior jobs/tokens. Log only method, sanitized path class,
status and synthetic assertion outcomes, omitting request bodies, credentials and session tokens.
These are future #3–#6 checks; this issue supplies their contract only.

## Future authorized lab comparison

1. The authorized operator chooses and records the permitted read-only request set first.
   Record HMC build, system firmware, negotiated schema, client revision and simulator revision
   privately; obtain separate target-specific authorization and recovery before mutations under
   the consumer's [live-testing procedure][C20]. No command here grants hardware access.
2. Compare R1–R10 methods, path case, Accept/Content-Type, envelopes, field shapes, UUID
   relationships, state spelling and session invalidation. Test documented versus selected
   quick spelling/media separately. Retain a private contradiction record tied to the build.
3. Only if separately authorized, compare R11–R14 for stable JobID versus Atom ids/links,
   status versus HTTP code, polling timing, first readback, cleanup, simultaneous requests
   and cross-session visibility. Treat destructive/failure induction as a separate approved
   procedure; do not force an unhealthy partition just to reproduce a simulator outcome.
4. Keep credentials, keys, tokens, raw captures and real device/network identifiers outside
   tracked artifacts. Before sharing, substitute consistent synthetic tokens across linked
   responses and scan the entire text for hostnames, addresses, serials, accounts, location
   codes and internal domains. Preserve versions, field names, errors and relationships.
5. Record each claim's D/O/C/A basis and comparison result: unverified, verified on the
   exact recorded build/revision, or divergent. Review a discrepancy against its named F assertion
   and add only anonymized synthetic regression material to ordinary reviewed changes.
   Simulator passes and historical observations remain separate from hardware release evidence.

## Source index

C references below are pinned consumer code or recorded history, not new runtime measurements.
D references identify the public pages of the retained snapshots; upstream text may change.

[issue]: https://github.com/randomparity/hmc-sim/issues/2
[epic]: https://github.com/randomparity/hmc-sim/issues/1
[D1]: https://www.ibm.com/docs/en/power10/5765-VHP?topic=appliance-hmc-rest-apis
[D2]: https://www.ibm.com/docs/en/power11/9824-22A?topic=apis-logon-logoff
[D3]: https://www.ibm.com/docs/en/power11/9824-22A?topic=apis-management-console
[D4]: https://www.ibm.com/docs/en/power11/9824-22A?topic=system-logical-partition
[D5]: https://www.ibm.com/docs/en/power11/9824-22A?topic=apis-jobs
[D6]: https://www.ibm.com/docs/en/power11/9824-22A?topic=jobs-poweron-logicalpartition-job
[D7]: https://www.ibm.com/docs/en/power11/9824-22A?topic=protocol-http-status-codes
[D8]: https://www.ibm.com/docs/en/power11/9824-22A?topic=apis-managed-system
[D9]: https://www.ibm.com/docs/en/power11/9824-22A?topic=jobs-poweroff-logicalpartition-job
[C1]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/docs/capabilities/README.md
[C2]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/docs/api-patterns.md#L29-L69
[C3]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/docs/adr/0138-managed-system-null-property-fallback.md
[C4]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/core.py#L672-L720
[C5]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/client_systems.py#L53-L110
[C6]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/core.py#L1060-L1175
[C7]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/jobs/requests.py#L1-L310
[C8]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/xmlutil.py#L347-L372
[C9]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/cli_commands/console.py
[C10]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/systems/core.py#L23-L43
[C11]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/lpar/inventory.py#L22-L109
[C12]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/systems/fleet.py#L201-L278
[C13]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/vios/core.py#L80-L101
[C14]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/client_lpars.py#L145-L184
[C15]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/jobs/core.py#L45-L188
[C16]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/lpar/activation.py#L120-L229
[C17]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/core.py#L1735-L1861
[C18]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/cli_commands/lpar/lifecycle.py#L146-L257
[C19]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/tests/lpar/test_power.py#L1102-L1128
[C20]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/docs/live-testing.md
[C21]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/client/client_systems.py#L388-L415
[C22]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/operations/lpar/activation.py#L338-L535
[C23]: https://github.com/randomparity/hmcpctl/blob/65db2d3f782fe48074b32210c5839ea3fee66981/src/hmcpctl/resource_identity.py#L225-L237
