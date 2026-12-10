"""Windows command-line front door for the bundled immutable runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    home = root / "Service"
    command = [str(home / "Python/python.exe"), "-I", "-S", "-B", "-X", "utf8", str(home / "StartMcp.py")]
    arguments = sys.argv[1:]
    if arguments and arguments[0] == "demo":
        parser = argparse.ArgumentParser(description="Run the bundled synthetic DXF/PDF extraction pipeline")
        parser.add_argument("--delay", type=float, default=0, help="Seconds between steps for demonstrations")
        args = parser.parse_args(arguments[1:])
        run_demo(command, max(0, min(args.delay, 10)))
        return
    if arguments and arguments[0] in {"--stdio", "--http", "--check"}:
        if arguments[0] == "--stdio" and len(arguments) != 1:
            raise SystemExit("--stdio accepts no additional arguments")
        selected = [] if arguments[0] == "--stdio" else arguments
    else:
        selected = ["--cli", *(arguments or ["--help"])]
    raise SystemExit(subprocess.call([*command, *selected]))


def run_demo(command, delay):
    home = Path(command[-1]).parent
    generation = json.loads((home / "launcher/current.json").read_bytes())["generation"]
    manifest = json.loads((home / "launcher/snapshots" / generation / "manifest.json").read_bytes())
    config = json.loads((home / manifest["config"]).read_bytes())
    sources = [Path(config["roots"]["demo"]) / name for name in ("control.dxf", "control.pdf")]
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}

    def invoke(*arguments):
        print("\n> AutoCADMCPServer " + " ".join(arguments), flush=True)
        result = subprocess.run([*command, "--cli", *arguments], text=True, capture_output=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        return json.loads(result.stdout)

    print("=" * 84, flush=True)
    print("  AUTOCAD MCP SERVER       DRAWING -> INVENTORY -> VERIFIED JSON", flush=True)
    print("  Synthetic control project / REV A       Local DXF + PDF extraction", flush=True)
    print("=" * 84, flush=True)
    files = invoke("inventory", "demo")
    print("[1/5] Source discovery complete. " + str(len(files["items"])) + " drawing files.", flush=True)
    time.sleep(delay)
    drawing = invoke("inspect", "demo", "control.dxf")
    print("[2/5] DXF extracted. SHA-256 " + drawing["source"]["sha256"][:24] + "...", flush=True)
    pdf = invoke("inspect", "demo", "control.pdf")
    print("      PDF extracted. SHA-256 " + pdf["source"]["sha256"][:24] + "...", flush=True)
    time.sleep(delay)
    project = invoke("electrical-build", "demo", "--wdp", "demo.wdp")
    print("[3/5] Electrical inventory built.", flush=True)
    print(
        "      " + " / ".join(str(count) + " " + name for name, count in project["counts"].items()),
        flush=True,
    )
    time.sleep(delay)
    devices = invoke("electrical-show", project["project_id"], "--collection", "devices")
    print("[4/5] Devices extracted from placed block attributes", flush=True)
    print("      TAG       DESCRIPTION                    CATALOG        LOCATION", flush=True)
    for device in devices["items"]:
        fields = device["fields"]
        print(
            f"      {fields.get('tag', ''):9} {fields.get('description', ''):30} "
            f"{fields.get('catalog', ''):14} {fields.get('location', '')}",
            flush=True,
        )
    print("      Connection basis is interpreted geometry. Object handles are retained.", flush=True)
    time.sleep(delay)
    export = invoke("electrical-export", project["project_id"])
    if export.get("readback_verified") is not True:
        raise RuntimeError("Export readback verification failed")
    print("[5/5] JSON export " + Path(export["path"]).name, flush=True)
    print("      SHA-256 " + export["sha256"], flush=True)
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != digest for path, digest in before.items()):
        raise RuntimeError("A demo source hash changed")
    print("\n  COMPLETE    Export readback verified / Original source hashes preserved", flush=True)
    print("=" * 84, flush=True)


if __name__ == "__main__":
    main()
