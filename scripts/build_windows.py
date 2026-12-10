"""Build a self-contained Windows setup EXE from a reviewed Python/dependency seed."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package import selected_files
from release_version import check
from stable_install import bootstrap, dependencies_from_seed, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-source", type=Path, required=True)
    parser.add_argument("--seed-site", type=Path, required=True)
    parser.add_argument("--makensis", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True, help="A new, disposable build directory")
    parser.add_argument("--output", type=Path, required=True, help="Durable release output directory")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:3] != (3, 13, 9):
        parser.error("Build with reviewed CPython 3.13.9 on Windows x64")
    if len(str(args.work.absolute() / "payload")) > 80:
        parser.error(
            "NSIS requires a short staging path. Keep the work/payload absolute path within 80 characters"
        )
    repo = Path(__file__).resolve().parents[1]
    release = check(repo)
    args.work.mkdir(parents=True, exist_ok=False)
    args.output.mkdir(parents=True, exist_ok=True)
    payload = args.work / "payload"
    source = payload / "Source"
    source.mkdir(parents=True)
    for path in selected_files(repo):
        target = source / path.relative_to(repo)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    shutil.copyfile(repo / "manifest.json", source / "manifest.json")
    shutil.copytree(repo / "examples/demo", payload / "Samples")
    shutil.copyfile(repo / "scripts/windows_app.cmd", payload / "AutoCADMCPServer.cmd")
    compiler = Path("C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe")
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            "/warnaserror+",
            "/reference:System.Windows.Forms.dll",
            "/reference:System.Drawing.dll",
            "/reference:System.Web.Extensions.dll",
            f"/win32icon:{repo / 'assets/autocad.ico'}",
            f"/out:{payload / 'AutoCADMCPServer.exe'}",
            str(repo / "scripts/WindowsViewer.cs"),
        ],
        check=True,
    )
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(args.work / "wheel"), str(repo)], check=True)
    (wheel,) = (args.work / "wheel").glob("*.whl")
    shutil.copyfile(wheel, payload / "App.whl")
    home = payload / "Service"
    bootstrap(home, args.python_source, repo / "scripts/stable_entry.py")
    library = dependencies_from_seed(home, args.seed_site, repo / "requirements-lock.txt")
    metadata = {"app_id": "autocad", **release, "library_id": library, "app_wheel": "App.whl"}
    (payload / "bundle.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    notices = [
        "Bundled dependency notices",
        "",
        "The application's MIT license applies to its own source.",
        "Dependencies retain their respective licenses. Full license files ship in Service/libraries.",
        "PyMuPDF/MuPDF are distributed under AGPL-3.0; see docs/third-party-sources.md.",
        "Matching application and PyMuPDF/MuPDF source archives are available at:",
        f"https://github.com/votecoffee/AutoCADMCPServer/releases/tag/v{release['version']}",
        "",
    ]
    for dist in sorted(
        importlib.metadata.distributions(path=[str(args.seed_site)]),
        key=lambda dist: dist.metadata.get("Name", ""),
    ):
        notices.append(f"{dist.metadata['Name']} {dist.version}")
        notices.extend(dist.metadata.get_all("Project-URL") or [])
        notices.append(
            dist.metadata.get("License-Expression")
            or dist.metadata.get("License")
            or "See distribution license"
        )
        notices.append("")
    (source / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(notices), encoding="utf-8")
    output = args.output / "AutoCADMCPServer-windows-x64-setup.exe"
    subprocess.run(
        [
            str(args.makensis),
            "/V2",
            "/WX",
            f"/DVERSION={release['version']}",
            f"/DPAYLOAD={payload}",
            f"/DOUTPUT={output}",
            str(repo / "scripts/windows_installer.nsi"),
        ],
        check=True,
    )
    checksum = sha256(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{checksum}  {output.name}\n", encoding="ascii")
    print(
        json.dumps(
            {
                "installer": str(output),
                "sha256": checksum,
                "bytes": output.stat().st_size,
                "version": release["version"],
                "library_id": library,
            }
        )
    )


if __name__ == "__main__":
    main()
