# Shared app framework integration

The upstream [CodexMCPBroker repository](https://github.com/votecoffee/CodexMCPBroker)
supplies the shared framework and a separate Windows MCP Service Manager application.
AutoCAD consumes the package in its own runtime and keeps its standalone MCP server,
app-owned Codex plugin and skills. There is no universal Codex plugin or broker route.
See the [implementation](implementation.md) and [developer](development.md) guides for
the current direct-service architecture, fixture checks and publication rules.

AutoCAD pins `universal-codex-tools==26.1103.191358` at commit `6c76d8a2850fda30e027a73a3dd51665b1bc7739`, retaining **MCP Python SDK 2.3.0**. Shared code now supplies durable resource ownership to the direct server. AutoCAD keeps its independent application, CLI, native endpoint, plugin and skills. The experimental `ApplicationHost` remains a source prototype: **host/proxy CLI deployment is blocked** until its SDK stdio launch path has an app-owned ownership/containment adapter. The shared background launcher cannot replace MCP stdio. No route is changed automatically.

```mermaid
flowchart LR
    P[AutoCAD standalone plugin] --> N[Direct native server]
    N --> S[Shared DrawingService and ElectricalService]
    N --> R[Durable resource owner and private workers]
    F[Blocked experimental frontend] -. ownership adapter required .-> H[App host prototype: 14 fixed tools]
    H -. source assessment .-> B[Versioned backend prototype]
    B --> S
    S --> D[Preserved drawing snapshots]
```

The experimental app-host front door uses the framework's existing search, description, invocation, receipt and session schemas. Its historical `broker_status` tool describes this prototype app host. The source exposes 38 definitions on both `drawing-engine` and direct `serve`, retaining the original 31 and adding guide/reference, capability, job and artifact tools. Backend job starts are rejected and job mutations remain outside the host write allowlist. Existing handler schemas, structured results, source checks and durable app receipts remain authoritative.

## Dependency and packaging

The reviewed repair releases completed session work and its arguments/results while
the connection remains usable. AutoCAD explicitly clears completed scheduler
captures, including cancellation before dispatch, while shielding running writes
until their durable operation completes. Resource cleanup records its dispatch
claim under the ledger lock, performs the OS action outside that lock, then records
the result against the claimed revision. Reconciliation requires every recorded
private member to have departed. AutoCAD retains its bounded lock acquisition and
existing JSON ledger; the optional indexed ledger is not enabled or migrated.

The current repair also reuses one full record scan within each cleanup lock,
including newly observed member conflicts and historical cleanup request IDs.
Private-directory checks read the exact protected DACL on each call and avoid
rewriting an already identical inheritable ACL. These shared paths are used by
AutoCAD's worker ownership and bounded ledger adapter; no record schema or store
migration is required.

Use the exact tested normal package dependency; do not vendor framework source, add a Git submodule or depend on a moving checkout. MCP is pinned at 2.3.0. Setup requires the framework wheel to declare that SDK version and rejects older pins; it never installs an older SDK to accommodate the framework. Windows pywin32 is an explicit app dependency for the existing guarded COM feature. Transitive runtime/development requirements remain hash locked. Coordinated development may explicitly install the framework checkout as an editable dependency in an isolated development environment, but acceptance uses a frozen wheel so concurrent edits cannot alter the test input. Distributed app metadata names the exact package version.

There is no public framework package feed at this checkpoint. Obtain the verified 26.1103.191358 wheel separately. It is built from [framework commit 6c76d8a](https://github.com/votecoffee/CodexMCPBroker/commit/6c76d8a2850fda30e027a73a3dd51665b1bc7739), with SHA-256 `becc0ced300c0ae7e7b538d58948795b7656abbdb6747bf1726ac184e65c7706`. This replaces the earlier development snapshot; the same package version alone does not identify equivalent bytes. A later framework artifact needs its own hash update and compatibility assessment. Setup verifies wheel identity, hash, RECORD inventory, SDK requirement and license before caching it under ignored `.local/wheels/` for ordinary dependency installation. An explicit verified wheel atomically replaces an older cached artifact; a failed copy leaves the existing cache intact. Setup reinstalls the locked framework so an unchanged version number cannot retain older installed code. The pip fallback reinstalls the runtime lock:

```powershell
python scripts/framework_dependency.py 'C:\Packages\universal_codex_tools-26.1103.191358-py3-none-any.whl'
.\InstallAndRun.cmd --framework-wheel 'C:\Packages\universal_codex_tools-26.1103.191358-py3-none-any.whl' --install-only
```

Manual installation uses `pip install --require-hashes --find-links C:\Packages -r requirements-lock.txt`, then `pip install --no-deps -e .`. Development uses the development lock similarly. A source ZIP does not redistribute the framework wheel or local bindings. Record artifact hashes and dependency versions in private acceptance evidence. An incompatible future SDK/native dependency set requires a separately managed out-of-process host; do not downgrade the app to force a shared environment. No native .NET/NuGet framework binding is assumed.

The direct server and app-owned host require SDK 2.3.0 and the pinned framework. The app uses its extension/resource lifecycle directly; SDK 1.x is outside this app's supported runtime.

The framework's supported interoperability floor is SDK 2.2; its upstream matrix covers 2.2.0 and 2.3.0. AutoCAD's own dependency remains exactly 2.3.0. The default downstream wire contract is the negotiated `2025-11-25` legacy handshake, independent of the SDK package version. SDK 2 Python fields use snake_case; wire serialization uses `model_dump(by_alias=True, mode="json")`, typed pagination and `_meta` for custom extensions. The framework captures retained connection identity across request-scoped session proxies. AutoCAD adds no owner ID argument or custom form relay. Index progress uses the initiating SDK request context. There is no app form workflow or chat-settings permission adapter here, and no published .NET binding.

## Framework 0.20 source profiles

Publication settings and historical protocol fixtures below are source-assessment material. They do not clear the current SDK stdio ownership deployment blocker. Direct standalone deployment remains the selected application profile.

AutoCAD defaults to a transient backend with explicit `protocol_mode: legacy`, `watch_catalog: false` and a zero discovery-cache TTL. The explicit `retained-modern` pilot uses dedicated state, shared retained workers, `2026-07-28`, watching and a two-second discovery ceiling. Setup preserves the selected standalone route and does not select this pilot. See [runtime profiles](runtime-features.md).

| Feature | AutoCAD profile |
| --- | --- |
| Modern discovery and `2026-07-28` wire revision | Explicit retained-host pilot; direct native clients can negotiate modern. Native modern listings carry two-second private hints. |
| Ownership | App-owned frontend affinity and explicit drawing targets; no model argument or `clientInfo` supplies identity. |
| Approval continuations | No app form/continuation workflow is enabled. Existing app authorization, source checks and uncertain-outcome handling remain authoritative. |
| Watched catalogs and retained discovery caches | Off by default; enabled in the explicit pilot. Invocation definitions and effects are still checked afresh. |
| SSE response budgets | Backend workers use stdio. The host frontend retains existing HTTP budgets and the library's unbounded SSE event default. |
| Diagnostics | Process-local aggregate counters and fixed-stage tracing; AutoCAD configures no exporter. Metrics are not operation receipts or proof of native completion. |
| Skill resources | Real generated `SkillCatalog` on direct and app-owned HTTP surfaces; fixed stdio proxies use ordinary guide/reference tools. Packaged bootstrap activation requires installation/reload. |
| Tasks and verified downstream skills | No `TaskExtension`, `TaskClient` route or `SkillRegistry` is composed. Direct-owner index jobs have their own durable intent, capability access and explicit cancellation. |
| Structural argument budgets | Depth 64 and 100,000 nodes, checked before schema validation, write claims and backend dispatch; byte/transport limits remain independent. |
| Native resources, prompts and completions | No `ProtocolRelay` sources are selected. Drawing context and credentials remain app-owned; no implicit federation is enabled. |
| MCP Apps | No UI extension or iframe resource is composed. Existing text and structured drawing results remain available. |
| Remote OAuth and service credentials | The selected host stays on authenticated literal loopback. No remote endpoint, token provider, PKCE, workload grant or DPoP key is configured. |
| Process ownership and Redis | One process owns the app host, journals and resource reservations. Replicated deployments are rejected. No Redis extra, shared Task repository or subscription bus is installed. |

The app host also exposes the framework's read-only `broker://catalog` resource containing only a public generation identifier. Its historical URI and `broker_status` tool name belong to the shared framework API; neither registers an external route. Protocol fixtures check that this resource changes after an explicit backend refresh while the fourteen tool definitions stay fixed. They do not establish subscription display or native Codex skill activation. See the [upstream feature contract](https://github.com/votecoffee/CodexMCPBroker/blob/6c76d8a2850fda30e027a73a3dd51665b1bc7739/docs/sdk2-features.md) before assessing any future opt-in.

The framework's `ExtensionServer` and real `SkillCatalog` publish the app's canonical guidance with list/get and hash-pinned resources. An explicit atomic admin publication updates connected clients; failed candidates leave the prior catalog intact. Immutable backend deployments capture generated guidance alongside their app source. The fixed stdio proxy forwards tools rather than native skill/resource methods, so ordinary guide/reference/artifact tools remain its supported surface. The focused packaged bootstrap remains the native plugin entrypoint. Protocol publication does not establish native host activation. See [workflow guidance](workflow-guidance.md).

Tasks would need an actual app-owned job adapter with durable handles, current authorization on polling/result reads, source/review revision bindings, cooperative cancellation and lost-start reconciliation without replay. Existing index/preview/export calls are not automatically converted to Tasks. Task notifications would require owner-authorized subscriptions and explicit readback after reconnect; URL acceptance would acknowledge navigation only, with authentication or completion verified separately by the app. Likewise, future skill federation would require explicit trusted origins, complete manifest verification and app-owned activation consent. See the [extension contract](https://github.com/votecoffee/CodexMCPBroker/blob/6c76d8a2850fda30e027a73a3dd51665b1bc7739/docs/extension-development.md). Installing this dependency preserves the selected standalone frontend; optional features require separate app integration.

The [deployment contract](https://github.com/votecoffee/CodexMCPBroker/blob/6c76d8a2850fda30e027a73a3dd51665b1bc7739/docs/deployment.md) distinguishes concurrent clients of one owning host from replicated native SDK servers. AutoCAD's SQLite receipts, native drawing sessions and process-local coordination do not implement the shared jobs, receipts and fencing needed by replicas. A durable task handle or SDK continuation would not make that state portable. Keep one owning host per app state, with explicit route selection and no native-effect retries or failover.

## Publish and run an isolated app host

`framework-prepare` only writes source publications. `framework-serve` and `framework-proxy` currently refuse before startup. The commands below describe the prototype's intended lifecycle and must not be treated as an accepted launch procedure.

Use disposable drawings and a separate configuration during assessment. The following commands are explicit local administrative operations, not model tools:

```powershell
python -m autocad_mcp --config .local/test-config.json framework-prepare --host-state .local/test-framework --port 8798
python -m autocad_mcp --config .local/test-config.json framework-serve --host-state .local/test-framework
```

The host state must be separate from source roots, app business state and other applications' service registrations. `framework-prepare` initializes private bearer-protected loopback settings, snapshots app code into immutable content-addressed deployments and atomically publishes the selected backend. It does not start a native application, install a plugin, change live registrations or migrate a workflow. Highlighting is excluded from the default write allowlist; `--include-highlighting` is an explicit additional policy choice requiring separate native acceptance.

In another process, `python -m autocad_mcp framework-proxy --host-state .local/test-framework` runs the app-owned stdio frontend against that already-running host. It does not start a universal daemon. Each frontend retains independent framework affinity; targets and results remain intentionally shared app state rather than private per-chat documents.

To prepare the standalone plugin for an authorized future framework pilot:

```powershell
python scripts/install_plugin.py --prepare-only --config .local/test-config.json --frontend framework --host-state .local/test-framework
```

This only generates private bindings. Explicit later standalone installation uses the same options without `--prepare-only`. Do not run it as part of source compatibility work. Existing install choices are preserved; default installer bindings remain on the legacy endpoint until an explicitly authorized pilot selects the framework frontend. Setup provides no external registration or aggregation route.

## Publication and recovery boundaries

Changing backend code or live workflow metadata requires a new content-addressed deployment. After quiescence and receipt reconciliation, repeat `framework-prepare` and call `refresh_services` on the same connected app frontend. Re-describe changed tool revisions. Backend additions and workflow read content can then change without modifying the fourteen native front-door schemas. Native skill/schema changes still require plugin installation and Codex reload. Runtime, identity and startup-instruction changes require host restart/reconnection.

The publication pins its entrypoint and deployment manifest. Every backend and nested extraction/render/table/highlight worker verifies all snapshotted app files, the selected config bytes, Python version and key dependency versions before importing handlers. Nested workers stay on that publication rather than resolving a newer editable app. App source edits cannot silently alter an already-published backend. This does not authenticate artifacts or hash the entire installed native/transitive dependency closure; retain normal package/install controls and native acceptance.

Use one selected route throughout an operation. Host and app write IDs/receipts are separate. The host's completed receipt means the MCP call returned; the app result may still report an uncertain native effect. App-owned publication and refresh therefore also check the inner app journal. Any non-successful app receipt blocks refresh/publication; generic framework uncertain/app-error and ownership barriers remain in force too. No automatic acknowledgment, retry, route failover or model-facing recovery override is supplied. App reconciliation/admin controls for resolving historical non-successful receipts remain future work; preserve direct read/audit access and involve the local operator. Restarting cannot establish rollback or completed native work.

## Validation and remaining gaps

`tests/test_framework.py` uses real AutoCAD handlers with synthetic DXF/PDF inputs and private state. It compares legacy tool schemas/results, preserves original bytes, exercises app-state writes and separate receipts, rejects altered deployment/configuration bytes, and checks unknown inner outcomes. Two unchanged native MCP sessions discover a new disposable backend operation and revised workflow after refresh while their fourteen front-door definitions remain identical. A deliberately changed parser also executes through the snapshot's nested worker. A separate stdio app frontend runs without an external daemon or plugin.

The default backend is transient and stateless: targets are explicit, snapshots/receipts are durable and no private native document session is retained. Framework calls to one backend remain serialized. Disposable warm-inspect benchmarks compare direct service, transient host and explicit retained-modern host, with complete synthetic-result parity. Process initialization adds material overhead for transient reads. Measurements and discovery round-trip counts remain private test evidence, not native/host performance acceptance. Retained-adapter retirement uses the framework's guarded admin API after app-owned quiescence and receipt/job reconciliation.

Actual Codex activation, multi-chat selection/lifetimes, UI/media display, live AutoCAD highlighting, native acceptance, recovery/admin UX, complete deployment dependency closure remain unassessed. The current app has no form-approval workflow to migrate and no adapter for Codex chat approval settings. Model arguments cannot override app policy. This checkpoint is source/package and isolated protocol alignment, not permission or evidence to migrate an installed workflow.

## Tray management

The source host adapter uses framework 0.20 ManagedService with cached metadata and synchronized backend activity; its CLI deployment remains blocked. The direct server uses the same shared management/resource package. Restart is disabled because no surviving supervisor can fence all chats and reconcile native effects. The tray interface adds no external route or drawing authorization. See [service management](service-management.md).
