# Windows release

The Windows x64 setup EXE includes the native Drawing Review viewer, reviewed CPython 3.13.9, the locked extraction libraries, framework 26.1103.191358 and MCP Python SDK 2.3.0. It installs for the current user and includes a synthetic DXF/PDF project. Source drawings and third-party CAD/converter applications are supplied separately.

[Download the Windows installer](https://github.com/votecoffee/AutoCADMCPServer/releases/latest/download/AutoCADMCPServer-windows-x64-setup.exe). Release assets include checksums and the corresponding source package. The installer is unsigned. Installation is local and the bundled extraction pipeline runs offline.

The installer prepares the same immutable runtime used by the existing source installer. AutoCAD owns its standalone Codex plugin and skill. Existing disabled/skip preferences are respected by the plugin installer, and optional registration is deferred if the Codex CLI is unavailable.

The default installation folder is under the current user's Local AppData Programs folder, with a version-specific subdirectory. User configuration, extracted records and the management registry live separately under `%USERPROFILE%\Applications\AutoCADMCPServer\WindowsData`. A new configuration contains only the bundled demo root. Existing configuration is preserved.

Open the installed version folder in PowerShell to run the pipeline or individual CLI commands.

```powershell
.\AutoCADMCPServer.cmd demo
.\AutoCADMCPServer.cmd inventory demo
.\AutoCADMCPServer.cmd inspect demo control.dxf
.\AutoCADMCPServer.cmd --stdio
.\AutoCADMCPServer.cmd --http 8796
```

The Start menu includes Drawing Review and a sample extraction pipeline shortcut. Drawing Review runs the same CLI pipeline and shows its actual structured results. The command front door uses the bundled interpreter and selected immutable app generation. `--stdio` selects the independent MCP server. Other drawing commands use the same CLI service and preserve source evidence.

To configure drawing folders, edit the roots in the separate user configuration JSON, then rerun the bundled setup completion script from the installed version folder. It selects and verifies a fresh configuration snapshot while preserving prior generations.

```powershell
.\Service\Python\python.exe -I -S -B .\Source\scripts\windows_install.py --root .
```

The default profile extracts local PDF/DXF and Electrical reports. DWG/DWT/DWS conversion requires the separately documented, explicitly configured ODA candidate. Native AutoCAD attachment and highlighting remain unavailable. Dependencies retain their own licenses, included with the bundled distributions and summarized in `Source/THIRD_PARTY_NOTICES.txt`.

## Building

Build with CPython 3.13.9 on Windows x64, NSIS 3.11 or later, uv and a reviewed dependency seed matching every version in `requirements-lock.txt`. The seed is read-only. All payloads are copied and inventoried into a new build directory. No local configuration, customer drawing or application state is selected for packaging.

The compiler also uses the .NET Framework 4.8 C# compiler included with supported Windows installations. Keep the absolute `work/payload` path within 80 characters to accommodate the NSIS compiler's path limit.

```powershell
python scripts/build_windows.py --python-source C:\ReviewedPython3139 --seed-site C:\ReviewedRuntime\site-packages --makensis C:\Tools\NSIS\makensis.exe --work G:\CodexScratch\AutoCADMCPServer\build-run --output .local\releases
```

`scripts/package.py` builds the corresponding allowlisted source ZIP and byte manifest. The Windows builder emits the EXE and a SHA-256 sidecar. Ordinary runtime startup performs no dependency installation.

For isolated acceptance, `/S /TESTMODE /D=<new directory>` installs silently with a private TestData directory, skips Codex registration, shortcuts and uninstall registry registration. Normal installation defaults remain independent of this test option. Preserve its logs and source-hash/export checks outside disposable build directories before cleanup.
