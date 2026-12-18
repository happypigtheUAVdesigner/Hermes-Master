"""
HermesBungeeLauncher  -  Autodesk Fusion Python script (rev B1, 1 Nov 2026)
==========================================================================
Pulley-driven bungee rail launcher for Hermes (Spearhead 5.0), sized for a
5.0 kg launch mass. Builds a fully parametric assembly in a NEW Fusion
document (your open designs are never touched). Re-running the script in the
same document deletes the old HBL_* components and rebuilds them from the
User Parameters (Modify > Change Parameters, all prefixed hbl_).

HOW TO RUN
  Utilities > Add-Ins > Scripts and Add-Ins > Scripts tab > "+" (Create)
  > Python > name it HermesBungeeLauncher > right-click > Edit/Open file >
  replace everything with this file > save > Run.  A build_log.txt is written
  next to the script.

AXES
  Rail frame : X up the rail (0 = bottom end of segment 1), Y left,
               Z perpendicular to the rail (up), millimetres.
  World      : X downrange (horizontal), Y left, Z up, ground at Z = 0.
  The rail frame is the world frame rotated nose-up by hbl_rail_angle and
  lifted by hbl_base_h.

WHAT IS MODELLED
  Every manufactured part (rail segments as cut/drilled 4040 V-slot,
  fish plates, carriages, head and base blocks, sheaves, saddles, arrestor,
  leg heads/feet/tubes) and every ball bearing in full (inner ring, outer
  ring with raceway groove and shield recess, balls, cage, both shields).
  Bearings are split into rotor / ball-set / inner-ring components and joined
  with revolute joints, so wheels and sheaves spin and both carriages slide.
  The V-wheel tyres are shown so the bearings have a housing.
  NOT modelled (bought, per request): latex bungee, Dyneema cable, bolts,
  nuts, ball-lock pins, snap shackle, winch, foam arrestor stack, stakes.

The geometry section below has no Fusion imports, so it can be tested and
plotted outside Fusion (it was checked with OpenCascade before release).
"""

import math
import os
import traceback

VERSION = "B1"
PREFIX = "HBL_"

# --------------------------------------------------------------------------
# User parameters (name, default, units, comment).  Lengths in mm.
# --------------------------------------------------------------------------
PARAMS = [
    ("hbl_seg_count", 8, "", "Number of 700 mm rail segments (8 = 5.6 m)"),
    ("hbl_seg_len", 700.0, "mm", "Rail segment length (<= 700 fits a 158 cm checked bag)"),
    ("hbl_rail_angle", 15.0, "deg", "Rail angle above horizontal"),
    ("hbl_base_h", 120.0, "mm", "Height of the rail axis at its bottom end"),
    ("hbl_state", 0.0, "", "Carriage position: 0 = cocked, 1 = end of power stroke"),
    ("hbl_xU0", 290.0, "mm", "Upper carriage centre when cocked (from rail bottom end)"),
    ("hbl_arrest", 400.0, "mm", "Arrestor (brake shoe) travel"),
    ("hbl_mid_joint", 3, "", "Joint index that carries the middle bipod"),
    ("hbl_head_leg_spread", 600.0, "mm", "Half-spread of the head bipod feet"),
    ("hbl_mid_leg_spread", 450.0, "mm", "Half-spread of the middle bipod feet"),
    ("hbl_leg_piece_max", 600.0, "mm", "Longest leg tube piece (packing)"),
]

# Fixed design constants (mm)
RAIL = 40.0          # 4040 V-slot
HALF = RAIL / 2.0
SLOT_OFF = 10.0      # slot centre offset from face centre
V_K = 0.424          # V-groove flank slope (depth per mm of width), matched to the wheel
V_W0 = 4.6           # groove half-width at the face
WHEEL_D = 10.0       # wheel axle distance from the rail face (OpenBuilds: width + 20)
WHEEL_R = 11.95      # V-wheel tip radius (23.9 OD)
WHEEL_W = 10.23
PLATE_T = 4.0        # fish plate thickness
Z_CAB = 39.0         # launch-cable height above/below the rail axis
DECK_Z0 = 36.0       # carriage deck underside (above the rail axis)
DECK_T = 6.0
SPACER = 6.0         # V-wheel spacer / eccentric spacer length
HOLE_PIN = 3.1       # radius of vertical pin/bolt holes (6.2 mm)
HOLES_SEG = (35.0, -55.0, -20.0)  # x of pin hole (from start), bolt holes (from end)


# ==========================================================================
# Pure-python geometry (no adsk imports)
# ==========================================================================
def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def v_len(a): return math.sqrt(v_dot(a, a))
def v_norm(a):
    l = v_len(a)
    return (a[0] / l, a[1] / l, a[2] / l)


# CSG node constructors ------------------------------------------------------
def box(x0, y0, z0, x1, y1, z1):
    return ("box", (min(x0, x1), min(y0, y1), min(z0, z1)), (max(x0, x1), max(y0, y1), max(z0, z1)))

def obox(c, xd, yd, size):
    """Oriented box: centre, x-direction, y-direction, (lx, ly, lz)."""
    xd = v_norm(xd)
    yd = v_norm(v_sub(yd, v_mul(xd, v_dot(yd, xd))))
    return ("obox", tuple(c), xd, yd, tuple(size))

def cyl(p0, p1, r): return ("cone", tuple(p0), r, tuple(p1), r)
def cone(p0, r0, p1, r1): return ("cone", tuple(p0), r0, tuple(p1), r1)
def sph(c, r): return ("sph", tuple(c), r)
def tor(c, ax, R, r): return ("tor", tuple(c), v_norm(ax), R, r)

def U(*nodes):
    out = []
    for n in nodes:
        if n is None:
            continue
        if isinstance(n, list):
            out.extend([m for m in n if m is not None])
        else:
            out.append(n)
    return out[0] if len(out) == 1 else ("union", out)

def D(a, *tools):
    t = []
    for n in tools:
        if n is None:
            continue
        if isinstance(n, list):
            t.extend([m for m in n if m is not None])
        else:
            t.append(n)
    return ("diff", a, t) if t else a

def I(a, b): return ("inter", a, b)


# 4x4 matrices ----------------------------------------------------------------
def m_id():
    return [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]

def m_mul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(4)) for j in range(4)] for i in range(4)]

def m_T(x, y, z):
    M = m_id()
    M[0][3], M[1][3], M[2][3] = x, y, z
    return M

def m_Rx(a):
    c, s = math.cos(a), math.sin(a)
    return [[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1.0]]

def m_Ry(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1.0]]

def m_Rz(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]]

def m_apply(M, p):
    return tuple(M[i][0] * p[0] + M[i][1] * p[1] + M[i][2] * p[2] + M[i][3] for i in range(3))

def m_dir(M, d):
    return tuple(M[i][0] * d[0] + M[i][1] * d[1] + M[i][2] * d[2] for i in range(3))


# Reusable shapes ---------------------------------------------------------------
def ring(r0, r1, z0, z1):
    """Annulus about Z between radii r0 < r1 and heights z0 < z1."""
    return D(cyl((0, 0, z0), (0, 0, z1), r1), cyl((0, 0, z0 - 1), (0, 0, z1 + 1), r0))


def face_basis(face):
    """Outward normal n and in-face cross direction t for a rail face."""
    return {
        "+z": ((0, 0, 1), (0, 1, 0)),
        "-z": ((0, 0, -1), (0, 1, 0)),
        "+y": ((0, 1, 0), (0, 0, 1)),
        "-y": ((0, -1, 0), (0, 0, 1)),
    }[face]


def vwedge(face, off, w0, h0, h1, x0, x1, face_h=HALF):
    """V-shaped prism on a rail face: |tau| flanks of slope V_K meeting below the
    face, cut to heights h in [h0, h1] (h = height above the face, negative = into
    the rail).  Used both as the groove cutter and as the alignment key."""
    n, t = face_basis(face)
    ex = (1, 0, 0)
    c0 = v_add(v_mul(n, face_h), v_mul(t, off))   # slot centre on the face, x = 0
    xm = 0.5 * (x0 + x1)
    L = x1 - x0
    S = 30.0
    q = math.sqrt(1 + V_K * V_K)
    halves = []
    for sgn in (1, -1):
        nA = (sgn * V_K / q, -1.0 / q)          # (tau, h) outward normal of the half-space
        dA = (1.0 / q, sgn * V_K / q)           # along the boundary line
        ctr_tau = sgn * w0 - nA[0] * S / 2
        ctr_h = 0.0 - nA[1] * S / 2
        c = v_add(v_add(v_add(c0, v_mul(t, ctr_tau)), v_mul(n, ctr_h)), v_mul(ex, xm))
        yd = v_add(v_mul(t, dA[0]), v_mul(n, dA[1]))
        halves.append(obox(c, ex, yd, (L, S, S)))
    lim_c = v_add(v_add(c0, v_mul(n, 0.5 * (h0 + h1))), v_mul(ex, xm))
    lim = obox(lim_c, ex, t, (L, 2 * w0 + 1.0, h1 - h0))
    return I(I(halves[0], halves[1]), lim)


def slot_cutter(face, off, x0, x1):
    n, t = face_basis(face)
    ex = (1, 0, 0)
    xm, L = 0.5 * (x0 + x1), x1 - x0
    c0 = v_add(v_mul(n, HALF), v_mul(t, off))
    v = vwedge(face, off, V_W0, -2.2, 1.0, x0, x1)
    neck = obox(v_add(v_add(c0, v_mul(n, -0.6)), v_mul(ex, xm)), ex, t, (L, 6.2, 3.2))
    chan = obox(v_add(v_add(c0, v_mul(n, -3.5)), v_mul(ex, xm)), ex, t, (L, 9.6, 3.0))
    return U(v, neck, chan)


def keys(face, x0, x1):
    """Self-centring V keys that sit in the two slots of a face."""
    return [vwedge(face, o, V_W0 - 0.25, -1.75, 0.01, x0, x1) for o in (-SLOT_OFF, SLOT_OFF)]


def vhole(x, r=HOLE_PIN, z0=-60, z1=60, y=0.0):
    return cyl((x, y, z0), (x, y, z1), r)


def yhole(x, z, r, y0=-90, y1=90):
    return cyl((x, y0, z), (x, y1, z), r)


# --------------------------------------------------------------------------
# Bearings (axis Z, centred at the origin)
# --------------------------------------------------------------------------
BEARINGS = {
    # name: d, D, B, balls, ball dia, pitch dia
    "625": (5.0, 16.0, 5.0, 7, 2.5, 10.5),
    "608": (8.0, 22.0, 7.0, 7, 3.969, 15.0),
}


def bearing_bodies(kind, zc=0.0, torus=True):
    d, Dd, B, n, db, pcd = BEARINGS[kind]
    Rp = pcd / 2.0
    zt = B / 2.0
    gap = 0.35 if torus else 0.53
    ri_out, ro_in = Rp - gap * db, Rp + gap * db
    groove = tor((0, 0, zc), (0, 0, 1), Rp, 0.52 * db) if torus else None
    inner = D(ring(d / 2, ri_out, zc - zt, zc + zt), groove)
    sh0, sh1 = zt - 0.65, zt - 0.25
    recess = [cyl((0, 0, zc + sh0), (0, 0, zc + sh1), ro_in + 0.3),
              cyl((0, 0, zc - sh1), (0, 0, zc - sh0), ro_in + 0.3)]
    outer = D(ring(ro_in, Dd / 2, zc - zt, zc + zt), groove, recess)
    shields = [ring(ri_out + 0.2, ro_in + 0.3, zc + sh0, zc + sh1),
               ring(ri_out + 0.2, ro_in + 0.3, zc - sh1, zc - sh0)]
    pos = [(Rp * math.cos(2 * math.pi * i / n), Rp * math.sin(2 * math.pi * i / n), zc) for i in range(n)]
    balls = [sph(p, db / 2) for p in pos]
    cage = D(ring(Rp - 0.15 * db, Rp + 0.15 * db, zc - 0.3 * db, zc + 0.62 * db),   # snap cage with rim
             [sph(p, 0.53 * db) for p in pos])
    return dict(inner=inner, outer=outer, shields=shields, balls=balls, cage=cage)


def wheel_rotor_set(torus):
    """V-wheel (two 625 bearings).  Returns rotor, ballset, innerset body lists."""
    zc = 2.5 + 0.115
    tyre = U(cone((0, 0, 0), WHEEL_R, (0, 0, WHEEL_W / 2), WHEEL_R - V_K * WHEEL_W / 2),
             cone((0, 0, 0), WHEEL_R, (0, 0, -WHEEL_W / 2), WHEEL_R - V_K * WHEEL_W / 2))
    tyre = D(tyre, cyl((0, 0, -8), (0, 0, 8), 8.0))
    tyre = U(tyre, ring(7.0, 8.0, -0.115, 0.115))
    rotor = [("V-wheel tyre (Delrin, bought)", tyre)]
    balls, inner = [], []
    for k, z in (("A", zc), ("B", -zc)):
        b = bearing_bodies("625", z, torus)
        rotor.append(("625 outer ring " + k, b["outer"]))
        rotor += [("625 shield " + k + str(i + 1), s) for i, s in enumerate(b["shields"])]
        balls += [("625 ball " + k + str(i + 1), s) for i, s in enumerate(b["balls"])]
        balls.append(("625 cage " + k, b["cage"]))
        inner.append(("625 inner ring " + k, b["inner"]))
    return rotor, balls, inner


def sheave_set(pitch_r, torus, label):
    """Grooved sheave on two 608 bearings, width 16, axis Z."""
    zc = 3.5 + 1.0
    od = pitch_r + 5.0
    body = cyl((0, 0, -8), (0, 0, 8), od)
    body = D(body, tor((0, 0, 0), (0, 0, 1), pitch_r, 1.7), cyl((0, 0, -9), (0, 0, 9), 11.0))
    body = U(body, ring(9.6, 11.0, -1.0, 1.0))
    # lightening holes in the web (big sheave only)
    if pitch_r > 30:
        holes = [cyl((25 * math.cos(a), 25 * math.sin(a), -9), (25 * math.cos(a), 25 * math.sin(a), 9), 6.0)
                 for a in [i * math.pi / 3 for i in range(6)]]
        body = D(body, holes)
    rotor = [(label, body)]
    balls, inner = [], []
    for k, z in (("A", zc), ("B", -zc)):
        b = bearing_bodies("608", z, torus)
        rotor.append(("608 outer ring " + k, b["outer"]))
        rotor += [("608 shield " + k + str(i + 1), s) for i, s in enumerate(b["shields"])]
        balls += [("608 ball " + k + str(i + 1), s) for i, s in enumerate(b["balls"])]
        balls.append(("608 cage " + k, b["cage"]))
        inner.append(("608 inner ring " + k, b["inner"]))
    return rotor, balls, inner


# --------------------------------------------------------------------------
# Parts (each returns a list of (body name, node) in the part's local frame)
# --------------------------------------------------------------------------
def part_rail_segment(Ls):
    body = box(0, -HALF, -HALF, Ls, HALF, HALF)
    cuts = []
    for f in ("+z", "-z", "+y", "-y"):
        for o in (-SLOT_OFF, SLOT_OFF):
            cuts.append(slot_cutter(f, o, -1, Ls + 1))
    cuts.append(cyl((-1, 0, 0), (Ls + 1, 0, 0), 3.6))      # centre bore (approx.)
    cuts += [vhole(HOLES_SEG[0]), vhole(Ls + HOLES_SEG[1]), vhole(Ls + HOLES_SEG[2])]
    return [("4040 V-slot segment (cut + 3 drilled holes)", D(body, cuts))]


def plate_with_keys(x0, x1, y0, y1, t, top=True):
    """Plate lying on the top (+z) face; mirrored instances give the bottom."""
    p = box(x0, y0, HALF, x1, y1, HALF + t)
    return U(p, keys("+z", x0, x1))


def part_fish_plate():
    x0, x1 = -75.0, 55.0
    p = plate_with_keys(x0, x1, -HALF, HALF, PLATE_T)
    holes = []
    for x in (-55.0, -20.0):        # fixed side: countersunk M6 (from the outer face)
        holes.append(vhole(x, 3.2, 0, 40))
        holes.append(cone((x, 0, HALF + PLATE_T - 3.2), 3.2, (x, 0, HALF + PLATE_T + 0.01), 6.4))
    holes.append(vhole(35.0, 3.1, 0, 40))   # click side: ball-lock pin
    return [("Fish plate 4 mm (5052/6061)", D(p, holes))]


def part_mid_leg_plate():
    """Replaces the bottom fish plate at the middle joint and carries the mid bipod."""
    x0, x1 = -75.0, 55.0
    p = box(x0, -42, -HALF - 8, x1, 42, -HALF)
    p = U(p, [vwedge("-z", o, V_W0 - 0.25, -1.75, 0.01, x0, x1) for o in (-SLOT_OFF, SLOT_OFF)])
    ears = [box(-30, s * 34, -80, 30, s * 42, -HALF - 8) for s in (1, -1)]
    p = U(p, ears)
    holes = [vhole(x, 3.2, -60, 0) for x in (-55.0, -20.0)]
    holes += [cone((x, 0, -HALF - 8 + 3.2), 3.2, (x, 0, -HALF - 8 - 0.01), 6.4) for x in (-55.0, -20.0)]
    holes.append(vhole(35.0, 3.1, -60, 0))
    holes.append(yhole(0, -62, 4.1))
    return [("Mid bipod plate", D(p, holes))]


def part_upper_carriage():
    zb, zt = DECK_Z0, DECK_Z0 + DECK_T
    sk0 = HALF - 10 + WHEEL_W / 2 + SPACER + 0.0    # skirt bottom = wheel top + spacer
    sk0 = 10 + WHEEL_W / 2 + SPACER
    parts = [box(-180, -HALF, zb, 180, HALF, zt)]                         # spine
    for x in (-100.0, 100.0):
        parts.append(box(x - 18, -40, zb, x + 18, 40, zt))                # cross plate
        for s in (1, -1):
            parts.append(box(x - 17, s * 21, sk0, x + 17, s * 40, zb))     # wheel skirt
    parts.append(box(160, -50, zb, 195, 50, zt))                           # front cross plate (horn root)
    parts.append(box(180, -8, zb, 205, 8, zt))                             # cable eye lug
    parts.append(box(-205, -8, zb, -180, 8, zt + 8))                       # latch lug (14 mm tall)
    for s in (1, -1):
        parts.append(box(170, s * 40, 24, 200, s * 50, zt))                # brake horns
    body = U(parts)
    holes = []
    for x in (-100.0, 100.0):
        holes.append(cyl((x, 30, sk0 - 1), (x, 30, zt + 1), 2.55))        # fixed wheel
        holes.append(cyl((x, -30, sk0 - 1), (x, -30, zt + 1), 3.6))       # eccentric spacer
    holes.append(cyl((195, 0, zb - 1), (195, 0, zt + 1), 3.1))             # cable shackle (vertical)
    holes.append(cyl((-198, 0, zb - 1), (-198, 0, zt + 9), 3.1))           # snap shackle / winch hook
    holes.append(yhole(-187, zt + 2, 3.1, -9, 9))                          # safety pin (z 44)
    for x in (-155.0, 155.0):
        for y in (-12.0, 12.0):
            holes.append(cyl((x, y, zb - 1), (x, y, zt + 1), 2.6))        # saddle bolts M5
    return [("Upper carriage (aircraft shuttle)", D(body, holes))]


def part_lower_carriage():
    zb, zt = -DECK_Z0 - DECK_T, -DECK_Z0
    sk1 = -(10 + WHEEL_W / 2 + SPACER)
    parts = [box(-100, -HALF, zb, 100, HALF, zt)]
    for x in (-70.0, 70.0):
        parts.append(box(x - 18, -40, zb, x + 18, 40, zt))
        for s in (1, -1):
            parts.append(box(x - 17, s * 21, zt, x + 17, s * 40, sk1))
    for s in (1, -1):
        parts.append(box(90, s * 10.5, -88, 150, s * 16.5, zt))             # sheave fork
        parts.append(cyl((125, s * 8.2, -59), (125, s * 10.6, -59), 6.0))   # bearing bosses
        parts.append(box(-150, s * 30, -95, -90, s * 36, zt))              # bungee yoke
    parts.append(box(-150, -36, zb, -88, 36, zt))                          # yoke bridge
    body = U(parts)
    holes = []
    for x in (-70.0, 70.0):
        holes.append(cyl((x, 30, zb - 1), (x, 30, sk1 + 1), 2.55))
        holes.append(cyl((x, -30, zb - 1), (x, -30, sk1 + 1), 3.6))
    holes.append(yhole(125, -59, 4.1, -20, 20))                            # sheave axle M8
    holes.append(yhole(-130, -70, 5.1, -40, 40))                           # bungee bar 10 mm
    return [("Lower carriage (sheave + bungee yoke)", D(body, holes))]


def part_head_block():
    """Local origin at the rail top end (x = R)."""
    parts = [box(-80, -28.5, HALF, 0, 28.5, HALF + 6), box(-80, -28.5, -HALF - 6, 0, 28.5, -HALF)]
    parts += keys("+z", -80, 0)
    parts += [vwedge("-z", o, V_W0 - 0.25, -1.75, 0.01, -80, 0) for o in (-SLOT_OFF, SLOT_OFF)]
    for s in (1, -1):
        parts.append(box(-80, s * 20.5, -95, 80, s * 28.5, 53))           # cheeks
        parts.append(cyl((50, s * 8.2, 0), (50, s * 20.6, 0), 6.0))      # sheave bosses
    parts.append(box(60, -28.5, 47, 80, 28.5, 53))                         # top bridge
    parts.append(box(-10, -28.5, -95, 80, 28.5, -89))                      # bottom bridge
    body = U(parts)
    holes = [vhole(-55.0, 3.1), vhole(-20.0, 3.1),
             yhole(50, 0, 4.1, -40, 40),        # head sheave axle M8
             yhole(20, -Z_CAB - 40, 3.1, -40, 40),   # cable dead-end pin (z = -79)
             yhole(40, -72, 4.1, -40, 40)]       # bipod hinge M8
    for x in (-70.0, -40.0):
        holes.append(yhole(x, 32.0, 2.6, -40, 40))   # arrestor bracket bolts
    return [("Head block", D(body, holes))]


def part_base_block():
    """Local origin at the rail bottom end (x = 0)."""
    parts = [box(-12, -28.5, HALF, 115, 28.5, HALF + 6),       # top plate
             box(-12, -36, -HALF - 6, 110, 36, -HALF),         # bottom plate
             box(-12, -36, -100, 0, 36, 60)]                   # end plate (rail end bears here)
    parts += keys("+z", 0, 115)
    parts += [vwedge("-z", o, V_W0 - 0.25, -1.75, 0.01, 0, 110) for o in (-SLOT_OFF, SLOT_OFF)]
    for s in (1, -1):
        parts.append(box(0, s * 20.5, -HALF, 75, s * 28.5, HALF))      # cheeks
        parts.append(box(0, s * 30, -100, 110, s * 36, -HALF))         # bungee anchor fork
        parts.append(box(94, s * 9, HALF + 6, 108, s * 15, 52))        # safety-pin ears
        parts.append(box(-90, s * 30, -20, -12, s * 36, 60))           # winch gussets
    parts.append(box(0, -4, 44, 25, 4, 58))                            # snap-shackle eye
    parts.append(box(-90, -36, 60, 0, 36, 66))                         # winch plate
    body = U(parts)
    holes = [vhole(35.0, 3.1),
             yhole(70, -70, 5.1, -45, 45),      # bungee anchor bar
             yhole(40, -80, 4.1, -45, 45),      # foot bolt
             yhole(103, 44, 3.1, -20, 20),      # safety pin (aligns with carriage lug when cocked)
             yhole(15, 51, 3.1, -10, 10)]       # snap shackle pin
    for x in (-70.0, -25.0):
        for y in (-22.0, 22.0):
            holes.append(cyl((x, y, 55), (x, y, 70), 4.2))   # winch bolts (slot to suit)
    return [("Base block", D(body, holes))]


def part_saddle(front):
    """Saddle in carriage-local coordinates (placed at carriage centre)."""
    c = 155.0 if front else -155.0
    ang = math.radians(6.0)
    ax = (math.cos(ang), 0, math.sin(ang))
    z_rear_axis = DECK_Z0 + DECK_T + 16 + 57 + 3          # rear cradle bottom 16 mm above deck
    z_axis = z_rear_axis + (c + 155.0) * math.tan(ang)
    r = (53.0 + 3.0) if front else (57.0 + 3.0)
    half_w = 40.0 if front else 42.0
    top = z_axis
    zb = DECK_Z0 + DECK_T
    b = box(c - 20, -half_w, zb, c + 20, half_w, top)
    p0 = v_sub((c, 0, z_axis), v_mul(ax, 60))
    p1 = v_add((c, 0, z_axis), v_mul(ax, 60))
    b = D(b, cyl(p0, p1, r))
    holes = [cyl((c, y, zb - 1), (c, y, zb + 10), 2.6) for y in (-12.0, 12.0)]
    z_bottom = z_axis - r / math.cos(ang)
    holes.append(cyl((c, 0, z_bottom - 14), (c, 0, z_bottom + 1), 3.0))   # drive pin
    if front:
        holes.append(cyl((c, 0, zb + 3), (c, 0, zb + 18), 7.0))          # lightening core
    name = "Front saddle (T-head pin)" if front else "Rear saddle (plain pin)"
    return [(name, D(b, holes))]


def part_arrestor_bracket():
    """Local origin at (R, 0, 32), right-hand (+y) side.  Symmetric in z."""
    p = U(box(-80, 28.5, -14, -30, 36.5, 14), box(-80, 36.5, -14, -30, 78, 14))
    holes = [cyl((-81, 64, 0), (-29, 64, 0), 8.1)]
    holes += [cyl((x, 20, 0), (x, 40, 0), 2.6) for x in (-70.0, -40.0)]
    holes.append(cyl((-35, 50, -9), (-35, 50, 9), 3.0))   # foam-stack retainer screw
    return [("Arrestor bracket", D(p, holes))]


def part_arrestor_arm(L):
    return [("Arrestor arm 16x1.5 tube", D(cyl((0, 0, 0), (L, 0, 0), 8.0), cyl((-1, 0, 0), (L + 1, 0, 0), 6.5)))]


def part_arm_cap():
    p = box(-15, -12, -12, 0, 12, 12)
    p = D(p, cyl((-5, 0, 0), (1, 0, 0), 8.1))
    return [("Arm end cap", p)]


def part_brake_shoe():
    """Rides on the arm, caught by the carriage horn.  Local origin on the arm axis."""
    collar = D(box(-20, -12, -12, 20, 12, 12), cyl((-21, 0, 0), (21, 0, 0), 8.4))
    stub = cyl((0, -26, 0), (0, -10, 0), 5.0)          # reaches in towards the rail
    return [("Brake shoe", U(collar, stub))]


def part_box_tube(L, outer=25.0, wall=1.5):
    return [("Leg tube 25x25x1.5", D(box(0, -outer / 2, -outer / 2, L, outer / 2, outer / 2),
                                       box(-1, -outer / 2 + wall, -outer / 2 + wall, L + 1,
                                           outer / 2 - wall, outer / 2 - wall)))]


def part_leg_joiner():
    s = 25.0 / 2 - 1.5 - 0.1
    p = box(-40, -s, -s, 40, s, s)
    p = D(p, cyl((-20, 0, -15), (-20, 0, 15), 4.1), cyl((20, 0, -15), (20, 0, 15), 4.1),
          box(-38, -s + 2.5, -s + 2.5, 38, s - 2.5, s - 2.5))
    return [("Leg joiner (snap buttons)", p)]


# --------------------------------------------------------------------------
# Whole design
# --------------------------------------------------------------------------
def read_params(values=None):
    P = {n: v for n, v, u, c in PARAMS}
    if values:
        P.update(values)
    P["hbl_seg_count"] = int(round(P["hbl_seg_count"]))
    P["hbl_mid_joint"] = int(round(P["hbl_mid_joint"]))
    return P


def layout(P):
    """All derived positions along the rail."""
    N, Ls = P["hbl_seg_count"], P["hbl_seg_len"]
    R = N * Ls
    L_arm = 650.0
    x_bracket = R - 80.0
    x_arm0 = x_bracket + 5.0 - L_arm          # arm runs from x_arm0 to x_bracket + 5 (inside socket)
    x_c = x_arm0 + 20.0                        # brake shoe centre (resting on the end cap)
    x_U0 = P["hbl_xU0"]
    stroke = (x_c - 5.0) - 200.0 - x_U0   # horn face (+200) meets the shoe stub (r 5)
    x_L0 = R - 180.0
    bungee_anchor = 70.0
    bungee_cocked = (x_L0 - 130.0) - bungee_anchor
    return dict(R=R, L_arm=L_arm, x_bracket=x_bracket, x_arm0=x_arm0, x_c=x_c, x_U0=x_U0,
                stroke=stroke, x_L0=x_L0, bungee_anchor=bungee_anchor, bungee_cocked=bungee_cocked)


def build_design(values=None, torus=True):
    P = read_params(values)
    N, Ls = P["hbl_seg_count"], P["hbl_seg_len"]
    th = math.radians(P["hbl_rail_angle"])
    G = layout(P)
    R = G["R"]
    st = max(0.0, min(1.0, float(P["hbl_state"])))
    M_rail = m_mul(m_T(0, 0, P["hbl_base_h"]), m_Ry(-th))
    def RW(M):
        return m_mul(M_rail, M)

    comps = {}
    inst = []
    joints = []

    def comp(name, bodies, proc, mat, color):
        if PREFIX + name not in comps:
            comps[PREFIX + name] = dict(bodies=bodies, proc=proc, mat=mat, color=color)
        return PREFIX + name

    def place(cname, M, label=None, ground=False):
        nm = label or cname
        inst.append(dict(comp=cname, name=nm, M=M, ground=ground))
        return nm

    # rail segments
    c_rail = comp("RailSegment", part_rail_segment(Ls), "cut", "Al 6063-T5 4040 V-slot", "alu")
    rail_names = [place(c_rail, RW(m_T(i * Ls, 0, 0)), "RailSeg%d" % (i + 1), True) for i in range(N)]

    # joints: fish plates (top + bottom); the middle joint's bottom plate carries the bipod
    c_fp = comp("FishPlate", part_fish_plate(), "laser", "Al 5052-H32 4 mm", "alu")
    c_mid = comp("MidBipodPlate", part_mid_leg_plate(), "cnc", "Al 6061-T6", "alu")
    jmid = max(1, min(N - 1, P["hbl_mid_joint"]))
    for j in range(1, N):
        place(c_fp, RW(m_T(j * Ls, 0, 0)), "FishTop%d" % j, True)
        if j == jmid:
            place(c_mid, RW(m_T(j * Ls, 0, 0)), "MidBipodPlate", True)
        else:
            place(c_fp, RW(m_mul(m_T(j * Ls, 0, 0), m_Rx(math.pi))), "FishBot%d" % j, True)

    c_head = comp("HeadBlock", part_head_block(), "cnc", "Al 6061-T6", "alu")
    place(c_head, RW(m_T(R, 0, 0)), "HeadBlock", True)
    c_base = comp("BaseBlock", part_base_block(), "cnc", "Al 6061-T6", "alu")
    place(c_base, RW(m_id()), "BaseBlock", True)

    # base foot (world frame)
    hole_w = m_apply(M_rail, (40, 0, -80))
    foot = U(box(-140, -130, 0, 160, 130, 5),
             box(15, 37, 5, 105, 45, 80), box(15, -45, 5, 105, -37, 80))
    foot = D(foot, [cyl((x, y, -1), (x, y, 9), 6.0) for x in (-115, 135) for y in (-105, 105)],
             [cyl((x, y, -1), (x, y, 9), 40.0) for x in (-60, 80) for y in (-70, 70)],
             cyl((hole_w[0], -50, hole_w[2]), (hole_w[0], 50, hole_w[2]), 4.1))
    c_foot = comp("BaseFoot", [("Base foot plate", foot)], "laser", "Al 5052 5 mm plate + 8 mm uprights", "alu")
    place(c_foot, m_id(), "BaseFoot", True)

    # carriages
    xU = G["x_U0"] + st * G["stroke"]
    xL = G["x_L0"] - st * G["stroke"] / 2.0
    M_U = RW(m_T(xU, 0, 0))
    M_L = RW(m_T(xL, 0, 0))
    c_uc = comp("UpperCarriage", part_upper_carriage(), "cnc", "Al 6061-T6 (6 mm plate + skirts)", "alu")
    c_lc = comp("LowerCarriage", part_lower_carriage(), "cnc", "Al 6061-T6", "alu")
    nU = place(c_uc, M_U, "UpperCarriage")
    nL = place(c_lc, M_L, "LowerCarriage")
    rail_dir_w = m_dir(M_rail, (1, 0, 0))
    joints.append(dict(kind="slider", a=nU, b=rail_names[0], point=m_apply(M_U, (205, 0, 39)), axis=rail_dir_w))
    joints.append(dict(kind="slider", a=nL, b=rail_names[0], point=m_apply(M_L, (150, 0, -60)), axis=rail_dir_w))

    c_sf = comp("SaddleFront", part_saddle(True), "print", "PETG-CF body + 3 mm EVA lining", "print")
    c_sr = comp("SaddleRear", part_saddle(False), "print", "PETG-CF body + 3 mm EVA lining", "print")
    place(c_sf, M_U, "SaddleFront")
    place(c_sr, M_U, "SaddleRear")
    joints.append(dict(kind="rigid", a="SaddleFront", b=nU))
    joints.append(dict(kind="rigid", a="SaddleRear", b=nU))

    # wheels: rotor (tyre + outer rings + shields), ball set, inner rings
    rot, bal, inn = wheel_rotor_set(torus)
    c_wr = comp("VWheelRotor", rot, "bought", "Delrin V-wheel + 625-2Z outer rings", "wheel")
    c_wb = comp("VWheelBallSet", bal, "bought", "625 balls + cages", "steel")
    c_wi = comp("VWheelInnerRings", inn, "bought", "625 inner rings", "steel")
    wheel_pos = [(M_U, nU, x, y, 10.0, "U") for x in (-100.0, 100.0) for y in (30.0, -30.0)] + \
                [(M_L, nL, x, y, -10.0, "L") for x in (-70.0, 70.0) for y in (30.0, -30.0)]
    for k, (Mc, host, x, y, z, tag) in enumerate(wheel_pos):
        Mw = m_mul(Mc, m_T(x, y, z))
        lbl = "%sWheel%d" % (tag, k % 4 + 1)
        axp, axd = m_apply(Mw, (0, 0, 0)), m_dir(Mw, (0, 0, 1))
        for cn, part in ((c_wr, "Rotor"), (c_wb, "Balls"), (c_wi, "Inner")):
            nm = place(cn, Mw, lbl + part)
            joints.append(dict(kind="rigid" if part == "Inner" else "revolute", a=nm, b=host, point=axp, axis=axd))

    # sheaves
    for tag, pr, Mhost, host, loc in (("Head", 39.0, RW(m_T(R, 0, 0)), "HeadBlock", (50, 0, 0)),
                                      ("Moving", 20.0, M_L, nL, (125, 0, -59))):
        r_, b_, i_ = sheave_set(pr, torus, "%s sheave (pitch %d)" % (tag, 2 * pr))
        cr = comp("%sSheaveRotor" % tag, r_, "print", "PAHT-CF (or 6061)", "print")
        cb = comp("%sSheaveBallSet" % tag, b_, "bought", "608 balls + cages", "steel")
        ci = comp("%sSheaveInnerRings" % tag, i_, "bought", "608 inner rings", "steel")
        Ms = m_mul(Mhost, m_mul(m_T(*loc), m_Rx(-math.pi / 2)))
        axp, axd = m_apply(Ms, (0, 0, 0)), m_dir(Ms, (0, 0, 1))
        for cn, part in ((cr, "Rotor"), (cb, "Balls"), (ci, "Inner")):
            nm = place(cn, Ms, "%sSheave%s" % (tag, part))
            joints.append(dict(kind="rigid" if part == "Inner" else "revolute", a=nm, b=host, point=axp, axis=axd))

    # arrestor
    c_ab = comp("ArrestorBracket", part_arrestor_bracket(), "cnc", "Al 6061-T6", "alu")
    c_aa = comp("ArrestorArm", part_arrestor_arm(G["L_arm"]), "cut", "Al tube 16x1.5", "alu")
    c_ac = comp("ArmEndCap", part_arm_cap(), "print", "PETG-CF", "print")
    c_bs = comp("BrakeShoe", part_brake_shoe(), "print", "PAHT-CF", "print")
    for s, lbl in ((1, "R"), (-1, "L")):
        Mside = m_id() if s > 0 else m_Rx(math.pi)
        place(c_ab, RW(m_mul(m_T(R, 0, 32.0), Mside)), "ArrestorBracket" + lbl, True)
        place(c_aa, RW(m_T(G["x_arm0"], s * 64.0, 32.0)), "ArrestorArm" + lbl, True)
        place(c_ac, RW(m_T(G["x_arm0"], s * 64.0, 32.0)), "ArmEndCap" + lbl, True)
        Mshoe = RW(m_mul(m_T(G["x_c"], s * 64.0, 32.0), m_id() if s > 0 else m_Rz(math.pi)))
        place(c_bs, Mshoe, "BrakeShoe" + lbl)
        joints.append(dict(kind="slider", a="BrakeShoe" + lbl, b="ArrestorArm" + lbl,
                           point=m_apply(Mshoe, (20, 0, 0)), axis=rail_dir_w))

    # legs: (hinge in rail frame, ground half-spread)
    legs = [("Head", RW(m_T(R + 40, 0, -72)), 33.0, P["hbl_head_leg_spread"]),
            ("Mid", RW(m_T(jmid * Ls, 0, -62)), 46.0, P["hbl_mid_leg_spread"])]
    c_lj = comp("LegJoiner", part_leg_joiner(), "print", "PAHT-CF", "print")
    ex_w, ez_w = m_dir(M_rail, (1, 0, 0)), m_dir(M_rail, (0, 0, 1))
    for tag, Mh, y_ear, spread in legs:
        for s, lbl in ((1, "R"), (-1, "L")):
            H = m_apply(Mh, (0, s * y_ear, 0))
            F = (H[0], s * spread, 0.0)
            u = v_norm(v_sub(F, H))
            # leg head: ear (in the rail XZ plane) + angled socket
            ear = obox(H, ex_w, (0, 1, 0), (26, 8, 26))
            sock_c = v_add(H, v_mul(u, 50))
            sock = obox(sock_c, u, (1, 0, 0), (40, 33, 33))
            web = obox(v_add(H, v_mul(u, 18)), u, (1, 0, 0), (36, 20, 8))
            head = U(ear, web, sock)
            head = D(head, cyl(v_add(H, (0, -10, 0)), v_add(H, (0, 10, 0)), 4.1),
                     obox(v_add(H, v_mul(u, 56)), u, (1, 0, 0), (30.2, 25.4, 25.4)))
            cname = comp("LegHead%s%s" % (tag, lbl), [("Leg head %s %s" % (tag, lbl), head)],
                         "print", "PAHT-CF", "print")
            place(cname, m_id(), "LegHead%s%s" % (tag, lbl), True)
            # foot
            t_up = 10.0
            k = (t_up - H[2]) / u[2]
            Fa = v_add(H, v_mul(u, k))                       # axis meets the foot top
            fsock = obox(v_sub(Fa, v_mul(u, 20)), u, (1, 0, 0), (40, 33, 33))
            fbase = box(Fa[0] - 40, Fa[1] - 40, 0, Fa[0] + 40, Fa[1] + 40, t_up)
            footp = D(U(fbase, fsock), obox(v_sub(Fa, v_mul(u, 24)), u, (1, 0, 0), (34, 25.4, 25.4)),
                      cyl((Fa[0] + 28, Fa[1], -1), (Fa[0] + 28, Fa[1], t_up + 1), 5.0),
                      cyl((Fa[0] - 28, Fa[1], -1), (Fa[0] - 28, Fa[1], t_up + 1), 5.0))
            cname = comp("LegFoot%s%s" % (tag, lbl), [("Leg foot %s %s" % (tag, lbl), footp)],
                         "print", "PETG-CF", "print")
            place(cname, m_id(), "LegFoot%s%s" % (tag, lbl), True)
            # tube pieces + joiners
            A = v_add(H, v_mul(u, 41.5))
            B = v_sub(Fa, v_mul(u, 8.0))
            Ltot = v_len(v_sub(B, A))
            npc = max(1, int(math.ceil(Ltot / P["hbl_leg_piece_max"])))
            Lp = Ltot / npc
            # orientation: local X along u, local Y horizontal (world X)
            ex = u
            ey = v_norm(v_cross((0, 0, 1), u)) if abs(u[2]) < 0.999 else (1, 0, 0)
            ey = (1, 0, 0)
            ez = v_cross(ex, ey)
            ey = v_cross(ez, ex)
            for i in range(npc):
                o = v_add(A, v_mul(u, i * Lp))
                Mt = [[ex[0], ey[0], ez[0], o[0]], [ex[1], ey[1], ez[1], o[1]],
                      [ex[2], ey[2], ez[2], o[2]], [0, 0, 0, 1.0]]
                cname = comp("LegTube%s%s%d" % (tag, lbl, i + 1), part_box_tube(Lp - 0.5),
                             "cut", "Al square tube 25x25x1.5", "alu")
                place(cname, Mt, "LegTube%s%s%d" % (tag, lbl, i + 1), True)
                if i > 0:
                    Mj = [row[:] for row in Mt]
                    place(c_lj, Mj, "LegJoiner%s%s%d" % (tag, lbl, i), True)

    info = dict(G, jmid=jmid, xU=xU, xL=xL, theta=P["hbl_rail_angle"], N=N, Ls=Ls)
    return dict(P=P, comps=comps, inst=inst, joints=joints, info=info, M_rail=M_rail)


# ==========================================================================
# Fusion side
# ==========================================================================
COLORS = {
    "alu": ("Aluminum - Satin", (0.75, 0.77, 0.80)),
    "print": ("Plastic - Matte (Black)", (0.12, 0.12, 0.12)),
    "wheel": ("Plastic - Matte (Black)", (0.10, 0.10, 0.10)),
    "steel": ("Steel - Satin", (0.6, 0.6, 0.62)),
}

_LOG = []


def log(msg):
    _LOG.append(str(msg))


def _flush(path):
    try:
        with open(path, "w") as f:
            f.write("\n".join(_LOG))
    except Exception:
        pass


def run(context):
    import adsk.core
    import adsk.fusion
    app = adsk.core.Application.get()
    ui = app.userInterface
    here = os.path.dirname(os.path.abspath(__file__))
    log_path = os.path.join(here, "build_log.txt")
    del _LOG[:]
    log("HermesBungeeLauncher %s" % VERSION)
    try:
        design = adsk.fusion.Design.cast(app.activeProduct)
        has_prev = False
        if design:
            try:
                has_prev = design.userParameters.itemByName("hbl_seg_count") is not None
            except Exception:
                has_prev = False
        if not has_prev:
            doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
            design = adsk.fusion.Design.cast(app.activeProduct)
            design.designType = adsk.fusion.DesignTypes.ParametricDesignType
            log("New document created")
        root = design.rootComponent

        # parameters
        values = {}
        ups = design.userParameters
        for name, val, units, comment in PARAMS:
            p = ups.itemByName(name)
            if p is None:
                expr = ("%g %s" % (val, units)).strip() if units else "%g" % val
                ups.add(name, adsk.core.ValueInput.createByString(expr), units, comment)
                values[name] = val
            else:
                if units == "mm":
                    values[name] = p.value * 10.0
                elif units == "deg":
                    values[name] = math.degrees(p.value)
                else:
                    values[name] = p.value
        log("Parameters: %s" % values)

        # delete previous build
        old = [root.occurrences.item(i) for i in range(root.occurrences.count)]
        n_del = 0
        for occ in reversed(old):
            if occ.component.name.startswith(PREFIX):
                occ.deleteMe()
                n_del += 1
        log("Deleted %d old occurrences" % n_del)

        tbm = adsk.fusion.TemporaryBRepManager.get()
        torus_ok = hasattr(tbm, "createTorus")
        log("TemporaryBRepManager.createTorus available: %s" % torus_ok)
        data = build_design(values, torus=torus_ok)
        info = data["info"]
        log("Rail %.0f mm, stroke %.0f mm, state %.2f" % (info["R"], info["stroke"], data["P"]["hbl_state"]))

        def P3(p):
            return adsk.core.Point3D.create(p[0] / 10.0, p[1] / 10.0, p[2] / 10.0)

        def V3(v):
            return adsk.core.Vector3D.create(v[0], v[1], v[2])

        BT = adsk.fusion.BooleanTypes

        def make(node):
            t = node[0]
            if t == "box":
                (x0, y0, z0), (x1, y1, z1) = node[1], node[2]
                obb = adsk.core.OrientedBoundingBox3D.create(
                    P3(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), V3((1, 0, 0)), V3((0, 1, 0)),
                    (x1 - x0) / 10.0, (y1 - y0) / 10.0, (z1 - z0) / 10.0)
                return tbm.createBox(obb)
            if t == "obox":
                c, xd, yd, s = node[1], node[2], node[3], node[4]
                obb = adsk.core.OrientedBoundingBox3D.create(P3(c), V3(xd), V3(yd),
                                                             s[0] / 10.0, s[1] / 10.0, s[2] / 10.0)
                return tbm.createBox(obb)
            if t == "cone":
                return tbm.createCylinderOrCone(P3(node[1]), node[2] / 10.0, P3(node[3]), node[4] / 10.0)
            if t == "sph":
                return tbm.createSphere(P3(node[1]), node[2] / 10.0)
            if t == "tor":
                return tbm.createTorus(P3(node[1]), V3(node[2]), node[3] / 10.0, node[4] / 10.0)
            if t == "union":
                b = make(node[1][0])
                for n in node[1][1:]:
                    tbm.booleanOperation(b, make(n), BT.UnionBooleanType)
                return b
            if t == "diff":
                b = make(node[1])
                for n in node[2]:
                    tbm.booleanOperation(b, make(n), BT.DifferenceBooleanType)
                return b
            if t == "inter":
                b = make(node[1])
                tbm.booleanOperation(b, make(node[2]), BT.IntersectionBooleanType)
                return b
            raise ValueError("unknown node " + str(t))

        # appearances
        appear_cache = {}
        libs = []
        for nm in ("Fusion Appearance Library", "Fusion 360 Appearance Library"):
            try:
                lib = app.materialLibraries.itemByName(nm)
                if lib:
                    libs.append(lib)
            except Exception:
                pass

        def appearance(key):
            if key in appear_cache:
                return appear_cache[key]
            name = COLORS.get(key, COLORS["alu"])[0]
            a = None
            try:
                a = design.appearances.itemByName(name)
                if a is None:
                    for lib in libs:
                        la = lib.appearances.itemByName(name)
                        if la:
                            a = design.appearances.addByCopy(la, name)
                            break
            except Exception:
                a = None
            appear_cache[key] = a
            return a

        def matrix(M):
            m = adsk.core.Matrix3D.create()
            for r in range(3):
                for c in range(3):
                    m.setCell(r, c, M[r][c])
                m.setCell(r, 3, M[r][3] / 10.0)
            return m

        # build components on first placement
        comp_obj = {}
        occ_by_name = {}
        n_bodies = 0
        for k, it in enumerate(data["inst"]):
            cname = it["comp"]
            M = matrix(it["M"])
            if cname not in comp_obj:
                occ = root.occurrences.addNewComponent(M)
                comp_ = occ.component
                comp_.name = cname
                cd = data["comps"][cname]
                bf = comp_.features.baseFeatures.add()
                bf.startEdit()
                names = []
                for bname, node in cd["bodies"]:
                    try:
                        tb = make(node)
                        comp_.bRepBodies.add(tb, bf)
                        names.append(bname)
                    except Exception:
                        log("FAILED body %s / %s\n%s" % (cname, bname, traceback.format_exc()))
                bf.finishEdit()
                app_ = appearance(cd["color"])
                for i in range(comp_.bRepBodies.count):
                    b = comp_.bRepBodies.item(i)
                    if i < len(names):
                        b.name = names[i]
                    if app_:
                        try:
                            b.appearance = app_
                        except Exception:
                            pass
                n_bodies += comp_.bRepBodies.count
                comp_obj[cname] = comp_
                log("Built %-28s %3d bodies (%s, %s)" % (cname, comp_.bRepBodies.count, cd["proc"], cd["mat"]))
                adsk.doEvents()
            else:
                occ = root.occurrences.addExistingComponent(comp_obj[cname], M)
            occ_by_name[it["name"]] = occ
            if it["ground"]:
                try:
                    occ.isGrounded = True
                except Exception:
                    pass
        log("Occurrences: %d, unique components: %d, bodies in components: %d"
            % (len(occ_by_name), len(comp_obj), n_bodies))

        # joints
        def circle_on_axis(occ, p, d):
            pc = (p[0] / 10.0, p[1] / 10.0, p[2] / 10.0)
            best = None
            for bi in range(occ.bRepBodies.count):
                body = occ.bRepBodies.item(bi)
                for ei in range(body.edges.count):
                    e = body.edges.item(ei)
                    g = e.geometry
                    if g.curveType != adsk.core.Curve3DTypes.Circle3DCurveType:
                        continue
                    c, nrm = g.center, g.normal
                    if abs(abs(nrm.x * d[0] + nrm.y * d[1] + nrm.z * d[2]) - 1.0) > 1e-4:
                        continue
                    w = (c.x - pc[0], c.y - pc[1], c.z - pc[2])
                    along = w[0] * d[0] + w[1] * d[1] + w[2] * d[2]
                    perp = math.sqrt(max(0.0, w[0] ** 2 + w[1] ** 2 + w[2] ** 2 - along ** 2))
                    if perp < 1e-3:
                        if best is None or abs(along) < best[0]:
                            best = (abs(along), e)
            return best[1] if best else None

        def planar_face_along(occ, d=None):
            best = None
            for bi in range(occ.bRepBodies.count):
                body = occ.bRepBodies.item(bi)
                for fi in range(body.faces.count):
                    f = body.faces.item(fi)
                    g = f.geometry
                    if g.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
                        continue
                    n = g.normal
                    if d is None or abs(abs(n.x * d[0] + n.y * d[1] + n.z * d[2]) - 1.0) < 1e-4:
                        if best is None or f.area > best[0]:
                            best = (f.area, f)
            return best[1] if best else None

        JD = adsk.fusion.JointDirections
        KP = adsk.fusion.JointKeyPointTypes
        n_ok, n_fail = 0, 0
        for j in data["joints"]:
            try:
                oa, ob = occ_by_name[j["a"]], occ_by_name[j["b"]]
                if j["kind"] == "slider":
                    f = planar_face_along(oa, j["axis"])
                    geo = adsk.fusion.JointGeometry.createByPlanarFace(f, None, KP.CenterKeyPoint)
                elif j["kind"] == "rigid" and "point" not in j:
                    f = planar_face_along(oa)
                    geo = adsk.fusion.JointGeometry.createByPlanarFace(f, None, KP.CenterKeyPoint)
                else:
                    e = circle_on_axis(oa, j["point"], j["axis"])
                    if e is None:
                        raise RuntimeError("no coaxial circle found")
                    geo = adsk.fusion.JointGeometry.createByCurve(e, KP.CenterKeyPoint)
                inp = root.asBuiltJoints.createInput(oa, ob, geo)
                if j["kind"] == "revolute":
                    inp.setAsRevoluteJointMotion(JD.ZAxisJointDirection)
                elif j["kind"] == "slider":
                    inp.setAsSliderJointMotion(JD.ZAxisJointDirection)
                else:
                    inp.setAsRigidJointMotion()
                jt = root.asBuiltJoints.add(inp)
                jt.name = "%s %s-%s" % (j["kind"], j["a"], j["b"])
                n_ok += 1
            except Exception:
                n_fail += 1
                log("Joint failed %s %s-%s: %s" % (j["kind"], j["a"], j["b"],
                                                    traceback.format_exc().splitlines()[-1]))
        log("Joints: %d created, %d failed" % (n_ok, n_fail))

        try:
            app.activeViewport.fit()
        except Exception:
            pass
        log("DONE")
        _flush(log_path)
        ui.messageBox("Hermes bungee launcher %s built.\n%d parts, %d joints (%d failed).\n"
                      "Stroke %.0f mm on a %.1f m rail.\nLog: %s"
                      % (VERSION, len(occ_by_name), n_ok, n_fail, info["stroke"], info["R"] / 1000.0, log_path))
    except Exception:
        log("ERROR\n" + traceback.format_exc())
        _flush(log_path)
        if ui:
            ui.messageBox("Build failed - see build_log.txt\n\n" + traceback.format_exc())


def stop(context):
    pass
