"""DEXPI XML import: DEXPI XML -> (upright, tightly cropped SVG, JSON digest).

The functions below are the DEXPI part of hilir-cad's `vector_import.py`,
unchanged. The DXF and SVG importers do not use pyDEXPI and are not included.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

SVG_NS = "http://www.w3.org/2000/svg"
MAX_TEXTS = 200
MAX_TEXT_CHARS = 160


class UploadError(ValueError):
    """The file could not be read as DEXPI XML."""


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _cap_strings(values) -> tuple[list[str], bool]:
    out, truncated = [], False
    seen = set()
    for v in values:
        s = str(v).strip()[:MAX_TEXT_CHARS]
        if not s or s in seen:
            continue
        seen.add(s)
        if len(out) >= MAX_TEXTS:
            truncated = True
            break
        out.append(s)
    return out, truncated


def _svg_document(view: tuple[float, float, float, float], parts: list[str]) -> str:
    x, y, w, h = view
    return (f'<svg xmlns="{SVG_NS}" width="{w:.2f}" height="{h:.2f}" '
            f'viewBox="{x:.3f} {y:.3f} {w:.3f} {h:.3f}">'
            + "".join(parts) + "</svg>")


def _load_dexpi(serializer, path: str):
    """pyDEXPI 2.1's documented loader is ``load(dir_path, filename)``.

    The byte/string/stream variants cover other pyDEXPI minor versions; a
    TypeError is a signature probe, any other error is a real load failure.
    """
    p = Path(path)
    attempts = [
        lambda: serializer.load(str(p.parent), p.name),
        lambda: serializer.load(str(path)),
        lambda: serializer.load_from_bytes(p.read_bytes()),
        lambda: serializer.load_from_string(p.read_text(encoding="utf-8")),
    ]
    for attempt in attempts:
        try:
            return attempt()
        except TypeError:
            continue
        except Exception as exc:
            raise UploadError(f"DEXPI load failed: {type(exc).__name__}: {exc}") from exc
    raise UploadError("pyDEXPI XML serializer has no supported load method")


def parse_dexpi(path: str | Path) -> tuple[str, dict]:
    path = str(path)
    counts: Counter = Counter()
    texts: list[str] = []
    try:
        root = ET.parse(path).getroot()
        for el in root.iter():
            tag = _strip_ns(el.tag)
            counts[tag] += 1
            # DEXPI writes tags/nozzle names as <Data property="TagName">
            #   <String>T-101</String></Data>; the String payload is the value.
            if tag in ("String", "Text", "Tag", "Name", "Label"):
                texts.append("".join(el.itertext()).strip())
            for key, value in el.attrib.items():
                if _strip_ns(key).lower() in ("tag", "tagname", "name"):
                    texts.append(value)
    except Exception as exc:
        raise UploadError(f"cannot read DEXPI XML: {type(exc).__name__}: {exc}")
    strings, truncated = _cap_strings(texts)

    svg = None
    notes: list[str] = []
    try:
        from pydexpi.loaders.xml_serializer import DexpiXmlSerializer
        from pydexpi.exports.svg_export import DrawDiagram

        model = _load_dexpi(DexpiXmlSerializer(), path)
        diagram = getattr(model, "diagram", None)
        if diagram is None and hasattr(model, "engineering_model"):
            diagram = getattr(model.engineering_model, "diagram", None)
        if diagram is None:
            raise UploadError("DEXPI model has no diagram; cannot render vector sheet")
        temp = Path(path).with_name("." + Path(path).stem + ".import.svg")
        try:
            DrawDiagram(diagram).save_svg(object_name="imported-dexpi", filepath=str(temp))
            # Our P&ID exporter applies the same two corrections to pyDEXPI's
            # raw SVG; reusing them keeps imported diagrams upright and tight.
            try:
                from engines.pid_engine import _upright, _tighten_canvas
                _upright(str(temp), diagram)
                _tighten_canvas(str(temp), diagram)
            except Exception:
                notes.append("DEXPI canvas corrections unavailable; raw pyDEXPI SVG kept")
            svg = temp.read_text(encoding="utf-8")
        finally:
            temp.unlink(missing_ok=True)
    except Exception as exc:
        notes.append(f"DEXPI vector render unavailable ({type(exc).__name__}: {exc}); "
                     "structural digest only")
        values = strings[:40] or ["DEXPI import"]
        parts = [f'<text x="10" y="{20 + i * 16}" font-family="Arial" font-size="10">'
                 f'{escape(v)}</text>' for i, v in enumerate(values)]
        svg = _svg_document((0.0, 0.0, 400.0, max(60.0, 30 + 16 * len(parts))), parts)

    digest = {
        "entity_counts": dict(sorted(counts.items())),
        "layers": [],
        "paths": counts.get("RepresentationTypeGroup", 0),
        "circles": 0,
        "text_count": len(texts),
        "texts": strings,
        "texts_truncated": truncated,
        "extents": None,
        "notes": notes,
    }
    return svg, digest
