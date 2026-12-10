# Pipeline media

These images show real states of the Windows Drawing Review application using the repository-authored synthetic DXF/PDF project. No customer drawing or personal configuration is included.

Capture the installed application with the following command, using a local directory outside the public source tree for intermediate frames.

```powershell
.\AutoCADMCPServer.exe --demo --capture-dir C:\Captures\AutoCAD --close-after-demo
python scripts/create_demo_media.py --frames C:\Captures\AutoCAD --output docs/media
```

The native application captures its own rendered form after discovery, extraction, inventory assembly and verified JSON export. The screenshot is the final successful frame. The five-frame GIF lasts 20 seconds with frame holds of 2, 4, 4, 5 and 5 seconds. These holds aid reading and do not represent processing times. The extraction results retain interpreted-connection labels, source handles and export hash.
