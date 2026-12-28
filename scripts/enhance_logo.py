"""Optimize and sharpen the OvaLens vector SVG logo for small and high-DPI display."""
from pathlib import Path
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


def enhance_svg(svg_path: Path) -> None:
    tree = ET.parse(svg_path)
    root = tree.getroot()

    # Remove oversized 2000x2000 raster-like dimensions so browsers scale natively from viewBox
    root.attrib.pop("width", None)
    root.attrib.pop("height", None)
    root.attrib.pop("zoomAndPan", None)
    root.set("viewBox", "485 425 635 660")
    root.set("shape-rendering", "geometricPrecision")
    root.set("preserveAspectRatio", "xMidYMid meet")

    # Add a subtle maroon outline around the light magnifying-glass body/handle
    # so the handle remains crisp and legible on white/light backgrounds.
    for path in root.iter(f"{{{SVG_NS}}}path"):
        fill = (path.get("fill") or "").lower()
        d = path.get("d") or ""
        if fill in ("#f8f8f8", "#f8f8f8") and "1025.324219" in d:
            path.set("fill", "#ffffff")
            path.set("stroke", "#800000")
            path.set("stroke-width", "12")
            path.set("stroke-linejoin", "round")
            path.set("paint-order", "stroke fill")
        elif fill == "#f8f8f8":
            path.set("fill", "#ffffff")

    tree.write(svg_path, encoding="utf-8", xml_declaration=False)
    print(f"[OK] Enhanced SVG logo: {svg_path}")


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "dashboard" / "src" / "assets" / "logos" / "ovalens_logo_final.svg"
    enhance_svg(target)
