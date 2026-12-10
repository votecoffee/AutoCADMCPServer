# Synthetic drawing pipeline

This repository-authored sample contains a DXF control drawing, its illustrative PDF companion and an Electrical project listing. The devices are PLC1, PE1 and SV1, with example installation, location, manufacturer and catalog attributes. A geometric wire joins the PLC input to the sensor.

All names, catalog numbers and addresses are illustrative. Ordinary block attributes and geometric connections are interpreted drawing evidence. Native Electrical connection reports remain a separate evidence source.

Run the installed Windows command to extract both drawings, build an inventory and export a readback-verified JSON record.

```powershell
.\AutoCADMCPServer.cmd demo
```

The maintained generator is `scripts/create_demo.py`. It uses ezdxf and PyMuPDF to regenerate these public inputs. The demo writes extracted data under the configured application state directory and verifies that input file hashes stay intact.
