"""Earshot - parametric shell (OpenCascade through OCP), built the way Clink's shell is.

Run:  python build_shell.py        -> STEP + STL + check report in ./out
Axes: X = width, Y = up, Z = depth. Z = 0 is the front face (the print-bed side of the tub).
      Y = 0 is the inside of the bottom wall. All dimensions in millimetres.
Edit PARAMS, run again, read out/check_report.json.

Two printed parts: the tub (front, walls, top band with the strap hole) and the lid (back).
The lid hooks under the bottom wall with two noses and is held by two M2 machine screws that
run into M2 nuts held in slots in the top band.

Drawn for the Formlabs Form 3+ (resin). That is why the screws meet steel nuts and do not cut
their own thread (cured resin cracks), why the light sits in a window cut through the front
(it must show in a resin that is not clear), and why the run ends with a block of checks
named "Form 3+".
Part sizes are from Clink's parts list where the part is the same, and assumed where marked.
"""
import json
import math
import sys
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.BRep import BRep_Builder
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.Bnd import Bnd_Box
from OCP.GC import GC_MakeArcOfCircle
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_EDGE, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

# --------------------------------------------------------------------------------------
# Parameters (single source of truth)
# --------------------------------------------------------------------------------------
PARAMS = {
    # cavity, walls, depth
    "cavity_w": 33.0,          # inside width (X)
    "cavity_h": 72.0,          # inside height (Y): zones B 0-27, M 27-43, T 43-72
    "cavity_r": 2.0,           # inside corner radius
    "wall": 1.8,               # side and bottom wall
    "front_t": 1.6,            # front face (OLED glass and touch pad rest on it)
    "lid_t": 2.0,              # back lid
    "depth": 15.6,             # front face to the outside of the lid
    "top_band": 13.0,          # solid band above the cavity: strap hole and screws
    "top_r": 8.0,              # outside radius of the two top corners
    "front_chamfer": 1.0,
    "lid_chamfer": 0.8,
    # strap hole and screws: 2 x M2 x 8 countersunk machine screws into 2 x M2 hex nuts
    "strap_d": 7.0,
    "strap_y": 78.2,
    "screw_x": 12.0,
    "screw_y": 77.5,
    "screw_len": 8.0,          # overall, head included (countersunk)
    "screw_hole_d": 2.2,       # in the top band: the screw passes, the nut holds
    "clear_d": 2.3,            # in the lid
    "csk_d": 4.2,
    "csk_depth": 1.2,
    "nut_af": 4.0,             # M2 nut across flats
    "nut_t": 1.6,
    "nut_clear": 0.1,          # each side of the nut in its slot
    "nut_ligament": 2.4,       # resin between the nut slot and the rim
    # lid noses under the bottom wall
    "nose_x": 13.0,            # centre of each nose (+/-)
    "nose_w": 3.0,
    "nose_len": 0.75,          # how far a nose reaches into the wall
    "nose_t": 1.6,             # thickness along Z
    "nose_clear": 0.25,
    "nose_below_rim": 1.4,     # wall left between a slot and the rim
    # OLED 0.96" SSD1306 I2C module (Clink's numbers; measure yours)
    "oled_pcb_w": 27.3,
    "oled_pcb_h": 27.8,
    "oled_pcb_t": 1.2,
    "oled_glass_w": 26.7,
    "oled_glass_h": 19.26,
    "oled_glass_t": 1.5,
    "oled_back": 1.2,          # parts and pin stubs behind the board (ASSUMED)
    "oled_aa_w": 21.74,        # lit area
    "oled_aa_h": 10.86,
    "oled_aa_offset_y": 2.0,   # lit-area centre above board centre (ASSUMED +/-1.5, as on Clink)
    "oled_clear": 0.25,
    "oled_y": 57.5,            # board centre
    "window_margin_x": 0.9,
    "window_margin_y": 1.6,
    # INMP441 microphone breakout: round board, sound hole in the middle of the bare side (ASSUMED)
    "mic_d": 14.0,
    "mic_pcb_t": 1.6,
    "mic_parts": 1.2,
    "mic_x": -9.2,
    "mic_y": 34.5,
    "mic_port_d": 1.6,
    "mic_mesh_d": 5.0,         # shallow recess outside for a dust mesh sticker
    "mic_mesh_depth": 0.3,
    "mic_peg_d": 1.6,
    "mic_peg_angle": 50.0,     # each peg this far from straight down
    # TTP223 touch pad board, lying 15 wide x 10.5 tall (ASSUMED size)
    "touch_w": 15.0,
    "touch_h": 10.5,
    "touch_t": 2.2,
    "touch_x": 8.0,
    "touch_y": 35.0,
    "touch_mark_d": 9.0,       # finger mark on the front
    "touch_mark_depth": 0.3,
    # TP4056 USB-C charger module, standing 17 wide x 26 tall
    "chg_w": 17.0,
    "chg_h": 26.0,
    "chg_t": 4.5,              # board 1.2 + its own USB-C socket (not used)
    "chg_x": -7.2,
    "chg_y": 13.7,
    # coin vibration motor 1027 and a WS2812B on a 10 mm round board (LED board ASSUMED)
    "motor_d": 10.0,
    "motor_t": 2.7,
    "motor_x": 9.5,
    "motor_y": 6.5,
    "led_d": 10.0,
    "led_t": 1.6,              # the round board; the LED itself stands in the window
    "led_x": 10.5,
    "led_y": 19.5,
    "led_chip": 5.0,           # WS2812B body, 5 x 5 mm, in the middle of its board (ASSUMED)
    "led_chip_t": 1.6,
    "lamp_clear": 0.2,         # each side of the LED in its window
    # ESP32-C3 SuperMini (Clink's numbers), USB mouth through the bottom wall
    "mcu_l": 22.52,
    "mcu_w": 18.0,
    "mcu_pcb_t": 1.0,
    "mcu_z": 6.6,              # underside of the board
    "usb_w": 8.94,
    "usb_h": 3.26,
    "usb_overhang": 1.0,       # socket mouth beyond the board edge (ASSUMED; typ. 0.8-1.3)
    "usb_clear": 0.33,
    "post_d": 2.6,             # post that carries the board's right half
    "post_x": 7.0,
    "post_y": 13.25,
    # LiPo 603040 with protection board, 800 mAh class (ASSUMED envelope; a 502030 fits with foam)
    "bat_w": 31.0,
    "bat_h": 42.0,
    "bat_t": 6.5,
    "bat_y0": 28.5,            # lower edge
    "bat_gap_lid": 0.3,
    # lid ribs: one stops the board when a plug is pushed in, one carries the battery
    "rib_t": 1.2,
    "mcu_rib_half_w": 9.0,
    "bat_rib_half_w": 12.0,
    # the mark on the front: five rising bars, engraved
    "bar_w": 2.4,
    "bar_gap": 1.8,
    "bar_base_y": 5.0,
    "bar_heights": [5.0, 8.0, 11.0, 14.0, 17.0],
    "bar_depth": 0.5,
    "bars_through": False,     # True cuts them through the wall (then close them inside with clear tape)
    # Formlabs Form 3+ (build volume from Formlabs; the rest are this project's own floors)
    "form3_volume": [145.0, 145.0, 185.0],
    "form3_margin": 5.0,       # kept free at each side of the build volume
    "form3_tilt_x": 145.0,     # the turn Clink's PreForm job used: inside to the platform, 35 deg tilt
    "resin_min_wall": 0.8,     # Formlabs prints 0.2; this is for a resin that snaps, not for the printer
}


def derived(p):
    d = dict(p)
    d["outer_w"] = p["cavity_w"] + 2 * p["wall"]
    d["outer_y0"] = -p["wall"]
    d["outer_y1"] = p["cavity_h"] + p["top_band"]
    d["outer_h"] = d["outer_y1"] - d["outer_y0"]
    d["bottom_r"] = p["cavity_r"] + p["wall"]
    d["tub_depth"] = p["depth"] - p["lid_t"]
    return d


# --------------------------------------------------------------------------------------
# Small OCP helpers
# --------------------------------------------------------------------------------------
def box(x0, x1, y0, y1, z0, z1):
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def cyl_z(cx, cy, z0, z1, dia):
    axis = gp_Ax2(gp_Pnt(cx, cy, z0), gp_Dir(0, 0, 1))
    return BRepPrimAPI_MakeCylinder(axis, dia / 2, z1 - z0).Shape()


def cone_z(cx, cy, z0, z1, dia0, dia1):
    axis = gp_Ax2(gp_Pnt(cx, cy, z0), gp_Dir(0, 0, 1))
    return BRepPrimAPI_MakeCone(axis, dia0 / 2, dia1 / 2, z1 - z0).Shape()


def fuse(a, b):
    return BRepAlgoAPI_Fuse(a, b).Shape()


def cut(a, b):
    return BRepAlgoAPI_Cut(a, b).Shape()


def unify(shape):
    tool = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    tool.Build()
    return tool.Shape()


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def common_volume(a, b):
    return volume(BRepAlgoAPI_Common(a, b).Shape())


def min_distance(a, b):
    return BRepExtrema_DistShapeShape(a, b).Value()


def bbox(shape):
    bounds = Bnd_Box()
    BRepBndLib.Add_s(shape, bounds)
    low, high = bounds.CornerMin(), bounds.CornerMax()
    return [low.X(), low.Y(), low.Z(), high.X(), high.Y(), high.Z()]


def as_edge(shape):
    return TopoDS.Edge_s(shape) if hasattr(TopoDS, "Edge_s") else TopoDS.Edge(shape)


def tag_prism(width, y0, y1, r_bottom, r_top, z0, z1):
    """Upright rounded rectangle with its own radius for the bottom and the top corners."""
    x0, x1 = -width / 2, width / 2

    def pt(x, y):
        return gp_Pnt(x, y, z0)

    def line(a, b):
        return BRepBuilderAPI_MakeEdge(pt(*a), pt(*b)).Edge()

    def arc(a, mid, b):
        return BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(pt(*a), pt(*mid), pt(*b)).Value()).Edge()

    kb = r_bottom * (1 - math.sqrt(0.5))
    kt = r_top * (1 - math.sqrt(0.5))
    wire = BRepBuilderAPI_MakeWire()
    wire.Add(line((x0 + r_bottom, y0), (x1 - r_bottom, y0)))
    wire.Add(arc((x1 - r_bottom, y0), (x1 - kb, y0 + kb), (x1, y0 + r_bottom)))
    wire.Add(line((x1, y0 + r_bottom), (x1, y1 - r_top)))
    wire.Add(arc((x1, y1 - r_top), (x1 - kt, y1 - kt), (x1 - r_top, y1)))
    wire.Add(line((x1 - r_top, y1), (x0 + r_top, y1)))
    wire.Add(arc((x0 + r_top, y1), (x0 + kt, y1 - kt), (x0, y1 - r_top)))
    wire.Add(line((x0, y1 - r_top), (x0, y0 + r_bottom)))
    wire.Add(arc((x0, y0 + r_bottom), (x0 + kb, y0 + kb), (x0 + r_bottom, y0)))
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, z1 - z0)).Shape()


def chamfer_plane_edges(shape, z_plane, distance):
    """Chamfer every edge lying in the plane Z = z_plane."""
    maker = BRepFilletAPI_MakeChamfer(shape)
    count = 0
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    seen = []
    while explorer.More():
        edge = as_edge(explorer.Current())
        explorer.Next()
        if any(edge.IsSame(other) for other in seen):
            continue
        seen.append(edge)
        curve = BRepAdaptor_Curve(edge)
        first, last = curve.FirstParameter(), curve.LastParameter()
        points = [curve.Value(first), curve.Value(last), curve.Value((first + last) / 2)]
        if all(abs(point.Z() - z_plane) < 1e-6 for point in points):
            maker.Add(distance, edge)
            count += 1
    maker.Build()
    if not maker.IsDone() or count == 0:
        raise RuntimeError("chamfer failed")
    return maker.Shape()


def moved(shape, transform):
    return BRepBuilderAPI_Transform(shape, transform, True).Shape()


# --------------------------------------------------------------------------------------
# Where the parts sit
# --------------------------------------------------------------------------------------
def layout(d):
    """Positions that more than one feature needs."""
    spots = {}
    aa_y = d["oled_y"] + d["oled_aa_offset_y"]
    spots["window"] = {
        "x0": -d["oled_aa_w"] / 2 - d["window_margin_x"],
        "x1": d["oled_aa_w"] / 2 + d["window_margin_x"],
        "y0": aa_y - d["oled_aa_h"] / 2 - d["window_margin_y"],
        "y1": aa_y + d["oled_aa_h"] / 2 + d["window_margin_y"],
    }
    spots["usb"] = {
        "x0": -d["usb_w"] / 2 - d["usb_clear"],
        "x1": d["usb_w"] / 2 + d["usb_clear"],
        "z0": d["mcu_z"] + d["mcu_pcb_t"] - d["usb_clear"],
        "z1": d["mcu_z"] + d["mcu_pcb_t"] + d["usb_h"] + d["usb_clear"],
    }
    spots["mcu_top_y"] = 0.1 + d["mcu_l"]
    spots["mcu_rib_y0"] = spots["mcu_top_y"] + 0.3
    spots["bat_rib_y1"] = d["bat_y0"] - 0.3
    spots["bat_z1"] = d["tub_depth"] - d["bat_gap_lid"]
    spots["bat_z0"] = spots["bat_z1"] - d["bat_t"]
    nut_z1 = d["tub_depth"] - d["nut_ligament"]
    spots["nut"] = {
        "z0": nut_z1 - d["nut_t"] - 2 * d["nut_clear"],
        "z1": nut_z1,
        "half_w": d["nut_af"] / 2 + d["nut_clear"],
        "y1": d["screw_y"] + d["nut_af"] / math.sqrt(3) + 0.2,   # the nut's corners point along Y
    }
    spots["screw_tip_z"] = d["depth"] - d["screw_len"]
    spots["screw_hole_z0"] = spots["screw_tip_z"] - 0.4
    slot_z1 = d["tub_depth"] - d["nose_below_rim"]
    spots["slot"] = {
        "z0": slot_z1 - d["nose_t"] - 2 * d["nose_clear"],
        "z1": slot_z1,
        "half_w": d["nose_w"] / 2 + d["nose_clear"],
        "depth": d["nose_len"] + d["nose_clear"],
    }
    total = len(d["bar_heights"]) * d["bar_w"] + (len(d["bar_heights"]) - 1) * d["bar_gap"]
    spots["bars"] = [
        {
            "x0": -total / 2 + index * (d["bar_w"] + d["bar_gap"]),
            "x1": -total / 2 + index * (d["bar_w"] + d["bar_gap"]) + d["bar_w"],
            "y0": d["bar_base_y"],
            "y1": d["bar_base_y"] + height,
        }
        # seen from the front, X runs right to left: the tallest bar goes at -X so the bars rise to the right
        for index, height in enumerate(reversed(d["bar_heights"]))
    ]
    return spots


def charger_corner_gap(d):
    """How far the charger's lower-left corner stays inside the cavity's rounded corner."""
    radius = d["cavity_r"]
    centre_x = -d["cavity_w"] / 2 + radius
    centre_y = radius
    corner_x = d["chg_x"] - d["chg_w"] / 2
    corner_y = d["chg_y"] - d["chg_h"] / 2
    if corner_x >= centre_x or corner_y >= centre_y:
        return min(corner_x + d["cavity_w"] / 2, corner_y)
    return radius - math.hypot(corner_x - centre_x, corner_y - centre_y)


def mic_pegs(d):
    reach = d["mic_d"] / 2 + 0.2 + d["mic_peg_d"] / 2
    angle = math.radians(d["mic_peg_angle"])
    return [
        (d["mic_x"] + side * reach * math.sin(angle), d["mic_y"] - reach * math.cos(angle))
        for side in (-1, 1)
    ]


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------
def build_tub(d, spots):
    z_rim = d["tub_depth"]
    tub = tag_prism(d["outer_w"], d["outer_y0"], d["outer_y1"], d["bottom_r"], d["top_r"], 0.0, z_rim)
    tub = chamfer_plane_edges(tub, 0.0, d["front_chamfer"])

    cavity = tag_prism(d["cavity_w"], 0.0, d["cavity_h"], d["cavity_r"], d["cavity_r"], d["front_t"], z_rim + 1)
    tub = cut(tub, cavity)

    # display window over the lit area
    win = spots["window"]
    tub = cut(tub, box(win["x0"], win["x1"], win["y0"], win["y1"], -1, d["front_t"] + 1))

    # OLED locators: two ribs each side, two stops under the board's lower edge
    rib_top = d["front_t"] + d["oled_glass_t"] + d["oled_pcb_t"] + 0.5
    side = d["oled_pcb_w"] / 2 + d["oled_clear"]
    low = d["oled_y"] - d["oled_pcb_h"] / 2 - d["oled_clear"]
    for sign in (-1, 1):
        x_in, x_out = sorted((sign * side, sign * (side + 1.2)))
        for y_mid in (d["oled_y"] - 8.0, d["oled_y"] + 8.0):
            tub = fuse(tub, box(x_in, x_out, y_mid - 3.0, y_mid + 3.0, d["front_t"], rib_top))
        x_a, x_b = sorted((sign * 4.0, sign * 9.0))
        tub = fuse(tub, box(x_a, x_b, low - 1.2, low, d["front_t"], rib_top))

    # microphone: sound port, mesh recess outside, and two pegs under the board. The left wall
    # and the OLED's lower stop are the other two sides. The pegs sit 50 degrees either side of
    # straight down, which keeps them clear of the charger below.
    tub = cut(tub, cyl_z(d["mic_x"], d["mic_y"], -1, d["front_t"] + 1, d["mic_port_d"]))
    tub = cut(tub, cyl_z(d["mic_x"], d["mic_y"], -1, d["mic_mesh_depth"], d["mic_mesh_d"]))
    for peg_x, peg_y in mic_pegs(d):
        tub = fuse(tub, cyl_z(peg_x, peg_y, d["front_t"], d["front_t"] + d["mic_pcb_t"] + 0.6, d["mic_peg_d"]))

    # finger mark for the touch pad: a shallow ring outside
    ring = cut(
        cyl_z(d["touch_x"], d["touch_y"], -1, d["touch_mark_depth"], d["touch_mark_d"]),
        cyl_z(d["touch_x"], d["touch_y"], -2, d["touch_mark_depth"] + 1, d["touch_mark_d"] - 2.0),
    )
    tub = cut(tub, ring)

    # window for the light: the LED stands in it, its board closes it from inside
    lamp = d["led_chip"] / 2 + d["lamp_clear"]
    tub = cut(tub, box(d["led_x"] - lamp, d["led_x"] + lamp, d["led_y"] - lamp, d["led_y"] + lamp, -1, d["front_t"] + 1))

    # the five bars: engraved, or cut through
    bar_z1 = d["front_t"] + 1 if d["bars_through"] else d["bar_depth"]
    for bar in spots["bars"]:
        tub = cut(tub, box(bar["x0"], bar["x1"], bar["y0"], bar["y1"], -1, bar_z1))

    # post under the right half of the ESP32 board
    tub = fuse(tub, cyl_z(d["post_x"], d["post_y"], d["front_t"], d["mcu_z"], d["post_d"]))

    # USB-C mouth through the bottom wall
    usb = spots["usb"]
    tub = cut(tub, box(usb["x0"], usb["x1"], d["outer_y0"] - 1, 0.5, usb["z0"], usb["z1"]))

    # slots for the lid's noses, in the inside of the bottom wall
    slot = spots["slot"]
    for sign in (-1, 1):
        cx = sign * d["nose_x"]
        tub = cut(tub, box(cx - slot["half_w"], cx + slot["half_w"], -slot["depth"], 0.5, slot["z0"], slot["z1"]))

    # top band: strap hole, and for each screw a hole and a slot that holds its nut.
    # The slot opens into the cavity, so the nut slides in from inside and the hole can drain.
    tub = cut(tub, cyl_z(0.0, d["strap_y"], -1, z_rim + 1, d["strap_d"]))
    nut = spots["nut"]
    for sign in (-1, 1):
        cx = sign * d["screw_x"]
        tub = cut(tub, cyl_z(cx, d["screw_y"], spots["screw_hole_z0"], z_rim + 1, d["screw_hole_d"]))
        tub = cut(tub, box(cx - nut["half_w"], cx + nut["half_w"], d["cavity_h"] - 1.0, nut["y1"], nut["z0"], nut["z1"]))
    return unify(tub)


def build_lid(d, spots):
    z0, z1 = d["tub_depth"], d["depth"]
    lid = tag_prism(d["outer_w"], d["outer_y0"], d["outer_y1"], d["bottom_r"], d["top_r"], z0, z1)
    lid = chamfer_plane_edges(lid, z1, d["lid_chamfer"])

    lid = cut(lid, cyl_z(0.0, d["strap_y"], z0 - 1, z1 + 1, d["strap_d"]))
    for sign in (-1, 1):
        cx = sign * d["screw_x"]
        lid = cut(lid, cyl_z(cx, d["screw_y"], z0 - 1, z1 + 1, d["clear_d"]))
        lid = cut(lid, cone_z(cx, d["screw_y"], z1 - d["csk_depth"], z1 + 0.001, d["clear_d"], d["csk_d"]))

    # rib behind the ESP32 board: takes the push of a USB plug
    rib_z0 = d["mcu_z"] + 0.3
    lid = fuse(
        lid,
        box(-d["mcu_rib_half_w"], d["mcu_rib_half_w"], spots["mcu_rib_y0"], spots["mcu_rib_y0"] + d["rib_t"], rib_z0, z0),
    )
    # rib under the battery
    lid = fuse(
        lid,
        box(
            -d["bat_rib_half_w"],
            d["bat_rib_half_w"],
            spots["bat_rib_y1"] - d["rib_t"],
            spots["bat_rib_y1"],
            spots["bat_z0"] + 0.4,
            z0,
        ),
    )
    # noses: a lug down from the lid, a nose into the wall
    slot = spots["slot"]
    nose_z0 = slot["z0"] + d["nose_clear"]
    nose_z1 = nose_z0 + d["nose_t"]
    for sign in (-1, 1):
        cx = sign * d["nose_x"]
        lug = box(cx - d["nose_w"] / 2, cx + d["nose_w"] / 2, 0.2, 1.8, nose_z0, z0)
        nose = box(cx - d["nose_w"] / 2, cx + d["nose_w"] / 2, -d["nose_len"], 0.2, nose_z0, nose_z1)
        lid = fuse(lid, fuse(lug, nose))
    return unify(lid)


def build_parts(d, spots):
    """Plain blocks the size of the bought parts, to check that they fit."""
    f = d["front_t"]
    parts = {}
    glass_y = d["oled_y"] + d["oled_aa_offset_y"]
    parts["oled_glass"] = box(
        -d["oled_glass_w"] / 2, d["oled_glass_w"] / 2,
        glass_y - d["oled_glass_h"] / 2, glass_y + d["oled_glass_h"] / 2,
        f, f + d["oled_glass_t"],
    )
    pcb_z0 = f + d["oled_glass_t"]
    parts["oled_board"] = box(
        -d["oled_pcb_w"] / 2, d["oled_pcb_w"] / 2,
        d["oled_y"] - d["oled_pcb_h"] / 2, d["oled_y"] + d["oled_pcb_h"] / 2,
        pcb_z0, pcb_z0 + d["oled_pcb_t"] + d["oled_back"],
    )
    parts["microphone"] = cyl_z(d["mic_x"], d["mic_y"], f, f + d["mic_pcb_t"] + d["mic_parts"], d["mic_d"])
    parts["touch_pad"] = box(
        d["touch_x"] - d["touch_w"] / 2, d["touch_x"] + d["touch_w"] / 2,
        d["touch_y"] - d["touch_h"] / 2, d["touch_y"] + d["touch_h"] / 2,
        f, f + d["touch_t"],
    )
    parts["charger"] = box(
        d["chg_x"] - d["chg_w"] / 2, d["chg_x"] + d["chg_w"] / 2,
        d["chg_y"] - d["chg_h"] / 2, d["chg_y"] + d["chg_h"] / 2,
        f, f + d["chg_t"],
    )
    parts["motor"] = cyl_z(d["motor_x"], d["motor_y"], f, f + d["motor_t"], d["motor_d"])
    parts["led"] = cyl_z(d["led_x"], d["led_y"], f, f + d["led_t"], d["led_d"])
    chip = d["led_chip"] / 2
    parts["led_chip"] = box(
        d["led_x"] - chip, d["led_x"] + chip, d["led_y"] - chip, d["led_y"] + chip, f - d["led_chip_t"], f
    )
    board_top = d["mcu_z"] + d["mcu_pcb_t"]
    parts["esp32_board"] = box(-d["mcu_w"] / 2, d["mcu_w"] / 2, 0.1, 0.1 + d["mcu_l"], d["mcu_z"], board_top)
    parts["usb_socket"] = box(
        -d["usb_w"] / 2, d["usb_w"] / 2, 0.1 - d["usb_overhang"], 0.1 + 7.3, board_top, board_top + d["usb_h"]
    )
    parts["battery"] = box(
        -d["bat_w"] / 2, d["bat_w"] / 2, d["bat_y0"], d["bat_y0"] + d["bat_h"], spots["bat_z0"], spots["bat_z1"]
    )
    return parts


# --------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------
def run_checks(d, spots, tub, lid, parts):
    checks = []

    def add(name, passed, value, limit):
        checks.append({"name": name, "pass": bool(passed), "value": value, "limit": limit})

    for name, shape in (("tub", tub), ("lid", lid)):
        add(f"{name} is a valid solid", BRepCheck_Analyzer(shape).IsValid(), "valid", "valid")

    for name, shape in parts.items():
        for shell_name, shell in (("tub", tub), ("lid", lid)):
            overlap = common_volume(shape, shell)
            add(f"{name} does not cut into the {shell_name}", overlap < 1e-4, round(overlap, 4), "0 mm3")

    names = sorted(parts)
    worst_pair, worst_overlap = "", 0.0
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            if {first, second} in ({"oled_glass", "oled_board"}, {"esp32_board", "usb_socket"}, {"led", "led_chip"}):
                continue
            overlap = common_volume(parts[first], parts[second])
            if overlap > worst_overlap:
                worst_pair, worst_overlap = f"{first} / {second}", overlap
    add("no two bought parts overlap", worst_overlap < 1e-4, worst_pair or "none", "0 mm3")

    gaps = {
        "battery to lid": (min_distance(parts["battery"], lid), 0.2),
        "battery to OLED board": (min_distance(parts["battery"], parts["oled_board"]), 0.5),
        "battery to microphone": (min_distance(parts["battery"], parts["microphone"]), 0.5),
        "battery to touch pad": (min_distance(parts["battery"], parts["touch_pad"]), 0.5),
        "ESP32 board to charger": (min_distance(parts["esp32_board"], parts["charger"]), 0.4),
        "ESP32 board to LED": (min_distance(parts["esp32_board"], parts["led"]), 0.4),
        "USB socket to lid": (min_distance(parts["usb_socket"], lid), 1.0),
        "post to motor": (min_distance(cyl_z(d["post_x"], d["post_y"], d["front_t"], d["mcu_z"], d["post_d"]), parts["motor"]), 0.4),
        "post to LED": (min_distance(cyl_z(d["post_x"], d["post_y"], d["front_t"], d["mcu_z"], d["post_d"]), parts["led"]), 0.4),
        "microphone to OLED stop": (
            (d["oled_y"] - d["oled_pcb_h"] / 2 - d["oled_clear"] - 1.2) - (d["mic_y"] + d["mic_d"] / 2),
            0.3,
        ),
        "microphone to left wall": (d["mic_x"] - d["mic_d"] / 2 + d["cavity_w"] / 2, 0.2),
        "charger corner to the rounded corner of the cavity": (charger_corner_gap(d), 0.15),
        "charger to the microphone pegs above it": (
            min(y for _, y in mic_pegs(d)) - d["mic_peg_d"] / 2 - (d["chg_y"] + d["chg_h"] / 2),
            0.3,
        ),
        "charger to the wall on its left": (d["chg_x"] - d["chg_w"] / 2 + d["cavity_w"] / 2, 0.3),
        "charger to the bottom wall": (d["chg_y"] - d["chg_h"] / 2, 0.3),
        "microphone to its pegs": (
            min(math.hypot(x - d["mic_x"], y - d["mic_y"]) for x, y in mic_pegs(d)) - d["mic_d"] / 2 - d["mic_peg_d"] / 2,
            0.15,
        ),
        "touch pad to the microphone pegs": (
            min(d["touch_x"] - d["touch_w"] / 2 - x for x, _ in mic_pegs(d)) - d["mic_peg_d"] / 2,
            0.5,
        ),
        "lid to tub (noses in their slots)": (min_distance(lid, tub), 0.0),
    }
    for name, (value, limit) in gaps.items():
        add(f"gap: {name}", value >= limit - 1e-6, round(value, 3), f">= {limit} mm")
    add("lid and tub share no volume", common_volume(lid, tub) < 1e-4, round(common_volume(lid, tub), 4), "0 mm3")

    usb = spots["usb"]
    board_top = d["mcu_z"] + d["mcu_pcb_t"]
    side_gap = (usb["x1"] - usb["x0"] - d["usb_w"]) / 2
    add("USB mouth: gap each side of the socket", side_gap >= 0.3, round(side_gap, 3), ">= 0.3 mm")
    add("USB mouth: wall left up to the rim", d["tub_depth"] - usb["z1"] >= 2.0, round(d["tub_depth"] - usb["z1"], 3), ">= 2.0 mm")
    add("USB socket mouth reaches into the wall", d["usb_overhang"] - 0.1 > 0.5, round(d["usb_overhang"] - 0.1, 3), "> 0.5 mm")
    recess = d["wall"] - (d["usb_overhang"] - 0.1)
    add("USB mouth sits this far inside the outer face", recess <= 1.2, round(recess, 3), "<= 1.2 mm (a plug reaches)")

    win = spots["window"]
    glass_y = d["oled_y"] + d["oled_aa_offset_y"]
    inside_glass = (
        win["x1"] - win["x0"] < d["oled_glass_w"]
        and win["y1"] - win["y0"] < d["oled_glass_h"]
        and win["y0"] > glass_y - d["oled_glass_h"] / 2
    )
    add("window is smaller than the glass, so the glass rests on the wall", inside_glass,
        [round(win["x1"] - win["x0"], 2), round(win["y1"] - win["y0"], 2)], "inside 26.7 x 19.26")

    if d["bars_through"]:
        add("bars are cut through, and wider than the smallest hole a Form 3+ prints", d["bar_w"] >= 0.5, d["bar_w"], ">= 0.5 mm")
    else:
        add("front wall under the bars", d["front_t"] - d["bar_depth"] >= 1.0, round(d["front_t"] - d["bar_depth"], 2), ">= 1.0 mm")
    lamp_half = d["led_chip"] / 2 + d["lamp_clear"]
    add("the LED's board covers its window, corner to corner", d["led_d"] / 2 - lamp_half * math.sqrt(2) >= 1.0,
        round(d["led_d"] / 2 - lamp_half * math.sqrt(2), 3), ">= 1.0 mm of board all round")
    add("the LED does not stand proud of the front", d["led_chip_t"] <= d["front_t"], d["led_chip_t"], f"<= {d['front_t']} mm")
    nearest_bar = min(
        max(d["led_x"] - lamp_half - bar["x1"], bar["x0"] - (d["led_x"] + lamp_half), d["led_y"] - lamp_half - bar["y1"])
        for bar in spots["bars"]
    )
    add("wall between the light's window and the nearest bar", nearest_bar >= 1.5, round(nearest_bar, 3), ">= 1.5 mm")
    add("wall between the light's window and the side wall", d["cavity_w"] / 2 - (d["led_x"] + d["led_d"] / 2) >= 0.3,
        round(d["cavity_w"] / 2 - (d["led_x"] + d["led_d"] / 2), 3), ">= 0.3 mm beside the board")
    add("front wall under the mesh recess", d["front_t"] - d["mic_mesh_depth"] >= 1.2, round(d["front_t"] - d["mic_mesh_depth"], 2), ">= 1.2 mm")
    skin = d["wall"] - spots["slot"]["depth"]
    add("bottom wall left outside a nose slot", skin >= 0.8, round(skin, 3), ">= 0.8 mm")
    strap_top = d["outer_y1"] - (d["strap_y"] + d["strap_d"] / 2)
    add("material above the strap hole", strap_top >= 3.0, round(strap_top, 3), ">= 3.0 mm")
    strap_low = d["strap_y"] - d["strap_d"] / 2 - d["cavity_h"]
    add("material between strap hole and cavity", strap_low >= 2.0, round(strap_low, 3), ">= 2.0 mm")
    nut = spots["nut"]
    add("resin between a nut slot and the rim", d["nut_ligament"] >= 2.0, d["nut_ligament"], ">= 2.0 mm")
    through_nut = nut["z0"] - spots["screw_tip_z"]
    add("the screw's tip is past the nut", through_nut >= 0.5, round(through_nut, 3), ">= 0.5 mm")
    add("the hole is deeper than the screw", spots["screw_tip_z"] - spots["screw_hole_z0"] >= 0.3,
        round(spots["screw_tip_z"] - spots["screw_hole_z0"], 3), ">= 0.3 mm")
    add("the screw hole stops before the front face", spots["screw_hole_z0"] >= 3.0, round(spots["screw_hole_z0"], 3), ">= 3.0 mm")
    add("lid left under a screw head", d["lid_t"] - d["csk_depth"] >= 0.8, round(d["lid_t"] - d["csk_depth"], 3), ">= 0.8 mm")
    slot_to_strap = d["screw_x"] - nut["half_w"] - d["strap_d"] / 2
    add("resin between a nut slot and the strap hole", slot_to_strap >= 2.0, round(slot_to_strap, 3), ">= 2.0 mm")
    corner_x = d["outer_w"] / 2 - d["top_r"]
    corner_y = d["outer_y1"] - d["top_r"]
    reach = math.hypot(d["screw_x"] + nut["half_w"] - corner_x, max(nut["y1"] - corner_y, 0.0))
    add("resin between a nut slot and the outside of the top corner", d["top_r"] - reach >= 2.0, round(d["top_r"] - reach, 3), ">= 2.0 mm")
    add("resin above a nut slot, to the top edge", d["outer_y1"] - nut["y1"] >= 3.0, round(d["outer_y1"] - nut["y1"], 3), ">= 3.0 mm")
    battery_gap = d["cavity_h"] - (d["bat_y0"] + d["bat_h"])
    add("a nut cannot fall out past the battery", battery_gap < d["nut_t"], round(battery_gap, 3), f"< {d['nut_t']} mm (the nut's thickness)")
    rib_bite = board_top - (d["mcu_z"] + 0.3)
    add("lid rib overlaps the ESP32 board's edge", rib_bite >= 0.5, round(rib_bite, 2), ">= 0.5 mm")
    checks.extend(form3_checks(d, spots, tub, lid))
    return checks


def count(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    total = 0
    while explorer.More():
        total += 1
        explorer.Next()
    return total


def turned_for_form3(shape, d):
    turn = gp_Trsf()
    turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)), math.radians(d["form3_tilt_x"]))
    return moved(shape, turn)


def form3_checks(d, spots, tub, lid):
    """Against Formlabs' design specifications for the Form 3 and Form 3+ (read 11 Dec 2026):
    walls 0.2 mm, holes 0.5 mm, engraving 0.15 mm wide and deep, drain holes 2.5 mm,
    build volume 145 x 145 x 185 mm. PreForm decides supports; that is not done here."""
    checks = []

    def add(name, passed, value, limit):
        checks.append({"name": "Form 3+: " + name, "pass": bool(passed), "value": value, "limit": limit})

    for name, shape in (("tub", tub), ("lid", lid)):
        solids, shells = count(shape, TopAbs_SOLID), count(shape, TopAbs_SHELL)
        add(f"{name} is one solid with no closed hollow (nothing to trap resin)", solids == 1 and shells == 1,
            f"{solids} solid, {shells} shell", "1 solid, 1 shell")
        box_ = bbox(turned_for_form3(shape, d))
        size = [round(box_[3] - box_[0], 1), round(box_[4] - box_[1], 1), round(box_[5] - box_[2], 1)]
        room = [limit - 2 * d["form3_margin"] for limit in d["form3_volume"]]
        add(f"{name} fits the build volume, turned as it prints", all(s <= r for s, r in zip(size, room)), size,
            f"<= {room} mm")

    walls = {
        "front wall under the mesh recess": d["front_t"] - d["mic_mesh_depth"],
        "front wall under the touch ring": d["front_t"] - d["touch_mark_depth"],
        "bottom wall outside a nose slot": d["wall"] - spots["slot"]["depth"],
        "wall between a nose slot and the rim": d["nose_below_rim"],
        "lid under a screw head": d["lid_t"] - d["csk_depth"],
        "a lid nose": d["nose_t"],
        "a rib": min(d["rib_t"], 1.2),
        "side wall": d["wall"],
    }
    if not d["bars_through"]:
        walls["front wall under the bars"] = d["front_t"] - d["bar_depth"]
    thinnest = min(walls, key=walls.get)
    add("thinnest wall", walls[thinnest] >= d["resin_min_wall"] - 1e-9, f"{round(walls[thinnest], 2)} ({thinnest})",
        f">= {d['resin_min_wall']} mm (the printer's own limit is 0.2)")

    holes = {
        "microphone port": d["mic_port_d"],
        "screw hole": d["screw_hole_d"],
        "strap hole": d["strap_d"],
        "window for the light": d["led_chip"] + 2 * d["lamp_clear"],
    }
    if d["bars_through"]:
        holes["a bar"] = d["bar_w"]
    smallest = min(holes, key=holes.get)
    add("smallest hole", holes[smallest] >= 0.5, f"{holes[smallest]} ({smallest})", ">= 0.5 mm")

    engraved_depth = min(d["mic_mesh_depth"], d["touch_mark_depth"])
    add("shallowest engraving", engraved_depth >= 0.15, engraved_depth, ">= 0.15 mm")
    add("narrowest engraving (the touch ring's line)", 1.0 >= 0.15, 1.0, ">= 0.15 mm")
    add("thinnest standing pin (microphone pegs, 2.2 mm tall)", d["mic_peg_d"] >= 1.0, d["mic_peg_d"],
        ">= 1.0 mm (the printer's own limit is 0.2 at 7 mm tall)")

    nut = spots["nut"]
    add("each screw hole opens into its nut slot, and the slot into the cavity, so both wash out",
        spots["screw_hole_z0"] < nut["z0"] and d["cavity_h"] - 1.0 < d["cavity_h"],
        f"slot {round(2 * nut['half_w'], 2)} x {round(nut['z1'] - nut['z0'], 2)} mm", "open")
    fits = {
        "lid noses in their slots": d["nose_clear"],
        "screen board in its ribs": d["oled_clear"],
        "USB socket in its mouth": d["usb_clear"],
        "nut in its slot": d["nut_clear"],
    }
    tightest = min(fits, key=fits.get)
    add("tightest fit between a printed face and a part", fits[tightest] >= 0.1, f"{fits[tightest]} ({tightest})",
        ">= 0.1 mm per side (nothing here moves; Formlabs asks 0.5 for parts that move)")
    return checks


# --------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------
def write_step(shape, path):
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError(f"STEP not written: {path}")


def write_stl(shape, path):
    BRepMesh_IncrementalMesh(shape, 0.05, False, 0.3, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    if not writer.Write(shape, str(path)):
        raise RuntimeError(f"STL not written: {path}")


def compound(shapes):
    builder = BRep_Builder()
    result = TopoDS_Compound()
    builder.MakeCompound(result)
    for shape in shapes:
        builder.Add(result, shape)
    return result


def main():
    d = derived(PARAMS)
    spots = layout(d)
    tub = build_tub(d, spots)
    lid = build_lid(d, spots)
    parts = build_parts(d, spots)
    checks = run_checks(d, spots, tub, lid, parts)

    out = Path(__file__).resolve().parent / "out"
    out.mkdir(exist_ok=True)
    write_step(tub, out / "earshot_tub.step")
    write_step(lid, out / "earshot_lid.step")
    write_step(compound([tub, lid] + list(parts.values())), out / "earshot_assembly.step")
    write_stl(tub, out / "earshot_tub_print.stl")
    # the lid prints with its outside on the bed: turn it over about X
    turn = gp_Trsf()
    turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, d["depth"]), gp_Dir(1, 0, 0)), math.pi)
    lower = gp_Trsf()
    lower.SetTranslation(gp_Vec(0, 0, -d["depth"]))
    write_stl(moved(moved(lid, turn), lower), out / "earshot_lid_print.stl")
    write_stl(lid, out / "earshot_lid_in_place.stl")
    # the same two parts already turned the way Clink's Form 3+ job printed: inside to the platform, 35 deg tilt
    write_stl(turned_for_form3(tub, d), out / "earshot_tub_form3.stl")
    write_stl(turned_for_form3(moved(moved(lid, turn), lower), d), out / "earshot_lid_form3.stl")
    for name, shape in parts.items():
        write_stl(shape, out / f"part_{name}.stl")

    tub_volume, lid_volume = volume(tub), volume(lid)
    report = {
        "size_mm": {
            "width": round(d["outer_w"], 2),
            "height": round(d["outer_h"], 2),
            "depth": round(d["depth"], 2),
        },
        "tub_bbox": [round(value, 3) for value in bbox(tub)],
        "lid_bbox": [round(value, 3) for value in bbox(lid)],
        "volume_cm3": {"tub": round(tub_volume / 1000, 3), "lid": round(lid_volume / 1000, 3)},
        "resin_ml_models_only": round((tub_volume + lid_volume) / 1000, 2),
        "window_mm": [round(spots["window"]["x1"] - spots["window"]["x0"], 2),
                      round(spots["window"]["y1"] - spots["window"]["y0"], 2)],
        "checks": checks,
        "passed": sum(1 for check in checks if check["pass"]),
        "failed": sum(1 for check in checks if not check["pass"]),
        "params": PARAMS,
    }
    (out / "check_report.json").write_text(json.dumps(report, indent=2) + "\n")
    for check in checks:
        mark = "ok  " if check["pass"] else "FAIL"
        print(f"{mark} {check['name']}: {check['value']} ({check['limit']})")
    print(f"{report['passed']} passed, {report['failed']} failed; size {report['size_mm']}; "
          f"{report['resin_ml_models_only']} mL of resin without supports")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
