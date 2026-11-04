"""Static startup and one-way activation through the real pinned SDK dispatcher."""

import io
import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest

from autocad_mcp import lazy_stdio as lazy
from autocad_mcp.config import Config
from autocad_mcp.server import create_server
from autocad_mcp.service import DrawingService


def descriptor():
    return json.loads(Path(lazy.__file__).with_name("discovery.json").read_bytes())


def initialized(*, modern=False):
    d = lazy.Discovery(descriptor())
    if modern:
        meta = {
            lazy.PROTOCOL: "2026-07-28",
            lazy.CLIENT: {"name": "owned", "version": "1"},
            lazy.CAPABILITIES: {},
        }
        assert d.static(dict(jsonrpc="2.0", id="catalog", method="tools/list", params={"_meta": meta}))
        return d, {"_meta": meta}
    assert d.static(
        dict(
            jsonrpc="2.0",
            id="init",
            method="initialize",
            params=dict(
                protocolVersion="2025-03-26", clientInfo=dict(name="owned", version="1"), capabilities={}
            ),
        )
    )
    assert d.static(dict(jsonrpc="2.0", method="notifications/initialized")) == {}
    return d, {}


@pytest.mark.parametrize("version", ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"])
def test_profile_catalog_is_exact_and_live_methods_activate(version):
    data = descriptor()
    d = lazy.Discovery(data)
    if version in data["handshake_versions"]:
        assert (
            d.static(
                dict(
                    jsonrpc="2.0",
                    id=1,
                    method="initialize",
                    params=dict(
                        protocolVersion=version, capabilities={}, clientInfo=dict(name="owned", version="1")
                    ),
                )
            )["result"]["protocolVersion"]
            == version
        )
        d.static(dict(jsonrpc="2.0", method="notifications/initialized"))
        params = {}
    else:
        params = {
            "_meta": {
                lazy.PROTOCOL: version,
                lazy.CLIENT: {"name": "owned", "version": "1"},
                lazy.CAPABILITIES: {},
            }
        }
    for method in ["tools/list", "resources/list", "resources/templates/list", "prompts/list"]:
        response = d.static(dict(jsonrpc="2.0", id="線🌍", method=method, params=params))
        expected = data["responses"][data["profiles"][version][method]]
        assert response == dict(jsonrpc="2.0", id="線🌍", **expected)
    assert (
        len(d.static(dict(jsonrpc="2.0", id=2, method="tools/list", params=params))["result"]["tools"]) == 38
    )
    for method, arguments in [
        ("tools/call", {"name": "cad_status", "arguments": {}}),
        ("resources/read", {"uri": "artifact://owned"}),
        ("unknown", {}),
    ]:
        assert d.static(dict(jsonrpc="2.0", id=7, method=method, params={**params, **arguments})) is None
    assert (
        d.static(dict(jsonrpc="2.0", id=8, method="tools/list", params={**params, "cursor": "nonempty"}))
        is None
    )


def test_invalid_initialization_and_protocol_switch_remain_sdk_validation():
    d = lazy.Discovery(descriptor())
    bad = dict(
        protocolVersion="2025-03-26",
        clientInfo=dict(name="owned", version="1"),
        capabilities={"roots": "invalid"},
    )
    assert d.static(dict(jsonrpc="2.0", id=1, method="initialize", params=bad)) is None
    assert d.era is None
    d, _ = initialized()
    assert d.static(dict(jsonrpc="2.0", id=4, method="initialize", params={})) is None
    assert (
        d.static(
            dict(jsonrpc="2.0", id=4, method="tools/list", params={"_meta": {lazy.PROTOCOL: "2026-07-28"}})
        )
        is None
    )


class Reader:
    def __init__(self, initial=b""):
        self.initial = initial
        self.eof = threading.Event()

    def readline(self, limit):
        if self.initial:
            raw, self.initial = self.initial, b""
            return raw
        assert self.eof.wait(8), "Fixture did not observe the expected response before EOF"
        return b""


class Writer(io.BytesIO):
    def __init__(self, reader, request_id):
        super().__init__()
        self.reader, self.request_id = reader, request_id

    def write(self, raw):
        count = super().write(raw)
        if json.loads(raw).get("id") == self.request_id:
            self.reader.eof.set()
        return count


def fixture(tmp_path, *, modern=False, cancelled=False, notify=True):
    d, params = initialized(modern=modern)
    if not modern:
        d.initialized = notify
    request_id = "request-線🌍"
    first = dict(
        jsonrpc="2.0",
        id=request_id,
        method="tools/call",
        params={**params, "name": "cad_list_files", "arguments": {"root_id": "owned"}},
    )
    cancellation = (
        (
            json.dumps(
                dict(jsonrpc="2.0", method="notifications/cancelled", params=dict(requestId=request_id))
            )
            + "\n"
        ).encode()
        if cancelled
        else b""
    )
    reader = Reader(cancellation)
    writer = Writer(reader, request_id)
    wire = lazy.Wire(reader, writer)
    if cancelled:
        end = time.monotonic() + 2
        while not wire.was_cancelled(request_id):
            assert time.monotonic() < end
            time.sleep(0.001)
    drawings = tmp_path / "drawings"
    drawings.mkdir()
    config = Config({"owned": drawings}, tmp_path / "state")
    service = DrawingService(config)
    effects = []
    payload = {
        "items": [{"name": "線🌍", "blob": "abc123" * 20000}],
        "source": {"sha256": "f" * 64},
        "_meta": {"fixture": "preserve"},
    }
    service.inventory = lambda *args: effects.append(args) or payload
    server = create_server(service)
    handoff = SimpleNamespace(
        wire=wire,
        discovery=d,
        first=(json.dumps(first) + "\n").encode(),
        deadline=time.monotonic() + 10,
        observed={},
        request_id=request_id,
        first_dispatched=False,
        first_answered=False,
    )
    return server, handoff, effects, payload, reader, writer


@pytest.mark.parametrize("modern", [False, True])
def test_one_activation_preserves_full_unicode_result_ids_and_clean_eof(tmp_path, modern):
    server, handoff, effects, payload, reader, writer = fixture(tmp_path, modern=modern)
    try:
        anyio.run(lazy.run_backend, server, handoff)
        replies = [json.loads(line) for line in writer.getvalue().splitlines()]
        assert len(effects) == 1 and len(replies) == 1
        assert replies[0]["id"] == handoff.request_id
        assert replies[0]["result"]["structuredContent"] == payload
        assert handoff.first is None and handoff.first_dispatched and handoff.first_answered
    finally:
        reader.eof.set()
        handoff.wire.thread.join(2)
        assert not handoff.wire.thread.is_alive()


def test_cancel_observed_during_activation_never_dispatches_original_operation(tmp_path):
    server, handoff, effects, _, reader, writer = fixture(tmp_path, cancelled=True)
    try:
        anyio.run(lazy.run_backend, server, handoff)
        replies = [json.loads(line) for line in writer.getvalue().splitlines()]
        assert not effects and len(replies) == 1
        assert replies[0]["id"] == handoff.request_id and replies[0]["error"]["code"] == -32800
        assert not handoff.first_dispatched and handoff.first_answered
    finally:
        reader.eof.set()
        handoff.wire.thread.join(2)


def test_missing_host_initialized_notification_is_not_fabricated(tmp_path):
    server, handoff, effects, _, reader, writer = fixture(tmp_path, notify=False)
    from mcp import types

    notifications = []

    async def initialized_notification(ctx, params):
        notifications.append(True)

    server._lowlevel_server.add_notification_handler(
        "notifications/initialized", types.NotificationParams, initialized_notification
    )
    try:
        anyio.run(lazy.run_backend, server, handoff)
        replies = [json.loads(line) for line in writer.getvalue().splitlines()]
        assert not notifications and len(replies) == 1
        # This SDK commits the initialized connection on the initialize reply;
        # the absent notification must still remain absent, without invention.
        assert len(effects) == 1
    finally:
        reader.eof.set()
        handoff.wire.thread.join(2)


def test_backend_handshake_mismatch_fences_first_operation(tmp_path):
    server, handoff, effects, _, reader, writer = fixture(tmp_path)
    handoff.discovery.captured("initialize")["result"]["serverInfo"]["version"] = "different-selection"
    try:
        with pytest.raises(BaseExceptionGroup, match="unhandled errors"):
            anyio.run(lazy.run_backend, server, handoff)
        assert not effects and not handoff.first_dispatched
        assert not writer.getvalue()
    finally:
        reader.eof.set()
        handoff.wire.thread.join(2)


def test_discovery_eof_releases_only_frontend_and_never_activates(tmp_path, monkeypatch):
    from autocad_mcp import lifetime

    closed = []

    @contextmanager
    def admission(config, **kwargs):
        assert config.max_frontdoor_instances == 20
        try:
            yield threading.Event()
        finally:
            closed.append(True)

    @contextmanager
    def wire():
        yield SimpleNamespace(receive=lambda: None)

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {"roots": {"missing": str(tmp_path / "moved-source")}, "state_dir": str(tmp_path / "state")}
        )
    )
    monkeypatch.setattr(lifetime, "server_lifetime", admission)
    monkeypatch.setattr(lazy, "original_wire", wire)
    monkeypatch.setattr(
        Config, "load", lambda *_: pytest.fail("EOF discovery must not load live backend configuration")
    )
    observed = dict(
        snapshot=str(tmp_path / "immutable-generation"),
        config_path=str(config),
        discovery={"path": "app/autocad_mcp/discovery.json"},
        verifier=SimpleNamespace(data=lambda _: json.dumps(descriptor()).encode()),
        dependencies=descriptor()["dependencies"],
    )
    assert lazy.serve(observed) == 0 and closed == [True]
    assert lazy.status()["backend_activations"] == 0


def test_frontend_refuses_source_state_overlap_before_admission(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"roots": {"source": str(tmp_path)}, "state_dir": str(tmp_path / "state")}))
    with pytest.raises(ValueError, match="overlap"):
        lazy.frontend_config({"config_path": str(path)})
    assert not (tmp_path / "state").exists()


def test_slow_output_does_not_block_cancellation_observation():
    reader = Reader(
        (
            json.dumps(dict(jsonrpc="2.0", method="notifications/cancelled", params=dict(requestId=7))) + "\n"
        ).encode()
    )
    entered, release = threading.Event(), threading.Event()

    class BlockedWriter(io.BytesIO):
        def write(self, raw):
            entered.set()
            assert release.wait(3)
            return super().write(raw)

    wire = lazy.Wire(reader, BlockedWriter())
    sender = threading.Thread(target=wire.send, args=({"jsonrpc": "2.0", "id": 1, "result": {}},))
    sender.start()
    try:
        assert entered.wait(1)
        end = time.monotonic() + 1
        while not wire.was_cancelled(7):
            assert time.monotonic() < end
            time.sleep(0.001)
    finally:
        release.set()
        reader.eof.set()
        sender.join(2)
        wire.thread.join(2)
    assert not sender.is_alive() and not wire.thread.is_alive()


def test_descriptor_reference_cannot_escape_its_authenticated_snapshot(tmp_path, monkeypatch):
    import hashlib

    from scripts import stable_entry
    from tests.test_stable_policy import fixture_home

    home, generation = fixture_home(tmp_path, monkeypatch)
    old = home / "launcher/snapshots" / generation
    manifest = json.loads((old / "manifest.json").read_bytes())
    manifest["discovery"] = dict(path="../unreviewed.json", sha256="f" * 64)
    raw = stable_entry.canonical_json(manifest)
    selected = hashlib.sha256(raw).hexdigest()
    target = home / "launcher/snapshots" / selected
    target.mkdir()
    (target / "manifest.json").write_bytes(raw)
    with pytest.raises(ValueError, match="outside the authenticated"):
        stable_entry.verify(home, selected)
