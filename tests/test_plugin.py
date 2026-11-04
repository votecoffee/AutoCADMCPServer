import json
import os
import shutil
from pathlib import Path

from autocad_mcp import __display_version__, __version__
from autocad_mcp.profile import NUMERICAL_ENVIRONMENT
from scripts.install_plugin import FILES, prepare


def test_plugin_binding_is_local_independent_and_relocatable(tmp_path):
    source = Path(__file__).resolve().parents[1]
    repo = tmp_path / "app & files"
    template = repo / "plugins/autocad"
    for name in FILES:
        target = template / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / "plugins/autocad" / name, target)
    drawings = tmp_path / "drawings"
    drawings.mkdir()
    config = repo / ".local/config.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"roots": {"test": str(drawings)}}), encoding="utf-8")
    import sys

    python = repo / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_bytes(b"test placeholder; never executed")
    result = prepare(repo)
    assert result["standalone"] is True
    package = Path(result["package"])
    manifest = json.loads((package / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "autocad"
    assert manifest["version"] == __version__
    assert json.loads((package / ".codex-plugin/plugin.json").read_bytes())["version"] == __version__
    assert result["version"] == __version__ and result["display_version"] == __display_version__
    assert package.name.startswith("autocad-" + __version__ + "-")
    servers = json.loads((package / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert (
        servers["autocad"]["env"]["AUTOCAD_MCP_PLUGIN_VERSION"]
        == json.loads((template / "plugin.json").read_bytes())["version"]
    )
    assert set(servers) == {"autocad"}
    assert servers["autocad"]["env"]["AUTOCAD_MCP_EXECUTION_PROFILE"] == "offline"
    assert all(servers["autocad"]["env"][name] == "1" for name in NUMERICAL_ENVIRONMENT)
    assert servers["autocad"]["env"]["AUTOCAD_MCP_PLUGIN_DISPLAY_VERSION"] == __display_version__
    assert servers["autocad"]["command"] == python.name
    assert servers["autocad"]["env"]["PATH"].split(os.pathsep)[0] == str(python.parent)
    assert servers["autocad"]["cwd"] == "${PLUGIN_DATA}"
    assert servers["autocad"]["args"] == ["-m", "autocad_mcp", "--config", str(config), "serve"]
    assert (
        json.loads((template / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["autocad"]["type"]
        == "streamable-http"
    )
    assert prepare(repo)["package"] == str(package)
    alternate = repo / ".local/alternate.json"
    alternate.write_bytes(config.read_bytes())
    alternate_package = Path(prepare(repo, alternate)["package"])
    assert alternate_package != package
    alternate_binding = json.loads((alternate_package / "mcp.json").read_text())
    assert str(alternate) in alternate_binding["mcpServers"]["autocad"]["args"]
    from autocad_mcp.framework_host import prepare as publish

    state = repo / ".local/framework-host"
    publish(config, state)
    framework_package = Path(prepare(repo, config, frontend="framework", host_state=state)["package"])
    binding = json.loads((framework_package / "mcp.json").read_bytes())["mcpServers"]["autocad"]
    assert "framework-proxy" in binding["args"] and str(state) in binding["args"]
    assert "universal_tools" not in binding["args"]

    # Explicit candidate configuration stays on AutoCAD's own standalone binding.
    # This only prepares disposable JSON; the placeholder binary is never started.
    converter = repo / "standin.exe"
    converter.write_bytes(b"not executable")
    import hashlib

    alternate.write_text(
        json.dumps(
            {
                "roots": {"test": str(drawings)},
                "execution_profile": "oda-read",
                "oda_executable": str(converter),
                "oda_sha256": hashlib.sha256(converter.read_bytes()).hexdigest(),
            }
        )
    )
    oda_package = Path(prepare(repo, alternate)["package"])
    oda_binding = json.loads((oda_package / "mcp.json").read_bytes())["mcpServers"]["autocad"]
    assert oda_binding["env"]["AUTOCAD_MCP_EXECUTION_PROFILE"] == "oda-read"
    assert oda_binding["args"] == ["-m", "autocad_mcp", "--config", str(alternate), "serve"]


def test_stable_plugin_bare_command_keeps_reviewed_runtime_and_direct_binding(tmp_path, monkeypatch):
    import hashlib

    from scripts.stable_install import binding

    source = Path(__file__).resolve().parents[1]
    repo = tmp_path / "publisher & source"
    for name in FILES:
        target = repo / "plugins/autocad" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / "plugins/autocad" / name, target)
    home = tmp_path / "reviewed app & 線"
    (home / "Python").mkdir(parents=True)
    (home / "Python/python.exe").write_bytes(b"fixture; never executed")
    (home / "StartMcp.py").write_bytes(b"# reviewed launcher fixture")
    config = home / "config.json"
    config.write_bytes(b'{"execution_profile":"offline"}')
    manifest = json.dumps(
        {"version": __version__, "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest()}
    ).encode()
    generation = hashlib.sha256(manifest).hexdigest()
    snapshot = home / "launcher/snapshots" / generation
    snapshot.mkdir(parents=True)
    (snapshot / "manifest.json").write_bytes(manifest)
    pointer = home / "launcher/current.json"
    pointer.write_text(json.dumps({"generation": generation}), encoding="utf-8")
    original = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    prior_path = str(tmp_path / "existing executable search")
    monkeypatch.setenv("PATH", prior_path)
    result = prepare(repo, config, stable_home=home)
    package = Path(result["package"])
    modern = json.loads((package / "mcp.json").read_bytes())["mcpServers"]["autocad"]
    legacy = json.loads((package / ".mcp.json").read_bytes())["mcpServers"]["autocad"]
    direct = binding(home)
    assert modern == legacy
    assert modern["command"] == "python.exe"
    assert modern["env"]["PATH"] == str(home / "Python") + os.pathsep + prior_path
    assert modern["args"] == direct["args"] and modern["cwd"] == "${PLUGIN_DATA}"
    assert direct["cwd"] == str(home)
    assert direct["command"] == str(home / "Python/python.exe")
    assert result["publishable"] and result["deployment_scope"] == "app_owned_stable"
    assert set(p.relative_to(package).as_posix() for p in package.rglob("*") if p.is_file()) == set(FILES)
    assert all(p.read_bytes() == data for p, data in original.items())
