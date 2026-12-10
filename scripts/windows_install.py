"""Finish an offline Windows installation using the existing stable deployment machinery."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stable_install import load_json, publish, sha256, snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--skip-plugin", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    metadata = load_json(root / "bundle.json")
    home = root / "Service"
    data = args.data_root or Path.home() / "Applications" / "AutoCADMCPServer" / "WindowsData"
    data.mkdir(parents=True, exist_ok=True)
    config = data / "config.json"
    if not config.exists():
        with config.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(
                {
                    "execution_profile": "offline",
                    "roots": {"demo": str(root / "Samples")},
                    "state_dir": str(data / "state"),
                },
                stream,
                indent=2,
            )
            stream.write("\n")
    pointer = home / "launcher/current.json"
    previous = pointer.read_bytes() if pointer.exists() else b""
    generation = None
    if previous:
        selected = load_json(pointer)["generation"]
        current = load_json(home / "launcher/snapshots" / selected / "manifest.json")
        if current["version"] == metadata["version"] and current["config_sha256"] == sha256(config):
            generation = selected
    if generation is None:
        generation = snapshot(
            home, root / metadata["app_wheel"], config, data / "registry", metadata["library_id"]
        )
        publish(home, generation, expected_current=hashlib.sha256(previous).hexdigest() if previous else "")
    if not args.skip_plugin:
        environment = dict(os.environ, PYTHONPATH=str(root / "Source/src"))
        subprocess.run(
            [
                sys.executable,
                str(root / "Source/scripts/install_plugin.py"),
                "--mode",
                "auto",
                "--config",
                str(config),
                "--stable-home",
                str(home),
            ],
            env=environment,
            check=True,
        )
    print(
        json.dumps(
            {
                "installed": True,
                "version": metadata["version"],
                "generation": generation,
                "config": str(config),
                "home": str(home),
            }
        )
    )


if __name__ == "__main__":
    main()
