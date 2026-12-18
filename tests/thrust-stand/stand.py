"""
Hermes EDF thrust stand TS2 - bell-crank lever onto an ordinary kitchen scale,
with a universal cradle: one fixed Ø136 bore in the rocker, and a printed ADAPTER
RING (two halves) per motor / EDF.  Each fan also gets its own bellmouth, three
nozzles and a calibration plug.  The thrust axis never moves, so the lever ratio
(x1.5 / x2.0) is the same for every fan.

Frame: X forward (inlet / thrust direction), Y left, Z up, bench top z = 0.
Pivot axle (8 mm steel, two 608 bearings) at (0, 0, ZP). Thrust axis at z = ZA.
Scale reading R (tared) -> thrust F = R * L_FOOT / H_T.

Run:
  python3 stand.py                      build the stand + every fan in fans.json
  python3 stand.py --fans-only          only the per-fan sets
  python3 stand.py --add NAME OD ID LEN [--noz 70 64 58] [--tabs]
                                        add a fan to fans.json and build its set
Outputs: STL/stand/, STL/fans/<NAME>/, STEP/, checks.txt
"""
import math, os, json, sys, argparse
import cadquery as cq

OUT = os.path.dirname(os.path.abspath(__file__))
P = dict(
    ZP=80.0,              # pivot height above bench
    H_T=110.0,            # thrust axis above pivot (lever arm 1)
    FOOT=[165.0, 220.0],  # foot positions forward of pivot -> x1.5, x2.0
    cradle_bore=136.0,    # fixed bore in rocker + cap; adapters fit inside
    cradle_wall=8.0,
    band=44.0,            # cradle band width (x)
    clamp_gap=4.0,        # split gap at the axis plane (clamp travel + casing tabs)
    adapter_clear=0.15,   # radial, adapter OD in cradle bore
    adapter_lip=3.0,      # axial locating lips each side of the band
    adapter_min_wall=2.5,
    liner=1.0,            # rubber / TPU strip between adapter and casing
    sleeve_clear=0.2, sleeve_len=14.0, sleeve_wall=3.8,
    noz_len=90.0,
    bear_od=22.1, bear_w=7.0, axle=8.1,
)
ZP, HT = P["ZP"], P["H_T"]
ZA = ZP + HT
G2 = P["clamp_gap"] / 2
R_BORE = P["cradle_bore"] / 2               # 68
R_RING = R_BORE + P["cradle_wall"]          # 76
BX = P["band"] / 2
MAX_OD = 2 * (R_BORE - P["adapter_clear"] - P["adapter_min_wall"] - P["liner"])  # ~128.7
MIN_LEN = 2 * P["sleeve_len"] + 12           # sleeves each end + >= 12 mm of adapter contact


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0).translate(
        ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))

def cyl_y(x, z, r, y0, y1):
    return cq.Workplane("XZ").workplane(offset=-y0).center(x, z).circle(r).extrude(-(y1 - y0))

def cyl_z(x, y, r, z0, z1):
    return cq.Workplane("XY").workplane(offset=z0).center(x, y).circle(r).extrude(z1 - z0)

def cyl_x(y, z, r, x0, x1):
    return cq.Workplane("YZ").workplane(offset=x0).center(y, z).circle(r).extrude(x1 - x0)

def hex_z(x, y, af, z0, z1):
    return (cq.Workplane("XY").workplane(offset=z0).center(x, y)
            .polygon(6, af / math.cos(math.pi / 6)).extrude(z1 - z0))

def hex_x(y, z, af, x0, x1):
    return (cq.Workplane("YZ").workplane(offset=x0).center(y, z)
            .polygon(6, af / math.cos(math.pi / 6)).extrude(x1 - x0))

def revolve_x(pts):
    """pts = [(x, r), ...] closed profile in the XZ half-plane (z = r >= 0),
    revolved about the X axis, then lifted to the thrust axis."""
    w = cq.Workplane("XZ").polyline([(x, r) for x, r in pts]).close()
    s = w.revolve(360, (0, 0, 0), (1, 0, 0))
    return s.translate((0, 0, ZA))

M5, M5_NUT, M6, M6_NUT, M4 = 5.4, 8.2, 6.4, 10.2, 3.4

# ------------------------------------------------------------------ BASE
def base():
    b = box(-90, 60, -110, 110, 0, 12)
    b = b.union(box(60, 92, -80, 80, 0, 4))                     # tongue for the scale tray
    for sy in (-1, 1):                                          # lightening pockets
        b = b.cut(box(-80, -50, sy * 20 - 14, sy * 20 + 14, 4, 12))
    b = b.cut(box(-45, 45, -24, 24, 4, 12))
    for x in (-78, 48):                                         # bench screws / clamp spots
        for y in (-98, 98):
            b = b.cut(cyl_z(x, y, 3.25, 0, 12)).cut(cyl_z(x, y, 6, 8, 12))
    for sy in (-1, 1):                                          # tower bolts, nuts from below
        for x in (-36, 36):
            for y in (39, 65):
                b = b.cut(cyl_z(x, sy * y, M5 / 2, 0, 12)).cut(hex_z(x, sy * y, M5_NUT, 0, 4.5))
    for y in (-60, 60):                                         # tray bolts in tongue
        b = b.cut(cyl_z(76, y, M5 / 2, 0, 4)).cut(hex_z(76, y, M5_NUT, 0, 4))
    return b

# ------------------------------------------------------------------ TOWER (x2)
def tower(side):
    s = side
    y_in, y_out = 45.0, 59.0
    foot = box(-44, 44, 33, 71, 12, 20)
    prof = (cq.Workplane("XZ").polyline([(-32, 20), (32, 20), (20, ZP + 2), (-20, ZP + 2)]).close()
            .extrude(-(y_out - y_in)).translate((0, y_in, 0)))
    boss = cyl_y(0, ZP, 20, y_in, y_out)
    t = foot.union(prof).union(boss)
    t = t.cut(cyl_y(0, ZP, P["bear_od"] / 2, y_in, y_in + P["bear_w"]))   # 608 pocket
    t = t.cut(cyl_y(0, ZP, 7.0, y_in, y_out))                             # through, clears inner race
    for x in (-36, 36):
        for y in (39, 65):
            t = t.cut(cyl_z(x, y, M5 / 2, 12, 20))
    if s < 0:
        t = t.mirror("XZ")
    return t

# ------------------------------------------------------------------ ROCKER (hub + cheeks + lower cradle)
EAR_Y0, EAR_Y1, EAR_YB = R_RING - 10, R_RING + 26, R_RING + 16   # 66 / 102 / 92
EAR_H = 14.0

def cradle_half(lower=True):
    ring = cyl_x(0, ZA, R_RING, -BX, BX)
    keep = box(-BX - 1, BX + 1, -150, 150, ZA - 150, ZA - G2) if lower else \
        box(-BX - 1, BX + 1, -150, 150, ZA + G2, ZA + 150)
    ring = ring.intersect(keep)
    z0, z1 = (ZA - G2 - EAR_H, ZA - G2) if lower else (ZA + G2, ZA + G2 + EAR_H)
    for sy in (-1, 1):
        ring = ring.union(box(-BX, BX, min(sy * EAR_Y0, sy * EAR_Y1), max(sy * EAR_Y0, sy * EAR_Y1), z0, z1))
    ring = ring.cut(cyl_x(0, ZA, R_BORE, -BX - 1, BX + 1))
    for sy in (-1, 1):
        for x in (-11, 11):
            ring = ring.cut(cyl_z(x, sy * EAR_YB, M5 / 2, z0, z1))
            if lower:
                ring = ring.cut(hex_z(x, sy * EAR_YB, M5_NUT, z0, z0 + 5))
            else:
                ring = ring.cut(cyl_z(x, sy * EAR_YB, 5.0, z1 - 3, z1))   # washer seat
    # anti-rotation key slot (bottom) - the lower adapter's key drops in here
    if lower:
        ring = ring.cut(box(-BX - 1, BX + 1, -4.2, 4.2, ZA - R_BORE - 3.2, ZA - R_BORE + 1))
    return ring

def rocker():
    r = box(-20, 20, -43, 43, ZP - 20, ZP + 20)
    z_top = ZA - R_RING + 6
    for sy in (-1, 1):
        r = r.union(box(-20, 20, min(sy * 27, sy * 43), max(sy * 27, sy * 43), ZP, z_top))
    r = r.union(box(-20, 20, -27, 27, z_top - 22, z_top))
    r = r.union(cradle_half(True))
    r = r.cut(cyl_x(0, ZA, R_BORE, -BX - 1, BX + 1))
    r = r.cut(box(-BX - 1, BX + 1, -4.2, 4.2, ZA - R_BORE - 3.2, ZA - R_BORE + 1))
    if z_top - 22 > ZP + 22 + 6:
        r = r.cut(box(-12, 12, -27, 27, ZP + 22, z_top - 22))
    r = r.cut(cyl_y(0, ZP, P["axle"] / 2, -44, 44))
    for sy in (-1, 1):
        r = r.cut(cyl_z(0, sy * 35, M4 / 2, ZP, ZP + 20))
    for sy in (-1, 1):
        for dz in (-12, 12):
            r = r.cut(cyl_x(sy * 33, ZP + dz, M5 / 2, -20, 20))
            r = r.cut(hex_x(sy * 33, ZP + dz, M5_NUT, -20, -15))
    return r

def cap():
    c = cradle_half(False)
    c = c.union(box(-8, 8, -10, 10, ZA + R_RING - 3, ZA + R_RING + 7))
    c = c.cut(box(-9, 9, -5, 5, ZA + R_RING + 0.5, ZA + R_RING + 4.5))
    return c


# ------------------------------------------------------------------ ARM
ARM_X1 = 235.0
def arm():
    a = box(20, ARM_X1, -20, 20, ZP - 15, ZP + 15)
    a = a.union(box(20, 30, -43, 43, ZP - 20, ZP + 20))           # flange onto the hub
    for sy in (-1, 1):                                             # gussets
        a = a.union(cq.Workplane("XY").polyline([(30, sy * 20), (30, sy * 43), (60, sy * 20)]).close()
                    .extrude(30).translate((0, 0, ZP - 15)))
    for sy in (-1, 1):
        for dz in (-12, 12):
            a = a.cut(cyl_x(sy * 33, ZP + dz, M5 / 2, 20, 30))
    for x in P["FOOT"]:                                            # M6 foot, nut trap on top
        a = a.cut(cyl_z(x, 0, M6 / 2, ZP - 15, ZP + 15)).cut(hex_z(x, 0, M6_NUT, ZP + 9.5, ZP + 15))
    a = a.cut(box(118, 148, -14, 14, ZP - 5, ZP + 15))             # ballast pocket (nuts / lead)
    for x in (48, 102):                                            # zip-tie slots for the ESC
        for sy in (-1, 1):
            a = a.cut(box(x - 1.5, x + 1.5, sy * 16 - 3, sy * 16 + 3, ZP - 15, ZP + 15))
    a = a.cut(box(36, 112, -14, 14, ZP - 15, ZP - 6))              # underside relief
    # engraved ratio marks
    for x, txt in zip(P["FOOT"], ["x1.5", "x2.0"]):
        a = a.cut(cq.Workplane("XY").workplane(offset=ZP + 14.4).center(x, 13)
                  .text(txt, 7, 1, combine=False, halign="center", valign="center"))
    return a

# ------------------------------------------------------------------ PER-FAN SET
def fan_geom(F):
    od, idd, L = F["od"], F["id"], F["len"]
    g = dict(RC=od / 2, RI=idd / 2, XF=L / 2, XR=-L / 2)
    g["RS_IN"] = g["RC"] + P["sleeve_clear"]
    g["RS_OUT"] = g["RS_IN"] + P["sleeve_wall"]
    g["RA_IN"] = g["RC"] + P["liner"]                       # adapter bore
    g["RA_OUT"] = R_BORE - P["adapter_clear"]
    g["XA"] = BX + 0.2 + P["adapter_lip"]                   # adapter half-length incl. lips
    # contact band must stay clear of the bellmouth / nozzle sleeves (and their hose clamps)
    g["XC"] = min(g["XA"], g["XF"] - P["sleeve_len"] - 1.5)
    return g

def check_fan(F):
    msg = []
    if F["od"] > MAX_OD:
        msg.append(f"OD {F['od']} > max {MAX_OD:.1f} for the Ø{P['cradle_bore']:.0f} cradle")
    if F["id"] >= F["od"]:
        msg.append("ID must be smaller than OD")
    if F["len"] < MIN_LEN:
        msg.append(f"casing length {F['len']} < {MIN_LEN:.0f} mm (sleeves + adapter contact)")
    for d in F["noz"]:
        if d >= F["id"]:
            msg.append(f"nozzle Ø{d} not smaller than casing ID {F['id']}")
    return msg

def adapter_half(F, lower=True):
    g = fan_geom(F)
    a = cyl_x(0, ZA, g["RA_OUT"], -BX - 0.2, BX + 0.2)
    lip_r = min(g["RA_OUT"] + 4, R_RING - 1)
    for s in (-1, 1):                                       # locating lips outside the band
        x0, x1 = sorted([s * (BX + 0.2), s * g["XA"]])
        a = a.union(cyl_x(0, ZA, lip_r, x0, x1))
    a = a.cut(cyl_x(0, ZA, g["RA_IN"], -g["XA"] - 1, g["XA"] + 1))
    if g["XC"] < g["XA"]:                                   # relieve the ends over the sleeves
        rr = g["RS_OUT"] + 1.0
        for s in (-1, 1):
            x0, x1 = sorted([s * g["XC"], s * (g["XA"] + 1)])
            a = a.cut(cyl_x(0, ZA, rr, x0, x1))
    keep = box(-80, 80, -150, 150, ZA - 150, ZA - G2) if lower else box(-80, 80, -150, 150, ZA + G2, ZA + 150)
    a = a.intersect(keep)
    if lower:   # key into the cradle slot: stops the adapter turning
        a = a.union(box(-BX + 1, BX - 1, -4.0, 4.0, ZA - R_BORE - 3.0, ZA - g["RA_OUT"] + 0.5))
    if F.get("tabs"):   # relief for mounting tabs lying in the split plane
        rz0, rz1 = (ZA - G2 - 2, ZA) if lower else (ZA, ZA + G2 + 2)
        for sy in (-1, 1):
            a = a.cut(box(-80, 80, min(sy * (g["RC"] - 1), sy * 80), max(sy * (g["RC"] - 1), sy * 80), rz0, rz1))
    # engrave the fan name on the outer lip face
    lbl = f"{F['name']} OD{F['od']:g}"
    zt = ZA - (g["RA_IN"] + g["RA_OUT"]) / 2 if lower else ZA + (g["RA_IN"] + g["RA_OUT"]) / 2
    if g["RA_OUT"] - g["RA_IN"] > 9:
        t = (cq.Workplane("YZ").workplane(offset=g["XA"] - 0.6).center(0, zt)
             .text(lbl, 5, 1, combine=False, halign="center", valign="center"))
        a = a.cut(t)
    return a

def bellmouth(F):
    g = fan_geom(F)
    XF, RI, RS_IN, RS_OUT = g["XF"], g["RI"], g["RS_IN"], g["RS_OUT"]
    a, b, wall = 0.344 * F["id"], 0.204 * F["id"], 3.0
    N = 24
    inner = [(XF + a * math.sin(t), RI + b * (1 - math.cos(t)))
             for t in [i / N * math.pi / 2 for i in range(N + 1)]]
    outer = []
    for i in range(N, -1, -1):
        t = i / N * math.pi / 2
        x, r = XF + a * math.sin(t), RI + b * (1 - math.cos(t))
        nx, nr = -b * math.sin(t), a * math.cos(t)
        n = math.hypot(nx, nr)
        ox, orr = x + wall * nx / n, r + wall * nr / n
        if orr < RS_OUT:
            break
        outer.append((ox, orr))
    xe, re_ = inner[-1]
    nose = [(xe + 1.5 * math.sin(th), re_ + 1.5 - 1.5 * math.cos(th)) for th in [k / 8 * math.pi for k in range(1, 8)]]
    ox_end = outer[-1][0]
    pts = ([(XF - P["sleeve_len"], RS_IN), (XF, RS_IN), (XF, RI)] + inner[1:] + nose
           + outer + [(ox_end, RS_OUT), (XF - P["sleeve_len"], RS_OUT)])
    s = revolve_x(pts)
    return slit(s, XF - P["sleeve_len"] - 1, XF - 2)

def nozzle(F, d_exit):
    g = fan_geom(F)
    XR, RI, RS_IN, RS_OUT = g["XR"], g["RI"], g["RS_IN"], g["RS_OUT"]
    re_, L, N = d_exit / 2, P["noz_len"], 30
    inner = []
    for i in range(N + 1):
        sp = i / N
        inner.append((XR - L * sp, re_ + (RI - re_) * (1 - 3 * sp ** 2 + 2 * sp ** 3)))
    outer = [(x, r + 2.6) for x, r in inner if x <= XR - 14]
    pts = ([(XR + P["sleeve_len"], RS_IN), (XR, RS_IN), (XR, RI)] + inner[1:]
           + list(reversed(outer)) + [(XR, RS_OUT), (XR + P["sleeve_len"], RS_OUT)])
    return slit(revolve_x(pts), XR + 2, XR + P["sleeve_len"] + 1)

def cal_plug(F):
    g = fan_geom(F)
    XF, RI, RS_IN, RS_OUT = g["XF"], g["RI"], g["RS_IN"], g["RS_OUT"]
    pts = [(XF - P["sleeve_len"], RS_IN), (XF, RS_IN), (XF, RI + 1.0), (XF + 4, RI + 1.0),
           (XF + 4, RS_OUT), (XF - P["sleeve_len"], RS_OUT)]
    s = revolve_x(pts)
    s = s.union(box(XF + 4, XF + 10, -RS_OUT + 2, RS_OUT - 2, ZA - 4, ZA + 4))
    s = s.union(cyl_x(0, ZA, 9, XF + 4, XF + 28))
    s = s.cut(cyl_z(XF + 22, 0, 2.5, ZA - 10, ZA + 10))     # string eye ON the thrust axis
    return slit(s, XF - P["sleeve_len"] - 1, XF - 2)

def slit(s, x0, x1):
    for k in range(4):
        sl = box(x0, x1, -0.75, 0.75, 0, 200).rotate((0, 0, 0), (1, 0, 0), 45 + 90 * k)
        s = s.cut(sl.translate((0, 0, ZA)))
    return s

def fan_mock(F):
    g = fan_geom(F)
    c = cyl_x(0, ZA, g["RC"], g["XR"], g["XF"]).cut(cyl_x(0, ZA, g["RI"], g["XR"], g["XF"]))
    c = c.union(cyl_x(0, ZA, g["RI"] * 0.5, g["XR"], g["XF"] - 6))
    if F.get("tabs"):
        for sy in (-1, 1):
            c = c.union(box(-min(26, g["XC"]), min(22, g["XC"]), min(sy * (g["RC"] - 1.5), sy * (g["RC"] + 11)),
                            max(sy * (g["RC"] - 1.5), sy * (g["RC"] + 11)), ZA - 1.5, ZA + 1.5))
    return c

def fan_set(F):
    s = {f"A1_Adapter_Lower": adapter_half(F, True), f"A2_Adapter_Upper": adapter_half(F, False),
         f"B_Bellmouth": bellmouth(F)}
    for d in F["noz"]:
        s[f"N_Nozzle_D{d:g}"] = nozzle(F, d)
    s["C_Cal_Plug"] = cal_plug(F)
    return s

# ------------------------------------------------------------------ SCALE TRAY
TX0, TX1, TY = 60.0, 290.0, 115.0
def tray():
    t = box(TX0, TX1, -TY, TY, 0, 8)
    t = t.cut(box(TX0 + 14, TX1 - 14, -TY + 14, TY - 14, 0, 8))
    for y in (-50, 50):
        t = t.union(box(TX0, TX1, y - 6, y + 6, 0, 8))
    t = t.union(box(TX0, TX1, -6, 6, 0, 8))
    t = t.union(box(170, 182, -TY, TY, 0, 8))
    t = t.union(box(TX0, TX0 + 35, -TY, TY, 0, 8))                 # rear strip over the tongue
    t = t.union(box(TX1 - 12, TX1, -TY, TY, 0, 20))                # front stop lip
    t = t.cut(box(TX0 - 1, 92.3, -80.3, 80.3, 0, 4.2))             # recess for the base tongue
    for y in (-60, 60):
        t = t.cut(cyl_z(76, y, M5 / 2, 0, 8)).cut(cyl_z(76, y, 5, 6, 8))
    for y in (-25, 25):                                            # pulley post bolts
        t = t.cut(cyl_x(y, 14, M5 / 2, TX1 - 12, TX1)).cut(hex_x(y, 14, M5_NUT, TX1 - 12, TX1 - 7))
    for x in (TX0 + 7, TX1 - 6):                                   # bench screws
        for y in (-TY + 7, TY - 7):
            t = t.cut(cyl_z(x, y, 3.25, 0, 20))
    return t

# ------------------------------------------------------------------ CALIBRATION PULLEY POST + WHEEL
PX = 318.0
R_PUL = 20.0
def pulley_post():
    p = box(292, 344, -40, 40, 0, 10).union(box(290, 297, -40, 40, 0, 24))
    for sy in (-1, 1):
        p = p.union(box(PX - 12, PX + 12, min(sy * 5.5, sy * 13.5), max(sy * 5.5, sy * 13.5), 10, ZA - R_PUL))
        p = p.union(cyl_y(PX, ZA - R_PUL, 12, min(sy * 5.5, sy * 13.5), max(sy * 5.5, sy * 13.5)))
    p = p.union(box(PX - 12, PX + 12, -5.5, 5.5, 10, 18))          # bridge between the cheeks
    for sy in (-1, 1):                                              # aft-facing gussets
        p = p.union(cq.Workplane("XZ").polyline([(297, 10), (PX - 12, 10), (PX - 12, 110)]).close()
                    .extrude(-4).translate((0, min(sy * 9.5, sy * 13.5) if sy > 0 else -13.5, 0)))
    p = p.cut(cyl_y(PX, ZA - R_PUL, 4.1, -14, 14))
    for y in (-25, 25):
        p = p.cut(cyl_x(y, 14, M5 / 2, 290, 297))
    p = p.cut(box(330, 344, -10, 10, 0, 10))                        # slot for the hanging string
    return p

def pulley_wheel():
    w = cyl_y(PX, ZA - R_PUL, R_PUL + 3, -4.5, 4.5)
    groove = cq.Workplane("XZ").center(PX, ZA - R_PUL).circle(R_PUL + 4).circle(R_PUL).extrude(1.5).translate((0, 0.75, 0))
    w = w.cut(groove)
    w = w.cut(cyl_y(PX, ZA - R_PUL, 11.05, -3.5, 3.5)).cut(cyl_y(PX, ZA - R_PUL, 8, -4.5, 4.5))
    return w

# ------------------------------------------------------------------ MOCK-UPS (not printed)
def scale_mock():   # a typical 5 kg kitchen scale 190 x 160 x 22
    return box(85, 276, -80, 80, 8, 30)

def axle_mock():
    return cyl_y(0, ZP, 4.0, -75, 75)

def foot_mock(x):
    return cyl_z(x, 0, 3, 32, ZP + 20).union(cyl_z(x, 0, 5, 30, 38))

def bearing_mock(sy):
    y0 = 45 if sy > 0 else -52
    return cyl_y(0, ZP, 11, y0, y0 + 7).cut(cyl_y(0, ZP, 4, y0, y0 + 7))

def export(s, path, fine=True):
    cq.exporters.export(s, path + ".stl", tolerance=0.05 if fine else 0.1, angularTolerance=0.15 if fine else 0.3)

def describe(n, s):
    v, bb = s.val().Volume(), s.val().BoundingBox()
    dims = sorted([bb.xlen, bb.ylen, bb.zlen], reverse=True)
    return (f"{n:28s} vol {v/1000:7.1f} cm3  bbox {bb.xlen:6.1f} x {bb.ylen:6.1f} x {bb.zlen:6.1f}"
            f"  valid={s.val().isValid()}  fits240={'YES' if dims[0] <= 240 else 'NO'}")

def overlap_report(bodies, rep):
    names = list(bodies)
    n_clash = 0
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            try:
                v = bodies[names[i]].intersect(bodies[names[j]]).val().Volume()
            except Exception:
                v = 0.0
            if v > 0.01:
                n_clash += 1
                rep.append(f"  CLASH {names[i]} x {names[j]}: {v:.2f} mm3")
    rep.append(f"  pairs with overlap: {n_clash}")
    return n_clash

def stand_parts():
    return {
        "TS2-01_Base": base(), "TS2-02_Tower_L": tower(1), "TS2-03_Tower_R": tower(-1),
        "TS2-04_Rocker_UniversalCradle": rocker(), "TS2-05_Cradle_Cap": cap(),
        "TS2-06_Lever_Arm": arm(), "TS2-11_Scale_Tray": tray(),
        "TS2-13_Pulley_Post": pulley_post(), "TS2-14_Pulley_Wheel": pulley_wheel(),
    }

def load_fans():
    fp = f"{OUT}/fans.json"
    if not os.path.exists(fp):
        json.dump([dict(name="DS51-DIA-HST", od=101, id=93, len=85, noz=[75, 68, 61], tabs=True, mass=400,
                        note="Schubeler DS-51-DIA HST. ID and tab position assumed - verify.")],
                  open(fp, "w"), indent=1)
    return json.load(open(fp))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fans-only", action="store_true")
    ap.add_argument("--add", nargs=4, metavar=("NAME", "OD", "ID", "LEN"))
    ap.add_argument("--noz", nargs="+", type=float)
    ap.add_argument("--tabs", action="store_true")
    ap.add_argument("--mass", type=float, default=300)
    ap.add_argument("--only", help="build only this fan name")
    args = ap.parse_args()

    fans = load_fans()
    if args.add:
        n, od, idd, L = args.add[0], float(args.add[1]), float(args.add[2]), float(args.add[3])
        noz = args.noz or [round(idd * f) for f in (0.80, 0.73, 0.66)]
        fans = [f for f in fans if f["name"] != n] + [dict(name=n, od=od, id=idd, len=L, noz=noz,
                                                           tabs=args.tabs, mass=args.mass)]
        json.dump(fans, open(f"{OUT}/fans.json", "w"), indent=1)
        args.only, args.fans_only = n, True

    rep = [f"Universal cradle bore Ø{P['cradle_bore']:.0f}: fan casing OD up to {MAX_OD:.1f} mm, "
           f"casing length >= {MIN_LEN:.0f} mm.  Thrust axis z = {ZA:.0f}, lever H_T = {HT:.0f}.\n"]
    for d in ("STL/stand", "STEP/stand", "STL/fans", "STEP/fans", "STL/mocks"):
        os.makedirs(f"{OUT}/{d}", exist_ok=True)

    sp = stand_parts()
    if not args.fans_only:
        rep.append("STAND PARTS (print once):")
        for n, s in sp.items():
            rep.append("  " + describe(n, s))
            export(s, f"{OUT}/STL/stand/{n}")
            cq.exporters.export(s, f"{OUT}/STEP/stand/{n}.step")
        for n, s in {"MOCK_Scale": scale_mock(), "MOCK_Axle": axle_mock(), "MOCK_Foot_x2": foot_mock(P["FOOT"][1]),
                     "MOCK_Bearing_L": bearing_mock(1), "MOCK_Bearing_R": bearing_mock(-1)}.items():
            export(s, f"{OUT}/STL/mocks/{n}", fine=False)

    mocks = {"MOCK_Scale": scale_mock(), "MOCK_Axle": axle_mock(), "MOCK_Foot": foot_mock(P["FOOT"][1]),
             "MOCK_Bearing_L": bearing_mock(1), "MOCK_Bearing_R": bearing_mock(-1)}
    first_asm = None
    for F in fans:
        if args.only and F["name"] != args.only:
            continue
        rep.append(f"\nFAN SET {F['name']}: OD {F['od']} ID {F['id']} L {F['len']} nozzles {F['noz']} tabs={F.get('tabs', False)}")
        bad = check_fan(F)
        if bad:
            rep += ["  NOT BUILT: " + m for m in bad]
            continue
        fs = fan_set(F)
        d_stl, d_stp = f"{OUT}/STL/fans/{F['name']}", f"{OUT}/STEP/fans/{F['name']}"
        os.makedirs(d_stl, exist_ok=True); os.makedirs(d_stp, exist_ok=True)
        for n, s in fs.items():
            rep.append("  " + describe(n, s))
            export(s, f"{d_stl}/{F['name']}_{n}")
            cq.exporters.export(s, f"{d_stp}/{F['name']}_{n}.step")
        fm = fan_mock(F)
        export(fm, f"{OUT}/STL/mocks/MOCK_FAN_{F['name']}", fine=False)
        # installed set: adapters, bellmouth, first nozzle
        inst = {k: v for k, v in sp.items()}
        inst.update({k: v for k, v in fs.items() if not k.startswith("C_") and not (k.startswith("N_") and k != f"N_Nozzle_D{F['noz'][0]:g}")})
        inst["MOCK_FAN"] = fm
        inst.update(mocks)
        rep.append("  interference with the stand (installed):")
        overlap_report(inst, rep)
        # cal plug instead of bellmouth
        cal = {k: v for k, v in inst.items() if k != "B_Bellmouth"}
        cal["C_Cal_Plug"] = fs["C_Cal_Plug"]
        rep.append("  interference, calibration set-up:")
        overlap_report({k: cal[k] for k in ("C_Cal_Plug", "A1_Adapter_Lower", "A2_Adapter_Upper", "MOCK_FAN",
                                            "TS2-04_Rocker_UniversalCradle", "TS2-05_Cradle_Cap", "TS2-13_Pulley_Post")}, rep)
        # clearance of bellmouth bottom over the arm
        bb = fs["B_Bellmouth"].val().BoundingBox()
        rep.append(f"  bellmouth bottom z {bb.zmin:.1f} (arm top z {ZP+15:.0f}) -> gap {bb.zmin-(ZP+15):.1f} mm")
        # preload
        rho = 1.24e-3 * 0.55
        Mx = mt = 0.0
        rock = ["TS2-04_Rocker_UniversalCradle", "TS2-05_Cradle_Cap", "TS2-06_Lever_Arm"]
        for n in rock:
            s = sp[n].val(); m = s.Volume() * rho; Mx += m * s.Center().x; mt += m
        for n in ("A1_Adapter_Lower", "A2_Adapter_Upper", "B_Bellmouth", f"N_Nozzle_D{F['noz'][0]:g}"):
            s = fs[n].val(); m = s.Volume() * rho; Mx += m * s.Center().x; mt += m
        for m, x in ((F.get("mass", 300), 0.0), (110, 75.0), (45, 140.0), (30, 0.0)):
            Mx += m * x; mt += m
        rep.append(f"  rocking mass ~{mt:.0f} g; scale preload {Mx/P['FOOT'][0]:.0f} g (foot x1.5) / "
                   f"{Mx/P['FOOT'][1]:.0f} g (foot x2.0) -> tare it out")
        if first_asm is None:
            first_asm = (F, fs, fm)

    if first_asm and not args.fans_only:
        F, fs, fm = first_asm
        asm = cq.Assembly(name="Hermes_ThrustStand_TS2")
        orange, dark, grey, blue = (0.85, 0.45, 0.1), (0.25, 0.25, 0.28), (0.7, 0.7, 0.72), (0.2, 0.6, 0.9)
        for n, s in sp.items():
            c = orange if any(k in n for k in ("Rocker", "Cap", "Arm")) else blue if "Pulley" in n else dark
            asm.add(s, name=n, color=cq.Color(*c))
        for n, s in fs.items():
            if n.startswith("C_") or (n.startswith("N_") and n != f"N_Nozzle_D{F['noz'][0]:g}"):
                continue
            asm.add(s, name=f"{F['name']}_{n}", color=cq.Color(*((0.95, 0.8, 0.2) if n.startswith("A") else grey)))
        asm.add(fm, name="MOCK_FAN", color=cq.Color(0.1, 0.1, 0.1))
        for n, s in mocks.items():
            asm.add(s, name=n, color=cq.Color(0.6, 0.6, 0.6))
        asm.export(f"{OUT}/STEP/Hermes_ThrustStand_TS2_assembly_{F['name']}.step")

    txt = "\n".join(rep)
    open(f"{OUT}/checks{'_' + args.only if args.only else ''}.txt", "w").write(txt)
    json.dump(P, open(f"{OUT}/params.json", "w"), indent=1)
    print(txt)
