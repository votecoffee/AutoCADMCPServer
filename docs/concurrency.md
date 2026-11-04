# Concurrent requests and operation receipts

Blocking MCP operations run in a bounded thread pool. HTTP sessions and stdio callers can overlap requests. Separate plugin/chat processes coordinate through the same configured app-state directory. Extraction, rendering, PDF tables and AutoCAD highlighting run in bounded child processes. Transport handling stays available while those workers run.

## Limits and resource ownership

| Resource | Default | Scope |
| --- | --- | --- |
| Active normal requests | 4 | Each MCP process |
| Offline stdio/HTTP frontdoors | 20 | Shared offline connection pool by state; raw admission lasts through OS exit |
| Legacy/native owners | 2 | Separate owner pool by state; no migration terminates an existing peer |
| App-host backends | 2 | Separate bounded pool by configured state |
| Waiting normal requests | 32 | Each MCP process; excess requests receive a busy error |
| Control calls | 2 active, 8 admitted | Separate per-process capacity for status and transaction lookup |
| Drawing execution slots | 2 | Shared by all processes using one state directory; includes analysis and child work |
| Drawing-memory reservations | 2 | New frontdoors; expansion/retained memory, separate from operation slots |
| ODA conversions | 1 | Shared by state directory; other worker slots remain available |
| Index-job intents | 8 | Active, queued and unknown jobs share a per-state budget; unknown outcomes retain admission |
| AutoCAD UI operations | 1 | Serialized across processes using the state directory |
| Resource wait | 180 seconds | Configurable, distinct from a worker's execution timeout |

Configure `max_concurrent_requests`, `max_queued_requests`, `max_worker_processes`, `max_oda_processes`, `max_server_instances`, `max_frontdoor_instances`, `max_index_jobs` and `lock_timeout_seconds` in private configuration. Offline frontdoors admit at most twenty. Keep settings consistent across processes sharing a state directory. Existing configurations retain their explicit worker counts; the reviewed capacity design uses two workers. Only this server/state participates; external AutoCAD automation is outside these locks. See [resource lifetimes](resource-ownership.md) for durable shared ownership and native acceptance boundaries.

An idle offline chat holds only its connection slot. Guidance, capabilities, status and
receipt lookup do not acquire drawing execution capacity or import CAD/numerical engines.
Synchronous drawing operations acquire the existing shared worker pool immediately before execution;
nested extraction on the same thread/state reuses that lease. Saturation returns a bounded
busy error before a new write receipt or effect begins. Background jobs acquire their own
execution lease and can cancel while waiting. Job submission has its own selection
admission inside the submission transaction; a refusal can retain a failed submission
receipt without starting a job. Older clients use the same drawing pool,
so separate connection admission does not increase scarce drawing capacity.

Each new offline frontdoor starts with four configured job actors and 128 MiB private
commit. Before drawing dispatch it obtains one of two cross-process memory reservations
and expands its owned job to eight configured actors / 768 MiB. Nested and concurrent
work in one frontdoor shares that reservation. Scarce execution still uses the existing
operation-scoped worker pool, including older clients. Busy expansion is refused before
a new transaction/effect begins.

The last active drawing call can demote only when the original nonzero owned job reports
one remaining process, measured private commit fits 128 MiB with an 8 MiB margin, and
exact lower-policy readback succeeds. High memory or a remaining child keeps the larger
policy and reservation. A later `cad_concurrency_status` observation can reclaim it once
safe. Policy/query uncertainty closes drawing admission and preserves the reservation.
Unlock/close uncertainty after verified demotion keeps the lower policy and raw handle,
blocks further drawing dispatch, and is reported explicitly; it never re-expands a claim
that might already be unlocked. No effect is replayed. Metadata remains available within
its process budget. Closing a frontdoor does not release an expanded reservation early.

With twenty new frontdoors and two reservations, app jobs reserve up to 3,840 MiB and
88 configured actors. Separately plan SDK/Windows console helpers for frontdoors and
workers: a per-helper planning allowance is not a kernel cap. Implicit console helpers
can sit outside a nested job or its configured process quota; count original indirect
actors in an honestly sufficient observer envelope. Host clients and observers are
additional. Configured job actors alone are not a complete sampled actor ceiling.

Legacy generations do not acquire the new memory reservations. Their active slot limits
do not bound closing OS generations, and uncapped old memory has no retroactive ceiling.
Capture and account for every live old root/worker/helper at transition. No finite
all-generation hard bound or successful twenty-client startup is established by these
source limits. Existing clients are never terminated or their lock files stolen.

The app's framework-0.20 ledger adapter waits up to two seconds for the same byte-zero
lock, interoperating with existing owners. It retries acquisition only; the protected body
executes once and its original failure remains a failure. No reservation or lock file is
deleted to make capacity appear available.
The process-local ledger mutex releases even if closing its lock stream raises.
That close error still propagates; the existing OS byte lock and durable ownership
records continue to gate subsequent effects. Unknown cleanup is not marked resolved.

`cad_concurrency_status` reports active/queued counts for the answering MCP process and shared worker limits. It does not claim to count all requests in other chats. `cad_status` reports configured concurrency settings. Control calls use separate admission capacity so extraction saturation does not put them behind the normal work queue.

Cancellation before local admission prevents dispatch. After admission, an independent
operation task retains that local permit until the synchronous work and its worker
lease finish. Repeated direct `asyncio.Task.cancel()` calls cannot make a request
appear finished while its worker still owns capacity. The caller receives cancellation
after drain; successful or failed durable write receipts retain the actual outcome.
Completed operation-task references are cleared after drain so retaining a cancelled
reader's traceback does not also retain its discarded result or request context.
Original EOF/parent-loss fences still govern whole-process shutdown.

Same-content cold extraction is coordinated by a content-key lock: one process publishes the cache, and other callers reuse it. Cache and snapshot publication uses atomic replacement. The index uses SQLite WAL, explicit per-file write transactions, and a consistent read transaction for search metadata and records. Failed index replacement rolls back its rows and source metadata. Connections are closed after each transaction. Existing project snapshots cannot be overwritten with different content under the same ID.

OS locks release when an owner process exits. Lock files remain in app state; their existence alone does not mean a resource is locked. There is no time-based lock stealing or unsafe deletion of a live owner's lock.

New offline connections use noninherited raw Windows byte-lock handles with the same
v1 role/slot filenames as old clients. Context exit, dropped Python references and
interpreter stream cleanup do not release frontend admission. The OS closes these
handles at process exit. A second frontdoor in the same process is refused; reconnect
with a new process. Native/backend profiles keep their existing independent leases.

Original transport EOF or parent loss closes local admission. Queued requests cannot
begin execution after that fence. Normal idle shutdown can finish with exit zero; an
offline owner that remains active exits itself after a one-second drain fence, closing its
private job before the SDK's two-second escalation grace. Interrupted write intent remains
unknown and is never automatically retried. Native profiles retain their separate fence.

New lock files stay empty. The Windows lock covers byte zero beyond EOF, avoiding an
initialization write that could race with another handle's exclusive byte lock. The
same rule works with POSIX file locks. See Microsoft's [byte-range contract](https://learn.microsoft.com/en-us/windows/win32/fileio/locking-and-unlocking-byte-ranges-in-files).

## Durable request IDs

All seven state-changing tools accept an optional `request_id`: indexing, preview creation, electrical building, export, source highlighting, index-job submission and index-job cancellation. Use a unique ID for each intended operation and retain it before dispatch. The response includes a `transaction` receipt with the ID, operation, state, timestamps and replay flag. An omitted ID is generated by the server; supply one when a caller needs recovery after a lost response. A job-submission receipt confirms admission; poll its separate execution status. A cancellation receipt does not prove an in-flight converter stopped or that prior file commits were rolled back.

```json
{
  "project_id": "project_0123456789abcdef01234567",
  "request_id": "export-review-2026-01"
}
```

For `cad_export_electrical_project`, sending the same ID and identical arguments again returns the recorded artifact path and hash, with `replayed: true`. It does not create another export. A different argument set under that ID is rejected. IDs are shared by all clients of the configured state directory; prefer UUIDs or another suitably unique scheme. Explicit default values and omitted defaults are normalized before fingerprinting.

Replayed responses retain their original timestamps and as-of freshness observations. Use a current read operation when the caller needs to verify source freshness again.

Call `cad_get_transaction` after a timeout or disconnect. Set `include_result=true` for a recorded result. Lookup never dispatches the original operation.

| State | Meaning |
| --- | --- |
| `not_found` | No execution receipt exists yet; a request may still be waiting for admission. A same-ID retry remains safe. |
| `running` | The execution owner holds the request lock. |
| `succeeded` | The operation returned and its result was committed. Inspect per-file statuses and interpretation limits in that result. |
| `failed` | An error or failure result was recorded. Partial app-state work may exist; the same ID is not executed again. |
| `unknown` | An owner disappeared or an operation reported an uncertain outcome. Inspect effects before considering another request. |

An owner that disappears after publishing an artifact but before recording completion produces an unknown outcome. The server does not infer that the operation was rolled back. A client cancellation does not abandon a running worker; its result can still be recorded. Process shutdown can interrupt work, so recovery uses the durable receipt and owner-lock check. Request records survive server restarts. Results are bounded to 185 KB before receipt metadata; larger write responses fail explicitly and require state inspection.

## Transaction boundaries

Index batches commit each file independently. Snapshots and exports publish complete JSON files, with export readback verification. A whole drawing root is not one rollback transaction, and JSON publication and the receipt journal are not a distributed commit: a crash between them is deliberately reported unknown. Source drawings are preserved. AutoCAD highlighting changes display state and has no transactional rollback; native drawing-edit transactions are not exposed.

Concurrency does not resolve a source drawing being edited externally. Hash checks detect changes around extraction and publication; current-source checks flag stale snapshots and indexes. Native report assertions and geometry interpretation retain their existing evidence limits.

## Verification

The synthetic suite exercises cross-process lock release after termination, shared capacity, duplicate cold-cache coalescing, index rollback after a partial insert, duplicate request replay, argument conflicts, interrupted-owner recovery and client cancellation. A blocked-operation test verifies that MCP control calls still complete. A real two-process stdio test concurrently indexes/builds/exports through two clients sharing state and verifies one export for one request ID. These tests cover server coordination; live AutoCAD behavior requires separate native validation.
