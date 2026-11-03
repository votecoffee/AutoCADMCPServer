# App-owned stable launcher

Published standalone connections use a dedicated installed root outside the checkout,
build outputs and Codex plugin caches. The Windows adoption installer currently requires
reviewed CPython 3.13.9 and `uv` for a fresh dependency install/build. A retained reviewed
wheel and runtime seed support offline adoption. The general source package still supports
Python 3.11 and later. Framework 26.1103.174507 and MCP/MCP-types 2.3.0 remain independently pinned.

```text
Installation root/
  Python/                         actual interpreter, DLLs and standard library
  python-manifest.json            exact bootstrap inventory
  StartMcp.py                     stable in-process entry
  libraries/<sha256>/             immutable locked dependencies and inventory
  configurations/<sha256>.json    exact reviewed offline configuration
  launcher/current.json           atomic selection, no directory discovery
  launcher/snapshots/<sha256>/    app wheel payload, pinned worker, launch inventory
  launcher/backups/               exact previous selection bytes
  codex-marketplace/              standalone package and native skill
```

The default durable root is `%USERPROFILE%\Applications\AutoCADMCPServer\Service`.
This separate root permits a reviewed bootstrap migration while preserving an older
installation and its active clients. Existing immutable entry/interpreter bytes are not
overwritten in place. The installed command invokes
`Python/python.exe -I -S -B -u -X utf8 StartMcp.py` with that root as cwd. It checks the
selected inventories, configuration, dependency identities and app version before
serving in the same process. Launch never
downloads packages, updates itself, selects the newest directory or falls back to another
profile. Missing, malformed, reparse, hard-linked records and changed payloads refuse startup.
The initial interpreter/entry are trusted installed bootstrap bytes; this is local integrity
checking, not a cryptographic secure-boot claim.

Installation/publication and `--check` hash the complete payload. Normal startup checks
the exact inventory shape, then freshly hashes imported source/bytecode and package assets
before use. It retains non-inherited read handles that refuse writes/replacement and
directory handles that refuse directory replacement. Pywin32's reviewed flat DLLs are
hashed and leased before its bootstrap hook runs. Other package native assets, including
adjacent `.libs` directories, are sealed before package code executes; extension origins
and same-directory DLL companions are checked before loading. This covers the locked
runtime's native loaders while leaving unused CAD engines off the metadata cold path.
New dependency layouts require a fresh loader-closure review. Unlisted import origins,
hard links and reparse members refuse.
File IDs, sizes and timestamps are diagnostic information, never byte authority.

The installer creates checked-hash bytecode with reviewed CPython 3.13.9 before making
the inventories. The runtime uses it only after its own manifest SHA256, interpreter
magic/header and source-hash checks pass, while retaining the verified source lease.
A newly appeared or unreviewed cache cannot execute. This avoids compiling the same
Python dependencies in every simultaneous cold client without weakening byte checks.
The interpreter, launcher and stdlib loaded before the verifier remain the explicitly
trusted bootstrap; operating-system DLLs remain outside the app payload trust boundary.

Each process retains its selected generation. Nested extraction workers use that generation's
immutable `worker.py`, even after an atomic pointer update. Updates compare the expected
selection hash, preflight with the actual installed interpreter, retain the old selection
bytes, publish by atomic replace and verify readback. They never delete old generations.
Source `scripts/stable_install.py` exposes explicit staging/publication for administrators;
the root CMD provides ordinary install/run handling. `--check` verifies the selected runtime
without starting MCP or native software.

The actual serving supervisor owns worker Job Objects and durable resource claims. The
existing original-input-pipe duplication and independent parent watcher remain in effect.
Startup verification retains the original parent and pipe before SDK descriptor diversion.
Numerical pools remain limited to one thread. Offline connections use a bounded lightweight
frontdoor pool and admit scarce drawing work lazily through the existing shared worker pool.
Installation does not terminate peers or raise worker/native limits. See [concurrency](concurrency.md).

Startup reconciles only recognizable private worker claims with exact dead owner/root/member
identities and an absent or empty private named job. Reconciliation changes metadata only;
it never stops a process, replays work, resets journals or clears uncertainty. Unknown, live,
attached/shared, incomplete, recovery-barrier and uncertain records remain protected.
Windows executable identity resolves the physical image through a file handle, allowing
logical MSIX aliases only when host, PID and creation time also match.

Management reports running and selected versions separately. A selected pointer is not
runtime health. Native activation, current-chat tool discovery and a new installed connection
are separate acceptance layers. This stable adoption is offline only; ODA/native acceptance
is not implied.

## Registration and legacy migration

The standalone plugin and skill remain app-owned. Published bindings use the stable command
and cwd. Development-only `install_plugin.py --prepare-only` output is explicitly unpublished
unless `--stable-home` is supplied; registration requires it. A legacy saved route must be
migrated before plugin registration can prune a referenced cache. The installer retains
exact settings and positively identified AutoCAD cache payloads and defers registration.
It never edits immutable cached files.

`--prepare-plugin --codex-integration none` prepares a stable package without host writes.
`scripts/stable_binding.py::propose` creates an exact settings backup, expected configuration
hash, existing route and proposed route for a serialized publisher. It does not write live
settings. The publisher must preserve BOM, comments, Unicode, newline convention and unrelated
settings, detect intervening edits and atomically write validated binary TOML bytes. Never
restore an old whole-file backup over another application's settings.

New host-binding proposals include a 60-second startup allowance; an explicit existing
operator value is preserved. This is separate from worker/request budgets and the
two-second SDK shutdown grace. Measure actual cold imports and simultaneous clients
before changing this allowance; a faster warm process is not a cold-start guarantee.
Codex documents `startup_timeout_sec` and its 10-second default in the
[official MCP settings reference](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

Actual acceptance uses synthetic drawings, real initialization/catalog/guidance/read calls,
authenticated management snapshots and EOF receipts, plus disposable cache removal,
tamper/missing refusal, active-peer updates, admission and owner/parent loss. Preserve
the previous installation and journals until the replacement route and host discovery are
verified. Direct SDK evidence does not prove activation inside an already-open Codex chat.
