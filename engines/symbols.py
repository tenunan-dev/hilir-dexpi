"""Symbol library for PFD/P&ID drawings.

Each symbol is a pyDEXPI `Shape` built from documented pyDEXPI graphical
primitive classes (Polygon, PolyLine, Ellipse, Text), plus nozzle offsets
relative to the symbol origin. The origin convention is the shape's anchor
point (usually its process-flow center); element x/y place that origin.

The registry carries, per kind: a category (equipment / valve / instrument /
boundary), a builder, nozzle offsets, a label offset and the description an
agent sees in `symbol_library`. PFD and P&ID availability are separate sets so
the advertised vocabulary is exactly what the engine accepts.

A builder with `takes_element: True` receives the element dict, which is how a
parametric symbol (package boundary w/d) and an ISA instrument bubble (function
letters + loop number parsed from the tag) draw their own content.
"""
import functools
import math
import re

from pydexpi.pydexpi_classes import (
    Shape, PolyLine, Polygon, Ellipse, Text,
    Point, Stroke, Color, FillStyle, TextAlignment, DashStyle,
)

_EQUIP_STROKE = Stroke(color=Color(r=0, g=0, b=0), dashStyle=DashStyle("Solid"), width=0.45)
_INST_STROKE = Stroke(color=Color(r=0, g=0, b=0), dashStyle=DashStyle("Solid"), width=0.25)
_STROKE = _EQUIP_STROKE
_DASH = Stroke(color=Color(r=0, g=0, b=0), dashStyle=DashStyle("Dash"), width=0.25)
_INST_DASH = Stroke(color=Color(r=0, g=0, b=0), dashStyle=DashStyle("Dash"), width=0.22)
_FILL = FillStyle("Transparent")
_SOLID = FillStyle("Solid")
_WHITE_MASK_STROKE = Stroke(color=Color(r=255, g=255, b=255), dashStyle=DashStyle("Solid"), width=0.01)
_BLACK_SOLID_STROKE = Stroke(color=Color(r=0, g=0, b=0), dashStyle=DashStyle("Solid"), width=0.25)
_CENTER = TextAlignment("CenterCenter")
_BLACK = Color(r=0, g=0, b=0)

INSTRUMENT_LOCATIONS = (
    "field", "panel", "local_panel", "aux", "dcs", "dcs_aux", "sis", "sis_aux", "computer",
)


def _poly(pts, stroke=_STROKE):
    return PolyLine(points=[Point(x=x, y=y) for x, y in pts], stroke=stroke)


def _dash(pts):
    return PolyLine(points=[Point(x=x, y=y) for x, y in pts], stroke=_DASH)


def _polyg(pts, stroke=_STROKE):
    return Polygon(points=[Point(x=x, y=y) for x, y in pts], fillStyle=_FILL, stroke=stroke)


def _white_polyg(pts):
    return Polygon(points=[Point(x=x, y=y) for x, y in pts], fillStyle=_SOLID, stroke=_WHITE_MASK_STROKE)


def _ellipse(cx, cy, rx, ry, stroke=_STROKE):
    return Ellipse(center=Point(x=cx, y=cy), horizontalSemiAxis=rx, verticalSemiAxis=ry,
                   fillStyle=_FILL, stroke=stroke, rotation=0.0)


def _white_ellipse(cx, cy, rx, ry):
    return Ellipse(center=Point(x=cx, y=cy), horizontalSemiAxis=rx, verticalSemiAxis=ry,
                   fillStyle=_SOLID, stroke=_WHITE_MASK_STROKE, rotation=0.0)


def _text(x, y, t, size=10.0):
    return Text(alignment=_CENTER, color=_BLACK, font="Arial", position=Point(x=x, y=y),
                rotation=0.0, size=size, text=t)


def _rect(x0, y0, x1, y1, stroke=_STROKE):
    return _polyg([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], stroke=stroke)


def _white_rect(x0, y0, x1, y1):
    return _white_polyg([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _dished_horiz_drum(x0: float, x1: float, y0: float, y1: float, cap_r: float, steps: int = 10):
    """Smooth horizontal drum with dished heads (no internal vertical chord lines)."""
    cy = (y0 + y1) / 2.0
    ry = (y1 - y0) / 2.0
    pts = [(x0, y0), (x1, y0)]
    for i in range(1, steps):
        ang = -math.pi / 2.0 + math.pi * (i / steps)
        pts.append((x1 + cap_r * math.cos(ang), cy + ry * math.sin(ang)))
    pts += [(x1, y1), (x0, y1)]
    for i in range(1, steps):
        ang = math.pi / 2.0 + math.pi * (i / steps)
        pts.append((x0 + cap_r * math.cos(ang), cy + ry * math.sin(ang)))
    return [_white_polyg(pts), _polyg(pts)]


def _dome_pts(cx: float, base_y: float, rx: float, ry: float, steps: int = 12):
    pts = [(cx - rx, base_y)]
    for i in range(1, steps):
        ang = math.pi * (1.0 - i / steps)
        pts.append((cx + rx * math.cos(ang), base_y + ry * math.sin(ang)))
    pts.append((cx + rx, base_y))
    return pts


def _build_column(el: dict):
    out = _dished_vert_column(-25, 25, 0, 140, 12)
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    intl = str(el.get("internals") or attrs.get("internals") or "trays").strip().lower()
    if intl == "packed":
        for y0, y1 in ((22, 62), (76, 116)):
            out.extend([
                _dash([(-25, y0), (25, y0)]),
                _dash([(-25, y1), (25, y1)]),
                _poly([(-25, y0), (25, y1)], stroke=_INST_STROKE),
                _poly([(-25, y1), (25, y0)], stroke=_INST_STROKE),
            ])
    elif intl == "demister":
        out.extend([
            _dash([(-25, 35), (25, 35)]),
            _dash([(-25, 70), (25, 70)]),
            _rect(-23, 108, 23, 118, stroke=_INST_STROKE),
            _poly([(-23, 108), (23, 118)], stroke=_INST_STROKE),
            _poly([(-23, 118), (23, 108)], stroke=_INST_STROKE),
        ])
    else:
        out.extend([
            _dash([(-25, 35), (25, 35)]),
            _dash([(-25, 70), (25, 70)]),
            _dash([(-25, 105), (25, 105)]),
        ])
    return out


def _build_eccentric_reducer(el: dict):
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    flat = str(el.get("flat") or attrs.get("flat") or "top").strip().lower()
    if flat in ("bottom", "fob"):
        pts = [(-16, -8), (16, -8), (16, 2), (-16, 10)]
        lbl = "FOB"
        ly = 12
    else:
        pts = [(-16, -10), (16, -2), (16, 8), (-16, 8)]
        lbl = "FOT"
        ly = -13
    return [_white_polyg(pts), _polyg(pts), _text(0, ly, lbl, size=5.0)]


def _build_drain_vent(el: dict):
    ori = str(el.get("orientation") or "down").strip().lower()
    if ori in ("up", "vent", "v"):
        return [
            _poly([(-12, 0), (12, 0)]),
            _poly([(0, 0), (0, 14)], stroke=_INST_STROKE),
            _polyg([(-4, 6), (4, 6), (0, 11)], stroke=_INST_STROKE),
            _poly([(-4, 14), (4, 14)], stroke=_INST_STROKE),
            _text(9, 12, "V", size=5.5),
        ]
    return [
        _poly([(-12, 0), (12, 0)]),
        _poly([(0, 0), (0, -14)], stroke=_INST_STROKE),
        _polyg([(-4, -6), (4, -6), (0, -11)], stroke=_INST_STROKE),
        _poly([(-4, -14), (4, -14)], stroke=_INST_STROKE),
        _text(9, -12, "D", size=5.5),
    ]


def _build_fired_heater(el: dict):
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    style = str(el.get("style") or attrs.get("style") or "box").strip().lower()
    out = []
    if style == "cabin":
        pts = [(-30, -40), (30, -40), (30, 12), (14, 40), (-14, 40), (-30, 12)]
        out.extend([_white_polyg(pts), _polyg(pts)])
    elif style == "cylindrical":
        pts = [(-22, -40), (22, -40), (22, 24), (10, 40), (-10, 40), (-22, 24)]
        out.extend([_white_polyg(pts), _polyg(pts)])
    else:
        out.extend([_white_rect(-30, -40, 30, 40), _rect(-30, -40, 30, 40)])
    # Radiant/convection serpentine coil + flame triangle + stack
    out.extend([
        _poly([(-26, 0), (-18, 0), (-18, 26), (18, 26), (18, 0), (26, 0)], stroke=_INST_STROKE),
        _polyg([(-12, -34), (12, -34), (0, -4)]),
        _poly([(-9, 40), (-9, 62)]),
        _poly([(9, 40), (9, 62)]),
    ])
    return out


def _build_flare(el: dict):
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    style = str(el.get("style") or attrs.get("style") or "elevated").strip().lower()
    if style == "enclosed":
        return [
            _white_rect(-20, 0, 20, 74),
            _rect(-20, 0, 20, 74),
            _poly([(-20, 10), (-12, 10)], stroke=_INST_STROKE),
            _poly([(12, 10), (20, 10)], stroke=_INST_STROKE),
            _polyg([(-10, 12), (10, 12), (0, 36)], stroke=_INST_STROKE),
            _dash([(-20, 62), (20, 62)]),
        ]
    return [
        _poly([(-16, 0), (-5, 70)]),
        _poly([(16, 0), (5, 70)]),
        _polyg([(-8, 70), (8, 70), (0, 96)]),
    ]


def _build_damper(el: dict):
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    act = str(el.get("actuator") or attrs.get("actuator") or "").strip().lower()
    out = [
        _white_rect(-14, -12, 14, 12),
        _rect(-14, -12, 14, 12),
        _poly([(-8, -8), (8, 8)], stroke=_INST_STROKE),
        _poly([(-8, 2), (2, 8)], stroke=_INST_STROKE),
        _poly([(-2, -8), (8, -2)], stroke=_INST_STROKE),
    ]
    if act:
        out.append(_poly([(0, 12), (0, 24)], stroke=_INST_STROKE))
        code = {"motor": "M", "pneumatic": "P", "fire": "F", "manual": "H"}.get(act, act[:1].upper())
        out.extend([
            _white_rect(-6, 24, 6, 36),
            _rect(-6, 24, 6, 36, stroke=_INST_STROKE),
            _text(0, 30, code, size=6.0),
        ])
    return out


def _build_spec_break(el: dict):
    fspec = str(el.get("from_spec") or "").strip()
    tspec = str(el.get("to_spec") or "").strip()
    txt = f"{fspec} | {tspec}" if (fspec and tspec) else str(el.get("tag") or "SPEC BREAK")
    return [
        _poly([(0, -18), (0, 18)], stroke=_INST_STROKE),
        _polyg([(0, 18), (8, 14), (0, 10)], stroke=_INST_STROKE),
        _text(0, 26, txt, size=6.0),
    ]


def _build_utility_station(el: dict):
    utils = el.get("utilities")
    u_txt = "/".join(str(u) for u in utils) if isinstance(utils, list) else str(utils or "")
    out = [
        _white_rect(-12, -10, 12, 10),
        _rect(-12, -10, 12, 10, stroke=_INST_STROKE),
        _text(0, 0, "US", size=7.5),
    ]
    if u_txt:
        out.append(_text(0, -17, u_txt[:14], size=5.2))
    return out


def _dished_vert_column(x0: float, x1: float, y0: float, y1: float, cap_h: float, steps: int = 10):
    """Vertical vessel/column with smooth elliptical top and bottom heads."""
    cx = (x0 + x1) / 2.0
    rx = (x1 - x0) / 2.0
    yt, yb = y1 - cap_h, y0 + cap_h
    pts = [(x0, yb), (x0, yt)]
    for i in range(1, steps):
        ang = math.pi * (1.0 - i / steps)
        pts.append((cx + rx * math.cos(ang), yt + cap_h * math.sin(ang)))
    pts += [(x1, yt), (x1, yb)]
    for i in range(1, steps):
        ang = -math.pi * (i / steps)
        pts.append((cx + rx * math.cos(ang), yb + cap_h * math.sin(ang)))
    return [_white_polyg(pts), _polyg(pts)]


def _build_control_valve(el: dict):
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    act = str(el.get("actuator") or attrs.get("actuator") or "diaphragm").strip().lower()
    if act == "piston":
        act_prims = [
            _white_rect(-10, 22, 10, 38),
            _rect(-10, 22, 10, 38),
            _poly([(-10, 30), (10, 30)], stroke=_INST_STROKE),
        ]
        stem_top = 22
    elif act in ("electro_hydraulic", "eh", "e/h"):
        act_prims = [
            _white_rect(-11, 22, 11, 38),
            _rect(-11, 22, 11, 38),
            _text(0, 30, "E/H", size=6.0),
        ]
        stem_top = 22
    else:
        act_prims = [
            _white_polyg(_dome_pts(0, 24, 13, 14)),
            _polyg(_dome_pts(0, 24, 13, 14)),
        ]
        stem_top = 24

    out = _bowtie() + [_poly([(0, 0), (0, stem_top)])] + act_prims

    if el.get("handwheel") or attrs.get("handwheel"):
        out.extend([
            _poly([(0, 14), (11, 14)], stroke=_INST_STROKE),
            _poly([(11, 8), (11, 20)], stroke=_INST_STROKE),
        ])
    if el.get("positioner") or attrs.get("positioner") or el.get("solenoid") or attrs.get("solenoid"):
        p_lbl = "S" if (el.get("solenoid") or attrs.get("solenoid")) else "I/P"
        out.extend([
            _poly([(-6, 14), (0, 14)], stroke=_INST_STROKE),
            _white_rect(-15, 10, -6, 18),
            _rect(-15, 10, -6, 18, stroke=_INST_STROKE),
            _text(-10.5, 14, p_lbl, size=4.6),
        ])
    lim = el.get("limit_switches") or attrs.get("limit_switches")
    if lim:
        lim_s = "/".join(str(x) for x in lim) if isinstance(lim, list) else str(lim)
        out.append(_text(-22, 30, lim_s[:10], size=4.8))

    fa = str(el.get("fail_action") or attrs.get("fail_action") or "").strip().upper()
    if fa == "FC":
        out.extend([
            Polygon(points=[Point(x=0, y=5), Point(x=-3.2, y=11), Point(x=3.2, y=11)],
                    fillStyle=_SOLID, stroke=_BLACK_SOLID_STROKE),
            _text(13, 21 if (el.get("handwheel") or attrs.get("handwheel")) else 14, "FC", size=5.5),
        ])
    elif fa == "FO":
        out.extend([
            Polygon(points=[Point(x=0, y=18), Point(x=-3.2, y=12), Point(x=3.2, y=12)],
                    fillStyle=_SOLID, stroke=_BLACK_SOLID_STROKE),
            _text(13, 21 if (el.get("handwheel") or attrs.get("handwheel")) else 14, "FO", size=5.5),
        ])
    elif fa == "FL":
        out.extend([
            _poly([(-4.5, 10.5), (4.5, 10.5)], stroke=_INST_STROKE),
            _poly([(-4.5, 13.5), (4.5, 13.5)], stroke=_INST_STROKE),
            _text(13, 21 if (el.get("handwheel") or attrs.get("handwheel")) else 14, "FL", size=5.5),
        ])
    return out


def _build_relief_valve(el: dict):
    out = [
        _white_polyg([(-14, 0), (0, 0), (-14, -10)]),
        _white_polyg([(14, 0), (0, 0), (14, -10)]),
        _polyg([(-14, -10), (-14, 0), (0, 0)]),
        _polyg([(14, -10), (14, 0), (0, 0)]),
        _poly([(0, 0), (0, 6)]),
        _poly([(0, 6), (-5, 9), (5, 12), (-5, 15), (5, 18), (0, 21)], stroke=_INST_STROKE),
        _poly([(0, 21), (0, 24)]),
        _poly([(-7, 24), (7, 24)]),
    ]
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    set_p = el.get("set_pressure") or attrs.get("set_pressure")
    if set_p not in (None, ""):
        out.append(_text(24, 12, str(set_p), size=5.5))
    return out


def _build_interlock(el: dict):
    diamond = [(0, 16), (16, 0), (0, -16), (-16, 0)]
    tag = str(el.get("tag") or "I").strip() or "I"
    out = [
        _white_polyg(diamond),
        _polyg(diamond, stroke=_INST_STROKE),
        _text(0, 0, tag[:7], size=6.2 if len(tag) > 3 else 7.5),
    ]
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    sil = el.get("sil") or attrs.get("sil")
    if sil not in (None, ""):
        s_txt = str(sil).strip()
        if s_txt.isdigit():
            s_txt = f"SIL {s_txt}"
        out.append(_text(22, -10, s_txt, size=5.0))
    return out


def _bowtie():
    left = [(-14, -10), (-14, 10), (0, 0)]
    right = [(14, -10), (14, 10), (0, 0)]
    return [
        _white_polyg(left),
        _white_polyg(right),
        _polyg(left),
        _polyg(right),
    ]


_TAG_RE = re.compile(
    r"^\s*([A-Za-z]{1,5})\s*[-_ ]?\s*(\d{1,5}[A-Za-z]?(?:/[A-Za-z0-9]{1,3})?)(?:\b|\s|$)"
)


def instrument_text(tag: str) -> tuple[str, str]:
    """Split an instrument tag into ISA-5.1 function letters and loop number.

    'PIC 1101' / 'PIC-1101' / 'FIC_101' -> ('PIC', '1101'); 'AT-1103 O2' ->
    ('AT', '1103'); 'PSHH-1108A/B' -> ('PSHH', '1108A/B'); anything unparseable
    still retains readable text so a bubble never renders blank.
    """
    raw = (tag or "").strip()
    if not raw:
        return ("", "")
    m = _TAG_RE.match(raw)
    if m:
        return m.group(1).upper(), m.group(2)
    parts = re.split(r"[\s\-_]+", raw, maxsplit=1)
    if len(parts) == 2 and parts[0]:
        return parts[0][:6].upper(), parts[1][:7].upper()
    return (raw[:6].upper(), "")


def _resolve_location(kind: str, el: dict, func: str) -> str:
    loc = str(el.get("location") or "").strip().lower()
    if loc in INSTRUMENT_LOCATIONS:
        return loc
    if func.upper().startswith(("BMS", "SIS", "ESD")):
        return "sis"
    if kind in ("transmitter", "indicator", "analyzer"):
        return "field"
    if kind == "controller":
        return "dcs"
    return "panel"


def _bubble(func: str, loop: str, location: str = "panel", el: dict | None = None):
    """ISA-5.1 instrument bubble with location symbol, white mask, and optional alarms/SIL."""
    if location in ("dcs", "dcs_aux"):
        out = [
            _white_rect(-16, -16, 16, 16),
            _rect(-16, -16, 16, 16, stroke=_INST_STROKE),
            _ellipse(0, 0, 16, 16, stroke=_INST_STROKE),
        ]
    elif location in ("sis", "sis_aux"):
        diamond = [(0, 16), (16, 0), (0, -16), (-16, 0)]
        out = [
            _white_rect(-16, -16, 16, 16),
            _rect(-16, -16, 16, 16, stroke=_INST_STROKE),
            _polyg(diamond, stroke=_INST_STROKE),
        ]
    elif location == "computer":
        hex_pts = [(16, 0), (8, 14), (-8, 14), (-16, 0), (-8, -14), (8, -14)]
        out = [_white_polyg(hex_pts), _polyg(hex_pts, stroke=_INST_STROKE)]
    else:
        out = [_white_ellipse(0, 0, 16, 16), _ellipse(0, 0, 16, 16, stroke=_INST_STROKE)]

    if location == "local_panel":
        out.append(_poly([(-15.5, 1.3), (15.5, 1.3)], stroke=_INST_STROKE))
        out.append(_poly([(-15.5, -1.3), (15.5, -1.3)], stroke=_INST_STROKE))
    elif location in ("aux", "dcs_aux", "sis_aux"):
        out.append(_poly([(-15.5, 0.0), (15.5, 0.0)], stroke=_INST_DASH))
    elif location in ("panel", "dcs", "sis", "computer"):
        out.append(_poly([(-15.5, 0.0), (15.5, 0.0)], stroke=_INST_STROKE))

    if func and loop:
        out += [_text(0, 5.2, func, size=6.2), _text(0, -5.2, loop, size=6.2)]
    elif func:
        y_off = 0.0 if location == "field" else 5.2
        out.append(_text(0, y_off, func, size=8.0 if location == "field" else 6.5))
    elif loop:
        y_off = 0.0 if location == "field" else -5.2
        out.append(_text(0, y_off, loop, size=8.0 if location == "field" else 6.5))

    if el:
        attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
        alarms = el.get("alarms") or attrs.get("alarms")
        if alarms:
            al_txt = "/".join(str(a) for a in alarms) if isinstance(alarms, list) else str(alarms)
            out.append(_text(29, 12, al_txt[:14], size=5.0))
        sil = el.get("sil") or attrs.get("sil")
        if sil not in (None, ""):
            s_txt = str(sil).strip()
            if s_txt.isdigit():
                s_txt = f"SIL {s_txt}"
            out.append(_text(27, -12, s_txt[:8], size=5.0))
        rng = el.get("range") or el.get("setpoint") or attrs.get("range") or attrs.get("setpoint")
        if rng not in (None, ""):
            out.append(_text(0, -23, str(rng)[:18], size=4.8))
    return out


def _bubble_for(el: dict, default: str = "", kind: str = "instrument"):
    func, loop = instrument_text(el.get("tag") or "")
    eff_func = func or default
    loc = _resolve_location(kind, el, eff_func)
    return _bubble(eff_func, loop, location=loc, el=el)


def _build_level_gauge(el: dict):
    tag = str(el.get("tag") or "LG").strip()
    return [
        _white_rect(-5, -24, 5, 24),
        _rect(-5, -24, 5, 24, stroke=_INST_STROKE),
        _poly([(-5, 0), (5, 0)], stroke=_INST_STROKE),
        _poly([(-8, 18), (8, 18)], stroke=_INST_STROKE),
        _poly([(-8, -18), (8, -18)], stroke=_INST_STROKE),
        _text(18, 0, tag, size=6.0),
    ]


def _build_fg_detector(el: dict, default_fn: str):
    func, loop = instrument_text(el.get("tag") or "")
    eff = func or default_fn
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    hex_pts = [(16, 0), (8, 14), (-8, 14), (-16, 0), (-8, -14), (8, -14)]
    out = [
        _white_polyg(hex_pts),
        _polyg(hex_pts, stroke=_INST_STROKE),
        _poly([(-15.5, 0.0), (15.5, 0.0)], stroke=_INST_STROKE),
        _text(0, 5.0, eff, size=6.0),
    ]
    if loop:
        out.append(_text(0, -5.0, loop, size=6.0))
    gas = el.get("gas") or attrs.get("measured_property")
    if gas:
        out.append(_text(0, -21, str(gas)[:10], size=5.0))
    return out


def _build_manual_call_point(el: dict):
    tag = str(el.get("tag") or "MAC").strip()
    return [
        _white_rect(-13, -13, 13, 13),
        _rect(-13, -13, 13, 13, stroke=_INST_STROKE),
        _ellipse(0, 0, 5, 5, stroke=_INST_STROKE),
        _text(0, -20, tag, size=5.8),
    ]


def _build_beacon_horn(el: dict):
    tag = str(el.get("tag") or "XA").strip()
    return [
        _white_rect(-13, -10, 13, 14),
        _rect(-13, -10, 13, 2, stroke=_INST_STROKE),
        _polyg(_dome_pts(0, 2, 7, 11), stroke=_INST_STROKE),
        _polyg([(13, -8), (22, -13), (22, 1), (13, -4)], stroke=_INST_STROKE),
        _text(0, -18, tag, size=5.8),
    ]


# kind -> spec. "build" is a zero-arg callable returning primitives;
# "nozzles" maps nozzle key -> (dx, dy); "label" is the tag offset.
SYMBOLS = {
    # ── equipment (process) ────────────────────────────────────────────────
    "tank": {
        "category": "equipment",
        "build": lambda: [_polyg([(-40, 0), (40, 0), (40, 90), (-40, 90)]),
                          _ellipse(0, 90, 40, 12)],
        "nozzles": {"N1": (0, 0), "N2": (0, 102)},
        "label": (0, 118),
        "description": "vertical storage tank, origin at bottom-center",
    },
    "pump": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 30, 30),
            _ellipse(0, 0, 30, 30),
            _polyg([(-14, -15), (-14, 15), (22, 0)], stroke=_INST_STROKE),
            _poly([(-16, -26), (-26, -40)]),
            _poly([(16, -26), (26, -40)]),
            _poly([(-30, -40), (30, -40)]),
        ],
        "nozzles": {"S": (-30, 0), "D": (30, 0)},
        "label": (0, -52),
        "description": "centrifugal pump (ISO directional casing & pedestal)",
    },
    "heat_exchanger": {
        "category": "equipment",
        "build": lambda: [_polyg([(-50, -20), (50, -20), (50, 20), (-50, 20)]),
                          _poly([(-50, -10), (50, 10)])],
        "nozzles": {"SI": (-50, 10), "SO": (50, 10), "TI": (-50, -10), "TO": (50, -10)},
        "label": (0, 34),
        "description": "shell & tube exchanger; SI/SO shell side, TI/TO tube side",
    },
    "column": {
        "category": "equipment",
        "takes_element": True,
        "build": _build_column,
        "nozzles": {"BOTTOM": (0, 0), "TOP": (0, 140), "FEED": (25, 70)},
        "label": (0, 155),
        "description": "distillation column / tower with dished heads & optional internals (trays|packed|demister)",
    },
    "compressor": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-32, -24), (32, -12), (32, 12), (-32, 24)]),
            _polyg([(-32, -24), (32, -12), (32, 12), (-32, 24)]),
            _poly([(-20, -10), (20, -5)], stroke=_INST_STROKE),
            _poly([(-20, 10), (20, 5)], stroke=_INST_STROKE),
        ],
        "nozzles": {"S": (-32, 0), "D": (32, 0)},
        "label": (0, -36),
        "description": "compressor (ISO converging trapezoid), suction S / discharge D",
    },
    "vessel_vertical": {
        "category": "equipment",
        "build": lambda: [_rect(-22, 0, 22, 80), _ellipse(0, 80, 22, 8),
                          _ellipse(0, 0, 22, 8)],
        "nozzles": {"TOP": (0, 88), "BOTTOM": (0, 0), "FEED": (-22, 50)},
        "label": (0, 100),
        "description": "vertical process drum/vessel with dished heads",
    },
    "vessel_horizontal": {
        "category": "equipment",
        "build": lambda: _dished_horiz_drum(-40, 40, -18, 18, 8),
        "nozzles": {"L": (-48, 0), "R": (48, 0), "TOP": (0, 18), "BOTTOM": (0, -18)},
        "label": (0, 36),
        "description": "horizontal drum/separator with dished heads",
    },
    "air_cooler": {
        "category": "equipment",
        "build": lambda: [_rect(-40, -14, 40, 14), _ellipse(0, 0, 12, 12),
                          _poly([(-12, 0), (12, 0)]), _poly([(0, -12), (0, 12)])],
        "nozzles": {"I": (-40, 0), "O": (40, 0)},
        "label": (0, 30),
        "description": "air-cooled heat exchanger (fin-fan)",
    },
    "fired_heater": {
        "category": "equipment",
        "takes_element": True,
        "build": _build_fired_heater,
        "nozzles": {
            "IN": (-30, 0), "OUT": (30, 0), "STACK": (0, 62),
            "FUEL": (-14, -40), "AIR": (14, -40), "PILOT": (0, -40),
        },
        "label": (0, -52),
        "description": "fired heater / furnace (style: box|cabin|cylindrical); "
                       "IN/OUT process, STACK flue, FUEL, AIR, PILOT",
    },
    "boiler": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-42, -32, 42, 16),
            _rect(-42, -32, 42, 16),
            _poly([(-26, -24), (-26, 16)], stroke=_INST_STROKE),
            _poly([(-12, -24), (-12, 16)], stroke=_INST_STROKE),
            _poly([(2, -24), (2, 16)], stroke=_INST_STROKE),
            _poly([(16, -24), (16, 16)], stroke=_INST_STROKE),
            _polyg([(-38, -26), (-28, -20), (-38, -14)]),
            *_dished_horiz_drum(-32, 32, 16, 34, 8),
            _poly([(-8, 34), (-8, 52)]),
            _poly([(8, 34), (8, 52)]),
        ],
        "nozzles": {
            "BFW": (-42, 0),
            "STEAM": (40, 25),
            "FUEL": (-42, -20),
            "STACK": (0, 52),
            "BLOWDOWN": (0, -32),
        },
        "label": (0, -46),
        "description": "steam / package boiler with steam drum, tube bank and stack; "
                       "BFW in, STEAM out, FUEL in, STACK flue, BLOWDOWN bottom",
    },
    "reactor": {
        "category": "equipment",
        "build": lambda: [_rect(-24, 0, 24, 70), _ellipse(0, 70, 24, 8),
                          _poly([(0, 70), (0, 84)]), _poly([(-16, 84), (16, 84)]),
                          _poly([(0, 30), (0, 60)])],
        "nozzles": {"TOP": (0, 84), "BOTTOM": (0, 0), "FEED": (-24, 40)},
        "label": (0, 96),
        "description": "stirred reactor (vessel with agitator)",
    },
    "mixer": {
        "category": "equipment",
        "build": lambda: [_ellipse(0, 0, 16, 16), _poly([(-11, -11), (11, 11)]),
                          _poly([(-11, 11), (11, -11)])],
        "nozzles": {"A": (-16, 0), "B": (0, 16), "OUT": (16, 0)},
        "label": (0, 26),
        "description": "in-line mixer / junction: inlets A and B, outlet OUT",
    },
    "splitter": {
        "category": "equipment",
        "build": lambda: [_polyg([(-20, 0), (0, 20), (20, 0), (0, -20)]),
                          _poly([(0, -20), (0, 20)])],
        "nozzles": {"IN": (-20, 0), "A": (20, 14), "B": (20, -14)},
        "label": (0, 30),
        "description": "flow splitter: IN splits to A and B",
    },
    "filter": {
        "category": "equipment",
        "build": lambda: [_rect(-28, -20, 28, 20),
                          _dash([(-28, -20), (28, 20)]),
                          _dash([(-28, 0), (28, 0)])],
        "nozzles": {"IN": (-28, 0), "OUT": (28, 0)},
        "label": (0, 30),
        "description": "filter / strainer vessel",
    },
    "flare": {
        "category": "equipment",
        "takes_element": True,
        "build": _build_flare,
        "nozzles": {"IN": (0, 0), "PILOT": (-12, 16), "PURGE": (12, 16), "ASSIST": (-10, 44)},
        "label": (28, 44),
        "description": "flare stack (style: elevated|enclosed); IN flare gas, PILOT, PURGE, ASSIST",
    },
    "ejector": {
        "category": "equipment",
        "build": lambda: [_poly([(-30, -14), (0, 0), (-30, 14), (-30, -14)]),
                          _poly([(0, -14), (18, -6)]), _poly([(0, 14), (18, 6)]),
                          _poly([(18, -6), (30, 0), (18, 6)])],
        "nozzles": {"MOTIVE": (-30, 0), "SUCTION": (0, 18), "OUT": (30, 0)},
        "label": (0, -26),
        "description": "steam/air ejector: MOTIVE in, SUCTION in, OUT",
    },
    # ── power / utility plant (generation, exhaust, water) ────────────────
    "gas_engine": {
        "category": "equipment",
        "build": lambda: [
            _rect(-45, -25, 45, 25),
            _ellipse(-22, 5, 8, 8), _ellipse(0, 5, 8, 8), _ellipse(22, 5, 8, 8),
            _poly([(-30, -14), (30, -14)]),
        ],
        "nozzles": {"FUEL": (-45, 15), "AIR": (-45, -15), "EXHAUST": (45, 18),
                    "COOL_IN": (-20, -25), "COOL_OUT": (20, -25), "POWER": (45, -15)},
        "label": (0, 40),
        "description": "reciprocating gas engine / genset driver: FUEL and AIR in, "
                       "EXHAUST out, COOL_IN/COOL_OUT jacket water, POWER shaft out",
    },
    "generator": {
        "category": "equipment",
        "build": lambda: [_ellipse(0, 0, 30, 30), _text(0, 0, "G", size=16.0)],
        "nozzles": {"POWER": (-30, 0), "OUT": (30, 0)},
        "label": (0, 44),
        "description": "AC generator: POWER shaft in, OUT electrical out",
    },
    "exhaust_stack": {
        "category": "equipment",
        "build": lambda: [_polyg([(-14, 0), (14, 0), (9, 70), (-9, 70)]),
                          _dash([(-6, 82), (4, 88)]), _dash([(-2, 82), (8, 88)])],
        "nozzles": {"IN": (0, 0)},
        "label": (0, 96),
        "description": "exhaust stack / chimney: IN flue gas at the base",
    },
    "scr_catalyst_bed": {
        "category": "equipment",
        "build": lambda: [_rect(-25, 0, 25, 60),
                          _dash([(-25, 20), (25, 20)]), _dash([(-25, 30), (25, 30)]),
                          _dash([(-25, 40), (25, 40)])],
        "nozzles": {"IN": (0, 0), "OUT": (0, 60)},
        "label": (0, 72),
        "description": "SCR / catalyst bed (fixed bed): IN bottom, OUT top",
    },
    "dry_radiator": {
        "category": "equipment",
        "build": lambda: [_rect(-40, -20, 40, 20),
                          _poly([(-30, -20), (-30, 20)]), _poly([(-20, -20), (-20, 20)]),
                          _poly([(20, -20), (20, 20)]), _poly([(30, -20), (30, 20)]),
                          _ellipse(0, 0, 13, 13),
                          _poly([(-8, -8), (8, 8)]), _poly([(-8, 8), (8, -8)])],
        "nozzles": {"IN": (-40, 0), "OUT": (40, 0)},
        "label": (0, 32),
        "description": "dry radiator / air-cooled cooler (fin-fan bank): IN and OUT coolant",
    },
    "basin": {
        "category": "equipment",
        "build": lambda: [_polyg([(-45, 0), (45, 0), (38, 25), (-38, 25)]),
                          _dash([(-36, 12), (36, 12)])],
        "nozzles": {"IN": (-40, 8), "OUT": (40, 8)},
        "label": (0, 38),
        "description": "detention pond / open basin: IN and OUT at the water line",
    },
    "oil_water_separator": {
        "category": "equipment",
        "build": lambda: [_rect(-45, -18, 45, 18),
                          _poly([(10, -18), (10, 8)]),
                          _dash([(-45, 8), (10, 8)]), _dash([(-45, -8), (45, -8)])],
        "nozzles": {"IN": (-45, 4), "OIL": (45, 11), "WATER": (45, -13)},
        "label": (0, 32),
        "description": "oil-water separator (API/CPI type): IN, OIL out, WATER out",
    },
    # ── upstream O&G / LNG / petrochemical / power additions ──────────────
    "three_phase_separator": {
        "category": "equipment",
        "build": lambda: [
            *_dished_horiz_drum(-52, 52, -20, 20, 12),
            _poly([(18, -20), (18, 4)]),
            _white_rect(-6, -34, 14, -19),
            _rect(-6, -34, 14, -20),
            _dash([(-64, 4), (18, 4)]),
            _dash([(-60, -8), (18, -8)]),
        ],
        "nozzles": {"IN": (-64, 0), "GAS": (0, 20), "OIL": (64, 0), "WATER": (4, -34)},
        "label": (0, 34),
        "description": "three-phase production separator with weir & water boot (IN, GAS, OIL, WATER)",
    },
    "deaerator": {
        "category": "equipment",
        "build": lambda: [
            *_dished_horiz_drum(-48, 48, -18, 14, 10),
            _white_rect(-16, 14, 16, 48),
            _rect(-16, 14, 16, 48),
            _dash([(-16, 26), (16, 26)]),
            _dash([(-16, 36), (16, 36)]),
        ],
        "nozzles": {"COND": (-16, 42), "VENT": (0, 48), "LP_STEAM": (-58, -2), "BFW": (0, -18)},
        "label": (0, 62),
        "description": "tray/spray deaerator with dome & storage tank (COND, LP_STEAM, BFW, VENT)",
    },
    "plate_fin_exchanger": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-34, -26, 34, 26),
            _rect(-34, -26, 34, 26),
            _poly([(-34, -12), (34, -12)], stroke=_INST_STROKE),
            _poly([(-34, 0), (34, 0)], stroke=_INST_STROKE),
            _poly([(-34, 12), (34, 12)], stroke=_INST_STROKE),
            _poly([(-22, -26), (-10, 26), (2, -26), (14, 26), (26, -26)], stroke=_INST_STROKE),
        ],
        "nozzles": {"HOT_IN": (-34, 14), "HOT_OUT": (34, 14), "COLD_IN": (34, -14), "COLD_OUT": (-34, -14)},
        "label": (0, 38),
        "description": "plate-fin / cryogenic MCHE multi-stream heat exchanger (HOT_IN/OUT, COLD_IN/OUT)",
    },
    "steam_turbine": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-24, -12), (24, -24), (24, 24), (-24, 12)]),
            _polyg([(-24, -12), (24, -24), (24, 24), (-24, 12)]),
            _poly([(24, 0), (34, 0)]),
            _text(0, 0, "ST", size=8.5),
        ],
        "nozzles": {"IN": (-24, 0), "OUT": (24, 12), "SHAFT": (34, 0)},
        "label": (0, -36),
        "description": "steam turbine (ISO expanding trapezoid): IN steam, OUT exhaust, SHAFT",
    },
    "gas_turbine": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-44, -20), (-12, -10), (-12, 10), (-44, 20)]),
            _polyg([(-44, -20), (-12, -10), (-12, 10), (-44, 20)]),
            _white_polyg([(12, -10), (44, -22), (44, 22), (12, 10)]),
            _polyg([(12, -10), (44, -22), (44, 22), (12, 10)]),
            _white_rect(-12, -12, 12, 16),
            _rect(-12, -12, 12, 16),
            _poly([(-54, 0), (-44, 0)]),
            _poly([(44, 0), (54, 0)]),
            _text(0, 2, "GT", size=8.0),
        ],
        "nozzles": {"AIR": (-54, 0), "FUEL": (0, 16), "EXHAUST": (54, 0), "SHAFT": (-44, -12)},
        "label": (0, -34),
        "description": "gas turbine (compressor + combustor + turbine): AIR, FUEL, EXHAUST, SHAFT",
    },
    "expander": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-22, -10), (22, -22), (22, 22), (-22, 10)]),
            _polyg([(-22, -10), (22, -22), (22, 22), (-22, 10)]),
            _poly([(22, 0), (32, 0)]),
            _text(0, 0, "EXP", size=7.5),
        ],
        "nozzles": {"IN": (-22, 0), "OUT": (22, 12), "SHAFT": (32, 0)},
        "label": (0, -34),
        "description": "cryogenic turboexpander: IN high-P gas, OUT cold gas, SHAFT",
    },
    "hrsg": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-50, -24, 50, 24),
            _rect(-50, -24, 50, 24),
            _poly([(-34, -18), (-26, 18), (-18, -18), (-10, 18)], stroke=_INST_STROKE),
            _poly([(-2, -18), (6, 18), (14, -18), (22, 18)], stroke=_INST_STROKE),
            *_dished_horiz_drum(-20, 20, 28, 44, 6),
            _poly([(-8, 24), (-8, 28)], stroke=_INST_STROKE),
            _poly([(8, 24), (8, 28)], stroke=_INST_STROKE),
            _poly([(30, 24), (30, 54)]),
            _poly([(44, 24), (44, 54)]),
        ],
        "nozzles": {
            "EXHAUST_IN": (-50, 0), "STACK": (37, 54), "BFW": (-28, -24),
            "STEAM": (0, 44), "FUEL": (-42, -24), "BLOWDOWN": (20, -24),
        },
        "label": (0, -38),
        "description": "heat recovery steam generator (HRSG): EXHAUST_IN, STEAM, BFW, FUEL, BLOWDOWN, STACK",
    },
    "cooling_tower": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-28, -26), (28, -26), (18, 26), (-18, 26)]),
            _polyg([(-28, -26), (28, -26), (18, 26), (-18, 26)]),
            _dash([(-20, 8), (20, 8)]),
            _dash([(-25, -16), (25, -16)]),
        ],
        "nozzles": {"HOT_IN": (-22, 10), "COLD_OUT": (28, -20), "MAKEUP": (-28, -20), "BLOWDOWN": (0, -26)},
        "label": (0, 38),
        "description": "induced-draft / hyperbolic cooling tower: HOT_IN, COLD_OUT, MAKEUP, BLOWDOWN",
    },
    "condenser": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-34, -18, 34, 18),
            _rect(-34, -18, 34, 18),
            _poly([(-12, 18), (-16, 30), (16, 30), (12, 18)]),
            _poly([(-34, -6), (34, -6)], stroke=_INST_STROKE),
            _poly([(-34, 6), (34, 6)], stroke=_INST_STROKE),
        ],
        "nozzles": {"STEAM_IN": (0, 30), "COND_OUT": (0, -18), "CW_IN": (-34, 0), "CW_OUT": (34, 0)},
        "label": (0, -32),
        "description": "surface condenser: STEAM_IN top, COND_OUT bottom, CW_IN/CW_OUT tubes",
    },
    "fan": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 18, 18),
            _ellipse(0, 0, 18, 18),
            _poly([(0, 18), (24, 18), (24, 6), (15, 6)]),
            _poly([(-10, -10), (10, 10)], stroke=_INST_STROKE),
            _poly([(-10, 10), (10, -10)], stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-18, 0), "OUT": (24, 12)},
        "label": (0, -30),
        "description": "centrifugal fan / blower (FD/ID/PA fan): IN suction, OUT tangential discharge",
    },
    "adsorber": {
        "category": "equipment",
        "build": lambda: [
            *_dished_vert_column(-20, 20, 0, 100, 10),
            _poly([(-20, 20), (20, 80)], stroke=_INST_STROKE),
            _poly([(-20, 80), (20, 20)], stroke=_INST_STROKE),
            _dash([(-20, 20), (20, 20)]),
            _dash([(-20, 80), (20, 80)]),
        ],
        "nozzles": {"IN": (0, 100), "OUT": (0, 0), "REGEN_IN": (-20, 20), "REGEN_OUT": (20, 80)},
        "label": (0, 114),
        "description": "packed adsorber / mole-sieve dehydration bed: IN, OUT, REGEN_IN, REGEN_OUT",
    },
    "pig_launcher": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-46, -18), (18, -18), (44, -10), (44, 10), (18, 18), (-46, 18)]),
            _polyg([(-46, -18), (18, -18), (44, -10), (44, 10), (18, 18), (-46, 18)]),
            _poly([(-52, -16), (-46, -16), (-46, 16), (-52, 16)]),
        ],
        "nozzles": {"IN": (44, 0), "OUT": (-46, 0), "KICKER": (-20, 18), "DRAIN": (0, -18)},
        "label": (0, 32),
        "description": "pipeline pig launcher / receiver barrel with reducer & quick-opening closure",
    },
    # ── rotating mechanical additions ──────────────────────────────────────
    "reciprocating_pump": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-22, -16, 14, 16),
            _rect(-22, -16, 14, 16),
            _poly([(-30, 0), (-22, 0)]),
            _poly([(14, 0), (30, 0)]),
            _poly([(-4, -16), (-4, 16)], stroke=_INST_STROKE),
            _poly([(-4, 0), (24, 0)], stroke=_INST_STROKE),
            _poly([(24, -10), (24, 10)], stroke=_INST_STROKE),
        ],
        "nozzles": {"S": (-30, 0), "D": (30, 0)},
        "label": (0, -28),
        "description": "reciprocating plunger/piston pump: suction S, discharge D",
    },
    "diaphragm_pump": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 22, 22),
            _ellipse(0, 0, 22, 22),
            _poly([(0, -22), (6, -8), (6, 8), (0, 22)], stroke=_INST_STROKE),
            _poly([(-26, 0), (-22, 0)]),
            _poly([(22, 0), (26, 0)]),
        ],
        "nozzles": {"S": (-26, 0), "D": (26, 0)},
        "label": (0, -34),
        "description": "diaphragm metering/dosing pump: suction S, discharge D",
    },
    "rotary_pump": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 24, 24),
            _ellipse(0, 0, 24, 24),
            _ellipse(-7, 0, 8, 8, stroke=_INST_STROKE),
            _ellipse(7, 0, 8, 8, stroke=_INST_STROKE),
            _poly([(-28, 0), (-24, 0)]),
            _poly([(24, 0), (28, 0)]),
        ],
        "nozzles": {"S": (-28, 0), "D": (28, 0)},
        "label": (0, -36),
        "description": "rotary gear/screw positive-displacement pump: S, D",
    },
    "submersible_pump": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, -14, 18, 18),
            _ellipse(0, -14, 18, 18),
            _polyg([(-8, -22), (-8, -6), (12, -14)], stroke=_INST_STROKE),
            _poly([(0, 4), (0, 30)]),
            _poly([(0, 24), (22, 24)]),
        ],
        "nozzles": {"S": (0, -32), "D": (22, 24)},
        "label": (0, 42),
        "description": "vertical / submerged cryogenic in-tank pump: suction S, discharge D",
    },
    "reciprocating_compressor": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-24, -18, 18, 18),
            _rect(-24, -18, 18, 18),
            _poly([(-8, -18), (-8, 18)], stroke=_INST_STROKE),
            _poly([(-8, 0), (28, 0)], stroke=_INST_STROKE),
            _poly([(28, -14), (28, 14)]),
            _poly([(-32, 0), (-24, 0)]),
            _poly([(18, 0), (32, 0)]),
        ],
        "nozzles": {"S": (-32, 0), "D": (32, 0)},
        "label": (0, -30),
        "description": "reciprocating piston compressor (gas lift / BOG): S, D",
    },
    "screw_compressor": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-32, -22), (32, -12), (32, 12), (-32, 22)]),
            _polyg([(-32, -22), (32, -12), (32, 12), (-32, 22)]),
            _ellipse(-8, 0, 8, 8, stroke=_INST_STROKE),
            _ellipse(8, 0, 6, 6, stroke=_INST_STROKE),
        ],
        "nozzles": {"S": (-32, 0), "D": (32, 0)},
        "label": (0, -34),
        "description": "rotary twin-screw compressor (VRU / fuel gas): S, D",
    },
    "blower": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-22, -16, 22, 16),
            _rect(-22, -16, 22, 16),
            _ellipse(-8, 0, 8, 8, stroke=_INST_STROKE),
            _ellipse(8, 0, 8, 8, stroke=_INST_STROKE),
            _poly([(-26, 0), (-22, 0)]),
            _poly([(22, 0), (26, 0)]),
        ],
        "nozzles": {"S": (-26, 0), "D": (26, 0)},
        "label": (0, -28),
        "description": "positive-displacement / Roots rotary blower: S, D",
    },
    "motor_driver": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 18, 18),
            _ellipse(0, 0, 18, 18),
            _text(0, 0, "M", size=11.0),
        ],
        "nozzles": {"SHAFT": (18, 0)},
        "label": (0, -28),
        "description": "electric motor driver (coupled to pump/compressor): SHAFT",
    },
    "gearbox": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-16, -12, 16, 12),
            _rect(-16, -12, 16, 12),
            _ellipse(-5, 0, 6, 6, stroke=_INST_STROKE),
            _ellipse(6, 0, 4, 4, stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-16, 0), "OUT": (16, 0)},
        "label": (0, -22),
        "description": "speed-increasing / reduction gearbox: IN shaft, OUT shaft",
    },
    "centrifuge": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-28, -20, 28, 20),
            _rect(-28, -20, 28, 20),
            _polyg([(-18, 12), (18, 12), (8, -14), (-8, -14)], stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-28, 12), "LIQUID": (28, 12), "SOLIDS": (0, -20)},
        "label": (0, 32),
        "description": "filtering / decanter centrifuge: IN, LIQUID, SOLIDS",
    },
    # ── static equipment additions ─────────────────────────────────────────
    "kettle_reboiler": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-48, -14), (-10, -14), (2, -24), (48, -24), (48, 24), (2, 24), (-10, 14), (-48, 14)]),
            _polyg([(-48, -14), (-10, -14), (2, -24), (48, -24), (48, 24), (2, 24), (-10, 14), (-48, 14)]),
            _poly([(26, -24), (26, -4)]),
            _poly([(-48, 6), (8, 6), (14, 0), (8, -6), (-48, -6)], stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-48, -14), "VAPOR": (16, 24), "LIQUID": (48, -14),
                    "HEAT_IN": (-48, 6), "HEAT_OUT": (-48, -6)},
        "label": (0, 36),
        "description": "TEMA K-type kettle reboiler with weir & U-tube bundle",
    },
    "spiral_exchanger": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 24, 24),
            _ellipse(0, 0, 24, 24),
            _ellipse(0, 0, 16, 16, stroke=_INST_STROKE),
            _ellipse(0, 0, 8, 8, stroke=_INST_STROKE),
        ],
        "nozzles": {"HOT_IN": (-24, 8), "HOT_OUT": (24, -8), "COLD_IN": (24, 8), "COLD_OUT": (-24, -8)},
        "label": (0, 36),
        "description": "spiral plate heat exchanger: HOT_IN/OUT, COLD_IN/OUT",
    },
    "double_pipe_exchanger": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-44, -14, 44, 14),
            _rect(-44, 2, 44, 14),
            _rect(-44, -14, 44, -2),
            _poly([(44, 8), (52, 8), (52, -8), (44, -8)]),
        ],
        "nozzles": {"HOT_IN": (-44, 8), "HOT_OUT": (-44, -8), "COLD_IN": (44, -8), "COLD_OUT": (44, 8)},
        "label": (0, 26),
        "description": "double-pipe hairpin heat exchanger",
    },
    "spherical_tank": {
        "category": "equipment",
        "build": lambda: [
            _white_ellipse(0, 0, 32, 32),
            _ellipse(0, 0, 32, 32),
            _dash([(-31, 0), (31, 0)]),
            _poly([(-24, -21), (-28, -38)]),
            _poly([(24, -21), (28, -38)]),
        ],
        "nozzles": {"TOP": (0, 32), "BOTTOM": (0, -32), "IN": (-32, 0), "OUT": (32, 0)},
        "label": (0, 44),
        "description": "pressurized Horton sphere (LPG / ethylene storage)",
    },
    "floating_roof_tank": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-40, 0, 40, 86),
            _poly([(-40, 86), (-40, 0), (40, 0), (40, 86)]),
            _rect(-38, 62, 38, 70),
            _poly([(-38, 62), (0, 48), (38, 62)], stroke=_INST_STROKE),
        ],
        "nozzles": {"N1": (0, 0), "N2": (40, 14), "IN": (-40, 14)},
        "label": (0, 98),
        "description": "API 650 external floating-roof storage tank",
    },
    "cyclone": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-22, 24), (22, 24), (22, 60), (-22, 60), (-22, 24)]),
            _polyg([(-22, 24), (22, 24), (0, -24)]),
            _rect(-22, 24, 22, 60),
            _poly([(0, 60), (0, 30)], stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-22, 46), "GAS": (0, 60), "SOLIDS": (0, -24)},
        "label": (0, 72),
        "description": "gas-solid / hydrocyclone separator: IN, GAS, SOLIDS",
    },
    "silo": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-24, 24), (24, 24), (24, 88), (0, 102), (-24, 88)]),
            _polyg([(-24, 24), (24, 24), (0, -10)]),
            _rect(-24, 24, 24, 88),
            _polyg([(-24, 88), (24, 88), (0, 102)]),
        ],
        "nozzles": {"IN": (0, 102), "OUT": (0, -10)},
        "label": (0, 114),
        "description": "catalyst / polymer storage silo & hopper: IN, OUT",
    },
    "dryer": {
        "category": "equipment",
        "build": lambda: [
            *_dished_horiz_drum(-36, 36, -18, 18, 8),
            _poly([(-26, -10), (26, -10)], stroke=_INST_STROKE),
            _poly([(-26, 10), (26, 10)], stroke=_INST_STROKE),
            _dash([(-20, 0), (20, 0)]),
        ],
        "nozzles": {"IN": (-44, 0), "OUT": (44, 0), "VENT": (0, 18)},
        "label": (0, 32),
        "description": "rotary / heated-surface dryer: IN, OUT, VENT",
    },
    "ko_drum": {
        "category": "equipment",
        "build": lambda: [
            *_dished_vert_column(-24, 24, 0, 96, 10),
            _rect(-22, 66, 22, 76, stroke=_INST_STROKE),
            _poly([(-22, 66), (22, 76)], stroke=_INST_STROKE),
            _poly([(-22, 76), (22, 66)], stroke=_INST_STROKE),
        ],
        "nozzles": {"IN": (-24, 40), "GAS": (0, 96), "LIQUID": (0, 0)},
        "label": (0, 110),
        "description": "vertical knockout drum / gas scrubber with demister pad",
    },
    # ── static fired / combustion & ACMV plant ──────────────────────────────
    "burner": {
        "category": "equipment",
        "build": lambda: [
            _white_polyg([(-22, -14), (10, -8), (10, 8), (-22, 14)]),
            _polyg([(-22, -14), (10, -8), (10, 8), (-22, 14)]),
            _polyg([(10, -7), (22, 0), (10, 7)], stroke=_INST_STROKE),
        ],
        "nozzles": {"FUEL": (-22, 6), "AIR": (-22, -6), "OUT": (22, 0)},
        "label": (0, -24),
        "description": "burner assembly (gas/oil/duct burner): FUEL, AIR, OUT",
    },
    "electric_heater": {
        "category": "equipment",
        "build": lambda: [
            *_dished_horiz_drum(-28, 28, -16, 16, 8),
            _poly([(-20, 0), (-14, 9), (-8, -9), (-2, 9), (4, -9), (10, 9), (16, -9), (20, 0)], stroke=_INST_STROKE),
            _white_rect(-8, 16, 8, 26),
            _rect(-8, 16, 8, 26, stroke=_INST_STROKE),
            _text(0, 21, "E", size=6.0),
        ],
        "nozzles": {"IN": (-36, 0), "OUT": (36, 0), "POWER": (0, 26)},
        "label": (0, -28),
        "description": "electric process / regeneration heater: IN, OUT, POWER",
    },
    "incinerator": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-44, -22, 44, 22),
            _rect(-44, -22, 44, 22),
            _dash([(-38, -16), (26, -16), (26, 16), (-38, 16), (-38, -16)]),
            _polyg([(-44, -10), (-30, 0), (-44, 10)], stroke=_INST_STROKE),
            _poly([(26, 22), (26, 48)]),
            _poly([(42, 22), (42, 48)]),
        ],
        "nozzles": {"IN": (-44, 8), "FUEL": (-44, -8), "AIR": (-30, -22), "STACK": (34, 48)},
        "label": (0, -36),
        "description": "thermal oxidizer / waste incinerator with refractory & stack",
    },
    "waste_heat_boiler": {
        "category": "equipment",
        "build": lambda: [
            *_dished_horiz_drum(-36, 36, -20, 20, 8),
            _poly([(-36, -8), (36, -8)], stroke=_INST_STROKE),
            _poly([(-36, 0), (36, 0)], stroke=_INST_STROKE),
            _poly([(-36, 8), (36, 8)], stroke=_INST_STROKE),
            _white_rect(-14, 20, 14, 38),
            _rect(-14, 20, 14, 38),
            _dash([(-14, 29), (14, 29)]),
        ],
        "nozzles": {"GAS_IN": (-44, 0), "GAS_OUT": (44, 0), "BFW": (-20, -22), "STEAM": (0, 38), "BLOWDOWN": (20, -22)},
        "label": (0, -34),
        "description": "shell-and-tube waste heat boiler (WHB): GAS_IN/OUT, BFW, STEAM, BLOWDOWN",
    },
    "indirect_bath_heater": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-42, -24, 42, 24),
            _rect(-42, -24, 42, 24),
            _dash([(-42, 16), (42, 16)]),
            _poly([(-42, 8), (-20, 8), (-12, 13), (-4, 3), (4, 13), (12, 3), (20, 8), (42, 8)], stroke=_INST_STROKE),
            _poly([(-42, -12), (32, -12), (32, 46)]),
            _poly([(24, 24), (24, 46)]),
            _poly([(40, 24), (40, 46)]),
        ],
        "nozzles": {"IN": (-42, 8), "OUT": (42, 8), "FUEL": (-42, -12), "STACK": (32, 46)},
        "label": (0, -36),
        "description": "indirect water/glycol bath line heater with firetube & coil",
    },
    "air_preheater": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-28, -22, 28, 22),
            _rect(-28, -22, 28, 22),
            _ellipse(0, 0, 14, 14, stroke=_INST_STROKE),
            _poly([(-14, 0), (14, 0)], stroke=_INST_STROKE),
            _poly([(0, -14), (0, 14)], stroke=_INST_STROKE),
        ],
        "nozzles": {"FLUE_IN": (-28, 12), "FLUE_OUT": (-28, -12), "AIR_IN": (28, -12), "AIR_OUT": (28, 12)},
        "label": (0, -34),
        "description": "rotary / recuperative combustion-air preheater: FLUE_IN/OUT, AIR_IN/OUT",
    },
    "flare_seal_drum": {
        "category": "equipment",
        "build": lambda: [
            *_dished_vert_column(-30, 30, -34, 34, 10),
            _poly([(0, 44), (0, -16)]),
            _dash([(-30, 4), (30, 4)]),
        ],
        "nozzles": {"IN": (0, 44), "OUT": (30, 30), "WATER_IN": (-30, -10), "DRAIN": (0, -44)},
        "label": (0, -56),
        "description": "API 537 flare liquid water-seal drum with dip leg",
    },
    "chiller": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-40, -24, 40, 26),
            _rect(-40, -24, 40, 26),
            _rect(-34, -20, 34, -4, stroke=_INST_STROKE),
            _rect(-34, 4, 34, 20, stroke=_INST_STROKE),
            _ellipse(0, 0, 8, 8, stroke=_INST_STROKE),
        ],
        "nozzles": {"CHW_IN": (-40, -12), "CHW_OUT": (40, -12), "CW_IN": (-40, 14), "CW_OUT": (40, 14)},
        "label": (0, -36),
        "description": "ACMV chilled-water chiller (evaporator & condenser barrels)",
    },
    "ahu": {
        "category": "equipment",
        "build": lambda: [
            _white_rect(-44, -22, 44, 22),
            _rect(-44, -22, 44, 22),
            _poly([(-34, -18), (-28, 0), (-34, 18)], stroke=_INST_STROKE),
            _rect(-14, -16, 10, 16, stroke=_INST_STROKE),
            _poly([(-14, -16), (10, 16)], stroke=_INST_STROKE),
            _ellipse(26, 0, 11, 11, stroke=_INST_STROKE),
        ],
        "nozzles": {"RA": (-44, 0), "FA": (-30, 22), "SA": (44, 0), "CHW_IN": (-8, -22), "CHW_OUT": (8, -22)},
        "label": (0, -34),
        "description": "air handling unit (AHU) with filter, cooling coil, and supply fan",
    },
    "expansion_tank": {
        "category": "equipment",
        "build": lambda: [
            *_dished_vert_column(-18, 18, -20, 20, 8),
            _dash([(-18, 0), (18, 0)]),
        ],
        "nozzles": {"IN": (0, -28), "VENT": (0, 28)},
        "label": (28, 0),
        "description": "closed diaphragm expansion tank / pressurisation vessel",
    },
    "package_boundary": {
        "category": "boundary",
        "takes_element": True,
        "build": lambda el: [_dash([(0, 0), (float(el.get("w", 120)), 0),
                                    (float(el.get("w", 120)), float(el.get("d", 80))),
                                    (0, float(el.get("d", 80))), (0, 0)])],
        "nozzles": {},
        "label": (0, -8),
        "description": "dashed package / bund boundary: x,y = lower-left corner, "
                       "w x d in drawing units (no process nozzle)",
    },
    # ── valves (inline; mounted via a line's "through") ────────────────────
    "gate_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 22)]),
            _poly([(-7, 22), (7, 22)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "manual gate valve with handwheel (mount via line 'through')",
    },
    "globe_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [_white_ellipse(0, 0, 5, 5), _ellipse(0, 0, 5, 5), _poly([(0, 5), (0, 22)])],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "manual globe valve (mount via line 'through')",
    },
    "check_valve": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-12, -9), (-12, 9), (12, 0)]),
            _polyg([(-12, -9), (-12, 9), (12, 0)]),
            _poly([(12, -9), (12, 9)]),
            _poly([(-14, 0), (-12, 0)]),
            _poly([(12, 0), (14, 0)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "check (non-return) valve (mount via line 'through')",
    },
    "ball_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [_white_ellipse(0, 0, 5.5, 5.5), _ellipse(0, 0, 5.5, 5.5)],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "ball valve (mount via line 'through')",
    },
    "control_valve": {
        "category": "valve",
        "takes_element": True,
        "build": _build_control_valve,
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 50),
        "description": "control valve with diaphragm actuator & optional fail_action (FC|FO|FL)",
    },
    "relief_valve": {
        "category": "valve",
        "takes_element": True,
        "build": _build_relief_valve,
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 34),
        "description": "pressure relief/safety valve (PSV) with spring & optional set_pressure",
    },
    "rupture_disc": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -10, 14, 10),
            _poly([(-14, 0), (-14, -10), (0, 0), (14, -10), (14, 0)]),
            _dash([(-14, 10), (-14, 0)]), _dash([(14, 10), (14, 0)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "rupture disc",
    },
    "blind": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-6, -14, 6, 14),
            _poly([(-14, 0), (14, 0)]),
            _poly([(0, -3), (0, 3)]),
            _white_ellipse(0, 8, 5, 5),
            _ellipse(0, 8, 5, 5),
            Ellipse(center=Point(x=0, y=-8), horizontalSemiAxis=5, verticalSemiAxis=5,
                    fillStyle=_SOLID, stroke=_BLACK_SOLID_STROKE, rotation=0.0),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "figure-8 spectacle blind / spade (flanged isolation)",
    },
    "reducer": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-16, -10), (16, -5), (16, 5), (-16, 10)]),
            _polyg([(-16, -10), (16, -5), (16, 5), (-16, 10)]),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -24),
        "description": "concentric reducer (large end I, small end O)",
    },
    "strainer": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-16, -10, 16, 10),
            _rect(-16, -10, 16, 10),
            _dash([(0, -10), (0, 10)]), _dash([(4, -10), (4, 10)]),
            _dash([(8, -10), (8, 10)]),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -24),
        "description": "in-line strainer with mesh",
    },
    "butterfly_valve": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-10, -12, 10, 12),
            _poly([(-10, -12), (-10, 12)]), _poly([(10, -12), (10, 12)]),
            _ellipse(0, 0, 8, 5), _poly([(0, 5), (0, 20)]),
        ],
        "nozzles": {"I": (-10, 0), "O": (10, 0)},
        "label": (0, 30),
        "description": "butterfly valve",
    },
    "plug_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [_white_rect(-6, -6, 6, 6), _rect(-6, -6, 6, 6), _poly([(0, 6), (0, 20)])],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 30),
        "description": "plug valve",
    },
    "needle_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 20)]),
            _white_polyg([(-9, 20), (9, 20), (0, 32)]),
            _polyg([(-9, 20), (9, 20), (0, 32)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 44),
        "description": "needle valve (fine throttling)",
    },
    "orifice_plate": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-7, -12, 7, 12),
            _poly([(-14, 0), (14, 0)]),
            _poly([(-5, -11), (-5, 11)]),
            _poly([(5, -11), (5, 11)]),
            _poly([(0, -11), (0, -3)]),
            _poly([(0, 3), (0, 11)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 20),
        "description": "flanged orifice plate / restriction orifice (ISO/ISA symbol)",
    },
    "motor_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 14)]),
            _white_ellipse(0, 21, 7, 7),
            _ellipse(0, 21, 7, 7),
            _text(0, 21, "M", size=7.0),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 38),
        "description": "motor-operated valve (MOV): bowtie + M actuator",
    },
    "solenoid_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 14)]),
            _white_rect(-6, 14, 6, 26),
            _rect(-6, 14, 6, 26),
            _text(0, 20, "S", size=7.0),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 36),
        "description": "solenoid / ESD shutdown valve (SOV/XV): bowtie + S actuator",
    },
    "three_way_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _white_polyg([(-10, -14), (10, -14), (0, 0)]),
            _polyg([(-10, -14), (10, -14), (0, 0)]),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "three-way diverting/mixing valve (mount via line 'through')",
    },
    "steam_trap": {
        "category": "valve",
        "build": lambda: [
            _white_ellipse(0, 0, 10, 10),
            _ellipse(0, 0, 10, 10),
            _text(0, 0, "T", size=8.0),
        ],
        "nozzles": {"I": (-10, 0), "O": (10, 0)},
        "label": (0, -20),
        "description": "inline steam trap (condensate discharge)",
    },
    "flame_arrestor": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-12, -10, 12, 10),
            _rect(-12, -10, 12, 10),
            _poly([(-10, -7), (-5, 7), (0, -7), (5, 7), (10, -7)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-12, 0), "O": (12, 0)},
        "label": (0, -20),
        "description": "inline flame / detonation arrestor",
    },
    "silencer": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -10, 14, 10),
            _rect(-14, -10, 14, 10),
            _poly([(-6, -10), (-6, 4)], stroke=_INST_STROKE),
            _poly([(0, -4), (0, 10)], stroke=_INST_STROKE),
            _poly([(6, -10), (6, 4)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -20),
        "description": "inline acoustic silencer / vent muffler",
    },
    # ── primary flow / temp / self-acting instrumentation elements ─────────
    "venturi": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-16, -10), (-5, -5), (5, -5), (16, -10), (16, 10), (5, 5), (-5, 5), (-16, 10)]),
            _polyg([(-16, -10), (-5, -5), (5, -5), (16, -10), (16, 10), (5, 5), (-5, 5), (-16, 10)]),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -20),
        "description": "venturi flow tube (primary flow element, mount via line 'through')",
    },
    "flow_nozzle": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -10, 14, 10),
            _poly([(-6, -10), (-6, 10)]),
            _poly([(6, -10), (6, 10)]),
            _poly([(-14, 0), (-6, 0)]),
            _poly([(6, 0), (14, 0)]),
            _poly([(-6, 9), (4, 4), (-6, -1)], stroke=_INST_STROKE),
            _poly([(-6, -9), (4, -4), (-6, 1)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -20),
        "description": "flow nozzle (ISA/ISO primary differential-pressure flow element)",
    },
    "coriolis_meter": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-16, -12, 16, 12),
            _poly([(-14, -11), (-14, 11)]),
            _poly([(14, -11), (14, 11)]),
            _poly([(-16, 0), (16, 0)]),
            _poly([(-10, 0), (-10, 10), (10, 10), (10, 0)], stroke=_INST_STROKE),
            _poly([(-10, 0), (-10, -10), (10, -10), (10, 0)], stroke=_INST_STROKE),
            _text(0, 0, "M", size=6.0),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -22),
        "description": "Coriolis mass flowmeter (custody/mass flow, mount via 'through')",
    },
    "magnetic_flowmeter": {
        "category": "valve",
        "build": lambda: [
            _white_ellipse(0, 0, 11, 11),
            _poly([(-14, -11), (-14, 11)]),
            _poly([(14, -11), (14, 11)]),
            _poly([(-14, 0), (-11, 0)]),
            _poly([(11, 0), (14, 0)]),
            _ellipse(0, 0, 11, 11),
            _text(0, 0, "M", size=8.0),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -22),
        "description": "electromagnetic flowmeter (Magmeter, mount via 'through')",
    },
    "ultrasonic_meter": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-16, -10, 16, 10),
            _rect(-16, -10, 16, 10),
            _poly([(-12, -10), (12, 10)], stroke=_INST_STROKE),
            _poly([(-12, 10), (12, -10)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -20),
        "description": "ultrasonic / multipath custody flowmeter (mount via 'through')",
    },
    "vortex_meter": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -10, 14, 10),
            _rect(-14, -10, 14, 10),
            _polyg([(-4, -7), (-4, 7), (4, 0)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -20),
        "description": "vortex shedding flowmeter (mount via 'through')",
    },
    "turbine_meter": {
        "category": "valve",
        "build": lambda: [
            _white_ellipse(0, 0, 10, 10),
            _poly([(-14, 0), (-10, 0)]),
            _poly([(10, 0), (14, 0)]),
            _ellipse(0, 0, 10, 10),
            _poly([(-7, -7), (7, 7)], stroke=_INST_STROKE),
            _poly([(-7, 7), (7, -7)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -20),
        "description": "turbine flowmeter (mount via 'through')",
    },
    "rotameter": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-14, -10), (14, -6), (14, 6), (-14, 10)]),
            _polyg([(-14, -10), (14, -6), (14, 6), (-14, 10)]),
            _polyg([(-4, 0), (0, 4), (4, 0), (0, -4)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -20),
        "description": "variable-area rotameter (mount via 'through')",
    },
    "thermowell": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-6, 4), (6, 4), (2, -14), (-2, -14)]),
            _poly([(-10, 0), (10, 0)]),
            _poly([(-6, 4), (6, 4)]),
            _polyg([(-4, 4), (4, 4), (1, -14), (-1, -14)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-10, 0), "O": (10, 0)},
        "label": (0, -24),
        "description": "flanged thermowell / sensor well (TW, mount via 'through')",
    },
    "pressure_regulator": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 22)]),
            _white_polyg(_dome_pts(0, 22, 11, 11)),
            _polyg(_dome_pts(0, 22, 11, 11)),
            _poly([(10, 0), (10, 22), (7, 22)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 44),
        "description": "self-acting pressure regulator / back-pressure valve (PCV/PRV)",
    },
    "choke_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 18)]),
            _white_rect(-6, 18, 6, 26),
            _rect(-6, 18, 6, 26),
            _poly([(-5, 0), (5, 0)], stroke=_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, 36),
        "description": "wellhead / manifold choke valve (mount via 'through')",
    },
    "breather_valve": {
        "category": "valve",
        "build": lambda: [
            _white_polyg([(-12, -10), (12, -10), (0, 0)]),
            _polyg([(-12, 0), (12, 0), (0, 10)]),
            _polyg([(-12, -10), (12, -10), (0, 0)]),
            _poly([(-12, 0), (12, 0)]),
        ],
        "nozzles": {"I": (-12, 0), "O": (12, 0)},
        "label": (0, 22),
        "description": "tank pressure-vacuum breather valve (PVRV / conservation vent)",
    },
    "eccentric_reducer": {
        "category": "valve",
        "takes_element": True,
        "build": _build_eccentric_reducer,
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -26),
        "description": "eccentric reducer (optional flat: top|bottom for FOT/FOB)",
    },
    "conical_strainer": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -11, 14, 11),
            _poly([(-14, -11), (-14, 11)]),
            _poly([(14, -11), (14, 11)]),
            _polyg([(-10, -9), (-10, 9), (12, 0)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -22),
        "description": "temporary conical witch-hat startup strainer",
    },
    "expansion_joint": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-14, -10, 14, 10),
            _poly([(-14, -10), (-14, 10)]),
            _poly([(14, -10), (14, 10)]),
            _poly([(-14, 6), (-8, 11), (-2, 6), (4, 11), (10, 6), (14, 8)], stroke=_INST_STROKE),
            _poly([(-14, -6), (-8, -11), (-2, -6), (4, -11), (10, -6), (14, -8)], stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -22),
        "description": "corrugated metallic bellows expansion joint",
    },
    "flexible_hose": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-16, -8, 16, 8),
            _poly([(-16, -8), (-16, 8)]),
            _poly([(16, -8), (16, 8)]),
            _poly([(-16, 0), (-10, 7), (-2, -7), (6, 7), (12, -5), (16, 0)]),
        ],
        "nozzles": {"I": (-16, 0), "O": (16, 0)},
        "label": (0, -20),
        "description": "flexible hose assembly with end couplings",
    },
    "spacer": {
        "category": "valve",
        "build": lambda: [
            _white_rect(-12, -11, 12, 11),
            _poly([(-4, -11), (-4, 11)]),
            _poly([(4, -11), (4, 11)]),
            _poly([(-12, 0), (-4, 0)]),
            _poly([(4, 0), (12, 0)]),
            _ellipse(0, 0, 4, 7, stroke=_INST_STROKE),
        ],
        "nozzles": {"I": (-12, 0), "O": (12, 0)},
        "label": (0, -22),
        "description": "flanged spacer ring (spool spacer / blind counterpart)",
    },
    "drain_vent": {
        "category": "valve",
        "takes_element": True,
        "build": _build_drain_vent,
        "nozzles": {"I": (-12, 0), "O": (12, 0)},
        "label": (0, -26),
        "description": "inline low-point drain or high-point vent (orientation: down|up)",
    },
    "damper": {
        "category": "valve",
        "takes_element": True,
        "build": _build_damper,
        "nozzles": {"I": (-14, 0), "O": (14, 0)},
        "label": (0, -24),
        "description": "flue-gas / duct louver damper (actuator?: motor|pneumatic|fire|manual)",
    },
    "balancing_valve": {
        "category": "valve",
        "build": lambda: _bowtie() + [
            _poly([(0, 0), (0, 16)]),
            _poly([(-6, 16), (6, 16)]),
            _ellipse(0, 0, 3.5, 3.5),
        ],
        "nozzles": {"I": (-12, 0), "O": (12, 0)},
        "label": (0, -22),
        "description": "ACMV double-regulating / PICV balancing valve",
    },
    # ── instruments / annotations ──────────────────────────────────────────
    # The tag IS the bubble: function letters over the loop number (ISA-5.1),
    # parsed from the tag, so 'PIC 1101' renders PIC / 1101 inside the circle.
    "instrument": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _bubble_for(el, kind="instrument"),
        "nozzles": {},
        "label": (0, 22),
        "description": "generic instrument bubble; the tag renders inside "
                       "(function letters over loop number; optional 'location': field|panel|dcs|sis|aux)",
    },
    "transmitter": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _bubble_for(el, "T", kind="transmitter"),
        "nozzles": {},
        "label": (0, 22),
        "description": "field transmitter bubble; tag e.g. TT-101 renders TT / 101 inside",
    },
    "controller": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _bubble_for(el, "C", kind="controller"),
        "nozzles": {},
        "label": (0, 22),
        "description": "controller bubble (DCS shared display by default); tag e.g. PIC-1101 renders PIC / 1101 inside",
    },
    "indicator": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _bubble_for(el, "I", kind="indicator"),
        "nozzles": {},
        "label": (0, 22),
        "description": "local indicator bubble; tag e.g. PI-101 renders PI / 101 inside",
    },
    "analyzer": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _bubble_for(el, "A", kind="analyzer"),
        "nozzles": {},
        "label": (0, 22),
        "description": "analyser bubble; tag e.g. AI-201 renders AI / 201 inside",
    },
    "interlock": {
        "category": "instrument",
        "takes_element": True,
        "build": _build_interlock,
        "nozzles": {},
        "label": (0, 22),
        "description": "ISA-5.1 safety/interlock logic diamond (DCS/SIS interlock, optional 'sil')",
    },
    "level_gauge": {
        "category": "instrument",
        "takes_element": True,
        "build": _build_level_gauge,
        "nozzles": {},
        "label": (18, 0),
        "description": "level gauge / sight glass / magnetic bridle column (LG)",
    },
    "gas_detector": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _build_fg_detector(el, "GD"),
        "nozzles": {},
        "label": (0, 22),
        "description": "Fire & Gas combustible/toxic gas detector (HC, H2S, O2; optional 'gas')",
    },
    "flame_detector": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _build_fg_detector(el, "FD"),
        "nozzles": {},
        "label": (0, 22),
        "description": "Fire & Gas UV/IR optical flame detector",
    },
    "smoke_detector": {
        "category": "instrument",
        "takes_element": True,
        "build": lambda el: _build_fg_detector(el, "SD"),
        "nozzles": {},
        "label": (0, 22),
        "description": "Fire & Gas smoke / heat detector",
    },
    "manual_call_point": {
        "category": "instrument",
        "takes_element": True,
        "build": _build_manual_call_point,
        "nozzles": {},
        "label": (0, -22),
        "description": "ESD / Fire & Gas manual call point push button (MAC / HS)",
    },
    "beacon_horn": {
        "category": "instrument",
        "takes_element": True,
        "build": _build_beacon_horn,
        "nozzles": {},
        "label": (0, -22),
        "description": "F&G visual strobe beacon and acoustic alarm horn (XA/XB)",
    },
    "off_page": {
        "category": "boundary",
        "takes_element": True,
        "build": lambda el: [
            _polyg([(0, -10), (14, -10), (26, 0), (14, 10), (0, 10)]),
            _text(8, 19, str(el.get("partner") or "?"), size=6.5),
        ],
        "nozzles": {"IN": (0, 0)},
        "label": (0, -22),
        "description": "off-page / continuation connector: 'partner' names the "
                       "other sheet or drawing, printed above the flag",
    },
    "tie_in": {
        "category": "boundary",
        "build": lambda: [_poly([(-14, 0), (14, 0)]), _poly([(0, -14), (0, 14)]),
                          _ellipse(0, 0, 6, 6)],
        "nozzles": {"T": (0, 0)},
        "label": (0, 22),
        "description": "tie-in point (existing facility connection), crosshair",
    },
    "circuit": {
        "category": "boundary",
        "takes_element": True,
        "build": lambda el: [
            PolyLine(points=[Point(x=0, y=-24), Point(x=0, y=24)],
                     stroke=Stroke(color=_BLACK, dashStyle=DashStyle("Dash"), width=0.7)),
            _text(0, 34, str(el.get("letter") or ""), size=10.0),
        ],
        "nozzles": {},
        "label": (0, -34),
        "description": "design-circuit demarcation: a heavy dashed rule with the "
                       "circuit 'letter' at the top",
    },
    "sample_point": {
        "category": "boundary",
        "takes_element": True,
        "build": lambda el: [_ellipse(0, 0, 5, 5), _poly([(0, 0), (0, -14)]),
                             _text(0, 12, str(el.get("service") or "SP"), size=6.5)],
        "nozzles": {},
        "label": (0, 24),
        "description": "analyser sample point: probe stub with 'service' (default SP)",
    },
    "battery_limit": {
        "category": "boundary",
        "build": lambda: [PolyLine(points=[Point(x=0, y=-30), Point(x=0, y=30)],
                                   stroke=Stroke(color=_BLACK, dashStyle=DashStyle("Dash"), width=0.5))],
        "nozzles": {"BL": (0, 0)},
        "label": (0, 40),
        "description": "battery-limit break symbol (scope boundary)",
    },
    "spec_break": {
        "category": "boundary",
        "takes_element": True,
        "build": _build_spec_break,
        "nozzles": {"SB": (0, 0)},
        "label": (0, -24),
        "description": "piping spec break flag (from_spec | to_spec across pipe junction)",
    },
    "utility_station": {
        "category": "boundary",
        "takes_element": True,
        "build": _build_utility_station,
        "nozzles": {},
        "label": (0, 18),
        "description": "plant utility / hose station (US, optional utilities e.g. 'N2/IA/SW')",
    },
}

# process equipment that is NOT a valve/instrument
PFD_SYMBOLS = {
    "tank", "pump", "heat_exchanger", "column", "compressor", "vessel_vertical",
    "vessel_horizontal", "air_cooler", "fired_heater", "reactor", "mixer",
    "splitter", "filter", "flare", "ejector", "instrument", "battery_limit",
    # power / utility / O&G / LNG / petrochemical plant
    "boiler", "gas_engine", "generator", "exhaust_stack", "scr_catalyst_bed",
    "dry_radiator", "basin", "oil_water_separator", "package_boundary",
    "three_phase_separator", "deaerator", "plate_fin_exchanger", "steam_turbine",
    "gas_turbine", "expander", "hrsg", "cooling_tower", "condenser", "fan",
    "adsorber", "pig_launcher",
    # rotating & static mechanical additions
    "reciprocating_pump", "diaphragm_pump", "rotary_pump", "submersible_pump",
    "reciprocating_compressor", "screw_compressor", "blower", "motor_driver",
    "gearbox", "centrifuge", "kettle_reboiler", "spiral_exchanger",
    "double_pipe_exchanger", "spherical_tank", "floating_roof_tank",
    "cyclone", "silo", "dryer", "ko_drum",
    # static fired / combustion & ACMV plant
    "burner", "electric_heater", "incinerator", "waste_heat_boiler",
    "indirect_bath_heater", "air_preheater", "flare_seal_drum", "damper",
    "chiller", "ahu", "expansion_tank", "balancing_valve",
    # a detailed PFD carries valve, ESD/MOV, self-acting, custody & F&G classes
    "control_valve", "gate_valve", "ball_valve", "check_valve", "relief_valve",
    "motor_valve", "solenoid_valve", "pressure_regulator", "choke_valve",
    "breather_valve", "eccentric_reducer", "expansion_joint", "flexible_hose",
    "coriolis_meter", "ultrasonic_meter", "interlock",
    "gas_detector", "flame_detector", "smoke_detector", "manual_call_point",
    "beacon_horn",
    # annotations a PFD sheet needs (off-page, tie-in, circuit, sample point, spec_break)
    "off_page", "tie_in", "circuit", "sample_point", "spec_break", "utility_station",
}
PID_SYMBOLS = PFD_SYMBOLS | {
    "globe_valve", "rupture_disc", "blind", "reducer", "strainer",
    "butterfly_valve", "plug_valve", "needle_valve", "orifice_plate",
    "three_way_valve", "steam_trap", "flame_arrestor", "silencer",
    "conical_strainer", "spacer", "drain_vent",
    "venturi", "flow_nozzle", "magnetic_flowmeter", "vortex_meter",
    "turbine_meter", "rotameter", "thermowell", "level_gauge",
    "transmitter", "controller", "indicator", "analyzer",
}

VALVE_KINDS = {k for k, v in SYMBOLS.items() if v["category"] == "valve"}
INSTRUMENT_KINDS = {k for k, v in SYMBOLS.items() if v["category"] == "instrument"}
EQUIPMENT_KINDS = {k for k, v in SYMBOLS.items() if v["category"] == "equipment"}

# iso runs declare fittings/valves as free text; this is the vocabulary MTO
# resolves reliably. Unknown items are accepted but reported as advisory.
ISO_FITTINGS = {
    "elbow_90": "90-degree elbow",
    "elbow_45": "45-degree elbow",
    "tee_run": "tee, run",
    "tee_branch": "tee, branch",
    "reducer_concentric": "concentric reducer",
    "reducer_eccentric": "eccentric reducer",
    "flange_pair": "flanged joint (2 flanges + gasket + bolts)",
    "cap": "pipe cap",
    "blind_spade": "spade/blind",
}
ISO_VALVES = {
    "gate_valve": "gate valve",
    "globe_valve": "globe valve",
    "check_valve": "check valve",
    "ball_valve": "ball valve",
    "butterfly_valve": "butterfly valve",
    "plug_valve": "plug valve",
    "needle_valve": "needle valve",
    "control_valve": "control valve",
    "relief_valve": "relief valve",
}


def symbol_kinds_for(dtype: str) -> set[str]:
    if dtype == "pfd":
        return PFD_SYMBOLS
    return PID_SYMBOLS


def build_shape(kind: str, srn: str, uid: str = "", el: dict | None = None) -> Shape:
    """Build the Shape for `kind`; uid makes the id unique per diagram element
    (pyDEXPI validation requires each Shape instance to occur exactly once).
    A `takes_element` builder receives the element dict (parametric boundary,
    instrument bubble whose tag is the bubble text)."""
    spec = SYMBOLS[kind]
    primitives = spec["build"](el or {}) if spec.get("takes_element") else spec["build"]()
    return Shape(id=f"sh-{kind}-{uid}" if uid else f"sh-{kind}", name=kind,
                 symbolRegistrationNumber=srn, primitives=primitives)


def draws_own_tag(kind: str) -> bool:
    """Instruments print their tag inside the bubble, so the renderer must not
    also draw it at the label offset."""
    return SYMBOLS[kind].get("category") == "instrument"


def nozzle_offsets(kind: str) -> dict[str, tuple[float, float]]:
    return SYMBOLS[kind]["nozzles"]


def label_offset(kind: str) -> tuple[float, float]:
    return SYMBOLS[kind]["label"]


def category(kind: str) -> str:
    return SYMBOLS[kind]["category"]


def description(kind: str) -> str:
    return SYMBOLS[kind]["description"]


# ── layout geometry: ink extent and clashes ─────────────────────────────────
# Kinds that put real outline on the sheet. Boundary/annotation kinds
# (package_boundary, circuit, sample_point, tie_in, off_page, battery_limit)
# are deliberately excluded: a package boundary or a design circuit is *meant*
# to enclose equipment, so calling that a clash would be wrong.
SOLID_CATEGORIES = ("equipment", "valve", "instrument")

# Outlines may touch but must not intersect. A whole drawing unit of slack stops
# coincident edges - a valve sitting on its nozzle line, an instrument touching
# the vessel it watches - from being reported as a clash.
OVERLAP_EPSILON = 1.0


def extent_of(shape: Shape) -> tuple[float, float, float, float]:
    """Ink extent (x0, y0, x1, y1) of a built symbol, in its own local coords.

    Measured from the primitives, never assumed from the element origin: the
    tall verticals reach +140 (column), +102 (tank head crown) and +88
    (vessel_vertical), widths run to +-50, and a tag can be ~100 units wide.
    """
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for p in getattr(shape, "primitives", None) or []:
        pts = getattr(p, "points", None)
        if pts:
            for pt in pts:
                x0, y0 = min(x0, pt.x), min(y0, pt.y)
                x1, y1 = max(x1, pt.x), max(y1, pt.y)
            continue
        centre = getattr(p, "center", None)
        if centre is not None:
            rx = float(getattr(p, "horizontalSemiAxis", 0) or 0)
            ry = float(getattr(p, "verticalSemiAxis", 0) or 0)
            x0, y0 = min(x0, centre.x - rx), min(y0, centre.y - ry)
            x1, y1 = max(x1, centre.x + rx), max(y1, centre.y + ry)
            continue
        pos = getattr(p, "position", None)  # Text inside a symbol (ISA bubble)
        if pos is not None:
            size = float(getattr(p, "size", 0) or 0)
            x0, y0 = min(x0, pos.x - size), min(y0, pos.y - size)
            x1, y1 = max(x1, pos.x + size), max(y1, pos.y + size)
    if math.isinf(x0):
        return (0.0, 0.0, 0.0, 0.0)
    return (x0, y0, x1, y1)


@functools.lru_cache(maxsize=None)
def _static_extent(kind: str) -> tuple[float, float, float, float]:
    return extent_of(build_shape(kind, srn=f"SRN-{kind.upper()}"))


def ink_extent(kind: str, el: dict | None = None) -> tuple[float, float, float, float]:
    """Local ink extent of a kind, without building a shape at the call site.

    Cached for the fixed symbols; parametric ones (package_boundary's w/d, the
    ISA bubble's tag) are rebuilt because their geometry depends on the element.
    """
    if el and SYMBOLS[kind].get("takes_element"):
        return extent_of(build_shape(kind, srn=f"SRN-{kind.upper()}", el=el))
    return _static_extent(kind)


def size_of(kind: str, el: dict | None = None) -> tuple[float, float]:
    """(width, height) of a kind's outline - what an agent needs to lay it out."""
    x0, y0, x1, y1 = ink_extent(kind, el)
    return (round(x1 - x0, 1), round(y1 - y0, 1))


def solid_bounds(el: dict) -> tuple[float, float, float, float] | None:
    """Absolute outline of an element, or None for a boundary/annotation kind or
    an element with no numeric position."""
    spec = SYMBOLS.get(el.get("kind"))
    if spec is None or spec.get("category") not in SOLID_CATEGORIES:
        return None
    x, y = el.get("x"), el.get("y")
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    x0, y0, x1, y1 = ink_extent(el["kind"], el)
    return (x + x0, y + y0, x + x1, y + y1)


def overlaps(elements) -> list[dict]:
    """Solid symbols whose outlines intersect.

    One dict per clash: the two refs, the overlap in units on each axis, and the
    shortest move that clears it. A drawing must not contain any.
    """
    boxes = []
    for el in elements or []:
        box = solid_bounds(el)
        if box is not None and el.get("ref"):
            boxes.append((el, box))
    clashes: list[dict] = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            (ea, ba), (eb, bb) = boxes[i], boxes[j]
            ox = min(ba[2], bb[2]) - max(ba[0], bb[0])
            oy = min(ba[3], bb[3]) - max(ba[1], bb[1])
            if ox > OVERLAP_EPSILON and oy > OVERLAP_EPSILON:
                hint = (f"move one of them {ox:.0f} units apart in x"
                        if ox <= oy else f"move one of them {oy:.0f} units apart in y")
                clashes.append({"refs": [ea["ref"], eb["ref"]],
                                "overlap": [round(ox, 1), round(oy, 1)], "hint": hint})
    return clashes


def clash_message(clash: dict) -> str:
    a, b = clash["refs"]
    ox, oy = clash["overlap"]
    return (f"elements {a} and {b} overlap ({ox:.0f}x{oy:.0f} units) - their outlines "
            f"intersect; {clash['hint']}")


def signal_anchor(kind: str, el: dict, target_pt: tuple[float, float]) -> tuple[float, float]:
    """Exterior perimeter attachment point for an ISA-5.1 signal/impulse line.

    Keeps signal and impulse lines terminating cleanly at symbol rims, valve
    actuators, or equipment outlines rather than plunging into symbol interiors.
    """
    x, y = float(el["x"]), float(el["y"])
    tx, ty = float(target_pt[0]), float(target_pt[1])
    if kind == "level_gauge":
        dx, dy = tx - x, ty - y
        if abs(dx) >= abs(dy):
            return (x + (5.0 if dx >= 0 else -5.0), min(max(ty, y - 18.0), y + 18.0))
        return (x, y + (24.0 if dy >= 0 else -24.0))
    if kind == "manual_call_point":
        dx, dy = tx - x, ty - y
        if abs(dx) >= abs(dy):
            return (x + (13.0 if dx >= 0 else -13.0), y)
        return (x, y + (13.0 if dy >= 0 else -13.0))
    if kind == "beacon_horn":
        dx, dy = tx - x, ty - y
        if abs(dx) >= abs(dy):
            return (x + (13.0 if dx >= 0 else -13.0), y)
        return (x, y + (13.0 if dy >= 0 else -10.0))
    if kind in INSTRUMENT_KINDS:
        dx, dy = tx - x, ty - y
        if abs(dx) >= abs(dy):
            return (x + (16.0 if dx >= 0 else -16.0), y)
        return (x, y + (16.0 if dy >= 0 else -16.0))
    if kind in ("control_valve", "pressure_regulator"):
        act = str(el.get("actuator") or (el.get("attrs") or {}).get("actuator") or "").strip().lower()
        top_y = 38.0 if (kind == "pressure_regulator" or act in ("diaphragm", "")) else 38.0
        if kind == "pressure_regulator":
            top_y = 33.0
        return (x, y + top_y) if ty >= y else (x, y - 10.0)
    if kind == "motor_valve":
        return (x, y + 28.0) if ty >= y else (x, y - 10.0)
    if kind == "damper":
        act = str(el.get("actuator") or (el.get("attrs") or {}).get("actuator") or "").strip().lower()
        return (x, y + (36.0 if act else 12.0)) if ty >= y else (x, y - 12.0)
    if kind == "solenoid_valve":
        return (x, y + 26.0) if ty >= y else (x, y - 10.0)
    if kind == "needle_valve":
        return (x, y + 32.0) if ty >= y else (x, y - 10.0)
    if kind in ("gate_valve", "globe_valve"):
        return (x, y + 22.0) if ty >= y else (x, y - 10.0)
    if kind in ("butterfly_valve", "plug_valve"):
        return (x, y + 20.0) if ty >= y else (x, y - 10.0)
    if kind in VALVE_KINDS:
        return (x, y + 10.0) if ty >= y else (x, y - 10.0)
    box = solid_bounds(el)
    if box is not None:
        x0, y0, x1, y1 = box
        if kind == "boiler":
            y1 = y + 34.0  # attach impulse taps to the boiler/drum body, not narrow stack collar
        if x0 <= tx <= x1 and y0 <= ty <= y1:
            dists = [(abs(tx - x0), (x0, ty)), (abs(x1 - tx), (x1, ty)),
                     (abs(ty - y0), (tx, y0)), (abs(y1 - ty), (tx, y1))]
            return min(dists, key=lambda item: item[0])[1]
        return (min(max(tx, x0), x1), min(max(ty, y0), y1))
    return (x, y)
