"""Immutable discovery, followed by one retained in-process SDK backend.

The inexpensive frontend and activated backend share one OS lifetime/admission
lease. No backend process, native context or resource owner exists at discovery.
Only explicitly captured static methods are answered before activation.
"""

import json
import os
import queue
import re
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

PROTOCOL = "io.modelcontextprotocol/protocolVersion"
CLIENT = "io.modelcontextprotocol/clientInfo"
CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
STATIC_METHODS = {
    "initialize",
    "notifications/initialized",
    "server/discover",
    "tools/list",
    "resources/list",
    "resources/templates/list",
    "prompts/list",
    "ping",
}
MAX_FRAME = 2 * 1024 * 1024
MAX_RESPONSE = 16 * 1024 * 1024
QUEUE_FRAMES = 4
ACTIVATION_SECONDS = 20
_status = {"phase": "not_used", "backend_activations": 0}
_probe_token = uuid.uuid4().hex
_probe_phases = {}


def status():
    return {
        **_status,
        "backend_placement": "same admitted OS process",
        "idle_restart": False,
        "instance_admission": "held until OS exit",
        "metadata_commit_limit_bytes": 128 * 1024 * 1024,
        "scope": "This connection only; discovery is not a live health observation",
    }


def valid_id(value):
    return type(value) in (int, str)


def client_info(value):
    return isinstance(value, dict) and all(isinstance(value.get(k), str) for k in ("name", "version"))


def conforms(value, schema, root=None):
    """Conservative subset of generated JSON Schema; unknown rules activate SDK.

    This only decides whether a static answer is safe. Full validation, including
    coercions and unsupported schema features, stays with the reviewed backend.
    """
    root = schema if root is None else root
    if "$ref" in schema:
        reference = schema["$ref"]
        return reference.startswith("#/$defs/") and conforms(value, root["$defs"][reference[8:]], root)
    annotations = {"title", "description", "default", "deprecated", "examples", "$defs"}
    supported = {
        "type",
        "anyOf",
        "enum",
        "const",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
    }
    if set(schema) - supported - annotations:
        return False
    if "anyOf" in schema and not any(conforms(value, choice, root) for choice in schema["anyOf"]):
        return False
    kind = schema.get("type")
    types = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: type(v) is int,
        "number": lambda v: type(v) in (int, float),
        "boolean": lambda v: type(v) is bool,
        "null": lambda v: v is None,
    }
    if kind is not None and (kind not in types or not types[kind](value)):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, dict):
        if not all(key in value for key in schema.get("required", [])):
            return False
        properties = schema.get("properties", {})
        for key, item in value.items():
            rule = properties.get(key, schema.get("additionalProperties", True))
            if rule is False or (isinstance(rule, dict) and not conforms(item, rule, root)):
                return False
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            return False
        if isinstance(schema.get("items"), dict) and not all(
            conforms(item, schema["items"], root) for item in value
        ):
            return False
    if isinstance(value, str) and not schema.get("minLength", 0) <= len(value) <= schema.get(
        "maxLength", len(value)
    ):
        return False
    if type(value) in (int, float) and not schema.get("minimum", value) <= value <= schema.get(
        "maximum", value
    ):
        return False
    return True


class Discovery:
    def __init__(self, descriptor):
        self.descriptor = descriptor
        self.era = self.version = self.initialization = self.meta = None
        self.initialized = False
        self.methods = {}

    def captured(self, method):
        reference = self.descriptor["profiles"][self.version].get(method)
        return self.descriptor["responses"][reference] if reference else None

    def static(self, frame):
        """Return a captured response or None to activate the normal SDK.

        Validation outside this small reviewed subset remains backend behavior.
        No live status, guidance read, artifact read or domain call is cached.
        """
        if not isinstance(frame, dict) or frame.get("jsonrpc") != "2.0":
            return None
        method = frame.get("method")
        params = frame.get("params", {})
        if not isinstance(method, str) or not isinstance(params, dict):
            return None
        key = method if method in STATIC_METHODS else "other"
        self.methods[key] = self.methods.get(key, 0) + 1
        if method == "notifications/initialized" and "id" not in frame and self.era == "handshake":
            self.initialized = True
            return {}
        if method == "notifications/cancelled" and "id" not in frame:
            return {}  # Discovery has no pending operation or native intent.
        if not valid_id(frame.get("id")):
            return None
        if method == "initialize" and self.era is None:
            if not conforms(params, self.descriptor["schemas"]["initialize"]):
                return None
            if (
                not client_info(params.get("clientInfo"))
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(params.get("protocolVersion"), str)
            ):
                return None
            if set(params) - {"clientInfo", "capabilities", "protocolVersion", "_meta"}:
                return None
            self.era = "handshake"
            requested = params["protocolVersion"]
            self.version = (
                requested
                if requested in self.descriptor["handshake_versions"]
                else self.descriptor["latest_handshake"]
            )
            self.initialization = params
            return self._response(frame, self.captured("initialize"))
        meta = params.get("_meta", {})
        if method == "initialize":
            return None
        if not isinstance(meta, dict):
            return None
        if self.era == "handshake":
            if not self.initialized or PROTOCOL in meta:
                return None
        else:
            if (
                meta.get(PROTOCOL) not in self.descriptor["modern_versions"]
                or not client_info(meta.get(CLIENT))
                or not isinstance(meta.get(CAPABILITIES), dict)
            ):
                return None
            if not conforms(meta[CLIENT], self.descriptor["schemas"]["client"]) or not conforms(
                meta[CAPABILITIES], self.descriptor["schemas"]["capabilities"]
            ):
                return None
            if self.version and self.version != meta[PROTOCOL]:
                return None
            self.era, self.version, self.meta = "modern", meta[PROTOCOL], meta
        if set(params) - {"_meta", "cursor"} or params.get("cursor") is not None:
            return None
        captured = self.captured(method)
        return self._response(frame, captured) if captured is not None and "result" in captured else None

    @staticmethod
    def _response(frame, captured):
        return {"jsonrpc": "2.0", "id": frame["id"], **captured}

    def handshake(self, request_id):
        if self.era == "handshake":
            return dict(jsonrpc="2.0", id=request_id, method="initialize", params=self.initialization)
        if self.era == "modern":
            return dict(jsonrpc="2.0", id=request_id, method="server/discover", params={"_meta": self.meta})
        return None

    def expected_handshake(self):
        return self.captured("initialize" if self.era == "handshake" else "server/discover")


class Wire:
    """One retained reader; bounded frames wait while the backend initializes."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.queue = queue.Queue(QUEUE_FRAMES)
        self.cancelled = set()
        self.guard = threading.RLock()
        self.write_guard = threading.RLock()
        self.closed = False
        self.observe_cancellation = True
        self.thread = threading.Thread(target=self._read, name="autocad-lazy-wire", daemon=True)
        self.thread.start()

    def _read(self):
        try:
            while True:
                raw = self.reader.readline(MAX_FRAME + 1)
                if not raw:
                    self.queue.put(None)
                    return
                if len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
                    raise ValueError("MCP input exceeds the complete-frame budget or ends mid-frame")
                try:
                    value = json.loads(raw)
                    if (
                        self.observe_cancellation
                        and isinstance(value, dict)
                        and value.get("method") == "notifications/cancelled"
                    ):
                        request = value.get("params", {}).get("requestId")
                        if valid_id(request):
                            with self.guard:
                                if len(self.cancelled) >= 256:
                                    raise ValueError("Cancellation observation budget exceeded")
                                self.cancelled.add((type(request), request))
                except (json.JSONDecodeError, AttributeError):
                    pass  # The SDK owns invalid JSON/application semantics after activation.
                self.queue.put(raw)
                raw = value = None
        except BaseException as error:
            self.queue.put(error)

    def receive(self):
        value = self.queue.get()
        if isinstance(value, BaseException):
            raise value
        return value

    def was_cancelled(self, request_id):
        with self.guard:
            return valid_id(request_id) and (type(request_id), request_id) in self.cancelled

    def finish_activation(self):
        with self.guard:
            self.observe_cancellation = False
            self.cancelled.clear()

    def send(self, value):
        raw = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) > MAX_RESPONSE:
            raise ValueError("MCP response exceeds the complete-frame budget; no truncation or replay")
        with self.write_guard:
            self.writer.write(raw)
            self.writer.flush()

    def error(self, request_id, code, message):
        if valid_id(request_id):
            self.send(dict(jsonrpc="2.0", id=request_id, error=dict(code=code, message=message)))


@contextmanager
def original_wire():
    """Retain the real wire before fd diversion; stray handler output stays off it."""
    incoming, outgoing = os.dup(0), os.dup(1)
    for descriptor in (incoming, outgoing):
        os.set_inheritable(descriptor, False)
    try:
        with (
            os.fdopen(incoming, "rb", buffering=0) as reader,
            os.fdopen(outgoing, "wb", buffering=0) as writer,
        ):
            saved_input, saved_output = os.dup(0), os.dup(1)
            try:
                with open(os.devnull, "rb") as null:
                    os.dup2(null.fileno(), 0)
                os.dup2(2, 1)
                yield Wire(reader, writer)
            finally:
                if os.name == "nt" and not reader.closed:
                    import ctypes
                    import msvcrt
                    from ctypes import wintypes as w

                    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                    kernel.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
                    kernel.CancelIoEx.restype = w.BOOL
                    if (
                        not kernel.CancelIoEx(msvcrt.get_osfhandle(reader.fileno()), None)
                        and ctypes.get_last_error() != 1168
                    ):
                        raise ctypes.WinError(ctypes.get_last_error())
                os.dup2(saved_input, 0)
                os.dup2(saved_output, 1)
                os.close(saved_input)
                os.close(saved_output)
    except BaseException:
        # fdopen owns descriptors once entered. No PID/name cleanup is performed.
        raise


def frontend_config(observed):
    raw = json.loads(Path(observed["config_path"]).read_bytes())
    if raw.get("execution_profile", "offline") != "offline":
        raise ValueError("Lazy discovery is only available for the selected offline profile")
    maximum = raw.get("max_frontdoor_instances", 20)
    if type(maximum) is not int or not 1 <= maximum <= 20:
        raise ValueError("Invalid frontdoor admission bound")
    # Root availability is live backend health, not a static catalog prerequisite.
    path = Path(raw.get("state_dir", Path(observed["config_path"]).parent / "state")).absolute()
    for value in raw.get("roots", {}).values():
        source = Path(value).resolve(strict=False)
        state = path.resolve(strict=False)
        if source == state or source in state.parents or state in source.parents:
            raise ValueError("State and drawing roots must not overlap")
    return SimpleNamespace(
        state=path, execution_profile="offline", max_frontdoor_instances=maximum, max_server_instances=2
    )


def probe(observed, discovery, phase):
    """Optional operator-owned witness; never enabled by MCP request arguments."""
    nonce = os.environ.get("AUTOCAD_MCP_LAZY_PROBE", "")
    if not re.fullmatch("[a-f0-9]{32}", nonce):
        return
    import ctypes
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.GetProcessTimes.argtypes = [w.HANDLE, *([ctypes.POINTER(w.FILETIME)] * 4)]
    kernel.GetProcessTimes.restype = w.BOOL
    values = [w.FILETIME() for _ in range(4)]
    if not kernel.GetProcessTimes(kernel.GetCurrentProcess(), *(ctypes.byref(value) for value in values)):
        raise ctypes.WinError(ctypes.get_last_error())
    identity = dict(
        pid=os.getpid(),
        created=str((values[0].dwHighDateTime << 32) | values[0].dwLowDateTime),
        executable=os.path.normcase(sys.executable),
    )
    path = (
        frontend_config(observed).state / "scratch" / ("lazy-probe-" + nonce + "-" + _probe_token + ".json")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    import win32api
    import win32process

    memory = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
    data = {
        **status(),
        "phase": phase,
        "identity": identity,
        "generation": observed["generation"],
        "methods": dict(discovery.methods),
        "heavy_backend_imported": "autocad_mcp.server" in sys.modules,
        "sdk_imported": "mcp" in sys.modules,
        "private_commit_bytes": memory["PagefileUsage"],
        "peak_private_commit_bytes": memory["PeakPagefileUsage"],
    }
    _probe_phases[phase] = data
    temporary = path.with_suffix(".pending")
    temporary.write_bytes((json.dumps({**data, "phases": _probe_phases}, indent=2) + "\n").encode())
    os.replace(temporary, path)


def serve(observed):
    global _status
    from . import __version__
    from .lifetime import server_lifetime

    descriptor_path = Path(observed["snapshot"]) / observed["discovery"]["path"]
    descriptor = json.loads(observed["verifier"].data(descriptor_path))
    if descriptor["app_version"] != __version__ or descriptor["dependencies"] != observed["dependencies"]:
        raise ValueError("Discovery descriptor differs from the authenticated runtime selection")
    discovery = Discovery(descriptor)
    _status = dict(phase="discovery", backend_activations=0)
    with server_lifetime(frontend_config(observed), stdio=True) as closing, original_wire() as wire:
        probe(observed, discovery, "discovery")
        try:
            while True:
                raw = wire.receive()
                if raw is None:
                    return 0
                try:
                    frame = json.loads(raw)
                except (ValueError, UnicodeError):
                    frame = None
                answer = discovery.static(frame)
                if answer is not None:
                    if answer:
                        wire.send(answer)
                    probe(observed, discovery, "discovery")
                    raw = frame = answer = None
                    continue
                _status = dict(phase="activating", backend_activations=1)
                probe(observed, discovery, "activating")
                deadline = time.monotonic() + ACTIVATION_SECONDS
                handoff = None
                request_id = frame.get("id") if isinstance(frame, dict) else None
                try:
                    from .__main__ import _serve
                    from .config import Config
                    from .deployment_status import bind_deployment_status
                    from .worker_launch import bind_deployment

                    bind_deployment(Path(observed["snapshot"]), observed["generation"], stable=True)
                    bind_deployment_status(observed)
                    config = Config.load(observed["config_path"])
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Backend activation deadline expired before dispatch")
                    handoff = SimpleNamespace(
                        wire=wire,
                        discovery=discovery,
                        first=raw,
                        deadline=deadline,
                        observed=observed,
                        request_id=request_id,
                        first_dispatched=False,
                        first_answered=False,
                    )
                    raw = frame = None
                    args = SimpleNamespace(
                        port=8796, workflow=False, management_registry=observed["registry"], transport="stdio"
                    )
                    _serve(config, args, closing=closing, stdio_handoff=handoff)
                    return 0
                except BaseException as error:
                    _status["phase"] = "failed"
                    if handoff is None or not (handoff.first_dispatched or handoff.first_answered):
                        message = (
                            "Configured drawing source is unavailable; inspect configured roots."
                            if isinstance(error, FileNotFoundError)
                            else "Backend activation/transport failed; inspect private diagnostics."
                        )
                        wire.error(request_id, -32603, message + " No operation is automatically retried.")
                    raise
        finally:
            probe(observed, discovery, "closed")
            closing.set()


async def run_backend(server, handoff):
    """Use the pinned SDK dispatcher/context streams, without another wire reader."""
    import anyio
    from mcp import types
    from mcp.shared._context_streams import create_context_streams
    from mcp.shared.message import SessionMessage

    global _status
    wire, discovery = handoff.wire, handoff.discovery
    private_id = "autocad-private-" + uuid.uuid4().hex
    handshake = discovery.handshake(private_id)
    ready = anyio.Event()
    if handshake is None:
        ready.set()
    incoming, read_stream = create_context_streams(0)
    write_stream, outgoing = create_context_streams(0)

    async def send_frame(raw, *, first=False):
        try:
            message = SessionMessage(types.jsonrpc_message_adapter.validate_json(raw, by_name=False))
        except ValueError as error:
            await incoming.send(error)
            return
        if first:
            handoff.first_dispatched = True
        await incoming.send(message)

    async def receive():
        nonlocal handshake
        async with incoming:
            if handshake is not None:
                await send_frame(json.dumps(handshake))
                with anyio.fail_after(max(0.001, handoff.deadline - time.monotonic())):
                    await ready.wait()
                if discovery.era == "handshake" and discovery.initialized:
                    await send_frame('{"jsonrpc":"2.0","method":"notifications/initialized"}')
                handshake = None
                discovery.initialization = discovery.meta = None
            _status["phase"] = "active"
            probe(handoff.observed, discovery, "active")
            raw = handoff.first
            handoff.first = None
            if wire.was_cancelled(handoff.request_id):
                wire.error(handoff.request_id, -32800, "Cancelled before backend dispatch")
                handoff.first_answered = True
                raw = None
            elif raw is not None:
                await send_frame(raw, first=True)
                raw = None
            wire.finish_activation()
            while True:
                raw = await anyio.to_thread.run_sync(wire.receive, abandon_on_cancel=True)
                if raw is None:
                    return
                try:
                    await send_frame(raw)
                except ValueError as error:
                    await incoming.send(error)
                raw = None

    async def transmit():
        async with outgoing:
            async for message in outgoing:
                value = json.loads(message.message.model_dump_json(by_alias=True, exclude_unset=True))
                if not ready.is_set() and value.get("id") == private_id:
                    actual = {k: v for k, v in value.items() if k in {"result", "error"}}
                    if actual != discovery.expected_handshake():
                        raise RuntimeError("Activated backend differs from its pinned discovery descriptor")
                    ready.set()
                else:
                    wire.send(value)
                    if value.get("id") == handoff.request_id:
                        handoff.first_answered = True
                value = message = None

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(receive)
        tasks.start_soon(transmit)
        try:
            await server._lowlevel_server.run(
                read_stream, write_stream, server._lowlevel_server.create_initialization_options()
            )
        finally:
            await write_stream.aclose()
