"""Regenerate the public synthetic electrical drawing used by the Windows demo."""

from pathlib import Path

import ezdxf
import pymupdf


def main():
    target = Path(__file__).resolve().parents[1] / "examples/demo"
    target.mkdir(parents=True, exist_ok=True)
    drawing = ezdxf.new("R2010")
    drawing.header["$INSUNITS"] = 4
    drawing.layers.new("WIRE", dxfattribs={"color": 3})
    block = drawing.blocks.new("DEVICE")
    block.add_lwpolyline([(-3, -3), (3, -3), (3, 3), (-3, 3)], close=True)
    for index, key in enumerate(
        ("TAG1", "DESC1", "MFG", "CAT", "INST", "LOC", "TERM01", "X1TERM01", "TAGA01", "CHANNEL01")
    ):
        block.add_attdef(key, (0, 5 + index * 3), height=2)
    for point, values in [
        (
            (15, 20),
            {
                "TAG1": "PLC1",
                "DESC1": "Demo controller input",
                "CAT": "DEMO-DI16",
                "TAGA01": "I0.0",
                "TERM01": "0",
                "CHANNEL01": "0",
            },
        ),
        ((65, 20), {"TAG1": "PE1", "DESC1": "Part-present sensor", "CAT": "DEMO-PE", "TERM01": "1"}),
        ((115, 20), {"TAG1": "SV1", "DESC1": "Clamp solenoid valve", "CAT": "DEMO-SV", "TERM01": "1"}),
    ]:
        values.update({"MFG": "Example Devices", "INST": "DEMO", "LOC": "PANEL-01"})
        drawing.modelspace().add_blockref("DEVICE", point).add_auto_attribs(values)
    drawing.modelspace().add_line((15, 20), (65, 20), dxfattribs={"layer": "WIRE"})
    drawing.modelspace().add_text(
        "SYNTHETIC CONTROL DRAWING - REV A", dxfattribs={"height": 3}
    ).set_placement((15, 80))
    drawing.saveas(target / "control.dxf")
    path = target / "control.dxf"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    document = pymupdf.open()
    page = document.new_page(width=842, height=595)
    page.insert_text((48, 48), "AUTOCAD MCP SERVER | SYNTHETIC DEMO", fontsize=20)
    page.insert_text((48, 78), "CONTROL SCHEMATIC | SHEET 1 | REV A", fontsize=12)
    for x, label, description in [
        (80, "PLC1", "I0.0 / Channel 0"),
        (350, "PE1", "Part-present sensor"),
        (620, "SV1", "Clamp solenoid valve"),
    ]:
        page.draw_rect(pymupdf.Rect(x, 200, x + 140, 290), color=(0.1, 0.2, 0.3))
        page.insert_text((x + 12, 230), label, fontsize=18)
        page.insert_text((x + 12, 260), description, fontsize=10)
    page.draw_line((220, 245), (350, 245), color=(0.1, 0.5, 0.4))
    page.insert_text((48, 510), "Example Devices | Installation DEMO | Location PANEL-01", fontsize=11)
    page.insert_text((48, 535), "Illustrative training data authored for this repository.", fontsize=10)
    document.save(target / "control.pdf", garbage=4, deflate=True)
    (target / "demo.wdp").write_text(
        "===Synthetic control schematic\ncontrol.dxf\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
