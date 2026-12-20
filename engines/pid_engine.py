"""PFD/P&ID engine: drawing document -> pyDEXPI EngineeringModel.

The document JSON (see store.py) is the single source of truth. This engine
builds a transient, fully validated pyDEXPI EngineeringModel from it —
equipment classes, nozzles with piping nodes, piping network system with
segments, plus the DEXPI diagram layer (shape catalogue, representation
groups, connector lines) — so that validate / render / export all operate on
real DEXPI semantics using documented pyDEXPI APIs only.
"""
import math

from pydexpi.pydexpi_classes import (
    EngineeringModel, PlantModel, Tank, CentrifugalPump, TubularHeatExchanger,
    Vessel, GateValve, GlobeValve, SwingCheckValve, BallValve, HeatExchanger,
    CentrifugalCompressor, Furnace, Boiler, Mixer, Filter, Flare, AirEjector,
    SpringLoadedGlobeSafetyValve, RuptureDisc, LineBlind,
    OperatedValve, PipeReducer,
    Strainer, ButterflyValve, PlugValve, NeedleValve, RestrictionOrifice,
    CombustionEngine, ElectricGenerator, Chimney, DryCoolingTower,
    GravitationalSeparator,
    Separator, PressureVessel, PlateHeatExchanger, SteamTurbine, GasTurbine,
    Turbine, CoolingTower, Fan, SteamTrap, FlameArrestor, Silencer,
    VenturiTube, MassFlowMeasuringElement, ElectromagneticFlowMeter,
    VolumeFlowMeasuringElement, TurbineFlowMeter, VariableAreaFlowMeter,
    Sensorwell, BreatherValve, FlowNozzle,
    ReciprocatingPump, RotaryPump, ReciprocatingCompressor, RotaryCompressor,
    CentrifugalBlower, FilteringCentrifuge, SpiralHeatExchanger, Silo, Dryer,
    ScrubbingSeparator, Motor, ConicalStrainer, Hose, PipeFlangeSpacer,
    Burner, ElectricHeater, SteamGenerator, Heater,
    ProcessInstrumentationFunction, Nozzle, PipingNode,
    PipingNetworkSegment, PipingNetworkSystem, PipingConnection,
    Diagram, ShapeCatalogue, ShapeUsage, RepresentationGroup, RepresentationTypeGroup,
    ConnectorLine, NodePosition, Text, CustomSymbol, Polygon, Ellipse, PolyLine,
    Point, Stroke, Color, FillStyle, TextAlignment, DashStyle,
)
from pydexpi.validation import validate as dexpi_validate
from pydexpi.exports.svg_export import DrawDiagram
from pydexpi.loaders.xml_serializer import DexpiXmlSerializer
from pydexpi.loaders.json_serializer import JsonSerializer

from engines import symbols

_BLACK = Color(r=0, g=0, b=0)
_WHITE = Color(r=255, g=255, b=255)
_PIPE_STROKE = Stroke(color=_BLACK, dashStyle=DashStyle("Solid"), width=0.75)
_SECONDARY_PIPE_STROKE = Stroke(color=_BLACK, dashStyle=DashStyle("Solid"), width=0.45)
_FUTURE_PIPE_STROKE = Stroke(color=_BLACK, dashStyle=DashStyle("Dash"), width=0.45)
_IMPULSE_STROKE = Stroke(color=_BLACK, dashStyle=DashStyle("Solid"), width=0.22)
_SIGNAL_DASH = Stroke(color=_BLACK, dashStyle=DashStyle("Dash"), width=0.22)
_SOLID_ARROW_STROKE = Stroke(color=_BLACK, dashStyle=DashStyle("Solid"), width=0.1)
_WHITE_MASK_STROKE = Stroke(color=_WHITE, dashStyle=DashStyle("Solid"), width=0.01)
_SOLID_FILL = FillStyle("Solid")
_TRANSPARENT_FILL = FillStyle("Transparent")
_STROKE = _PIPE_STROKE
_DASH = _SIGNAL_DASH
_CENTER = TextAlignment("CenterCenter")

SIGNAL_TYPES = (
    "electrical", "process", "impulse", "pneumatic", "software", "data",
    "hydraulic", "capillary", "wireless", "electromagnetic", "sonic",
    "fiber", "mechanical",
)
LINE_STYLES = ("primary", "secondary", "utility", "future")
PRIMARY_ELEMENT_KINDS = {
    "orifice_plate", "venturi", "flow_nozzle", "coriolis_meter",
    "magnetic_flowmeter", "ultrasonic_meter", "vortex_meter",
    "turbine_meter", "rotameter", "thermowell", "sample_point",
}

# symbol kind -> documented pyDEXPI plant-item class. Kinds with no DEXPI
# equivalent of their own (splitter is a piping tee, not a vessel) map to the
# closest tagged item that carries nozzles; the drawing still renders the
# symbol it was given.
PLANT_CLASS = {
    "tank": Tank,
    "pump": CentrifugalPump,
    "heat_exchanger": TubularHeatExchanger,
    "column": Vessel,
    "compressor": CentrifugalCompressor,
    "vessel_vertical": Vessel,
    "vessel_horizontal": Vessel,
    "air_cooler": HeatExchanger,
    "fired_heater": Furnace,
    "boiler": Boiler,
    "reactor": Vessel,
    "mixer": Mixer,
    "splitter": Vessel,
    "filter": Filter,
    "flare": Flare,
    "ejector": AirEjector,
    # power / utility plant: documented pyDEXPI classes, not stand-ins. DEXPI
    # 2.1 has no catalyst-bed or basin class, so those two carry the closest
    # real item (a fixed bed is a vessel, a pond is a tank) - the SYMBOL is
    # right either way, and the export stays structurally valid.
    "gas_engine": CombustionEngine,
    "generator": ElectricGenerator,
    "exhaust_stack": Chimney,
    "scr_catalyst_bed": Vessel,
    "dry_radiator": DryCoolingTower,
    "basin": Tank,
    "oil_water_separator": GravitationalSeparator,
    "three_phase_separator": Separator,
    "deaerator": PressureVessel,
    "plate_fin_exchanger": PlateHeatExchanger,
    "steam_turbine": SteamTurbine,
    "gas_turbine": GasTurbine,
    "expander": Turbine,
    "hrsg": Boiler,
    "cooling_tower": CoolingTower,
    "condenser": TubularHeatExchanger,
    "fan": Fan,
    "adsorber": Vessel,
    "pig_launcher": PressureVessel,
    "gate_valve": GateValve,
    "globe_valve": GlobeValve,
    "check_valve": SwingCheckValve,
    "ball_valve": BallValve,
    # a control valve is an actuated valve, not a globe valve; a spectacle
    # blind / spade is a line blind, not a blind flange. Both have a documented
    # DEXPI class, so the export carries the right type for the reader.
    "control_valve": OperatedValve,
    "motor_valve": OperatedValve,
    "solenoid_valve": OperatedValve,
    "three_way_valve": OperatedValve,
    "steam_trap": SteamTrap,
    "flame_arrestor": FlameArrestor,
    "silencer": Silencer,
    "relief_valve": SpringLoadedGlobeSafetyValve,
    "rupture_disc": RuptureDisc,
    "blind": LineBlind,
    "reducer": PipeReducer,
    "strainer": Strainer,
    "butterfly_valve": ButterflyValve,
    "plug_valve": PlugValve,
    "needle_valve": NeedleValve,
    "orifice_plate": RestrictionOrifice,
    "venturi": VenturiTube,
    "flow_nozzle": FlowNozzle,
    "coriolis_meter": MassFlowMeasuringElement,
    "magnetic_flowmeter": ElectromagneticFlowMeter,
    "ultrasonic_meter": VolumeFlowMeasuringElement,
    "vortex_meter": VolumeFlowMeasuringElement,
    "turbine_meter": TurbineFlowMeter,
    "rotameter": VariableAreaFlowMeter,
    "thermowell": Sensorwell,
    "pressure_regulator": OperatedValve,
    "choke_valve": OperatedValve,
    "breather_valve": BreatherValve,
    "reciprocating_pump": ReciprocatingPump,
    "diaphragm_pump": ReciprocatingPump,
    "rotary_pump": RotaryPump,
    "submersible_pump": CentrifugalPump,
    "reciprocating_compressor": ReciprocatingCompressor,
    "screw_compressor": RotaryCompressor,
    "blower": CentrifugalBlower,
    "motor_driver": Motor,
    "gearbox": Motor,
    "centrifuge": FilteringCentrifuge,
    "kettle_reboiler": TubularHeatExchanger,
    "spiral_exchanger": SpiralHeatExchanger,
    "double_pipe_exchanger": HeatExchanger,
    "spherical_tank": Tank,
    "floating_roof_tank": Tank,
    "cyclone": Separator,
    "silo": Silo,
    "dryer": Dryer,
    "ko_drum": ScrubbingSeparator,
    "eccentric_reducer": PipeReducer,
    "conical_strainer": ConicalStrainer,
    "expansion_joint": Hose,
    "flexible_hose": Hose,
    "spacer": PipeFlangeSpacer,
    "drain_vent": OperatedValve,
    "burner": Burner,
    "electric_heater": ElectricHeater,
    "incinerator": Furnace,
    "waste_heat_boiler": SteamGenerator,
    "indirect_bath_heater": Heater,
    "air_preheater": HeatExchanger,
    "flare_seal_drum": ScrubbingSeparator,
    "damper": ButterflyValve,
    "chiller": HeatExchanger,
    "ahu": Fan,
    "expansion_tank": PressureVessel,
    "balancing_valve": GlobeValve,
}

ANNOTATION_ONLY = set(symbols.INSTRUMENT_KINDS)


class DocError(ValueError):
    pass


VALVE_KINDS = set(symbols.VALVE_KINDS)
NOZZLE_OWNERS = set(symbols.EQUIPMENT_KINDS)


def _end_point(doc: dict, end: dict) -> tuple[float, float]:
    """Resolve a line end ({element,nozzle} or {point:[x,y]}) to coordinates."""
    if "point" in end:
        p = end["point"]
        if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)):
            raise DocError(f"point end must be [x, y], got {p!r}")
        return float(p[0]), float(p[1])
    el_ref, noz = end.get("element"), end.get("nozzle")
    el = next((e for e in doc["elements"] if e["ref"] == el_ref), None)
    if el is None:
        raise DocError(f"line endpoint references unknown element {el_ref!r}")
    if el.get("kind") in VALVE_KINDS:
        raise DocError(f"line endpoint cannot reference valve {el_ref!r}; "
                       f"reference the equipment nozzle and add the valve via the line's 'through'")
    offsets = symbols.nozzle_offsets(el["kind"])
    if noz not in offsets:
        raise DocError(f"element {el_ref!r} ({el['kind']}) has no nozzle {noz!r}; "
                       f"available: {sorted(offsets)}")
    dx, dy = offsets[noz]
    return float(el["x"]) + dx, float(el["y"]) + dy


def _element_center(doc: dict, ref: str) -> tuple[float, float]:
    el = next((e for e in doc["elements"] if e["ref"] == ref), None)
    if el is None:
        raise DocError(f"unknown element {ref!r}")
    return float(el["x"]), float(el["y"])


def _element_or_point(doc: dict, end: dict) -> tuple[float, float]:
    """Resolve an end for a signal line: element centre or explicit point."""
    if "point" in end:
        p = end["point"]
        if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)):
            raise DocError(f"point end must be [x, y], got {p!r}")
        return float(p[0]), float(p[1])
    return _element_center(doc, end.get("element"))


def _path_midpoint(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Midpoint by arc length along a polyline."""
    total = 0.0
    seg_lens = []
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        ln = math.dist((x1, y1), (x2, y2))
        seg_lens.append(ln)
        total += ln
    if total == 0:
        return points[0]
    half = total / 2
    for (p1, p2), ln in zip(zip(points, points[1:]), seg_lens):
        if half <= ln:
            t = half / ln if ln else 0
            return (p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t)
        half -= ln
    return points[-1]


def _orthogonal_points(
    p0: tuple[float, float],
    p1: tuple[float, float],
    wps: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Return orthogonal route points; insert a Z-jog when waypoints are omitted."""
    if wps:
        return [p0] + wps + [p1]
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    if abs(dx) > 1e-6 and abs(dy) > 1e-6:
        if abs(dx) >= abs(dy):
            mid_x = (p0[0] + p1[0]) / 2.0
            return [p0, (mid_x, p0[1]), (mid_x, p1[1]), p1]
        mid_y = (p0[1] + p1[1]) / 2.0
        return [p0, (p0[0], mid_y), (p1[0], mid_y), p1]
    return [p0, p1]


def _label_anchor(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Midpoint of the longest segment so labels sit on main horizontal/vertical legs."""
    if len(points) < 2:
        return points[0]
    best_len = -1.0
    best_mid = _path_midpoint(points)
    for a, b in zip(points, points[1:]):
        ln = math.dist(a, b)
        if ln > best_len:
            best_len = ln
            best_mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    return best_mid


def _clear_label_anchor(
    points: list[tuple[float, float]],
    valve_pts: list[tuple[float, float]],
    clearance: float = 24.0,
    solid_boxes: list[tuple[float, float, float, float]] | None = None,
) -> tuple[float, float]:
    """Midpoint of the longest valve- and equipment-free sub-segment along a line."""
    if (not valve_pts and not solid_boxes) or len(points) < 2:
        return _label_anchor(points)
    best_len = -1.0
    best_mid = None
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        if ln <= 1e-6:
            continue
        ux, uy = dx / ln, dy / ln
        blocked: list[tuple[float, float]] = []
        for vx, vy in valve_pts:
            t = (vx - a[0]) * ux + (vy - a[1]) * uy
            perp = abs((vx - a[0]) * (-uy) + (vy - a[1]) * ux)
            if perp <= clearance and -clearance <= t <= ln + clearance:
                blocked.append((max(0.0, t - clearance), min(ln, t + clearance)))
        for x0, y0, x1, y1 in solid_boxes or ():
            pad = 12.0
            bx0, by0, bx1, by1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
            # Axis-aligned segment vs padded box projection
            if abs(ux) >= abs(uy):
                if by0 <= a[1] <= by1:
                    t0 = (bx0 - a[0]) * ux
                    t1 = (bx1 - a[0]) * ux
                    lo, hi = min(t0, t1), max(t0, t1)
                    if hi > 0.0 and lo < ln:
                        blocked.append((max(0.0, lo), min(ln, hi)))
            else:
                if bx0 <= a[0] <= bx1:
                    t0 = (by0 - a[1]) * uy
                    t1 = (by1 - a[1]) * uy
                    lo, hi = min(t0, t1), max(t0, t1)
                    if hi > 0.0 and lo < ln:
                        blocked.append((max(0.0, lo), min(ln, hi)))
        blocked.sort()
        cursor = 0.0
        intervals: list[tuple[float, float]] = []
        for s, e in blocked:
            if s > cursor:
                intervals.append((cursor, s))
            cursor = max(cursor, e)
        if cursor < ln:
            intervals.append((cursor, ln))
        for s, e in intervals:
            span = e - s
            if span > best_len:
                best_len = span
                mid_t = (s + e) / 2.0
                best_mid = (a[0] + ux * mid_t, a[1] + uy * mid_t)
    return best_mid if best_mid is not None else _label_anchor(points)


def _equipment_data_text(el: dict) -> str:
    """Compact PFD/P&ID equipment design-data string from optional element fields."""
    attrs = el.get("attrs") if isinstance(el.get("attrs"), dict) else {}
    parts: list[str] = []
    for k, prefix in (
        ("duty", "Q="),
        ("capacity", ""),
        ("power", ""),
        ("design_p", ""),
        ("design_t", ""),
        ("dimensions", ""),
    ):
        val = el.get(k) if el.get(k) not in (None, "") else attrs.get(k)
        if val not in (None, ""):
            parts.append(f"{prefix}{val}")
    return " | ".join(parts)


def _line_label_text(line: dict) -> str:
    tag = str(line.get("tag") or "").strip()
    spec = str(line.get("spec") or "").strip()
    ins = str(line.get("insulation") or "").strip().upper()
    if ins and tag and not tag.upper().endswith(f"-{ins}"):
        tag = f"{tag}-{ins}"
    if tag and spec:
        if spec.lower() == tag.lower() or spec.lower() in tag.lower().split():
            return tag
        return f"{tag}  {spec}"
    base = tag or spec
    return f"{base}-{ins}" if (ins and base and not tag) else base


def _process_stroke(line: dict):
    raw = line.get("line_style")
    if raw in (None, ""):
        return _PIPE_STROKE
    ls = str(raw).strip().lower()
    if ls == "primary":
        return _PIPE_STROKE
    if ls in ("secondary", "utility"):
        return _SECONDARY_PIPE_STROKE
    if ls == "future":
        return _FUTURE_PIPE_STROKE
    raise DocError(f"unknown line_style {raw!r}; allowed: {sorted(LINE_STYLES)}")


def _flow_arrow(route: list[tuple[float, float]]):
    """ISO 10628-2 filled flow-direction arrowhead near the destination end."""
    for a, b in reversed(list(zip(route, route[1:]))):
        ln = math.dist(a, b)
        if ln < 8.0:
            continue
        ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
        nx, ny = -uy, ux
        back = 10.0 if ln >= 26.0 else ln * 0.35
        tip = (b[0] - ux * back, b[1] - uy * back)
        base = (tip[0] - ux * 6.0, tip[1] - uy * 6.0)
        p_l = (base[0] + nx * 2.4, base[1] + ny * 2.4)
        p_r = (base[0] - nx * 2.4, base[1] - ny * 2.4)
        return Polygon(
            points=[Point(x=tip[0], y=tip[1]), Point(x=p_l[0], y=p_l[1]), Point(x=p_r[0], y=p_r[1])],
            fillStyle=_SOLID_FILL,
            stroke=_SOLID_ARROW_STROKE,
        )
    return None


def _resolve_signal_type(doc: dict, line: dict) -> str:
    raw = line.get("signal_type")
    if raw not in (None, ""):
        st = str(raw).strip().lower()
        if st not in SIGNAL_TYPES:
            raise DocError(f"unknown signal_type {raw!r}; allowed: {sorted(SIGNAL_TYPES)}")
        if st == "impulse":
            return "process"
        if st == "data":
            return "software"
        if st in ("electromagnetic", "sonic", "fiber"):
            return "wireless"
        return st
    by_ref = {e.get("ref"): e for e in doc.get("elements", [])}
    frm = line.get("from") if isinstance(line.get("from"), dict) else {}
    to = line.get("to") if isinstance(line.get("to"), dict) else {}
    frm_el = by_ref.get(frm.get("element"))
    to_el = by_ref.get(to.get("element"))

    def _is_sensing_inst(el: dict | None) -> bool:
        if not el or el.get("kind") not in ANNOTATION_ONLY:
            return False
        if el.get("kind") in ("transmitter", "indicator", "analyzer", "level_gauge"):
            return True
        if el.get("kind") == "instrument":
            func, _ = symbols.instrument_text(el.get("tag") or "")
            return "C" not in func and not func.startswith(("BMS", "SIS", "ESD", "I"))
        return False

    if frm_el and to_el:
        for a, b in ((frm_el, to_el), (to_el, frm_el)):
            ak = a.get("kind")
            if (ak in NOZZLE_OWNERS or ak in PRIMARY_ELEMENT_KINDS) and _is_sensing_inst(b):
                return "process"
    elif (frm_el and "point" in to and _is_num_pair(to["point"])) or (to_el and "point" in frm and _is_num_pair(frm["point"])):
        inst = frm_el or to_el
        pt_raw = to["point"] if frm_el else frm["point"]
        if _is_sensing_inst(inst) and _point_attached((float(pt_raw[0]), float(pt_raw[1])), doc, None, tol=2.0):
            return "process"
    return "electrical"


def _signal_route(doc: dict, line: dict) -> list[tuple[float, float]]:
    by_ref = {e.get("ref"): e for e in doc.get("elements", [])}
    frm = line.get("from") or {}
    to = line.get("to") or {}
    raw0 = _element_or_point(doc, frm)
    raw1 = _element_or_point(doc, to)
    wps = [(float(w[0]), float(w[1])) for w in line.get("waypoints") or []]
    aim0 = wps[0] if wps else raw1
    aim1 = wps[-1] if wps else raw0
    if "point" not in frm and frm.get("element") in by_ref:
        el0 = by_ref[frm["element"]]
        p0 = symbols.signal_anchor(el0["kind"], el0, aim0)
    else:
        p0 = raw0
    if "point" not in to and to.get("element") in by_ref:
        el1 = by_ref[to["element"]]
        p1 = symbols.signal_anchor(el1["kind"], el1, aim1)
    else:
        p1 = raw1
    return _orthogonal_points(p0, p1, wps)


def _signal_elements(
    route: list[tuple[float, float]], sig_type: str, *, show_arrow: bool = True
) -> list:
    """Build ISA-5.1 signal line primitives for the resolved signal_type."""
    pts = [Point(x=rx, y=ry) for rx, ry in route]
    if sig_type == "electrical":
        elems: list = [ConnectorLine(stroke=_SIGNAL_DASH, innerPoints=pts)]
    else:
        elems = [ConnectorLine(stroke=_IMPULSE_STROKE, innerPoints=pts)]

    segs = [(a, b, math.dist(a, b)) for a, b in zip(route, route[1:]) if math.dist(a, b) >= 10.0]

    if sig_type == "pneumatic" and segs:
        targets = [s for s in segs if s[2] >= 28.0] or [max(segs, key=lambda s: s[2])]
        for a, b, ln in targets:
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            nx, ny = -uy, ux
            mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
            for off in (-2.4, 2.4):
                cx, cy = mx + ux * off, my + uy * off
                p1 = Point(x=cx - nx * 3.0 - ux * 1.5, y=cy - ny * 3.0 - uy * 1.5)
                p2 = Point(x=cx + nx * 3.0 + ux * 1.5, y=cy + ny * 3.0 + uy * 1.5)
                elems.append(PolyLine(points=[p1, p2], stroke=_IMPULSE_STROKE))
    elif sig_type == "software" and segs:
        targets = [s for s in segs if s[2] >= 20.0] or [max(segs, key=lambda s: s[2])]
        for a, b, ln in targets:
            n_marks = max(1, min(4, int(ln // 42) + 1))
            for idx in range(1, n_marks + 1):
                t = idx / (n_marks + 1)
                cx = a[0] + (b[0] - a[0]) * t
                cy = a[1] + (b[1] - a[1]) * t
                elems.append(Ellipse(center=Point(x=cx, y=cy), horizontalSemiAxis=2.2,
                                     verticalSemiAxis=2.2, fillStyle=_SOLID_FILL,
                                     stroke=_WHITE_MASK_STROKE, rotation=0.0))
                elems.append(Ellipse(center=Point(x=cx, y=cy), horizontalSemiAxis=2.2,
                                     verticalSemiAxis=2.2, fillStyle=_TRANSPARENT_FILL,
                                     stroke=_IMPULSE_STROKE, rotation=0.0))
    elif sig_type == "hydraulic" and segs:
        targets = [s for s in segs if s[2] >= 28.0] or [max(segs, key=lambda s: s[2])]
        for a, b, ln in targets:
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            nx, ny = -uy, ux
            mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
            p1 = Point(x=mx - nx * 3.0, y=my - ny * 3.0)
            p2 = Point(x=mx + nx * 3.0, y=my + ny * 3.0)
            p3 = Point(x=mx + nx * 3.0 + ux * 3.0, y=my + ny * 3.0 + uy * 3.0)
            elems.append(PolyLine(points=[p1, p2, p3], stroke=_IMPULSE_STROKE))
    elif sig_type == "capillary" and segs:
        targets = [s for s in segs if s[2] >= 20.0] or [max(segs, key=lambda s: s[2])]
        for a, b, ln in targets:
            n_marks = max(1, min(4, int(ln // 40) + 1))
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            nx, ny = -uy, ux
            for idx in range(1, n_marks + 1):
                t = idx / (n_marks + 1)
                cx = a[0] + (b[0] - a[0]) * t
                cy = a[1] + (b[1] - a[1]) * t
                elems.append(PolyLine(points=[
                    Point(x=cx - ux * 2.2 - nx * 2.2, y=cy - uy * 2.2 - ny * 2.2),
                    Point(x=cx + ux * 2.2 + nx * 2.2, y=cy + uy * 2.2 + ny * 2.2),
                ], stroke=_IMPULSE_STROKE))
                elems.append(PolyLine(points=[
                    Point(x=cx - ux * 2.2 + nx * 2.2, y=cy - uy * 2.2 + ny * 2.2),
                    Point(x=cx + ux * 2.2 - nx * 2.2, y=cy + uy * 2.2 - ny * 2.2),
                ], stroke=_IMPULSE_STROKE))
    elif sig_type == "wireless" and segs:
        targets = [s for s in segs if s[2] >= 20.0] or [max(segs, key=lambda s: s[2])]
        for a, b, ln in targets:
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            nx, ny = -uy, ux
            mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
            wave = []
            for k in range(-3, 4):
                off = k * 2.2
                amp = (2.4 if (k % 2) else -2.4) if k != 0 else 0.0
                wave.append(Point(x=mx + ux * off + nx * amp, y=my + uy * off + ny * amp))
            elems.append(PolyLine(points=wave, stroke=_IMPULSE_STROKE))
    elif sig_type == "mechanical" and len(route) >= 2:
        for a, b in ((route[0], route[1]), (route[-1], route[-2])):
            ln = math.dist(a, b)
            if ln >= 12.0:
                ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
                cx, cy = a[0] + ux * 5.0, a[1] + uy * 5.0
                elems.append(Ellipse(center=Point(x=cx, y=cy), horizontalSemiAxis=1.6,
                                     verticalSemiAxis=1.6, fillStyle=_TRANSPARENT_FILL,
                                     stroke=_IMPULSE_STROKE, rotation=0.0))

    if show_arrow and sig_type != "process" and len(route) >= 2:
        a, b = route[-2], route[-1]
        ln = math.dist(a, b)
        if ln >= 8.0:
            ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            nx, ny = -uy, ux
            tip = b
            base = (b[0] - ux * 4.2, b[1] - uy * 4.2)
            elems.append(Polygon(
                points=[
                    Point(x=tip[0], y=tip[1]),
                    Point(x=base[0] + nx * 1.8, y=base[1] + ny * 1.8),
                    Point(x=base[0] - nx * 1.8, y=base[1] - ny * 1.8),
                ],
                fillStyle=_SOLID_FILL,
                stroke=_SOLID_ARROW_STROKE,
            ))
    return elems


def _point_to_segment_dist(
    pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    if len2 <= 1e-12:
        return math.dist(pt, a)
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / len2))
    return math.dist(pt, (a[0] + t * dx, a[1] + t * dy))


def _all_nozzle_points(doc: dict) -> list[tuple[str, str, tuple[float, float]]]:
    out: list[tuple[str, str, tuple[float, float]]] = []
    for el in doc.get("elements", []):
        kind = el.get("kind")
        if kind not in symbols.SYMBOLS or kind in VALVE_KINDS:
            continue
        x, y = el.get("x"), el.get("y")
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        for noz, (dx, dy) in symbols.nozzle_offsets(kind).items():
            out.append((el["ref"], noz, (float(x) + dx, float(y) + dy)))
    return out


def _line_polyline(doc: dict, line: dict) -> list[tuple[float, float]]:
    if line.get("kind") == "signal":
        return []
    try:
        p0 = _end_point(doc, line["from"])
        p1 = _end_point(doc, line["to"])
    except (DocError, KeyError, TypeError, ValueError):
        return []
    wps = [(float(w[0]), float(w[1])) for w in line.get("waypoints") or []]
    return _orthogonal_points(p0, p1, wps)


def _point_attached(
    pt: tuple[float, float], doc: dict, exclude_line_ref: str | None, tol: float = 1.0
) -> bool:
    for _, _, npt in _all_nozzle_points(doc):
        if math.dist(pt, npt) <= tol:
            return True
    for other in doc.get("lines", []):
        if other.get("kind") == "signal" or other.get("ref") == exclude_line_ref:
            continue
        pts = _line_polyline(doc, other)
        for a, b in zip(pts, pts[1:]):
            if _point_to_segment_dist(pt, a, b) <= tol:
                return True
    return False


def _is_num_pair(p) -> bool:
    return (
        isinstance(p, (list, tuple))
        and len(p) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p)
    )


def connectivity_warnings(doc: dict) -> list[str]:
    """Non-fatal connectivity & layout advisories for PFD/P&ID drawings."""
    warnings: list[str] = []
    used_nozzles: set[tuple[str, str]] = set()
    nozzle_pts = _all_nozzle_points(doc)

    for line in doc.get("lines", []):
        if line.get("kind") == "signal":
            continue
        lref = line.get("ref", "?")
        frm, to = line.get("from"), line.get("to")
        p0_is_pt = isinstance(frm, dict) and "point" in frm and _is_num_pair(frm["point"])
        p1_is_pt = isinstance(to, dict) and "point" in to and _is_num_pair(to["point"])
        p0_att = _point_attached((float(frm["point"][0]), float(frm["point"][1])), doc, lref) if p0_is_pt else True
        p1_att = _point_attached((float(to["point"][0]), float(to["point"][1])), doc, lref) if p1_is_pt else True
        # Both-ends-unattached is a hard error in validate_doc; only warn on single open ends
        if not (p0_is_pt and p1_is_pt and not p0_att and not p1_att):
            if p0_is_pt and not p0_att:
                warnings.append(
                    f"line {lref}: 'from' point {frm['point']} is not connected to any nozzle or line"
                )
            if p1_is_pt and not p1_att:
                warnings.append(
                    f"line {lref}: 'to' point {to['point']} is not connected to any nozzle or line"
                )

        for end in (frm, to):
            if not isinstance(end, dict):
                continue
            if "element" in end and "nozzle" in end:
                used_nozzles.add((end["element"], end["nozzle"]))
            elif "point" in end and _is_num_pair(end["point"]):
                pt = (float(end["point"][0]), float(end["point"][1]))
                for el_ref, noz, npt in nozzle_pts:
                    if math.dist(pt, npt) <= 1.0:
                        used_nozzles.add((el_ref, noz))

        pts = _line_polyline(doc, line)
        if len(pts) >= 2:
            for vref in line.get("through") or []:
                vel = next((e for e in doc.get("elements", []) if e.get("ref") == vref), None)
                if vel is None:
                    continue
                vx, vy = vel.get("x"), vel.get("y")
                if isinstance(vx, bool) or isinstance(vy, bool) or not isinstance(vx, (int, float)) or not isinstance(vy, (int, float)):
                    continue
                dist = min(_point_to_segment_dist((float(vx), float(vy)), a, b)
                           for a, b in zip(pts, pts[1:]))
                if dist > 20.0:
                    warnings.append(
                        f"valve {vref} on line {lref}: positioned {dist:.1f} units off the line path"
                    )

    for el in doc.get("elements", []):
        kind = el.get("kind")
        if kind not in symbols.SYMBOLS or kind in VALVE_KINDS:
            continue
        nozzles = symbols.nozzle_offsets(kind)
        if not nozzles:
            continue
        unused = sorted(noz for noz in nozzles if (el["ref"], noz) not in used_nozzles)
        if len(unused) == len(nozzles):
            warnings.append(
                f"element {el['ref']} ({kind}): no connected lines "
                f"(unconnected nozzles: {', '.join(unused)})"
            )
        elif unused:
            warnings.append(
                f"element {el['ref']} ({kind}): unconnected nozzle(s): {', '.join(unused)}"
            )

    if doc.get("type") == "pid":
        signalled_refs: set[str] = set()
        for line in doc.get("lines", []):
            if line.get("kind") != "signal":
                continue
            for end_key in ("from", "to"):
                end = line.get(end_key)
                if isinstance(end, dict) and end.get("element"):
                    signalled_refs.add(end["element"])
        for el in doc.get("elements", []):
            ekind = el.get("kind")
            eref = el.get("ref")
            if ekind in ("control_valve", "solenoid_valve") and eref not in signalled_refs:
                warnings.append(
                    f"valve {eref} ({ekind}): no instrument/control signal attached"
                )
            elif ekind in ("transmitter", "controller", "analyzer", "interlock") and eref not in signalled_refs:
                warnings.append(
                    f"instrument {eref} ({ekind}): no signal/impulse line attached"
                )
    return warnings


def validate_doc(doc: dict) -> list[str]:
    """Document-level checks, then structural pyDEXPI validation. Empty = valid."""
    problems: list[str] = []
    allowed = symbols.symbol_kinds_for(doc["type"])
    tags_seen = set()
    for el in doc["elements"]:
        if el.get("kind") not in allowed:
            problems.append(f"element {el.get('ref')}: kind {el.get('kind')!r} not allowed on {doc['type']}")
        for f in ("x", "y"):
            if isinstance(el.get(f), bool) or not isinstance(el.get(f), (int, float)):
                problems.append(f"element {el.get('ref')}: {f} must be numeric")
        tag = el.get("tag")
        if tag:
            if tag in tags_seen:
                problems.append(f"duplicate tag {tag!r}")
            tags_seen.add(tag)
    nozzle_used: dict[tuple[str, str], str] = {}
    mounted_valves: set[str] = set()
    for line in doc["lines"]:
        is_signal = line.get("kind") == "signal"
        if is_signal and line.get("signal_type") not in (None, ""):
            st = str(line.get("signal_type")).strip().lower()
            if st not in SIGNAL_TYPES:
                problems.append(f"line {line.get('ref')}: unknown signal_type {line.get('signal_type')!r}; "
                                f"allowed: {sorted(SIGNAL_TYPES)}")
        if not is_signal and line.get("line_style") not in (None, ""):
            ls = str(line.get("line_style")).strip().lower()
            if ls not in LINE_STYLES:
                problems.append(f"line {line.get('ref')}: unknown line_style {line.get('line_style')!r}; "
                                f"allowed: {sorted(LINE_STYLES)}")
        for vref in line.get("through") or []:
            vel = next((e for e in doc["elements"] if e["ref"] == vref), None)
            if vel is None:
                problems.append(f"line {line.get('ref')}: 'through' references unknown element {vref!r}")
            elif vel.get("kind") not in VALVE_KINDS:
                problems.append(f"line {line.get('ref')}: 'through' element {vref!r} is not a valve")
            elif not is_signal:
                mounted_valves.add(vref)
        for end_key in ("from", "to"):
            end = line.get(end_key)
            if not isinstance(end, dict):
                problems.append(f"line {line.get('ref')}: missing {end_key}")
                continue
            if "point" in end:
                if not _is_num_pair(end["point"]):
                    problems.append(f"line {line.get('ref')}: {end_key}.point must be [x, y]")
                continue
            if is_signal:
                el = next((e for e in doc["elements"] if e["ref"] == end.get("element")), None)
                if el is None:
                    problems.append(f"line {line.get('ref')}: unknown element {end.get('element')!r}")
                continue
            el_ref, noz = end.get("element"), end.get("nozzle")
            el = next((e for e in doc["elements"] if e["ref"] == el_ref), None)
            if el is None:
                problems.append(f"line {line.get('ref')}: unknown element {el_ref!r}")
                continue
            if noz not in symbols.nozzle_offsets(el["kind"]):
                problems.append(f"line {line.get('ref')}: {el_ref} has no nozzle {noz!r}")
                continue
            key = (el_ref, noz)
            if key in nozzle_used:
                problems.append(f"line {line.get('ref')}: nozzle {el_ref}/{noz} already used by line {nozzle_used[key]}")
            else:
                nozzle_used[key] = line.get("ref", "?")
    for run in doc.get("runs", []):
        if doc["type"] not in ("iso",):
            problems.append(f"run {run.get('ref')}: iso runs not allowed on {doc['type']} drawing")
    if problems:
        return problems
    for line in doc["lines"]:
        if line.get("kind") == "signal":
            continue
        frm, to = line.get("from"), line.get("to")
        if (isinstance(frm, dict) and "point" in frm
                and isinstance(to, dict) and "point" in to):
            p0 = (float(frm["point"][0]), float(frm["point"][1]))
            p1 = (float(to["point"][0]), float(to["point"][1]))
            lref = line.get("ref")
            if not _point_attached(p0, doc, lref) and not _point_attached(p1, doc, lref):
                problems.append(
                    f"line {lref}: disconnected floating line — both 'from' ({frm['point']}) "
                    f"and 'to' ({to['point']}) are free points not connected to any nozzle or line"
                )
    for el in doc["elements"]:
        if el.get("kind") in VALVE_KINDS and el.get("ref") not in mounted_valves:
            problems.append(
                f"valve {el.get('ref')} ({el.get('kind')}): not mounted on any line via 'through'"
            )
    if problems:
        return problems
    try:
        model = build_model(doc)
    except DocError as e:
        return [str(e)]
    dexpi_issues = dexpi_validate(model)
    problems.extend(f"{i.short_description}: {i.long_description[:120]}" for i in dexpi_issues)
    return problems


def build_model(doc: dict):
    """Build the transient pyDEXPI EngineeringModel for the document."""
    allowed = symbols.symbol_kinds_for(doc["type"])
    plant_items = []
    plant_by_ref: dict[str, object] = {}
    instruments = []
    shapes = []
    groups = []
    bg_groups = []
    fg_groups = []
    connector_elements = []
    label_elements = []
    equip_boxes = [b for b in (symbols.solid_bounds(e) for e in doc["elements"]
                               if e.get("kind") in NOZZLE_OWNERS) if b is not None]
    min_x = min_y = math.inf
    max_x = max_y = -math.inf
    nozzle_node_positions: dict[tuple[str, str], Point] = {}

    for el in doc["elements"]:
        kind = el.get("kind")
        if kind not in allowed:
            raise DocError(f"element {el.get('ref')}: kind {kind!r} not allowed on {doc['type']}")
        x, y = float(el["x"]), float(el["y"])
        shape = symbols.build_shape(kind, srn=f"SRN-{kind.upper()}", uid=el["ref"], el=el)
        shapes.append(shape)

        if kind in ANNOTATION_ONLY:
            item = ProcessInstrumentationFunction()
            if el.get("tag"):
                item.processInstrumentationFunctionNumber = str(el["tag"])
            instruments.append(item)
        elif kind in NOZZLE_OWNERS:
            cls = PLANT_CLASS[kind]
            nozzles = []
            for noz in symbols.nozzle_offsets(kind):
                nozzles.append(Nozzle(subTagName=noz, nodes=[PipingNode()]))
            item = cls(tagName=el.get("tag"), nozzles=nozzles)
            plant_items.append(item)
            plant_by_ref[el["ref"]] = item
        else:
            # valves: DEXPI inline segment items, attached via a line's "through"
            item = None

        # diagram layer: symbol usage + tag/label text at the label offset
        # (instruments carry their tag inside the bubble, so no outside label)
        lx, ly = symbols.label_offset(kind)
        texts = []
        if el.get("tag") and not symbols.draws_own_tag(kind):
            texts.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                              position=Point(x=x + lx, y=y + ly), rotation=0.0,
                              size=9.0, text=str(el["tag"])))
        eq_data = _equipment_data_text(el) if symbols.category(kind) == "equipment" else ""
        if eq_data:
            dy_off = 11.0 if ly >= 0 else -11.0
            texts.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                              position=Point(x=x + lx, y=y + ly + dy_off), rotation=0.0,
                              size=6.0, text=eq_data))
        elements = [ShapeUsage(shape=shape, isMirrored=False, position=Point(x=x, y=y),
                               rotation=0.0, scaleX=1.0, scaleY=1.0)] + texts
        node_positions = []
        for noz, (dx, dy) in symbols.nozzle_offsets(kind).items():
            pos = Point(x=x + dx, y=y + dy)
            node_positions.append(NodePosition(position=pos))
            nozzle_node_positions[(el["ref"], noz)] = pos

        if item is not None:
            group = RepresentationGroup(represents=item,
                                        groups=[RepresentationTypeGroup(elements=elements)])
            group.nodePositions = node_positions
            fg_groups.append(group)
        else:
            # valve / boundary graphics ride as custom symbols; boundaries go behind lines
            sym = CustomSymbol(elements=elements)
            if symbols.category(kind) == "boundary" and kind in ("package_boundary", "circuit"):
                bg_groups.append(sym)
            else:
                fg_groups.append(sym)

        min_x, min_y = min(min_x, x - 60), min(min_y, y - 60)
        max_x, max_y = max(max_x, x + 60), max(max_y, y + 70)
        # the fixed offset above is breathing room, not a measurement: a column
        # runs to +140 and a tank's head to +102 from the element origin, so a
        # symbol - tagless ones especially - could sit outside the framed bbox
        # and then be cropped by the sheet's draw-area clip. Measure the ink.
        ex0, ey0, ex1, ey1 = _shape_extent(shape)
        min_x, min_y = min(min_x, x + ex0), min(min_y, y + ey0)
        max_x, max_y = max(max_x, x + ex1), max(max_y, y + ey1)
        # ink outside the symbol body counts too: a parametric boundary's w/d
        # and the tag label, which sits at the kind's label offset.
        if el.get("w") or el.get("d"):
            max_x = max(max_x, x + float(el.get("w") or 0))
            max_y = max(max_y, y + float(el.get("d") or 0))
        if el.get("tag") and not symbols.draws_own_tag(kind):
            lx, ly = symbols.label_offset(kind)
            half = 2.8 * len(str(el["tag"]))
            min_x, max_x = min(min_x, x + lx - half), max(max_x, x + lx + half)
            min_y, max_y = min(min_y, y + ly - 6), max(max_y, y + ly + 6)
        if symbols.category(kind) == "equipment":
            eq_data = _equipment_data_text(el)
            if eq_data:
                lx, ly = symbols.label_offset(kind)
                dy_off = 11.0 if ly >= 0 else -11.0
                half = 2.0 * len(eq_data)
                min_x, max_x = min(min_x, x + lx - half), max(max_x, x + lx + half)
                min_y, max_y = min(min_y, y + ly + dy_off - 5), max(max_y, y + ly + dy_off + 5)

    # piping network system + segments with real nozzle connections; valves
    # named in a line's "through" become inline segment items chained by
    # ordered PipingConnections (the structure pyDEXPI's validator expects).
    # kind="signal" lines are dashed instrument connectors (no segment).
    segments = []
    for line in doc.get("lines", []):
        if line.get("kind") == "signal":
            try:
                sig_type = _resolve_signal_type(doc, line)
                route = _signal_route(doc, line)
            except DocError as e:
                raise DocError(f"line {line.get('ref')}: {e}")
            connector_elements.extend(
                _signal_elements(route, sig_type, show_arrow=(line.get("arrow") is not False))
            )
            sig_tag = str(line.get("tag") or "").strip()
            if sig_tag and len(route) >= 2:
                mx, my = _label_anchor(route)
                label_elements.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                                           position=Point(x=mx, y=my + 5.5), rotation=0.0,
                                           size=6.5, text=sig_tag))
            for wx, wy in route:
                min_x, min_y = min(min_x, wx - 10), min(min_y, wy - 10)
                max_x, max_y = max(max_x, wx + 10), max(max_y, wy + 10)
            continue
        chain = []
        for end_key in ("from", "to"):
            end = line.get(end_key)
            if isinstance(end, dict) and "element" in end:
                el = next((e for e in doc["elements"] if e["ref"] == end["element"]), None)
                if el is not None and el.get("kind") in NOZZLE_OWNERS:
                    idx = list(symbols.nozzle_offsets(el["kind"])).index(end["nozzle"])
                    item = plant_by_ref[el["ref"]]
                    chain.append((end_key, item.nozzles[idx]))
                else:
                    chain.append((end_key, None))
            else:
                chain.append((end_key, None))
        through = line.get("through") or []
        inline_valves = []
        for vref in through:
            vel = next((e for e in doc["elements"] if e["ref"] == vref), None)
            if vel is None:
                raise DocError(f"line {line.get('ref')}: 'through' references unknown element {vref!r}")
            if vel.get("kind") not in VALVE_KINDS:
                raise DocError(f"line {line.get('ref')}: 'through' element {vref!r} is not a valve")
            inline_valves.append((None, PLANT_CLASS[vel["kind"]]()))
        chain[1:1] = inline_valves

        seg = PipingNetworkSegment(id=f"seg-{line.get('ref')}",
                                   fluidCode=str(line.get("spec") or "")[:10] or None)
        seg.sourceItem = chain[0][1]
        seg.targetItem = chain[-1][1]
        seg.items = [obj for _, obj in chain[1:-1] if obj is not None]
        connections = []
        for (_, a), (_, b) in zip(chain, chain[1:]):
            connections.append(PipingConnection(sourceItem=a, targetItem=b))
        seg.connections = connections
        segments.append(seg)
        # connector geometry: start -> waypoints -> end (orthogonal)
        try:
            p0 = _end_point(doc, line["from"])
            p1 = _end_point(doc, line["to"])
        except DocError as e:
            raise DocError(f"line {line.get('ref')}: {e}")
        wps = [(float(w[0]), float(w[1])) for w in line.get("waypoints") or []]
        route = _orthogonal_points(p0, p1, wps)
        pts = [Point(x=rx, y=ry) for rx, ry in route]
        try:
            pipe_stroke = _process_stroke(line)
        except DocError as e:
            raise DocError(f"line {line.get('ref')}: {e}")
        connector_elements.append(ConnectorLine(stroke=pipe_stroke, innerPoints=pts))
        arrow = _flow_arrow(route)
        if arrow is not None:
            connector_elements.append(arrow)
        valve_pts = []
        for vref in through:
            vel = next((e for e in doc["elements"] if e["ref"] == vref), None)
            if vel is not None:
                valve_pts.append((float(vel["x"]), float(vel["y"])))
        label = _line_label_text(line)
        stream_no = line.get("stream_no")
        slope = str(line.get("slope") or "").strip()
        if label or stream_no or slope:
            mx, my = _clear_label_anchor(route, valve_pts, solid_boxes=equip_boxes)
            if label:
                label_elements.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                                           position=Point(x=mx, y=my + 7.5), rotation=0.0,
                                           size=8.0, text=label))
            if stream_no:
                # ISO 10628-1 diamond stream-number flag above the line label
                sy = my + 19.5
                dx_d, dy_d = max(12.0, 3.2 * (len(str(stream_no)) + 2)), 7.5
                d_pts = [
                    Point(x=mx - dx_d, y=sy),
                    Point(x=mx, y=sy + dy_d),
                    Point(x=mx + dx_d, y=sy),
                    Point(x=mx, y=sy - dy_d),
                ]
                label_elements.append(Polygon(points=d_pts, fillStyle=_SOLID_FILL, stroke=_WHITE_MASK_STROKE))
                label_elements.append(Polygon(points=d_pts, fillStyle=_TRANSPARENT_FILL, stroke=_IMPULSE_STROKE))
                label_elements.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                                           position=Point(x=mx, y=sy), rotation=0.0,
                                           size=7.0, text=f"[{stream_no}]"))
            if slope:
                label_elements.append(PolyLine(
                    points=[Point(x=mx - 10, y=my - 8), Point(x=mx + 10, y=my - 8),
                            Point(x=mx + 10, y=my - 13), Point(x=mx - 10, y=my - 8)],
                    stroke=_IMPULSE_STROKE,
                ))
                label_elements.append(Text(alignment=_CENTER, color=_BLACK, font="Arial",
                                           position=Point(x=mx, y=my - 18.0), rotation=0.0,
                                           size=5.8, text=f"SLOPE {slope}"))
        for wx, wy in route:
            min_x, min_y = min(min_x, wx - 10), min(min_y, wy - 10)
            max_x, max_y = max(max_x, wx + 10), max(max_y, wy + 10)

    groups = bg_groups + [RepresentationTypeGroup(elements=connector_elements)] + fg_groups
    if label_elements:
        groups.append(RepresentationTypeGroup(elements=label_elements))

    plant = PlantModel(taggedPlantItems=plant_items,
                       processInstrumentationFunctions=instruments)
    if segments:
        plant.pipingNetworkSystems = [PipingNetworkSystem(id="pns-1", segments=segments)]

    if not doc["elements"]:
        min_x, min_y, max_x, max_y = 0.0, 0.0, 400.0, 300.0

    iso_runs = []
    for run in doc.get("runs", []):
        iso_runs.append(run)  # iso runs are rendered by the iso engine, not here

    diagram = Diagram(
        represents=plant, name=doc.get("title") or doc["name"],
        backgroundColor=Color(r=255, g=255, b=255),
        minX=math.floor(min_x), minY=math.floor(min_y),
        maxX=math.ceil(max_x), maxY=math.ceil(max_y),
        groups=groups,
    )
    return EngineeringModel(shapeCatalogues=[ShapeCatalogue(id="cat-1", name="hilir", shapes=shapes)],
                            conceptualModel=plant, diagram=diagram)


def _shape_extent(shape) -> tuple[float, float, float, float]:
    """Ink extent of a symbol in its own local coordinates (see
    symbols.extent_of, which owns the measurement)."""
    return symbols.extent_of(shape)


def render_svg(doc: dict, out_path: str) -> str:
    """Render the sheet content and crop the canvas to the drawn extent.

    pyDEXPI writes a viewBox anchored at the origin, which leaves the diagram's
    own offset (and any padding) as empty canvas — that reads as a wrongly
    scaled drawing once the sheet frame composes it. The diagram bbox is the
    authoritative ink extent, so the root viewBox is rewritten to it.
    """
    model = build_model(doc)
    DrawDiagram(model.diagram).save_svg(object_name=doc["name"], filepath=out_path)
    _upright(out_path, model.diagram)
    _tighten_canvas(out_path, model.diagram)
    return out_path


def _upright(out_path: str, diagram) -> None:
    """Mirror the diagram into SVG's y-down canvas.

    The symbol registry is authored y-up — a column's TOP nozzle sits at +140,
    a tank's dished head above its body at +90 with N2 on its crown at +102,
    a fired heater's stack runs from +40 to +62 — which is also the DEXPI
    convention, and it is why the DEXPI/JSON exports are correct as they stand.
    pyDEXPI's SVG exporter writes those coordinates straight into a y-down
    canvas, so an unflipped sheet draws every item upside down: a tank renders
    with its head at the base and its N2 nozzle appears ~100 units below the
    visible shell (reported as a misplaced nozzle, not as a mirrored sheet).

    Mirroring the diagram about its own bbox restores the authored orientation
    without moving any item relative to its neighbours, because the whole
    diagram flips as one rigid body — every nozzle stays welded to its symbol
    and every line stays connected. Text is counter-flipped about its own
    baseline so labels stay readable and in place.
    """
    import re
    from pathlib import Path

    path = Path(out_path)
    svg = path.read_text(encoding="utf-8")
    y0, y1 = float(diagram.minY), float(diagram.maxY)

    def _counter_flip_text(m):
        tag = m.group(0)
        if "transform=" in tag:
            return tag
        y = re.search(r'\by="([-+]?[\d.]+)"', tag)
        if not y:
            return tag
        # translate(0,2y) scale(1,-1) maps the anchor to itself and mirrors the
        # glyphs, so the parent flip restores them upright at the right place
        return tag[:-1] + f' transform="translate(0,{2 * float(y.group(1)):.4f}) scale(1,-1)">'

    svg = re.sub(r"<text\b[^>]*>", _counter_flip_text, svg)
    svg = re.sub(r'(<g id="diagram-[^"]*"[^>]*?)>',
                 rf'\1 transform="translate(0,{y0 + y1:.4f}) scale(1,-1)">',
                 svg, count=1)
    path.write_text(svg, encoding="utf-8")


def _tighten_canvas(out_path: str, diagram) -> None:
    import re
    from pathlib import Path
    path = Path(out_path)
    svg = path.read_text(encoding="utf-8")
    m = re.search(r"<svg\b[^>]*>", svg, re.S)
    if not m:
        return
    x, y = float(diagram.minX), float(diagram.minY)
    w = max(1.0, float(diagram.maxX) - x)
    h = max(1.0, float(diagram.maxY) - y)
    tag = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}" '
           f'height="{h:.2f}" viewBox="{x:.2f} {y:.2f} {w:.2f} {h:.2f}">')
    path.write_text(svg[:m.start()] + tag + svg[m.end():], encoding="utf-8")


def export_dexpi(doc: dict, out_dir: str) -> dict:
    """Export DEXPI XML + JSON via the documented serializers."""
    model = build_model(doc)
    xml_ser = DexpiXmlSerializer()
    json_ser = JsonSerializer()
    xml_ser.save(model, out_dir, doc["name"])
    json_ser.save(model, out_dir, doc["name"])
    import os
    return {"xml": os.path.join(str(out_dir), doc["name"] + ".xml"),
            "json": os.path.join(str(out_dir), doc["name"] + ".json")}
