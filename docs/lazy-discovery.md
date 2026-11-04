# Lazy discovery

The installed offline stdio binding starts a lightweight Python frontend. It
authenticates one immutable app/interpreter/dependency selection and retains its
file leases. Reviewed protocol and catalog requests are answered from the public
descriptor in that same selection. Full SDK/service construction is deferred
until an explicit request needs it. HTTP and direct source CLI startup retain
their existing eager behavior.

## Session and selection

The frontend and backend occupy the same admitted OS process. Activation happens
once; the full service remains present until that connection ends. Existing
supervisor IDs, transaction journals, native attachment rules and worker ownership
stay with that process. There is no extra backend process, idle restart, automatic
retry or replay of an uncertain request.

The descriptor is generated from the exact reviewed backend and its pinned SDK.
It contains server identity, initialization results and initial tool/resource/
template/prompt listings for the supported protocol profiles. A fresh artifact
provider has no known artifacts; artifact URIs become visible through the normal
backend after explicit use. Live status, configuration health, occupancy, current
guidance observations, artifact contents and drawing results are never served
from the descriptor. A missing configured source can leave discovery available;
activation returns an unavailable-source diagnostic and does not repin inputs.

Handshake-era clients receive a private backend initialize exchange using their
original negotiated parameters. Only an actually received initialized notification
is reproduced. Modern clients receive the SDK's private `server/discover` exchange
for their per-request envelope. The private reply must match the pinned descriptor
before the pending application request is dispatched. Unsupported methods and
validation outside the frontend's conservative generated-schema subset activate
the SDK and retain its normal behavior.

An open frontend retains its selected generation through activation. It does not
read a newer selector to choose backend bytes. A later installation cannot pair an
old catalog with a different backend. Integrity errors stop activation without
dispatch or automatic recovery. Immutable descriptors describe declarations,
not a current health or capacity observation.

## Bounds and lifetime

The existing shared limit of twenty offline connections applies from frontend
admission through OS exit. The same process remains under its 128 MiB metadata
job limit. Existing drawing expansion is bounded by two shared slots and the
reviewed 768 MiB/eight-actor job policy. Existing conditional drawing demotion
still verifies whole-job actors and private commit; base admission stays held.
No admission is released to pretend a resident backend has freed memory.

One retained non-inherited wire reader buffers at most four complete 2 MiB input
frames during activation. Complete output frames are limited to 16 MiB; the app's
200,000-byte tool-result and bounded artifact-chunk rules remain unchanged. Frames
are never truncated. Request IDs, Unicode, media, errors, metadata and notifications
pass through the pinned SDK dispatcher/context streams. Activation has a twenty
second deadline before dispatch. A cancellation observed before first dispatch
prevents that operation; later cancellation remains SDK behavior. A dispatched
operation never receives a fabricated second failure response.

The original parent and wire handles are retained before fd diversion. EOF before
activation releases only frontend resources and creates no backend launch intent
or native reservation. After activation, normal batch/worker drain and the reviewed
original-handle cleanup remain in force. The reader's own pending I/O is cancelled
before its duplicate is closed; no other connection or process is stopped.

## Development checks

After installing the exact development dependency lock, generate or verify the
descriptor before packaging:

```powershell
.venv\Scripts\python.exe -B scripts\generate_discovery.py
.venv\Scripts\python.exe -B scripts\generate_discovery.py --check
.venv\Scripts\python.exe -B -m pytest tests\test_lazy_discovery.py tests\test_stable_policy.py tests\test_frontdoor_budget.py
```

The installer checks descriptor app/dependency identities and includes its exact
hash in the immutable snapshot. Keep installation results and actual-host evidence
under ignored `.local/`. A focused release check consists of actual-host discovery
with zero backend activations and one useful owned drawing request with one
activation, normal result and original-handle EOF. Record cheap frontend memory
separately from activated service memory. A single result does not establish a
cold-start reliability matrix or activate existing chats.

For a bounded operator probe, `AUTOCAD_MCP_LAZY_PROBE` may contain a fresh 32-digit
lowercase hexadecimal nonce. The app writes its own generation, creation identity,
phase, method counts and activation count to that configured state's scratch
directory. The witness contains no request arguments or drawing data. It does not
enable domain work and is not accepted as an MCP tool argument.
