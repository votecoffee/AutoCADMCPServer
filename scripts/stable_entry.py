"""App-owned, in-process stdio entry. Copied unchanged to StartMcp.py and worker.py."""

from __future__ import annotations

import ctypes
import hashlib
import importlib.abc
import importlib.machinery
import importlib.metadata
import importlib.util
import json
import marshal
import os
import re
import site
import stat
import sys
import threading
import time
import types
from contextlib import contextmanager
from pathlib import Path

SCHEMA = 1
PINS = {"universal-codex-tools": "26.1103.191358", "mcp": "2.3.0", "mcp-types": "2.3.0"}
NUMERICAL = (
    "OPENBLAS_NUM_THREADS",
    "GOTO_NUM_THREADS",
    "OMP_NUM_THREADS",
    "OMP_THREAD_LIMIT",
    "MKL_NUM_THREADS",
    "BLIS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)
HEX = re.compile(r"[0-9a-f]{64}\Z")


class RuntimeVerifier(importlib.abc.MetaPathFinder):
    """Hash bytes before use and retain non-write/non-delete-sharing leases.

    Inventory metadata is a conservative shape/change diagnostic, never proof
    of content. No code is trusted merely because timestamps/file IDs match.
    Full --check still hashes every file. The executable/entry and initially
    loaded stdlib are the same explicitly trusted bootstrap as before.
    """

    def __init__(self, roots):
        self.records, self.leases, self.directories, self.packages = {}, {}, {}, set()
        self.native_companions = {}
        self.guard = threading.RLock()
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        from ctypes import wintypes as w

        self.kernel.CreateFileW.argtypes = [
            w.LPCWSTR,
            w.DWORD,
            w.DWORD,
            ctypes.c_void_p,
            w.DWORD,
            w.DWORD,
            w.HANDLE,
        ]
        self.kernel.CreateFileW.restype = w.HANDLE
        self.kernel.GetFileInformationByHandleEx.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.kernel.GetFileInformationByHandleEx.restype = w.BOOL
        self.kernel.CloseHandle.argtypes, self.kernel.CloseHandle.restype = [w.HANDLE], w.BOOL
        for root, records in roots:
            root = os.fspath(root)
            for relative, value in records.items():
                path = os.path.join(root, relative)
                self.records[self.key(path)] = (path, value)
                if path.lower().endswith(".dll"):
                    self.native_companions.setdefault(self.key(os.path.dirname(path)), []).append(path)
        if len(self.records) > 15000:
            raise ValueError("Installed payload exceeds the fixed verification budget")

    @staticmethod
    def key(path):
        value = os.fspath(path)
        return os.path.normcase(os.path.normpath(value if os.path.isabs(value) else os.path.abspath(value)))

    def pin_directories(self, path):
        if self.key(os.path.dirname(path)) in self.directories:
            return  # A retained parent already pins its complete ancestor chain.
        for directory in reversed(Path(path).absolute().parents):
            key = self.key(directory)
            if key in self.directories:
                continue
            if len(self.directories) >= 2048:
                raise ValueError("Installed directory lease budget exceeded")
            regular(directory, directory=True)
            handle = self.kernel.CreateFileW(str(directory), 0x81, 3, None, 3, 0x02200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            self.directories[key] = handle

    def hold(self, path, expected=None):
        with self.guard:
            return self._hold(path, expected)

    def _hold(self, path, expected=None):
        import msvcrt

        key = self.key(path)
        if key in self.leases:
            return self.leases[key]
        if expected is None:
            if key not in self.records:
                raise ValueError("Code/data origin is outside the reviewed payload inventory")
            path, expected = self.records[key]
        if len(self.leases) >= 15032:
            raise ValueError("Installed file lease budget exceeded")
        self.pin_directories(path)
        handle = self.kernel.CreateFileW(str(path), 0x80000080, 1, None, 3, 0x08200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = (ctypes.c_ulong * 2)()
            if not self.kernel.GetFileInformationByHandleEx(handle, 9, info, ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info[0] & (0x400 | 0x10):
                raise ValueError("Linked/reparse payload origin")
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
            handle = None
            stream = os.fdopen(descriptor, "rb", buffering=0)
            try:
                opened = os.fstat(stream.fileno())
                if opened.st_nlink != 1:
                    raise ValueError("Hard-linked installed payload")
                if expected.get("bytes", opened.st_size) != opened.st_size:
                    raise ValueError("Installed payload size differs")
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected["sha256"]:
                    raise ValueError("Installed payload SHA-256 differs before use")
                stream.seek(0)
            except BaseException:
                stream.close()
                raise
            self.leases[key] = stream
            return stream
        finally:
            if handle is not None:
                self.kernel.CloseHandle(handle)

    def data(self, path):
        with self.guard:
            stream = self.hold(path)
            stream.seek(0)
            return stream.read()

    def package_assets(self, location):
        with self.guard:
            prefix = self.key(location).rstrip("\\/") + os.sep
            if any(prefix.startswith(parent) for parent in self.packages):
                return
            # Windows wheel repair tools can put manually loaded native
            # companions beside the Python package (for example numpy.libs).
            companions = prefix.rstrip(os.sep) + ".libs" + os.sep
            for key, (path, _) in self.records.items():
                if key.startswith((prefix, companions)) and not path.lower().endswith((".py", ".pyc")):
                    self.hold(path)
            self.packages.add(prefix)

    def find_spec(self, fullname, path=None, target=None):
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None:
            return None
        if spec.origin is None:
            for location in spec.submodule_search_locations or ():
                self.package_assets(location)
            return spec
        if self.key(spec.origin) not in self.records:
            raise ValueError("Import origin is outside the reviewed installed inventory")
        self.hold(spec.origin)
        if spec.submodule_search_locations:
            for location in spec.submodule_search_locations:
                self.package_assets(location)
        if Path(spec.origin).suffix.lower() == ".pyd":
            parent = self.key(Path(spec.origin).parent)
            for candidate in self.native_companions.get(parent, ()):
                self.hold(candidate)
        if isinstance(spec.loader, importlib.machinery.SourceFileLoader):
            verifier = self

            class CheckedSource(importlib.machinery.SourceFileLoader):
                def get_code(self, name):
                    source = verifier.data(self.path)
                    cache = importlib.util.cache_from_source(self.path)
                    if verifier.key(cache) in verifier.records:
                        # Only installer-generated, manifest-pinned checked-hash
                        # bytecode can avoid repeated CPU compilation. A cache
                        # that appeared later has no authority, even with a
                        # plausible PEP 552 header.
                        raw = verifier.data(cache)
                        if (
                            raw[:4] != importlib.util.MAGIC_NUMBER
                            or raw[4:8] != b"\x03\x00\x00\x00"
                            or raw[8:16] != importlib.util.source_hash(source)
                        ):
                            raise ValueError("Reviewed bytecode does not match its verified source/runtime")
                        code = marshal.loads(raw[16:])
                        if not isinstance(code, types.CodeType):
                            raise ValueError("Reviewed bytecode is not a code object")
                        return code
                    return self.source_to_code(source, self.path)

                def get_data(self, path):
                    return verifier.data(path)

            spec.loader = CheckedSource(fullname, spec.origin)
        elif not isinstance(spec.loader, importlib.machinery.ExtensionFileLoader):
            raise ValueError("Unsupported installed module loader")
        return spec

    def activate(self):
        sys.meta_path.insert(0, self)

    def close(self):
        if self in sys.meta_path:
            sys.meta_path.remove(self)
        for stream in self.leases.values():
            stream.close()
        self.leases.clear()
        for handle in reversed(list(self.directories.values())):
            self.kernel.CloseHandle(handle)
        self.directories.clear()


def prepare_verifier(inputs, check=lambda: None):
    verifier = RuntimeVerifier(inputs["roots"])
    try:
        for path, digest in inputs["controls"]:
            verifier.hold(path, {"sha256": digest})
        for path in inputs["app_files"]:
            verifier.hold(path)
        for module in list(sys.modules.values()):
            origin = getattr(module, "__file__", None)
            if origin and verifier.key(origin) in verifier.records:
                verifier.hold(origin)
        for candidate, _ in verifier.records.values():
            parent, name = os.path.split(candidate)
            if (
                parent == os.fspath(inputs["python"])
                or candidate.endswith(".pth")
                # This pinned hook loads flat DLLs outside Python's import
                # finder. Other package native assets and adjacent .libs are
                # sealed by package_assets BEFORE package code can load them.
                # Unused CAD engines must not occupy the metadata cold path.
                or (
                    os.path.basename(parent).lower() == "pywin32_system32"
                    and candidate.lower().endswith(".dll")
                )
                or (parent.endswith(".dist-info") and name in {"METADATA", "WHEEL", "entry_points.txt"})
            ):
                verifier.hold(candidate)
        check()
        return verifier
    except BaseException:
        verifier.close()
        raise


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical_json(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def regular(path, *, directory=False):
    """Check the original path components before resolve can hide a junction."""
    path = Path(path).absolute()
    for current in [*reversed(path.parents), path]:
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Linked/reparse deployment paths are unsupported")
    info = path.stat()
    if directory and not stat.S_ISDIR(info.st_mode):
        raise ValueError("Deployment directory is unavailable")
    if not directory and not stat.S_ISREG(info.st_mode):
        raise ValueError("Deployment file is unavailable")
    return path


def member(root, relative):
    if not isinstance(relative, str) or not relative or ":" in relative or "\\" in relative:
        raise ValueError("Invalid deployment member")
    part = Path(relative)
    if part.is_absolute() or any(value in {"..", "."} for value in part.parts):
        raise ValueError("Deployment member escaped its root")
    target = Path(root).absolute() / part
    if not target.is_relative_to(Path(root).absolute()):
        raise ValueError("Deployment member escaped its root")
    return regular(target)


def load_json(path, maximum=4_000_000):
    path = regular(path)
    info = path.stat()
    if not 1 <= info.st_size <= maximum or info.st_nlink != 1:
        raise ValueError("Invalid bounded deployment record")
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("Deployment record must be an object")
    return value


def pinned_json(path, expected, maximum=4_000_000):
    path = regular(path)
    info = path.stat()
    if not 1 <= info.st_size <= maximum or info.st_nlink != 1:
        raise ValueError("Invalid bounded pinned deployment record")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Pinned deployment record bytes differ")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Pinned deployment record must be an object")
    return value


def inventory(root):
    root = regular(root, directory=True)
    result, todo = {}, [root]
    while todo:
        for entry in os.scandir(todo.pop()):
            info = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("Deployment inventory contains a linked/reparse member")
            path = Path(entry.path)
            if stat.S_ISDIR(info.st_mode):
                todo.append(path)
            elif stat.S_ISREG(info.st_mode):
                result[path.relative_to(root).as_posix()] = path
            else:
                raise ValueError("Unsupported deployment member")
    return result


def sealed_inventory(root):
    """Bounded directory enumeration for shape checks, never byte trust.

    IDs/times are diagnostics only. RuntimeVerifier independently hashes and
    leases code/assets before use even when all metadata has been forged.
    """
    root = regular(root, directory=True)
    if os.name != "nt":
        result = {}
        for name, path in inventory(root).items():
            value = path.stat()
            result[name] = {
                "path": path,
                "identity": {
                    "volume": value.st_dev,
                    "file_id": value.st_ino,
                    "created": value.st_ctime_ns,
                    "changed": value.st_ctime_ns,
                    "modified": value.st_mtime_ns,
                    "bytes": value.st_size,
                    "attributes": value.st_mode,
                },
            }
        return result
    from ctypes import wintypes as w

    class FileId(ctypes.Structure):
        _fields_ = [("volume", ctypes.c_ulonglong), ("file_id", ctypes.c_ubyte * 16)]

    class Entry(ctypes.Structure):
        _fields_ = [
            ("next", w.DWORD),
            ("index", w.DWORD),
            ("created", ctypes.c_longlong),
            ("accessed", ctypes.c_longlong),
            ("modified", ctypes.c_longlong),
            ("changed", ctypes.c_longlong),
            ("bytes", ctypes.c_longlong),
            ("allocated", ctypes.c_longlong),
            ("attributes", w.DWORD),
            ("name_bytes", w.DWORD),
            ("ea", w.DWORD),
            ("short_length", ctypes.c_ubyte),
            ("short_name", w.WCHAR * 12),
            ("file_id", ctypes.c_longlong),
            ("name", w.WCHAR * 1),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.GetFileInformationByHandleEx.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.GetFileInformationByHandleEx.restype = w.BOOL
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [w.HANDLE], w.BOOL
    result, todo = {}, [(str(root), "")]
    while todo:
        directory, relative_directory = todo.pop()
        handle = kernel.CreateFileW(str(directory), 1, 7, None, 3, 0x02000000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            volume = FileId()
            if not kernel.GetFileInformationByHandleEx(
                handle, 18, ctypes.byref(volume), ctypes.sizeof(volume)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            buffer = ctypes.create_string_buffer(65536)
            first = True
            while True:
                if not kernel.GetFileInformationByHandleEx(handle, 11 if first else 10, buffer, len(buffer)):
                    error = ctypes.get_last_error()
                    if error == 18:
                        break
                    raise ctypes.WinError(error)
                first, offset = False, 0
                while True:
                    if offset + Entry.name.offset > len(buffer):
                        raise ValueError("Invalid directory identity response")
                    row = Entry.from_buffer(buffer, offset)
                    if row.name_bytes % 2 or offset + Entry.name.offset + row.name_bytes > len(buffer):
                        raise ValueError("Invalid directory identity name")
                    name = ctypes.wstring_at(
                        ctypes.addressof(buffer) + offset + Entry.name.offset, row.name_bytes // 2
                    )
                    if name not in {".", ".."}:
                        if not name or "/" in name or "\\" in name or ":" in name or row.attributes & 0x400:
                            raise ValueError("Linked/reparse or invalid deployment member")
                        path = os.path.join(directory, name)
                        relative = relative_directory + name
                        if row.attributes & 0x10:
                            todo.append((path, relative + "/"))
                        else:
                            if not row.file_id or row.bytes < 0:
                                raise ValueError("Unverifiable installed file identity")
                            result[relative] = {
                                "path": path,
                                "identity": {
                                    "volume": volume.volume,
                                    "file_id": row.file_id,
                                    "created": row.created,
                                    "changed": row.changed,
                                    "modified": row.modified,
                                    "bytes": row.bytes,
                                    "attributes": row.attributes & (0x400 | 0x200 | 0x800 | 0x4000),
                                },
                            }
                    if row.next == 0:
                        break
                    if row.next < Entry.name.offset or offset + row.next <= offset:
                        raise ValueError("Invalid directory identity chain")
                    offset += row.next
        finally:
            kernel.CloseHandle(handle)
    return result


def verify_inventory(root, expected, check=lambda: None, *, full=True, exclude=()):
    actual = {name: row for name, row in sealed_inventory(root).items() if name not in exclude}
    if not isinstance(expected, dict) or not 1 <= len(expected) <= 15000 or actual.keys() != expected.keys():
        raise ValueError("Immutable deployment inventory differs")
    for relative, value in expected.items():
        check()
        if not isinstance(value, dict) or not HEX.fullmatch(value.get("sha256", "")):
            raise ValueError("Invalid immutable member identity")
        row = actual[relative]
        if row["identity"]["bytes"] != value["bytes"]:
            raise ValueError("Immutable deployment bytes differ")
        if full and (os.stat(row["path"]).st_nlink != 1 or sha256(row["path"]) != value["sha256"]):
            raise ValueError("Immutable deployment bytes differ")


@contextmanager
def startup_guard(enabled=True, *, stdio=True):
    """Retain the original parent/wire during verification, before SDK fd diversion."""
    if os.name != "nt" or not enabled:
        yield lambda: None
        return
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [w.HANDLE], w.BOOL
    kernel.WaitForSingleObject.argtypes, kernel.WaitForSingleObject.restype = [w.HANDLE, w.DWORD], w.DWORD
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.GetProcessTimes.argtypes = [w.HANDLE, *([ctypes.POINTER(w.FILETIME)] * 4)]
    kernel.GetProcessTimes.restype = w.BOOL
    kernel.GetStdHandle.argtypes, kernel.GetStdHandle.restype = [w.DWORD], w.HANDLE
    kernel.GetFileType.argtypes, kernel.GetFileType.restype = [w.HANDLE], w.DWORD
    kernel.DuplicateHandle.argtypes = [
        w.HANDLE,
        w.HANDLE,
        w.HANDLE,
        ctypes.POINTER(w.HANDLE),
        w.DWORD,
        w.BOOL,
        w.DWORD,
    ]
    kernel.DuplicateHandle.restype = w.BOOL
    kernel.PeekNamedPipe.argtypes = [
        w.HANDLE,
        ctypes.c_void_p,
        w.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    kernel.PeekNamedPipe.restype = w.BOOL
    parent = kernel.OpenProcess(0x101000, False, os.getppid())
    if not parent:
        raise OSError("Startup parent is unavailable")
    pipe = w.HANDLE()
    try:

        def created(handle):
            values = [w.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in values)):
                raise ctypes.WinError(ctypes.get_last_error())
            return (values[0].dwHighDateTime << 32) | values[0].dwLowDateTime

        if created(parent) > created(kernel.GetCurrentProcess()):
            raise ValueError("Startup parent generation changed")
        source = kernel.GetStdHandle(-10 & 0xFFFFFFFF)
        if stdio and kernel.GetFileType(source) == 3:
            current = kernel.GetCurrentProcess()
            if not kernel.DuplicateHandle(current, source, current, ctypes.byref(pipe), 0, False, 2):
                raise ctypes.WinError(ctypes.get_last_error())

        def check():
            if kernel.WaitForSingleObject(parent, 0) != 258:
                raise SystemExit(70)
            if pipe and not kernel.PeekNamedPipe(pipe, None, 0, None, None, None):
                if ctypes.get_last_error() in {6, 109, 232, 233}:
                    raise SystemExit(70)
                raise ctypes.WinError(ctypes.get_last_error())

        check()
        yield check
    finally:
        if pipe:
            kernel.CloseHandle(pipe)
        kernel.CloseHandle(parent)


def selection(root):
    record = load_json(Path(root) / "launcher/current.json", 65536)
    if set(record) != {"schema_version", "generation"} or record["schema_version"] != SCHEMA:
        raise ValueError("Unsupported launcher selection")
    if not isinstance(record["generation"], str) or not HEX.fullmatch(record["generation"]):
        raise ValueError("Malformed launcher generation")
    return record


def verify(root, generation=None, *, check=lambda: None, full=True):
    root = regular(root, directory=True)
    generation = generation or selection(root)["generation"]
    if not isinstance(generation, str) or not HEX.fullmatch(generation):
        raise ValueError("Malformed launcher generation")
    snapshot = regular(root / "launcher/snapshots" / generation, directory=True)
    path = regular(snapshot / "manifest.json")
    if sha256(path) != generation:
        raise ValueError("Launch snapshot identity differs")
    record = pinned_json(path, generation)
    if (
        record.get("schema_version") != SCHEMA
        or record.get("app_id") != "autocad"
        or record.get("profile") != "offline"
    ):
        raise ValueError("Only a reviewed standalone offline deployment is selected")
    if record.get("dependencies") != PINS:
        raise ValueError("Reviewed SDK/framework pins differ")
    if record.get("discovery"):
        descriptor = record["discovery"]
        if (
            set(descriptor) != {"path", "sha256"}
            or descriptor["path"] != "app/autocad_mcp/discovery.json"
            or record["files"].get(descriptor["path"], {}).get("sha256") != descriptor["sha256"]
        ):
            raise ValueError("Discovery descriptor is outside the authenticated selection")
    if not HEX.fullmatch(record.get("library_id", "")) or not HEX.fullmatch(record.get("bootstrap_id", "")):
        raise ValueError("Invalid retained runtime identity")
    bootstrap_manifest = member(root, "python-manifest.json")
    if sha256(bootstrap_manifest) != record["bootstrap_id"]:
        raise ValueError("Bootstrap interpreter manifest differs")
    bootstrap_record = pinned_json(bootstrap_manifest, record["bootstrap_id"])
    verify_inventory(root / "Python", bootstrap_record["files"], check, full=full)
    if sha256(regular(root / "StartMcp.py")) != record["entry_sha256"]:
        raise ValueError("Stable entrypoint differs")
    verify_inventory(snapshot, record["files"], check, full=full, exclude={"manifest.json"})
    libraries = regular(root / "libraries" / record["library_id"], directory=True)
    library_manifest = regular(libraries / "manifest.json")
    if sha256(library_manifest) != record["library_id"]:
        raise ValueError("Dependency closure identity differs")
    library_record = pinned_json(library_manifest, record["library_id"])
    verify_inventory(libraries / "site-packages", library_record["files"], check, full=full)
    config = member(root, record["config"])
    if sha256(config) != record["config_sha256"]:
        raise ValueError("Selected configuration differs")
    if Path(sys.executable).resolve() != (root / "Python/python.exe").resolve():
        raise ValueError("Use this installation's actual app-owned interpreter")
    if any(Path(value).resolve() != (root / "Python").resolve() for value in (sys.prefix, sys.base_prefix)):
        raise ValueError("Interpreter prefix escaped this installation")
    check()
    inputs = {
        "roots": [
            (root / "Python", bootstrap_record["files"]),
            (snapshot, record["files"]),
            (libraries / "site-packages", library_record["files"]),
        ],
        "controls": [
            (path, generation),
            (bootstrap_manifest, record["bootstrap_id"]),
            (library_manifest, record["library_id"]),
            (root / "StartMcp.py", record["entry_sha256"]),
            (config, record["config_sha256"]),
        ],
        "app_files": [snapshot / name for name in record["files"]],
        "python": root / "Python",
    }
    verifier = prepare_verifier(inputs, check) if not full else None
    return {
        **record,
        "generation": generation,
        "home": str(root),
        "snapshot": str(snapshot),
        "site": str(libraries / "site-packages"),
        "config_path": str(config),
        "verifier": verifier,
        "verification_inputs": inputs,
        "verification_policy": "Full SHA-256 before selection/--check; runtime SHA-256 before imported code and package assets, retained read leases; metadata is diagnostic only",
    }


def run(argv=None, script=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    script = Path(script or __file__).absolute()
    worker = script.name == "worker.py"
    root = script.parents[3] if worker else script.parent
    check_only = not worker and argv == ["--check"]
    check_generation = not worker and len(argv) == 2 and argv[0] == "--check-generation"
    check_only = check_only or check_generation
    cli = not worker and bool(argv) and argv[0] == "--cli"
    if cli and (
        len(argv) < 2
        or argv[1]
        not in {
            "--help",
            "--version",
            "status",
            "inventory",
            "inspect",
            "text",
            "render",
            "index",
            "search",
            "electrical-build",
            "electrical-show",
            "electrical-export",
            "electrical-trace",
            "electrical-compare",
        }
    ):
        raise ValueError("Select a supported drawing CLI command after --cli")
    debug = os.environ.get("AUTOCAD_MCP_DIAGNOSTIC_STARTUP") == "1" and not check_only

    def trace(stage):
        if debug:
            print(f"AutoCAD startup {time.monotonic():.6f}: {stage}", file=sys.stderr, flush=True)

    if debug:
        import faulthandler

        faulthandler.dump_traceback_later(8, repeat=False)
    trace("entry")
    http_port = None
    if not worker and len(argv) == 2 and argv[0] == "--http":
        http_port = int(argv[1])
        if not 1 <= http_port <= 65535:
            raise ValueError("HTTP port must be 1..65535")
    if worker:
        if not 2 <= len(argv) <= 258 or argv[1] not in {"_extract", "_render", "_tables", "_highlight"}:
            raise ValueError("Invalid immutable worker invocation")
        generation = argv[0]
        if script.parent.name != generation:
            raise ValueError("Worker generation differs")
    else:
        if argv and not check_only and not cli and http_port is None:
            raise ValueError("Stable server entry accepts no runtime/profile overrides")
        generation = argv[1] if check_generation else None
    sys.dont_write_bytecode = True
    with startup_guard(not worker and not check_only and not cli, stdio=http_port is None) as check:
        observed = verify(root, generation, check=check, full=check_only)
        trace("inventory_and_app_bytes_checked")
        for name in ("PYTHONPATH", "PYTHONHOME", "NODE_OPTIONS", "NODE_PATH", "AUTOCAD_MCP_OWNED_TREE"):
            if name == "AUTOCAD_MCP_OWNED_TREE" and worker:
                continue
            os.environ.pop(name, None)
        os.environ.update(observed["environment"])
        os.environ.update({name: "1" for name in NUMERICAL})
        os.chdir(root)
        verifier = observed["verifier"] or prepare_verifier(observed["verification_inputs"], check)
        observed["verifier"] = verifier
        verifier.activate()
        sys.path.insert(0, observed["site"])
        # Do not enumerate executable .pth hooks that appeared after scanning.
        for candidate, _ in verifier.records.values():
            if os.path.dirname(candidate) == observed["site"] and candidate.endswith(".pth"):
                verifier.hold(candidate)
                site.addpackage(observed["site"], os.path.basename(candidate), site._init_pathinfo())
        trace("site_hooks_checked")
        sys.path.insert(0, str(Path(observed["snapshot"]) / "app"))
        expected = {**PINS, "autocad-mcp-server": observed["version"]}
        if any(importlib.metadata.version(name) != version for name, version in expected.items()):
            raise ValueError("Loaded dependency identities differ")
        if not worker and not check_only and not cli and http_port is None and observed.get("discovery"):
            from autocad_mcp.lazy_stdio import serve

            try:
                return serve(observed)
            finally:
                verifier.close()
                if debug:
                    faulthandler.cancel_dump_traceback_later()
        from autocad_mcp.config import Config

        Config.load(observed["config_path"])
        trace("config_checked")
        if check_only:
            verifier.close()
            print(
                json.dumps(
                    {
                        "passed": True,
                        "generation": observed["generation"],
                        "version": observed["version"],
                        "profile": observed["profile"],
                        "mcp_started": False,
                        "native_started": False,
                    }
                )
            )
            return 0
        check()
    from autocad_mcp import __version__
    from autocad_mcp.__main__ import main
    from autocad_mcp.deployment_status import bind_deployment_status
    from autocad_mcp.worker_launch import bind_deployment

    if __version__ != observed["version"]:
        raise ValueError("App resolved outside its selected generation")
    bind_deployment(Path(observed["snapshot"]), observed["generation"], stable=True)
    bind_deployment_status(observed)
    if cli:
        os.environ["AUTOCAD_MCP_MANAGEMENT_REGISTRY"] = observed["registry"]
        sys.argv = [str(script), "--config", observed["config_path"], *argv[1:]]
    elif worker:
        sys.argv = [str(script), *argv[1:]]
    else:
        sys.argv = [
            str(script),
            "--config",
            observed["config_path"],
            "serve",
            "--management-registry",
            observed["registry"],
        ]
        if http_port is not None:
            sys.argv.extend(["--transport", "streamable-http", "--port", str(http_port)])
    try:
        trace("app_dispatch")
        main()
        return 0
    finally:
        if observed["verifier"] is not None:
            observed["verifier"].close()
        if debug:
            faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (OSError, ValueError, KeyError, TypeError, importlib.metadata.PackageNotFoundError) as error:
        print(
            f"AutoCAD stable launcher refused startup: {type(error).__name__}: {str(error)[:400]}",
            file=sys.stderr,
        )
        raise SystemExit(1)
