# Verification

The [oda-read candidate](docs/oda-read.md) has a separate source gate:
`python -m pytest tests/test_oda.py tests/test_offline_profile.py tests/test_plugin.py -q`.
It uses generated DXF, fake DWG bytes, a non-executable binary pin fixture and harmless
private Python process stand-ins. It checks fixed converter arguments, isolation,
input/DXF hashes, cache readback, source-change rejection, corrupt/ambiguous/oversized
output, wrong profile/pin, Windows write/delete denial and terminal durable receipts
on success/timeout. No actual ODA, AutoCAD, customer drawing or installed plugin starts.
Keep native pilot results separate; source preparation must not replace an accepted
offline deployment before the pilot described in that document.

`tests/test_stdio_lifetime.py` starts no MCP server: it uses the pinned SDK descriptor claim in harmless private Python jobs. It verifies a live writer survives fd 0 diversion beyond the grace interval, true EOF exits70, actual parent death with an external writer and blocking reader self-exits before outer cleanup, and non-inherited duplicate ownership across normal/partial startup and scope failure. Retain fixture source, exact identities, timelines, exit codes and job receipts; these are source lifecycle checks, not installed MCP acceptance.

The offline profile regression includes a real NumPy-only private helper: request two numerical threads before importing the app, then verify package bootstrap limits the actual OpenBLAS pool to one before numerical initialization. This starts no MCP or native engineering application. Retain per-process private commit, working set, thread counts, exact library hashes and bounded job metrics when investigating numerical startup allocation; an exception label alone is insufficient.

The selected source gate is [standalone offline](docs/offline-profile.md). Run `tests/test_offline_profile.py` for default/config/environment refusal, absent ODA discovery, native worker/tool refusal before side effects, and accurate capability/status scope. Native COM tests bypass only the release gate under explicit mocks to retain legacy preservation checks; they do not enable that route. Use synthetic library fixtures and harmless private Python jobs only while runtime activation is held. Real MCP tests wait for the app's explicit canary release.

Run `python scripts/release_version.py` and `python -m pytest tests/test_version.py -q` to verify the fixed timestamp, canonical Python/plugin identities and semantic comparisons. Build the app wheel with `uv build --wheel --out-dir ABSOLUTE_PRIVATE_DIRECTORY`; verify its METADATA version and import the built wheel in an isolated Python process without starting MCP. Inspect both generated plugin manifests and their binding versions using disposable configuration only. See [release versions](docs/versioning.md).

Run from the checkout with its Python environment. No customer or native CAD files are needed for the synthetic suite.

The default native profile is supported by the source implementation; the experimental framework host/proxy is disabled until SDK stdio ownership integration. Its protocol module `tests/test_framework.py` is explicitly skipped while that capability is false. Report these as unavailable-profile skips, not passed framework acceptance. Native MCP tests still require runtime authorization and do not bypass an operator's hold.

```powershell
.venv\Scripts\python.exe -m pip install --require-hashes --find-links C:\Packages -r requirements-dev-lock.txt
.venv\Scripts\python.exe -m pip install --no-deps -e .
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
```

The tests construct their own DXF and PDF fixtures. They verify geometry and dimensions, inserted attributes, text locations, source preservation, corrupt-input failure, root boundaries, cache/index freshness, coverage, comparison multiplicities, payload pagination, table cells, CAD/PDF previews, tool annotations and structured output schemas. Electrical tests cover nested transforms, split tags, ordinary aliases, WDP membership, native report fields/FILETIME mapping, unresolved provenance, same-pin terminal tracing, nonconductive associations, T joins, crossing/dot rules, signal ambiguity, domain/budget bounds, historical comparison and export readback. AutoCAD tests use mock COM objects to verify preconditions and rejection before UI changes; they do not establish live AutoCAD acceptance. A real stdio test exercises uncached PDF/DXF extraction, electrical endpoints and table workers to detect Windows worker startup failures that cached calls would miss.

For launcher-only checks, run `python -m pytest tests/test_launcher.py -q`. The actual root CMD is exercised from a disposable path with spaces and `&`: help returns zero, invalid port returns two, quoted paths/cwd reach a stand-in launcher unchanged, and its nonzero exit propagates. This starts only disposable Python fixtures, with no installation, service or Codex registration. Separately authorized full-install checks must use an extracted disposable checkout and source folder; verify environment placement, unchanged roots, stderr-only setup diagnostics for stdio, and real HTTP/stdio handshakes. Do not reinstall a normal runtime for documentation changes.

Run `python -m pytest tests/test_codex_config.py -q` for pure/disposable TOML byte checks. LF/CRLF input, UTF-8 BOM/no BOM, Unicode/multiline values, unrelated settings, complete parsed settings and exact output CRLF/LF are covered. Lone CR/CRCRLF and semantic mismatches fail before publication. `scripts/codex_config.py` has no live target discovery or file writes; public registration delegates to the Codex CLI. Audit private reusable publication helpers too, but preserve frozen historical sources and byte evidence. Tests must never rewrite a user's live `config.toml`. See the [developer publication guide](docs/development.md#toml-publication-bytes).

For a configured local corpus, exercise the real stdio protocol, initialization, discovery and extraction:

```powershell
.venv\Scripts\python.exe scripts\protocol_smoke.py --root drawings
.venv\Scripts\python.exe scripts\protocol_smoke.py --root drawings --project-id PROJECT_ID
```

For deliberate acceptance against every configured drawing root:

```powershell
.venv\Scripts\python.exe scripts\validate_corpus.py
```

This indexes supported files, records per-file metadata and errors, verifies project search coverage and hashes source files before and after. Files over the configured input limit are counted as excluded from preservation hashing. Failed extractions are recorded explicitly and produce a nonzero exit code. The private report is `.local/validation/corpus.json`; do not commit or redistribute it. Inspect representative PDF and CAD previews visually. Hash equality establishes byte preservation for the captured sources, not native CAD acceptance or semantic completeness.

Use `scripts/package.py --output ABSOLUTE_ZIP_PATH` to build a source-only archive with SHA-256 manifest. Packaging uses an explicit file allowlist. Extract that archive into a fresh work directory, verify its manifest with `scripts/package.py --verify`, install it into an isolated environment and rerun the synthetic and protocol checks. A source ZIP excludes runtime dependencies; a working ODA installation is a separate prerequisite for DWG extraction.

For private electrical acceptance, build snapshots for each selected scope, export their JSON, validate against `schemas/electrical-project.schema.json`, inspect representative inventory and trace records, and verify all input hashes. Native report import tests use synthetic CSV/JSON fixtures. Test live highlighting separately in full AutoCAD with an unchanged already-open drawing, verify the visible object and clear its highlighting. ODA/TrueView and mock tests do not establish that live behavior. Never commit private reports or drawing-derived fixtures.

Concurrency and operation receipt checks are documented in [docs/concurrency.md](docs/concurrency.md). Test the standalone plugin by preparing a local package, installing it with the Codex CLI, checking that it is enabled, and launching the installed cache MCP binding through real independent clients. Verify that the public source package excludes generated runtime bindings and private state.

Installer policy fixtures cover standalone installation and refresh, explicit skips and disabled plugins, unavailable CLI discovery, rejected removed modes and configuration without external registrations. Follow [standalone plugin installation](docs/codex-integrations.md). Test package refresh from the installed cache with separate clients, and retain native-highlighting and actual Codex UI acceptance as distinct checks.

The framework wheel is a required exact normal dependency built from the pushed baseline identified in [framework packaging](docs/shared-app-framework.md#dependency-and-packaging). Verify it with `python scripts/framework_dependency.py WHEEL_PATH`, then use its private/local wheel directory with the runtime or development lock. There is no public package feed. Verify both clean setup and explicit replacement of an earlier cached wheel: installation must use the new verified artifact, and copy/verification failure must preserve the previous cache. Seed an isolated environment with the previous same-version framework wheel, run setup through both uv and the pip fallback, then compare every installed framework module against the new wheel; metadata version checks alone are insufficient. Keep tests and package validation in a separate environment; update an installed app environment or plugin only when that installation is part of the requested task.

Run `python -m pytest tests/test_framework.py tests/test_framework_dependency.py tests/test_plugin.py -q -o junit_family=xunit1 --junitxml=PRIVATE_REPORT.xml` for focused framework checks, then the complete suite. Framework tests use actual drawing handlers, disposable sources, a private authenticated host and separate native clients/frontends. They verify fixed front-door schemas across backend/guide/parser updates, nested worker binding, result/schema parity, receipts, source preservation and deployment/config tampering. Latency samples are recorded as JUnit properties; keep reports private and state the selected transient lifecycle. See [framework acceptance limits](docs/shared-app-framework.md#validation-and-remaining-gaps). Native/Codex UI activation is not established by protocol fixtures.

For framework 26.1103.191358 alignment, verify the exact wheel metadata, license, RECORD and source bytes against its pinned commit, including durable resource ownership and Windows process modules. Keep MCP at 2.3.0. Host publication settings remain source-assessment material: host/proxy/backend CLI startup is blocked pending SDK stdio ownership integration, and the installer refuses that frontend outside `--prepare-only`. Historical framework protocol fixtures do not clear this implementation gap. Default deployment is AutoCAD's independent native plugin; no universal plugin is selected. Optional Tasks, relay sources, remote OAuth, Redis and UI extensions remain uncomposed. Keep installed/native migration separate from source/package evidence.

Current guidance, batch and artifact checks are in `tests/test_workflow_guidance.py` and `tests/test_batch_artifacts.py`. Run `python scripts/generate_skill.py --check` and validate the packaged skill's frontmatter separately. Real SDK protocol tests compare ordinary guide/reference results with `skills/list`, `skills/get` and resource hashes; exercise atomic update/removal/re-addition and failed publication; count cached discovery round trips; and verify independent clients plus reconnect. Test queued/running cancellation, duplicate start receipts, frozen paths/hashes, changed-source rejection, owner process loss and no redispatch. Check artifact bounds, current root authorization, completed receipt, tampering and tool/resource byte parity. The framework suite compares transient/retained results and records warm timings. Fixed stdio proxies do not forward native Skills/resources; verify ordinary readers there and native methods on the direct/app-owned HTTP profiles. Protocol success does not establish Codex skill activation or UI resource rendering.

When installation is requested, rerun the actual checkout's root installer using the verified wheel and the chosen standalone integration. Record installed versions and compare installed framework modules with the wheel. Preserve the drawing configuration bytes, verify the enabled plugin's cached files and launch its exact binding through two independent MCP clients. Run the app's `status`, protocol/parity and dependency checks, with private logs. Reconnecting the installed plugin is separate from native AutoCAD, host UI, remote identity-provider and Redis operational acceptance; optional profiles need their own app-owned implementation and validation before selection.

Management integration uses tests/test_management.py with dedicated registries. Verify cached app/plugin/framework/SDK versions, active work, stale and concurrent restart refusals, uncertain-intent barriers across lifetimes and clean shutdown. Run the pinned upstream management suite separately for accepted synthetic restart counts and durable lost-response behavior. Verify both direct stdio and the owning framework host register, while transient backends and proxies do not. No test should restart a real drawing process or install another manager. See docs/service-management.md.

Process-lifetime source changes require Windows acceptance in `tests/test_lifetime.py`: immediate instance-limit rejection and release, bounded diagnostics, timeout cleanup of a synthetic grandchild, cleanup after abrupt owner termination, and stdio EOF without a handshake. Run with an isolated management registry and private state. Verify the captured test process IDs have exited; never use broad names or an old PID inventory for cleanup. Add a long-running synthetic request when checking EOF/parent loss so an idle exit does not hide shielded request workers. Verify all owned descendants exit and unfinished intent remains unknown without replay. These lifecycle tests must pass before claiming installed/operational acceptance; do not launch them during an operator-imposed server shutdown hold.

Pure/stub ownership checks are in `tests/test_owned_resources.py`, `tests/test_owned_process_stubs.py`, `tests/test_owned_inventory.py`, `tests/test_worker_capture.py`, `tests/test_job_capacity.py`, `tests/test_autocad.py` and `tests/test_lifetime.py::test_server_slot_admission_is_immediate_and_released_on_exit`. They use private file/ledger state, file locks and stub process/COM APIs. They cover current-supervisor ownership, startup failure, concurrent cleanup, protected/foreign generations, exact attachment identities, cached-status purity, bounded capture/admission and uncertainty without replay.

When an operator explicitly permits harmless non-MCP fixtures, select these lifetime nodes: `test_worker_capture_is_bounded_and_failures_stay_failures`, `test_timeout_terminates_owned_grandchild`, `test_abrupt_owner_exit_closes_worker_job`, `test_stdio_eof_fence_terminates_inflight_owned_child`, `test_nested_helper_retains_the_actual_supervisor_as_sole_owner`, and `test_protected_attachment_survives_owner_close_and_uncertain_detach`. They launch only disposable Python stand-ins in private registries. Exact captured process identities and retained handles control fixture cleanup; orphan recovery is reviewed and original receipts remain. They do not start MCP, AutoCAD, another engineering application, a plugin or a manager. The separate `test_stdio_eof_stops_cli_owner_without_handshake` **does start MCP** and must wait for that explicit authorization. Harmless-process evidence is not real MCP/Codex/native acceptance.
## Stable launcher repair checks

For the shared cleanup repair, run `tests/test_scheduler_retention.py`,
`tests/test_owned_resources.py`, `tests/test_dead_claim_recovery.py` and
`tests/test_framework_dependency.py` against the exact pinned wheel. Verify idle
argument/result release with a usable next request, cancellation preserving durable
writes, independent ledger admission while an OS cleanup action waits, and refusal
to reconcile while any private member remains alive. Keep the existing JSON store.
Exercise repeated direct `asyncio.Task.cancel()` while a real worker lease is held:
the caller must stay pending until completion, counters must remain nonnegative,
and the exact write receipt must keep its successful or failed outcome. Separately
cancel a locally queued write and verify it never creates a transaction or effect.
Retain a completed cancelled reader task and its cancellation traceback. Its discarded
result must become unreachable while the traceback and cancellation remain intact;
verify both ordinary and control lanes, balanced permits, and a usable next read.
The app-owned cleanup path must reuse one full record scan; run
`test_app_cleanup_reuses_one_full_record_scan` with the exact framework wheel.
Run `test_ledger_close_error_releases_mutex_for_next_owned_helper`: inject a close
error after the exact private OS stream closes, preserve the error, and verify a
different thread can subsequently launch and close one synthetic owned helper.
Unknown-job admission and original uncertain receipts must remain protected.
Build a separate immutable installation for changed dependency bytes. Exercise one
traceable drawing read and compare owned-process memory before/after worker drain,
then verify normal EOF and exact owned exits. Preserve failed observations and live
owners; source tests alone do not establish native or current-chat acceptance.

Use disposable installation/configuration/state/registry roots and harmless DXF fixtures.
Keep normal clients, drawings, journals and cached plugin files untouched. Run
`tests/test_stable_policy.py`, `tests/test_process_identity.py`,
`tests/test_dead_claim_recovery.py`, `tests/test_tool_contract.py`,
`tests/test_launcher.py` and the existing ownership/lifetime/management suites against
the reviewed framework 26.1103.191358 and SDK 2.3.0 environment. These cover policy and schema
regressions; they do not replace installed protocol acceptance.

Exercise the actual root CMD from another cwd and a path containing spaces/non-ASCII,
including quoted destinations, unsupported options and exit-code propagation. Install
an app wheel through the root CMD into a dedicated root, verify `StartMcp.py --check`,
and repeat the installed no-op. Retain exact bootstrap/dependency/app/config inventories.

Actual stable-route acceptance must retain real initialization, 38-tool catalog, current
guide and pinned references, synthetic cold read, authenticated management observations,
normal EOF and terminal resource receipts. Separately retain disposable cache removal,
missing/tampered selection/payload refusal, CAS conflict, an active old peer while a fresh
client selects a new generation, server admission bounds and exact owner/parent-loss
cleanup with safe reconnect. Preserve the original retained-handle observation policy;
failures and unknown identities stay explicit. Observe MSIX image aliases read-only.

No source/package or direct SDK result establishes current-chat discovery or native ODA
acceptance. Host settings publication is separate and must preserve exact TOML bytes
outside owned changes. See [stable launcher](docs/stable-launcher.md).

For connection/startup changes, run `tests/test_runtime_byte_leases.py` and
`tests/test_frontdoor_admission.py` with the stable policy/protocol/lifetime suites.
Retain actual simultaneous cold initialization timings against the saved host deadline,
guide/reference hashes, shared-work busy refusals with metadata still available,
idle/active/queued EOF, startup refusal and reconnect. Budget Windows console helpers
explicitly; do not change scarce worker limits. Reviewed bytecode must have an authenticated
manifest hash plus matching interpreter/header/source, and injected caches must not execute.
Keep exact original process handles and active/unknown write receipts through fault cases.

For the twenty-frontdoor source policy, run `tests/test_frontdoor_budget.py` and
`tests/test_frontdoor_lifetime_policy.py` with private temporary roots. These cover
mixed old-v1 byte locks, twenty raw reservations/overflow refusal, actual-exit
admission, nested/concurrent expansion, retained high memory, live-child refusal,
policy/readback/unlock uncertainty and no effect replay. The harmless Windows case
uses no MCP client or CAD input, inventories original indirect process generations,
and serializes original-handle signals and empty-job proof before cleanup. Keep its
private captures and genuine owner receipts. These focused checks do not establish
installed twenty-client availability. Independent exact source/package/pin review
precedes changed actual MCP, domain or normal-promotion cases; do not repeat a
settled installation or reinterpret earlier timing/observer failures as passed.

For independent helper cleanup, run `tests/test_cleanup_failures.py`,
`tests/test_worker_capture.py`, `tests/test_owned_process_stubs.py`,
`tests/test_owned_resources.py`, `tests/test_lifetime.py` and
`tests/test_stdio_lifetime.py` against the pinned framework, including child processes.
Fault controls cover capture writer/reader and stdin close, reader-thread join,
exit observation, private job/thread/process handle close, terminal observation
and the parent-monitor handles. Check chained errors and repeated close without
effect replay. The harmless one-slot case retains the original process and job
handles: after a writer-close fault, tree exit and a terminal receipt must precede
successor admission. Keep the failing control and fixture-only safety cleanup
evidence. Existing uncertain receipts and protected owners must remain unchanged.
One installed candidate DXF read through the ordinary MCP wire separately verifies
worker drain and normal EOF; it does not establish current-chat or native acceptance.

For plugin command packaging, run `tests/test_plugin.py` and
`tests/test_stable_registration.py`. Confirm a bare command, the reviewed interpreter
directory first in the child `PATH`, identical modern/legacy server definitions,
unchanged absolute stable launcher arguments, a `${PLUGIN_DATA}` plugin cwd,
an unchanged canonical direct binding, and no added executable or wrapper.
Prepare with `scripts/install_plugin.py --prepare-only --stable-home ...` and check
that exact immutable package through the installed Codex loader in a disposable
`CODEX_HOME`. Keep normal settings and cached packages untouched during this check.
Record `plugin/read`, loader diagnostics, resolved process image and natural EOF;
loader acceptance alone does not establish normal plugin publication or activation.

For batch finalization, run `tests/test_batch_cleanup.py` with
`tests/test_batch_artifacts.py` and `tests/test_management.py` against the pinned
framework. The cleanup regression uses real private threads, SQLite job records
and OS byte locks, with a close error injected after the exact lease is released.
The original error must remain observable while the exited thread stops counting
as active. Completed work may admit a successor; an unknown job must retain its
record and continue to block admission at the configured job bound. Check that
the original effect executes once and the selected source bytes stay unchanged.

For retained original handles, run `tests/test_owned_handle_completion.py` with
`tests/test_cleanup_failures.py`, `tests/test_owned_resources.py` and
`tests/test_owned_process_stubs.py` against the pinned framework. Inject failures
before job/thread/process close, then verify a later explicit close finishes only
the pending originals, concurrent callers serialize, and termination/receipt data
are not replayed. Unknown outcomes must remain blocked. The Windows controls
protect real private job/process handles from close, retain creation identities,
verify process exit and empty containment before removing protection, and complete
closure through the app owner. Job closure must retain the raw value before
detaching PyHANDLE: its Close method can consume the wrapper on an OS failure.
Keep the old failing guard and test a newer framework separately from adoption;
compatibility alone does not change the installed dependency pin.

For lazy discovery, generate and check `scripts/generate_discovery.py` with the
exact pinned dependency closure. Run `tests/test_lazy_discovery.py` plus the
stable-selection and frontdoor-budget controls. Initial lists must match the
reviewed backend across its declared protocol profiles. Verify complete Unicode
responses within the existing tool budget, private handshake suppression,
cancellation before first dispatch, mismatched-backend fencing, and EOF without
service construction. Preserve the SDK's actual notification semantics.

One installed actual-host discovery should record zero backend activations, exact
catalog/version, retained creation identities, measured frontend commit and normal
EOF. Include the host's actual startup/prefetch methods. One useful owned DXF read
should activate the pinned service once and retain it through normal EOF without
changing original ownership, receipts or admission. Keep the original selected
route and any earlier failed controls intact; the coordinator publishes normal
settings separately. A small frontend remains resident and still holds admission.

## Windows release acceptance

The self-contained Windows release uses a fresh silent `/TESTMODE` installation to isolate configuration, state and Codex integration. Verify its immutable launcher with `Service\Python\python.exe -I -S -B Service\StartMcp.py --check`, run `AutoCADMCPServer.cmd demo` and confirm source hashes and JSON readback. Exercise the installed server using `python scripts/protocol_smoke.py --stable-home PATH_TO_SERVICE --root demo --project-id PROJECT_ID` from an environment with the pinned MCP client dependencies. The smoke initializes stdio, discovers 38 tools, inspects a drawing and exercises electrical inventories and export.

The native viewer capture and 20-second animation are reproducible using [pipeline media instructions](docs/media/README.md). Capture only the synthetic sample for public documentation. Preserve installation-specific evidence privately. See the [Windows build and setup guide](docs/windows-release.md) and [matching dependency sources](docs/third-party-sources.md).
