"""
HermesLauncher - parametric bungee rail launcher for Hermes, built by script.

Coordinates
-----------
RAIL FRAME (used for most parts): X along the rail from the rear end (forward),
Y to the left, Z up from the rail's bottom face. Rail is 40 x 40 4040 V-slot,
so the top face is Z = 40, side faces Y = +/-20.
WORLD: the rail frame rotated nose-up by rail_angle about Y and lifted by h0.
Ground is world Z = 0. Units mm (Fusion API uses cm: divide by 10).

Mechanism (2:1 speed pulley)
----------------------------
Carriage C (Hermes cradle) on top of the rail -> cord forward along the top ->
over the front pulley P1 (wraps 180 deg) -> back under the rail -> around the
moving pulley block B -> forward to the dead-end anchor A at the front.
Latex bands pull B REARWARD toward the rear foot. When B moves back s, C moves
forward 2s. Cocked: C at the rear, B near the front. A hand winch on the rear
foot pulls C back through a fairlead; a pull-ring snap shackle on the winch
line is the trigger.

Parts are rebuilt every run from User Parameters. Pure geometry functions
below have no adsk imports so they can be tested/plotted outside Fusion.
"""
import math
import os
import traceback

# --------------------------------------------------------------------------
# Parameters (name, default, unit, comment)
# --------------------------------------------------------------------------
PARAMS = [
    ("seg_len", 750, "mm", "length of each 4040 rail section"),
    ("n_seg", 8, "", "number of rail sections"),
    ("rail_angle", 10, "deg", "rail elevation angle"),
    ("h0", 25, "mm", "height of rail rear-bottom edge above ground"),
    ("plate_L", 127, "mm", "gantry plate length (along rail)"),
    ("plate_W", 88, "mm", "gantry plate width"),
    ("plate_T", 6, "mm", "gantry plate thickness"),
    ("plate_gap", 8, "mm", "gap rail top -> plate bottom"),
    ("plate_hole_dx", 40, "mm", "cradle-to-plate bolt pattern half-spacing X (match your plate)"),
    ("plate_hole_dy", 30, "mm", "cradle-to-plate bolt pattern half-spacing Y (match your plate)"),
    ("xc0", 150, "mm", "carriage centre when cocked (from rail rear end)"),
    ("stroke", 5400, "mm", "carriage travel"),
    ("spine_L", 480, "mm", "cradle spine (2040 V-slot, lying flat) length"),
    ("spine_dx0", -90, "mm", "spine rear end relative to carriage centre"),
    ("belly_gap", 10, "mm", "Hermes lowest point above spine top"),
    ("pad_off_rear", 110, "mm", "rear saddle centre behind Hermes CG"),
    ("pad_off_front", 110, "mm", "front saddle centre ahead of Hermes CG"),
    ("blk_W", 180, "mm", "pusher block width"),
    ("blk_T", 8, "mm", "pusher block base thickness"),
    ("prong_t", 30, "mm", "pusher prong thickness (along rail)"),
    ("prong_w", 14, "mm", "pusher prong width"),
    ("prong_cc", 115, "mm", "pusher prong spacing centre-to-centre"),
    ("prong_x0", 21, "mm", "prong rear face distance from spine rear end"),
    ("prong_h_min", 25, "mm", "minimum prong height above base"),
    ("prong_above_cg", 15, "mm", "prong top height above Hermes CG"),
    ("prong_h_default", 45, "mm", "prong height if Hermes not found"),
    ("pad_L", 20, "mm", "saddle pad length"),
    ("pad_W", 60, "mm", "saddle pad width"),
    ("guide_clr", 2, "mm", "side guide clearance each side"),
    ("guide_t", 4, "mm", "side guide thickness"),
    ("guide_h", 20, "mm", "side guide height"),
    ("cord_z", 44, "mm", "top cord height (rail frame)"),
    ("pf_d", 64, "mm", "front pulley diameter (cord wraps top->bottom)"),
    ("pulley_t", 12, "mm", "pulley thickness"),
    ("pb_d", 50, "mm", "moving block pulley diameter"),
    ("xb_cocked", 5850, "mm", "moving block pulley position when cocked"),
    ("y_x1", 1900, "mm", "Y-joint 1 (rear leg pair) position along rail"),
    ("y_x2", 3700, "mm", "Y-joint 2 (middle leg pair) position along rail"),
    ("y_x3", 5400, "mm", "Y-joint 3 (front leg pair) position along rail"),
    ("splay", 25, "deg", "leg splay from vertical"),
    ("leg_a", 40, "mm", "leg tube long side (along rail)"),
    ("leg_b", 20, "mm", "leg tube short side"),
    ("leg_wall", 2, "mm", "leg tube wall"),
    ("sock_clr", 0.5, "mm", "socket clearance (total)"),
    ("sock_wall", 5, "mm", "socket wall"),
    ("sock_depth", 50, "mm", "socket bore depth"),
    ("sock_stop", 8, "mm", "solid stop at socket top"),
    ("pin_d", 7, "mm", "snap-button hole diameter"),
    ("foot_lift", 20, "mm", "height of the leg's bottom end above the ground (printed foot)"),
    ("foot_depth", 35, "mm", "foot socket depth"),
    ("foot_floor", 5, "mm", "foot socket floor thickness"),
    ("foot_wall", 4, "mm", "foot socket wall"),
    ("foot_pad_L", 110, "mm", "foot ground pad length (along rail)"),
    ("foot_pad_W", 70, "mm", "foot ground pad width"),
    ("foot_pad_t", 8, "mm", "foot ground pad thickness"),
    ("export_parts", 1, "", "1 = save every printed part as its own Fusion file + STL"),
    ("herm_nose", 2, "", "Hermes nose axis in its file: 1 +X, 2 -X, 3 +Y, 4 -Y, 5 +Z, 6 -Z (Spearhead: X aft -> 2)"),
    ("herm_up", 5, "", "Hermes up axis in its file (same codes)"),
    ("herm_pitch", 2, "deg", "Hermes nose-up on cradle (from pad heights)"),
]

HERMES_NAME = "hermes_spearhead5"
PARAM_REV = 3
FORCE = {2: ("prong_cc", "blk_W"), 3: ("prong_cc", "prong_w", "prong_t")}


# --------------------------------------------------------------------------
# Small vector helpers (pure python)
# --------------------------------------------------------------------------
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a):
    l = math.sqrt(dot(a, a))
    return mul(a, 1.0 / l)


class Frame:
    """Rail frame -> world transform."""

    def __init__(self, angle_deg, h0):
        self.c = math.cos(math.radians(angle_deg))
        self.s = math.sin(math.radians(angle_deg))
        self.h0 = h0

    def vec(self, v):  # rail -> world direction
        x, y, z = v
        return (x * self.c - z * self.s, y, x * self.s + z * self.c)

    def pt(self, p):  # rail -> world point
        w = self.vec(p)
        return (w[0], w[1], w[2] + self.h0)

    def vec_inv(self, v):  # world -> rail direction
        x, y, z = v
        return (x * self.c + z * self.s, y, -x * self.s + z * self.c)

    def pt_inv(self, p):
        return self.vec_inv((p[0], p[1], p[2] - self.h0))


# Primitive builders (all in WORLD coordinates)
def box_w(center, u, v, L, W, H):
    return ("box", center, norm(u), norm(v), L, W, H)


def cyl_w(p1, p2, r):
    return ("cyl", p1, p2, r)


def rbox(F, x0, x1, y0, y1, z0, z1):
    """Axis-aligned box in RAIL frame -> world primitive."""
    c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    return box_w(F.pt(c), F.vec((1, 0, 0)), (0, 1, 0), x1 - x0, y1 - y0, z1 - z0)


def wbox(x0, x1, y0, y1, z0, z1):
    """Axis-aligned box in WORLD frame."""
    c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    return box_w(c, (1, 0, 0), (0, 1, 0), x1 - x0, y1 - y0, z1 - z0)


def rcyl(F, p1, p2, r):
    return cyl_w(F.pt(p1), F.pt(p2), r)


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------
def derived(P):
    D = {}
    D["rail_len"] = P["seg_len"] * P["n_seg"]
    D["plate_z0"] = 40 + P["plate_gap"]
    D["plate_z1"] = D["plate_z0"] + P["plate_T"]
    D["base_z0"] = D["plate_z1"]
    D["base_z1"] = D["base_z0"] + 20  # spine top
    D["xc1"] = P["xc0"] + P["stroke"]
    D["es_x0"] = D["xc1"] + P["plate_L"] / 2.0  # end stop rear face
    D["pf_x"] = D["rail_len"] + P["pf_d"] / 2.0 + 6
    D["pf_z"] = P["cord_z"] - P["pf_d"] / 2.0
    D["cord_bot_z"] = P["cord_z"] - P["pf_d"]
    D["xb_fired"] = P["xb_cocked"] - P["stroke"] / 2.0
    D["anchor_x"] = D["rail_len"] + 5
    return D


def cradle_x(P, xc):
    """x of base rear edge in rail frame for carriage centre xc."""
    return xc - P["base_L"] / 2.0


def build_parts(P, prong_h=None, fit=None):
    """Return (parts, info). parts: list of dict(name, group, kind, ops)."""
    F = Frame(P["rail_angle"], P["h0"])
    D = derived(P)
    parts = []
    info = {}
    if prong_h is None:
        prong_h = P["prong_h_default"]

    def part(name, group, kind, ops, pr=None):
        if kind == "print" and pr is None:
            pr = dict(file=name, frame="rail", qty=1)
        parts.append(dict(name=name, group=group, kind=kind, ops=ops, pr=pr))

    # ---- Rail sections (bought) ----------------------------------------
    for i in range(int(P["n_seg"])):
        x0 = i * P["seg_len"]
        x1 = x0 + P["seg_len"]
        ops = [("add", rbox(F, x0, x1, -20, 20, 0, 40))]
        for yc in (-10, 10):  # top and bottom slots
            ops.append(("cut", rbox(F, x0 - 1, x1 + 1, yc - 3.1, yc + 3.1, 34, 41)))
            ops.append(("cut", rbox(F, x0 - 1, x1 + 1, yc - 3.1, yc + 3.1, -1, 6)))
        for zc in (10, 30):  # side slots
            ops.append(("cut", rbox(F, x0 - 1, x1 + 1, 14, 21, zc - 3.1, zc + 3.1)))
            ops.append(("cut", rbox(F, x0 - 1, x1 + 1, -21, -14, zc - 3.1, zc + 3.1)))
        part("Rail_4040_%d" % (i + 1), "Bought", "buy", ops)

    # ---- Gantry carriage (bought, reference) ---------------------------
    xc = P["xc0"]
    hl, hw = P["plate_L"] / 2.0, P["plate_W"] / 2.0
    ops = [("add", rbox(F, xc - hl, xc + hl, -hw, hw, D["plate_z0"], D["plate_z1"]))]
    for sx in (-1, 1):
        for sy in (-1, 1):
            wx, wy = xc + sx * 48.5, sy * 30
            ops.append(("add", rcyl(F, (wx, wy, 24.5), (wx, wy, 35.5), 12)))
            ops.append(("add", rcyl(F, (wx, wy, 35.5), (wx, wy, D["plate_z0"]), 5)))
    part("Gantry_Carriage", "Bought", "buy", ops)

    # ---- Cradle: 2040 spine (bought) + pusher block + saddles + cord anchors
    fit = fit or {}
    sx0 = xc + P["spine_dx0"]
    sx1 = sx0 + P["spine_L"]
    z0, z1 = D["base_z0"], D["base_z1"]
    ops = [("add", rbox(F, sx0, sx1, -20, 20, z0, z1))]
    for yc in (-10, 10):
        ops.append(("cut", rbox(F, sx0 - 1, sx1 + 1, yc - 3.1, yc + 3.1, z1 - 6, z1 + 1)))
        ops.append(("cut", rbox(F, sx0 - 1, sx1 + 1, yc - 3.1, yc + 3.1, z0 - 1, z0 + 6)))
    part("Cradle_Spine_2040", "Bought", "buy", ops)
    face0 = sx0 + P["prong_x0"] + P["prong_t"]
    pface = fit.get("prong_face_x", face0)
    px1 = pface
    px0 = min(face0 - P["prong_t"], pface - P["prong_t"])
    bz1 = z1 + P["blk_T"]
    hb = P["blk_W"] / 2.0
    ops = [("add", rbox(F, sx0, px1 + 5, -hb, hb, z1, bz1))]
    for sy in (-1, 1):
        yc = sy * P["prong_cc"] / 2.0
        y0, y1 = sorted((yc - P["prong_w"] / 2.0, yc + P["prong_w"] / 2.0))
        ops.append(("add", rbox(F, px0, px1, y0, y1, bz1, z1 + prong_h)))
        ops.append(("add", rbox(F, sx0, px0, y0, y1, bz1, z1 + prong_h * 0.55)))  # gusset
    for hx in (sx0 + 10, px1 - 5):
        for hy in (-10, 10):
            ops.append(("cut", rcyl(F, (hx, hy, z1 - 1), (hx, hy, bz1 + 1), 2.75)))
    part("Pusher_Block", "Printed", "print", ops)
    info["prong_face_x"] = px1
    info["prong_h"] = prong_h
    info["belly_z"] = z1 + P["belly_gap"]
    info["spine"] = (sx0, sx1)
    # saddles
    pads = fit.get("pads")
    if not pads:
        pads = [dict(name="Saddle_Rear", xc=xc + 200, top=z1 + 10, guide=None),
                dict(name="Saddle_Front", xc=xc + 320, top=z1 + 10, guide=None)]
    for pd in pads:
        x0 = pd["xc"] - P["pad_L"] / 2.0
        x1 = x0 + P["pad_L"]
        hw = P["pad_W"] / 2.0
        top = max(pd["top"], z1 + 3)
        ops = [("add", rbox(F, x0, x1, -hw, hw, z1, top))]
        g = pd.get("guide")
        if g:
            gi, gz = g  # inner half-width, guide top z
            ops.append(("add", rbox(F, x0, x1, -(gi + P["guide_t"]), gi + P["guide_t"], z1, z1 + 6)))
            for sy in (-1, 1):
                ya, yb = sorted((sy * gi, sy * (gi + P["guide_t"])))
                ops.append(("add", rbox(F, x0, x1, ya, yb, z1, gz)))
        for hy in (-10, 10):
            ops.append(("cut", rcyl(F, (pd["xc"], hy, z1 - 1), (pd["xc"], hy, z1 + 5), 2.75)))
        part(pd["name"], "Printed", "print", ops)
    # cord anchors under the gantry plate (inside the 8 mm gap)
    for nm, ax in (("Cord_Anchor_Front", xc + 50), ("Cord_Anchor_Rear", xc - 50)):
        ops = [("add", rbox(F, ax - 10, ax + 10, -4, 4, 41, D["plate_z0"])),
               ("cut", rcyl(F, (ax - 11, 0, P["cord_z"]), (ax + 11, 0, P["cord_z"]), 1.75)),
               ("cut", rcyl(F, (ax + (6 if ax > xc else -6), 0, 40), (ax + (6 if ax > xc else -6), 0, D["plate_z0"] + 1), 2.75))]
        part(nm, "Printed", "print", ops)
    lug_f0 = xc + 50 - 12  # for cord drawing
    lug_r1 = xc - 50 + 12

    # ---- End stops (print) + rubber ------------------------------------
    es0 = D["es_x0"]
    for sy, nm in ((1, "EndStop_L"), (-1, "EndStop_R")):
        y0, y1 = sorted((sy * 5, sy * 19))
        ops = [("add", rbox(F, es0, es0 + 30, y0, y1, 40, D["plate_z1"] - 2))]
        ops.append(("cut", rcyl(F, (es0 + 20, sy * 10, 39), (es0 + 20, sy * 10, 60), 2.75)))
        part(nm, "Printed", "print", ops)

    # ---- Front pulley bracket cheeks (outsource: laser-cut alu) -------
    L = D["rail_len"]
    pfx, pfz = D["pf_x"], D["pf_z"]
    for sy, nm in ((1, "FrontCheek_L"), (-1, "FrontCheek_R")):
        y0, y1 = sorted((sy * 20.2, sy * 26.2))
        ops = [("add", rbox(F, L - 100, L - 10, y0, y1, 0, 52))]
        ops.append(("add", rbox(F, L - 10, pfx + P["pf_d"] / 2.0 + 10, y0, y1,
                                D["cord_bot_z"] - 16, 52)))
        for hx in (L - 85, L - 45):
            ops.append(("cut", rcyl(F, (hx, sy * 19, 10), (hx, sy * 27, 10), 2.75)))
            ops.append(("cut", rcyl(F, (hx, sy * 19, 30), (hx, sy * 27, 30), 2.75)))
        ops.append(("cut", rcyl(F, (pfx, sy * 19, pfz), (pfx, sy * 27, pfz), 4.1)))
        ops.append(("cut", rcyl(F, (D["anchor_x"], sy * 19, D["cord_bot_z"] - 8),
                                (D["anchor_x"], sy * 27, D["cord_bot_z"] - 8), 2.75)))
        part(nm, "Outsourced", "outsource", ops)
    # pulley + axle + anchor bolt (bought)
    r1 = P["pf_d"] / 2.0
    ops = [("add", rcyl(F, (pfx, -P["pulley_t"] / 2.0, pfz), (pfx, P["pulley_t"] / 2.0, pfz), r1))]
    ops.append(("add", rcyl(F, (pfx, -28, pfz), (pfx, 28, pfz), 4)))
    ops.append(("add", rcyl(F, (D["anchor_x"], -28, D["cord_bot_z"] - 8), (D["anchor_x"], 28, D["cord_bot_z"] - 8), 2.5)))
    part("FrontPulley_Axle", "Bought", "buy", ops)
    # pulley guard (print): cover over the front of the pulley
    ops = [("add", rbox(F, pfx + r1 + 3, pfx + r1 + 7, -19.5, 19.5, D["cord_bot_z"] - 10, 56))]
    ops.append(("add", rbox(F, L + 2, pfx + r1 + 7, -19.5, 19.5, 52, 56)))
    part("FrontPulley_Guard", "Printed", "print", ops)

    # ---- Moving pulley block B (print) --------------------------------
    xb = P["xb_cocked"]
    rb = P["pb_d"] / 2.0
    cz = D["cord_bot_z"]
    pt = P["pulley_t"]
    ops = [("add", rbox(F, xb - 100, xb - rb - 2, -30, 30, -40, -1))]
    ops.append(("add", rbox(F, xb - rb - 2, xb + rb + 5, -30, 30, cz + pt / 2.0 + 1, -1)))  # top arm
    ops.append(("add", rbox(F, xb - rb - 2, xb + rb + 5, -30, 30, -40, cz - pt / 2.0 - 1)))  # bottom arm
    for yc in (-10, 10):  # T-nubs riding the bottom slots
        ops.append(("add", rbox(F, xb - 100, xb + rb + 5, yc - 2.8, yc + 2.8, -1, 1.5)))
    ops.append(("cut", rcyl(F, (xb, 0, -41), (xb, 0, -2), 4.1)))  # M8 axle
    ops.append(("cut", rbox(F, xb - 101, xb - 70, -14, 14, -33, -7)))  # band pocket
    ops.append(("cut", rcyl(F, (xb - 85, -31, cz), (xb - 85, 31, cz), 4.1)))  # band bolt
    part("PulleyBlock_B", "Printed", "print", ops)
    ops = [("add", rcyl(F, (xb, 0, cz - pt / 2.0), (xb, 0, cz + pt / 2.0), rb))]
    part("PulleyB_Bought", "Bought", "buy", ops)

    # ---- Three Y-joints (side clamps) + legs + printed feet ------------
    sp = math.radians(P["splay"])
    sock_L = P["sock_depth"] + P["sock_stop"]
    oa = P["leg_a"] + P["sock_clr"] + 2 * P["sock_wall"]
    ob = P["leg_b"] + P["sock_clr"] + 2 * P["sock_wall"]
    y0c = 20 + 8 + ob / 2.0 + 8
    info["legs"] = []
    for k, yx in ((1, P["y_x1"]), (2, P["y_x2"]), (3, P["y_x3"])):
        for sy, side in ((1, "L"), (-1, "R")):
            a_w = (0.0, sy * math.sin(sp), -math.cos(sp))  # leg axis (world), points down/out
            l_w = (1.0, 0.0, 0.0)  # long side along world X
            w_w = cross(a_w, l_w)  # short side
            T = F.pt((yx, sy * y0c, -12))
            ops = []
            y_a, y_b = sorted((sy * 20.2, sy * 28.2))
            ops.append(("add", rbox(F, yx - 80, yx + 80, y_a, y_b, 0, 16)))  # side plate
            y_a, y_b = sorted((sy * 18.7, sy * 20.2))
            ops.append(("add", rbox(F, yx - 80, yx + 80, y_a, y_b, 7.3, 12.7)))  # key into lower side slot
            y_a, y_b = sorted((sy * 20.2, sy * (y0c + ob / 2.0 + 2)))
            ops.append(("add", rbox(F, yx - oa / 2.0, yx + oa / 2.0, y_a, y_b, 0, 16)))  # upper web
            y_a, y_b = sorted((sy * 34, sy * (y0c + ob / 2.0 + 2)))
            ops.append(("add", rbox(F, yx - oa / 2.0, yx + oa / 2.0, y_a, y_b, -30, 0)))  # lower web
            for gx in (yx - oa / 2.0 - 6, yx + oa / 2.0):  # side gussets plate -> socket
                y_a, y_b = sorted((sy * 28.2, sy * (y0c + ob / 2.0)))
                ops.append(("add", rbox(F, gx, gx + 6, y_a, y_b, -14, 16)))
            ops.append(("add", box_w(add(T, mul(a_w, sock_L / 2.0)), l_w, w_w, oa, ob, sock_L)))
            bore_c = add(T, mul(a_w, P["sock_stop"] + (P["sock_depth"] + 2) / 2.0))
            ops.append(("cut", box_w(bore_c, l_w, w_w, P["leg_a"] + P["sock_clr"],
                                     P["leg_b"] + P["sock_clr"], P["sock_depth"] + 2)))
            mouth = add(T, mul(a_w, sock_L))
            ops.append(("cut", box_w(add(mouth, mul(a_w, 0.5)), l_w, w_w, P["leg_a"] + P["sock_clr"] + 2,
                                     P["leg_b"] + P["sock_clr"] + 2, 3)))  # lead-in at the mouth
            hole_c = add(T, mul(a_w, sock_L - 20))
            ops.append(("cut", cyl_w(add(hole_c, mul(w_w, -(ob / 2.0 - P["sock_wall"] - 1))),
                                     add(hole_c, mul(w_w, -(ob / 2.0 + 2))), P["pin_d"] / 2.0)))
            for hx in (yx - 60, yx + 60):  # star-knob bolts into lower side slot
                ops.append(("cut", rcyl(F, (hx, sy * 17, 10), (hx, sy * 29, 10), 2.75)))
            part("YJoint%d_Clamp_%s" % (k, side), "Printed", "print", ops,
                 pr=dict(file="YJoint_Clamp_" + side, frame="axis", axis=a_w, qty=3))
            # leg: from the socket stop down to the foot
            top = add(T, mul(a_w, P["sock_stop"]))
            low_corner = abs(w_w[2]) * P["leg_b"] / 2.0
            leg_len = (top[2] - low_corner - P["foot_lift"]) / math.cos(sp)
            lc = add(top, mul(a_w, leg_len / 2.0))
            ops = [("add", box_w(lc, l_w, w_w, P["leg_a"], P["leg_b"], leg_len)),
                   ("cut", box_w(lc, l_w, w_w, P["leg_a"] - 2 * P["leg_wall"],
                                 P["leg_b"] - 2 * P["leg_wall"], leg_len + 2))]
            part("Leg%d_%s" % (k, side), "Bought", "buy", ops)
            # printed foot: angled socket + flat ground pad + stake holes + cross bolt
            B = add(top, mul(a_w, leg_len))  # centre of the leg's bottom end
            fd, ft = P["foot_depth"], P["foot_floor"]
            fa, fb = P["leg_a"] + P["sock_clr"] + 2 * P["foot_wall"], P["leg_b"] + P["sock_clr"] + 2 * P["foot_wall"]
            ops = [("add", box_w(add(B, mul(a_w, (ft - fd) / 2.0)), l_w, w_w, fa, fb, fd + ft))]
            pz = P["foot_pad_t"]
            ops.append(("add", wbox(B[0] - fa / 2.0, B[0] + fa / 2.0, B[1] - fb / 2.0 - 6, B[1] + fb / 2.0 + 6, 0, B[2])))
            ops.append(("add", wbox(B[0] - P["foot_pad_L"] / 2.0, B[0] + P["foot_pad_L"] / 2.0,
                                    B[1] - P["foot_pad_W"] / 2.0, B[1] + P["foot_pad_W"] / 2.0, 0, pz)))
            ops.append(("cut", box_w(add(B, mul(a_w, -(fd + 2) / 2.0)), l_w, w_w,
                                     P["leg_a"] + P["sock_clr"], P["leg_b"] + P["sock_clr"], fd + 2)))
            ops.append(("cut", wbox(B[0] - 200, B[0] + 200, B[1] - 200, B[1] + 200, -100, 0)))  # flat bottom
            cb = add(B, mul(a_w, -P["foot_depth"] / 2.0))
            ops.append(("cut", cyl_w(add(cb, (-fa, 0, 0)), add(cb, (fa, 0, 0)), 2.75)))  # M5 cross bolt
            for dx in (-1, 1):
                hx = B[0] + dx * (P["foot_pad_L"] / 2.0 - 12)
                ops.append(("cut", cyl_w((hx, B[1], -1), (hx, B[1], pz + 1), 4.5)))  # tent-stake holes
            part("LegFoot%d_%s" % (k, side), "Printed", "print", ops,
                 pr=dict(file="Leg_Foot", frame="world", qty=6))
        info["legs"].append((k, yx, leg_len, F.pt((yx, 0, 0))[2]))
    info["leg_len"] = info["legs"][-1][2]
    info["y_joint_rail_height"] = info["legs"][-1][3]

    # ---- Rear foot (print): rail clamp + band anchor + winch flange -----
    ops = [("add", rbox(F, 20, 220, -40, 40, -140, 0))]
    ops.append(("int", wbox(-50, 400, -200, 200, 0, 400)))
    ops.append(("add", wbox(-10, 250, -150, 150, 0, 10)))
    ops.append(("cut", rbox(F, 100, 225, -15, 15, cz - 14, cz + 12)))  # band pocket, open forward
    ops.append(("cut", rcyl(F, (120, -41, cz), (120, 41, cz), 4.5)))  # M8 band anchor bolt
    for hx in (60, 180):
        for hy in (-10, 10):
            ops.append(("cut", rcyl(F, (hx, hy, 1), (hx, hy, -12), 2.75)))
            ops.append(("cut", rcyl(F, (hx, hy, -12), (hx, hy, -160), 6)))
    for sx in (5, 235):
        for sy in (-135, 135):
            ops.append(("cut", cyl_w((sx, sy, -1), (sx, sy, 12), 4.5)))
    for wx in (80, 160):
        for wy in (75, 125):
            ops.append(("cut", cyl_w((wx, wy, -1), (wx, wy, 12), 3.3)))
    part("Rear_Foot", "Printed", "print", ops, pr=dict(file="Rear_Foot", frame="world", qty=1))
    # winch (bought, rough block)
    part("Hand_Winch", "Bought", "buy", [("add", wbox(70, 170, 70, 130, 10, 80))])

    # ---- Fairlead (print) at rail rear top ------------------------------
    ops = [("add", rbox(F, 5, 35, -12, 12, 40, 56)),
           ("cut", rcyl(F, (4, 0, P["cord_z"] + 1), (36, 0, P["cord_z"] + 1), 3.5))]
    for hy in (-10, 10):
        ops.append(("cut", rcyl(F, (25, hy, 39), (25, hy, 57), 2.75)))
    part("Fairlead", "Printed", "print", ops)

    # ---- Cords, bands (reference lines) --------------------------------
    cords = []
    cords.append(rcyl(F, (lug_f0 + 22, 0, P["cord_z"]), (pfx, 0, P["cord_z"]), 1.5))
    cords.append(rcyl(F, (pfx, 0, cz), (xb, rb, cz), 1.5))
    cords.append(rcyl(F, (xb, -rb, cz), (D["anchor_x"], -6, cz - 8), 1.5))
    cords.append(rcyl(F, (lug_r1 - 22, 0, P["cord_z"]), (5, 0, P["cord_z"]), 1.5))
    for by in (-6, 6):
        cords.append(rcyl(F, (xb - 85, by, cz), (120, by, cz), 6))
    part("Cords_and_Bands", "Reference", "ref", [("add", c) for c in cords])

    info["F"] = F
    info["D"] = D
    return parts, info


# --------------------------------------------------------------------------
# Hermes placement (pure)
# --------------------------------------------------------------------------
AXES = {1: (1, 0, 0), 2: (-1, 0, 0), 3: (0, 1, 0), 4: (0, -1, 0), 5: (0, 0, 1), 6: (0, 0, -1)}


def mat_vec(M, v):
    return tuple(M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2] for i in range(3))


def mat_mul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def hermes_placement(P, info, bb_min, bb_max):
    """Return (R, t) so that world = R*local + t, plus diagnostics."""
    n = AXES[int(P["herm_nose"])]
    u = AXES[int(P["herm_up"])]
    if abs(dot(n, u)) > 0.5:
        raise ValueError("herm_nose and herm_up must be different axes")
    Mo = [list(n), list(cross(u, n)), list(u)]
    corners = [(x, y, z) for x in (bb_min[0], bb_max[0]) for y in (bb_min[1], bb_max[1])
               for z in (bb_min[2], bb_max[2])]
    rc = [mat_vec(Mo, c) for c in corners]
    mn = [min(c[i] for c in rc) for i in range(3)]
    mx = [max(c[i] for c in rc) for i in range(3)]
    # place in rail frame: rear at prong face + 1, belly on rear pad, centred
    t1 = (info["prong_face_x"] + 1 - mn[0], -(mn[1] + mx[1]) / 2.0, info["belly_z"] - mn[2])
    # pitch about the rear-bottom point
    ph = math.radians(P["herm_pitch"])
    Rp = [[math.cos(ph), 0, -math.sin(ph)], [0, 1, 0], [math.sin(ph), 0, math.cos(ph)]]
    pivot = (info["prong_face_x"] + 1, 0, info["belly_z"])
    F = info["F"]
    Rr = [[F.c, 0, -F.s], [0, 1, 0], [F.s, 0, F.c]]
    R_rail = mat_mul(Rp, Mo)  # local -> rail (before translation)
    # rail point = Rp*(Mo*p + t1 - pivot) + pivot
    t_rail = add(mat_vec(Rp, sub(t1, pivot)), pivot)
    R = mat_mul(Rr, R_rail)
    t = add(mat_vec(Rr, t_rail), (0, 0, F.h0))
    diag = dict(length=mx[0] - mn[0], span=mx[1] - mn[1], height=mx[2] - mn[2])
    return R, t, R_rail, t_rail, diag


def print_matrix(pr, F):
    """3x3 rotation (rows) taking world vectors into the part's print frame."""
    if pr["frame"] == "rail":
        return [[F.c, 0, F.s], [0, 1, 0], [-F.s, 0, F.c]]  # world -> rail
    if pr["frame"] == "axis":
        a = norm(pr["axis"])  # rotate a onto +Z (socket mouth up)
        z = (0.0, 0.0, 1.0)
        v = cross(a, z)
        c = dot(a, z)
        s2 = dot(v, v)
        if s2 < 1e-12:
            return [[1, 0, 0], [0, 1, 0], [0, 0, 1]] if c > 0 else [[1, 0, 0], [0, -1, 0], [0, 0, -1]]
        vx = [[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]
        vx2 = mat_mul(vx, vx)
        k = (1 - c) / s2
        return [[(1 if i == j else 0) + vx[i][j] + vx2[i][j] * k for j in range(3)] for i in range(3)]
    return [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def export_parts(app, design, parts, built, F, log, here):
    import adsk.core
    import adsk.fusion
    tbm = adsk.fusion.TemporaryBRepManager.get()
    proj = None
    for p in app.data.dataProjects:
        if p.name == "UAV EDF Project":
            proj = p
    if proj is None:
        proj = app.data.activeProject
    fname = "Hermes Launcher Print Parts"
    folder = None
    for f in proj.rootFolder.dataFolders:
        if f.name == fname:
            folder = f
    if folder is None:
        folder = proj.rootFolder.dataFolders.add(fname)
    existing = set(f.name for f in folder.dataFiles)
    stl_dir = os.path.join(here, "STL_print")
    if not os.path.isdir(stl_dir):
        os.makedirs(stl_dir)
    done = set()
    summary = []
    for pdef in parts:
        pr = pdef.get("pr")
        if pdef["kind"] != "print" or not pr or pr["file"] in done:
            continue
        done.add(pr["file"])
        occ = built.get(pdef["name"])
        if occ is None or occ.component.bRepBodies.count == 0:
            log("export: no body for " + pdef["name"])
            continue
        body = tbm.copy(occ.component.bRepBodies.item(0))
        R = print_matrix(pr, F)
        m = adsk.core.Matrix3D.create()
        m.setWithCoordinateSystem(adsk.core.Point3D.create(0, 0, 0),
                                  adsk.core.Vector3D.create(R[0][0], R[1][0], R[2][0]),
                                  adsk.core.Vector3D.create(R[0][1], R[1][1], R[2][1]),
                                  adsk.core.Vector3D.create(R[0][2], R[1][2], R[2][2]))
        tbm.transform(body, m)
        bb = body.boundingBox
        t = adsk.core.Matrix3D.create()
        t.translation = adsk.core.Vector3D.create(-(bb.minPoint.x + bb.maxPoint.x) / 2.0,
                                                  -(bb.minPoint.y + bb.maxPoint.y) / 2.0, -bb.minPoint.z)
        tbm.transform(body, t)
        bb = body.boundingBox
        size = ((bb.maxPoint.x - bb.minPoint.x) * 10, (bb.maxPoint.y - bb.minPoint.y) * 10,
                (bb.maxPoint.z - bb.minPoint.z) * 10)
        doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
        d2 = adsk.fusion.Design.cast(app.activeProduct)
        d2.designType = adsk.fusion.DesignTypes.ParametricDesignType
        r2 = d2.rootComponent
        bf = r2.features.baseFeatures.add()
        bf.startEdit()
        r2.bRepBodies.add(body, bf)
        bf.finishEdit()
        nb = r2.bRepBodies.item(0)
        nb.name = pr["file"]
        try:
            stl = os.path.join(stl_dir, pr["file"] + ".stl")
            opt = d2.exportManager.createSTLExportOptions(nb, stl)
            opt.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementMedium
            d2.exportManager.execute(opt)
        except Exception as e:
            log("  stl export failed for %s: %s" % (pr["file"], e))
        name = pr["file"] if pr["file"] not in existing else pr["file"] + " (new)"
        doc.saveAs(name, folder, "Hermes launcher print part, qty %d" % pr["qty"], "")
        app.activeViewport.fit()
        doc.close(False)
        fits = size[0] <= 340 and size[1] <= 320 and size[2] <= 340
        summary.append("%-20s qty %d  %5.0f x %5.0f x %5.0f mm  %s" %
                       (pr["file"], pr["qty"], size[0], size[1], size[2], "fits H2S" if fits else "CHECK BED SIZE"))
        log("exported %s" % pr["file"])
    log("PRINT PARTS -> %s / %s (STL copies in %s)" % (proj.name, fname, stl_dir))
    for line in summary:
        log("  " + line)


# --------------------------------------------------------------------------
# Fusion side
# --------------------------------------------------------------------------
def run(context):
    import adsk.core
    import adsk.fusion

    here = os.path.dirname(os.path.realpath(__file__))
    log_path = os.path.join(here, "build_log.txt")
    lines = []

    def log(msg):
        lines.append(str(msg))
        with open(log_path, "w") as f:
            f.write("\n".join(lines) + "\n")

    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        log("HermesLauncher build start")
        design = adsk.fusion.Design.cast(app.activeProduct)
        need_new = True
        if design:
            for o in design.rootComponent.occurrences:
                if o.component.name == "Hermes_Launcher":
                    need_new = False
        if need_new:
            app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
            design = adsk.fusion.Design.cast(app.activeProduct)
            design.designType = adsk.fusion.DesignTypes.ParametricDesignType
            log("created new document")
        root = design.rootComponent
        asm_doc = app.activeDocument

        # ---- parameters
        P = {}
        names = set()
        for name, val, unit, comment in PARAMS:
            names.add(name)
            p = design.userParameters.itemByName(name)
            if p is None:
                expr = ("%g %s" % (val, unit)).strip() if unit else "%g" % val
                p = design.userParameters.add(name, adsk.core.ValueInput.createByString(expr), unit, comment)
            if unit == "mm":
                P[name] = p.value * 10.0
            elif unit == "deg":
                P[name] = math.degrees(p.value)
            else:
                P[name] = p.value
        rp = design.userParameters.itemByName("param_rev")
        cur = int(rp.value) if rp else 1
        if cur < PARAM_REV:
            defaults = {n: (v, u) for n, v, u, c in PARAMS}
            for rev in range(cur + 1, PARAM_REV + 1):
                for n in FORCE.get(rev, ()):
                    v, u = defaults[n]
                    p = design.userParameters.itemByName(n)
                    p.expression = ("%g %s" % (v, u)).strip() if u else "%g" % v
                    P[n] = v
                    log("param %s reset to new default %g" % (n, v))
            if rp:
                rp.expression = str(PARAM_REV)
            else:
                design.userParameters.add("param_rev", adsk.core.ValueInput.createByString(str(PARAM_REV)), "", "script parameter revision")
        log("params: " + ", ".join("%s=%g" % (k, v) for k, v in P.items()))

        for o in list(root.occurrences):
            if o.component.name == "Hermes_Launcher":
                o.deleteMe()

        # ---- Hermes: find existing occurrence or insert from cloud
        herm_occ = None
        others = [o for o in root.occurrences if o.component.name != "Hermes_Launcher"]
        log("existing top-level occurrences: " + ", ".join(o.name for o in others))
        if others:
            herm_occ = others[-1]
            for o in others[:-1]:
                log("deleting duplicate occurrence " + o.name)
                o.deleteMe()
        if herm_occ is None:
            df = None
            cands = []

            def search(folder, depth=0):
                for f in folder.dataFiles:
                    nm = f.name.lower().replace(" ", "_")
                    if HERMES_NAME in nm:
                        cands.append(f)
                if depth < 4:
                    for sf in folder.dataFolders:
                        search(sf, depth + 1)

            for proj in app.data.dataProjects:
                try:
                    search(proj.rootFolder)
                except Exception:
                    log("search failed in project " + proj.name)
            log("hermes candidates: " + ", ".join("%s (%s)" % (c.name, c.parentProject.name) for c in cands))
            if cands:
                df = cands[0]
                try:
                    herm_occ = root.occurrences.addByInsert(df, adsk.core.Matrix3D.create(), True)
                    log("inserted %s as reference" % df.name)
                except Exception as e:
                    log("insert failed (%s); saving assembly next to Hermes and retrying" % e)
                    app.activeDocument.saveAs("Hermes_Launcher_Assembly", df.parentFolder,
                                              "Bungee rail launcher assembly", "")
                    herm_occ = root.occurrences.addByInsert(df, adsk.core.Matrix3D.create(), True)
                    log("inserted after save")
        prong_h = None
        place = None
        fit = None
        if herm_occ is not None:
            herm_occ.transform2 = adsk.core.Matrix3D.create()
            if design.snapshots.hasPendingSnapshot:
                design.snapshots.add()
            vis = []

            def gather_v(o):
                for b in o.bRepBodies:
                    if b.isVisible:
                        vis.append(b)
                for so in o.childOccurrences:
                    gather_v(so)

            gather_v(herm_occ)
            bmin = [1e9] * 3
            bmax = [-1e9] * 3
            msum = 0.0
            mc = [0.0, 0.0, 0.0]
            for b in vis:
                bb = b.boundingBox
                for i, (a, c) in enumerate(((bb.minPoint.x, bb.maxPoint.x), (bb.minPoint.y, bb.maxPoint.y),
                                            (bb.minPoint.z, bb.maxPoint.z))):
                    bmin[i] = min(bmin[i], a * 10)
                    bmax[i] = max(bmax[i], c * 10)
                try:
                    bp = b.physicalProperties
                    m = bp.mass
                    c = bp.centerOfMass
                    msum += m
                    mc[0] += m * c.x * 10
                    mc[1] += m * c.y * 10
                    mc[2] += m * c.z * 10
                except Exception:
                    pass
            com_l = tuple(v / msum for v in mc) if msum > 0 else tuple((a + b) / 2 for a, b in zip(bmin, bmax))
            bmin, bmax = tuple(bmin), tuple(bmax)
            log("hermes visible bodies: %d" % len(vis))
            log("hermes bbox local mm: min %s max %s" % (tuple(round(v, 1) for v in bmin),
                                                         tuple(round(v, 1) for v in bmax)))
            log("hermes mass (visible bodies) %.3f kg, CoM local mm %s" % (msum, tuple(round(v, 1) for v in com_l)))
            _, info0 = build_parts(P)
            R, t, R_rail, t_rail, diag = hermes_placement(P, info0, bmin, bmax)
            com_rail = add(mat_vec(R_rail, com_l), t_rail)
            log("hermes length %.1f span %.1f height %.1f (after orientation)" %
                (diag["length"], diag["span"], diag["height"]))
            log("hermes CoM in rail frame mm: %s" % (tuple(round(v, 1) for v in com_rail),))
            z1 = info0["D"]["base_z1"]
            prong_h = max(P["prong_h_min"], com_rail[2] + P["prong_above_cg"] - z1)
            place = (R, t)
            # place now so rays can hit Hermes
            m = adsk.core.Matrix3D.create()
            m.setWithCoordinateSystem(
                adsk.core.Point3D.create(t[0] / 10.0, t[1] / 10.0, t[2] / 10.0),
                adsk.core.Vector3D.create(R[0][0], R[1][0], R[2][0]),
                adsk.core.Vector3D.create(R[0][1], R[1][1], R[2][1]),
                adsk.core.Vector3D.create(R[0][2], R[1][2], R[2][2]))
            herm_occ.transform2 = m
            if design.snapshots.hasPendingSnapshot:
                design.snapshots.add()
            Fr = info0["F"]

            def ray(o_r, d_r):
                o_w = Fr.pt(o_r)
                d_w = Fr.vec(d_r)
                hits = adsk.core.ObjectCollection.create()
                try:
                    root.findBRepUsingRay(adsk.core.Point3D.create(o_w[0] / 10.0, o_w[1] / 10.0, o_w[2] / 10.0),
                                          adsk.core.Vector3D.create(d_w[0], d_w[1], d_w[2]),
                                          adsk.fusion.BRepEntityTypes.BRepBodyEntityType, -1, True, hits)
                except Exception as e:
                    log("ray failed: %s" % e)
                    return None
                best = None
                for h in hits:
                    v = (h.x * 10 - o_w[0], h.y * 10 - o_w[1], h.z * 10 - o_w[2])
                    dd = dot(v, d_w)
                    if dd > 0 and (best is None or dd < best):
                        best = dd
                return best

            fit = {}
            # prongs: how far forward is Hermes at the prong positions?
            pf = info0["prong_face_x"]
            dmin = None
            for sy in (-1, 1):
                for yy in (P["prong_cc"] / 2.0 - P["prong_w"] / 2.0 + 0.5, P["prong_cc"] / 2.0 - 5,
                           P["prong_cc"] / 2.0, P["prong_cc"] / 2.0 + 5, P["prong_cc"] / 2.0 + P["prong_w"] / 2.0 - 0.5):
                    zz = z1 + 10
                    while zz <= z1 + prong_h:
                        d = ray((pf - 0.5, sy * yy, zz), (1, 0, 0))
                        if d is not None and (dmin is None or d < dmin):
                            dmin = d
                        zz += 2
            if dmin is not None and dmin > 1.5:
                fit["prong_face_x"] = pf + dmin - 1.0
            log("prong contact: Hermes is %s mm ahead of the default prong face" %
                ("none" if dmin is None else "%.1f" % dmin))
            # saddles: belly height + fuselage half-width
            pads = []
            for nm, xcen in (("Saddle_Rear", com_rail[0] - P["pad_off_rear"]),
                             ("Saddle_Front", com_rail[0] + P["pad_off_front"])):
                xcen = max(min(xcen, info0["spine"][1] - P["pad_L"]), fit.get("prong_face_x", pf) + P["pad_L"])
                dz = None
                for yy in (-P["pad_W"] / 2.0 + 3, -12, 0, 12, P["pad_W"] / 2.0 - 3):
                    for xx in (xcen - 8, xcen, xcen + 8):
                        d = ray((xx, yy, z1 + 0.5), (0, 0, 1))
                        if d is not None and (dz is None or d < dz):
                            dz = d
                top = z1 + 0.5 + dz - 0.5 if dz is not None else z1 + 10
                guide = None
                if dz is not None:
                    gz = top + 14
                    wl = ray((xcen, 300, gz), (0, -1, 0))
                    wr = ray((xcen, -300, gz), (0, 1, 0))
                    if wl is not None and wr is not None:
                        half = max(300 - wl, 300 - wr)
                        if half < 120:
                            guide = (half + P["guide_clr"], gz)
                    log("%s at x=%.0f: belly %.1f mm above spine, half-width %s" %
                        (nm, xcen, top - z1, "n/a" if guide is None else "%.1f" % (guide[0] - P["guide_clr"])))
                else:
                    log("%s at x=%.0f: no belly hit" % (nm, xcen))
                pads.append(dict(name=nm, xc=xcen, top=top, guide=guide))
            fit["pads"] = pads
        else:
            log("Hermes not found - using default prong height")

        parts, info = build_parts(P, prong_h, fit if herm_occ is not None and place is not None else None)
        log("prong height above base: %.1f mm" % info["prong_h"])
        for k, yx, ll, rh in info["legs"]:
            log("Y-joint %d at x=%.0f: leg length %.0f mm, rail underside %.0f mm above ground" % (k, yx, ll, rh))

        # ---- build new launcher
        top = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        top.component.name = "Hermes_Launcher"
        tbm = adsk.fusion.TemporaryBRepManager.get()

        def P3(p):
            return adsk.core.Point3D.create(p[0] / 10.0, p[1] / 10.0, p[2] / 10.0)

        def V3(v):
            return adsk.core.Vector3D.create(v[0], v[1], v[2])

        def make(prim):
            if prim[0] == "box":
                _, c, u, v, L_, W_, H_ = prim
                obb = adsk.core.OrientedBoundingBox3D.create(P3(c), V3(u), V3(v), L_ / 10.0, W_ / 10.0, H_ / 10.0)
                return tbm.createBox(obb)
            _, p1, p2, r = prim
            return tbm.createCylinderOrCone(P3(p1), r / 10.0, P3(p2), r / 10.0)

        groups = {}
        BT = adsk.fusion.BooleanTypes
        built_bodies = {}
        for pdef in parts:
            g = pdef["group"]
            if g not in groups:
                go = top.component.occurrences.addNewComponent(adsk.core.Matrix3D.create())
                go.component.name = g
                groups[g] = go
            occ = groups[g].component.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            comp = occ.component
            comp.name = pdef["name"]
            body = None
            for op, prim in pdef["ops"]:
                b = make(prim)
                if body is None:
                    body = b
                    continue
                kind = {"add": BT.UnionBooleanType, "cut": BT.DifferenceBooleanType,
                        "int": BT.IntersectionBooleanType}[op]
                ok = tbm.booleanOperation(body, b, kind)
                if not ok:
                    log("  boolean %s failed in %s" % (op, pdef["name"]))
            bf = comp.features.baseFeatures.add()
            bf.startEdit()
            nb = comp.bRepBodies.add(body, bf)
            bf.finishEdit()
            try:
                nb = comp.bRepBodies.item(0)
                nb.name = pdef["name"]
            except Exception:
                pass
            built_bodies[pdef["name"]] = occ
            log("built %s (%s)" % (pdef["name"], pdef["kind"]))

        # ---- place Hermes
        if herm_occ is not None and place is not None:
            R, t = place
            m = adsk.core.Matrix3D.create()
            m.setWithCoordinateSystem(
                adsk.core.Point3D.create(t[0] / 10.0, t[1] / 10.0, t[2] / 10.0),
                adsk.core.Vector3D.create(R[0][0], R[1][0], R[2][0]),
                adsk.core.Vector3D.create(R[0][1], R[1][1], R[2][1]),
                adsk.core.Vector3D.create(R[0][2], R[1][2], R[2][2]))
            herm_occ.transform2 = m
            if design.snapshots.hasPendingSnapshot:
                design.snapshots.add()
            log("placed Hermes on cradle")

            # interference check: Hermes vs cradle parts
            try:
                coll = adsk.core.ObjectCollection.create()

                def gather(o):
                    for b in o.bRepBodies:
                        if b.isVisible:
                            coll.add(b)
                    for so in o.childOccurrences:
                        gather(so)

                gather(herm_occ)
                nh = coll.count
                for nm in ("Cradle_Spine_2040", "Pusher_Block", "Saddle_Rear", "Saddle_Front", "EndStop_L", "EndStop_R",
                           "FrontCheek_L", "FrontCheek_R", "FrontPulley_Guard"):
                    o = built_bodies.get(nm)
                    if o:
                        for b in o.bRepBodies:
                            coll.add(b)
                ii = design.createInterferenceInput(coll)
                res = design.analyzeInterference(ii)
                log("interference check (%d Hermes bodies): %d interferences" % (nh, res.count))
                for r in res:
                    try:
                        v = r.interferenceBody.volume * 1000
                    except Exception:
                        v = -1
                    log("  %s <-> %s  vol %.1f mm3" % (r.entityOne.name, r.entityTwo.name, v))
            except Exception:
                log("interference check failed: " + traceback.format_exc().splitlines()[-1])

        # ---- export every printed part to its own Fusion file + STL
        if int(P.get("export_parts", 0)) == 1:
            try:
                export_parts(app, design, parts, built_bodies, info["F"], log, here)
            except Exception:
                log("export failed\n" + traceback.format_exc())
            try:
                asm_doc.activate()
            except Exception:
                pass
        app.activeViewport.fit()
        log("DONE")
    except Exception:
        log("FAILED\n" + traceback.format_exc())
        if ui:
            ui.messageBox("HermesLauncher failed - see build_log.txt")
