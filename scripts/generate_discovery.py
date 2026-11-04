"""Generate public startup descriptors from the exact reviewed SDK/app backend."""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


async def capture(server, version, *, modern=False):
    import anyio
    from mcp import types
    from mcp.shared.memory import create_client_server_memory_streams
    from mcp.shared.message import SessionMessage

    answers = {}
    async with create_client_server_memory_streams() as (client, backend), anyio.create_task_group() as tasks:
        tasks.start_soon(
            server._lowlevel_server.run, *backend, server._lowlevel_server.create_initialization_options()
        )

        async def request(number, method, params):
            value = {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
            await client[1].send(SessionMessage(types.jsonrpc_message_adapter.validate_python(value)))
            with anyio.fail_after(10):
                while True:
                    message = await client[0].receive()
                    response = json.loads(message.message.model_dump_json(by_alias=True, exclude_unset=True))
                    if response.get("id") == number:
                        return {key: value for key, value in response.items() if key in {"result", "error"}}

        if not modern:
            answers["initialize"] = await request(
                1,
                "initialize",
                {
                    "protocolVersion": version,
                    "clientInfo": {"name": "descriptor-build", "version": "1"},
                    "capabilities": {},
                },
            )
            await client[1].send(
                SessionMessage(
                    types.jsonrpc_message_adapter.validate_python(
                        {"jsonrpc": "2.0", "method": "notifications/initialized"}
                    )
                )
            )
        meta = (
            {
                "_meta": {
                    types.PROTOCOL_VERSION_META_KEY: version,
                    types.CLIENT_INFO_META_KEY: {"name": "descriptor-build", "version": "1"},
                    types.CLIENT_CAPABILITIES_META_KEY: {},
                }
            }
            if modern
            else {}
        )
        for number, method in enumerate(
            [
                "server/discover",
                "tools/list",
                "resources/list",
                "resources/templates/list",
                "prompts/list",
                "ping",
            ],
            2,
        ):
            answers[method] = await request(number, method, meta)
        tasks.cancel_scope.cancel()
    return answers


async def build():
    from importlib.metadata import version

    from mcp.types import ClientCapabilities, Implementation, InitializeRequestParams
    from mcp_types.version import (
        HANDSHAKE_PROTOCOL_VERSIONS,
        LATEST_HANDSHAKE_VERSION,
        MODERN_PROTOCOL_VERSIONS,
    )

    from autocad_mcp import __version__
    from autocad_mcp.config import Config
    from autocad_mcp.server import create_server
    from autocad_mcp.service import DrawingService

    expected = {"mcp": "2.3.0", "mcp-types": "2.3.0", "universal-codex-tools": "26.1103.191358"}
    if any(version(name) != value for name, value in expected.items()):
        raise RuntimeError("Generate descriptors with the exact reviewed dependency closure")
    (ROOT / ".local").mkdir(exist_ok=True)
    if not (ROOT / ".local").resolve(strict=True).is_relative_to(ROOT):
        raise ValueError("Catalog fixture directory escaped this checkout")
    with tempfile.TemporaryDirectory(prefix="catalog-", dir=ROOT / ".local") as temporary:
        root = Path(temporary)
        assert root.resolve(strict=True).is_relative_to((ROOT / ".local").resolve(strict=True))
        (root / "drawings").mkdir()
        config = Config({"synthetic": root / "drawings"}, root / "state")
        profiles = {}
        for protocol in (*HANDSHAKE_PROTOCOL_VERSIONS, *MODERN_PROTOCOL_VERSIONS):
            # Fresh connection objects: artifact lists start empty by contract.
            server = create_server(DrawingService(config))
            profiles[protocol] = await capture(server, protocol, modern=protocol in MODERN_PROTOCOL_VERSIONS)
            assert "result" in profiles[protocol]["tools/list"], (protocol, profiles[protocol])
            assert len(profiles[protocol]["tools/list"]["result"]["tools"]) == 38
            assert not any("artifact://" in json.dumps(v) for v in profiles[protocol].values())
    responses = {}
    references = {}
    for protocol, methods in profiles.items():
        references[protocol] = {}
        for method, response in methods.items():
            identity = hashlib.sha256(
                json.dumps(response, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            responses[identity] = response
            references[protocol][method] = identity
    return dict(
        schema_version=1,
        app_version=__version__,
        dependencies=expected,
        handshake_versions=list(HANDSHAKE_PROTOCOL_VERSIONS),
        latest_handshake=LATEST_HANDSHAKE_VERSION,
        modern_versions=list(MODERN_PROTOCOL_VERSIONS),
        profiles=references,
        responses=responses,
        schemas={
            name: model.model_json_schema(by_alias=True)
            for name, model in {
                "initialize": InitializeRequestParams,
                "client": Implementation,
                "capabilities": ClientCapabilities,
            }.items()
        },
    )


def main():
    import anyio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = ROOT / "src/autocad_mcp/discovery.json"
    raw = (json.dumps(anyio.run(build), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if args.check:
        if not path.exists() or path.read_bytes() != raw:
            raise SystemExit("The committed discovery descriptor differs from the reviewed backend")
    else:
        path.write_bytes(raw)
    print(json.dumps({"descriptor": str(path), "bytes": len(raw), "checked": args.check}))


if __name__ == "__main__":
    main()
