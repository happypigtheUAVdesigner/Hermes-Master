"""geomTW.py - pure geometry for Hermes Spearhead 5.4 + the TW1 low-speed test wing (no CAD imports).

Shared by buildTW_ocp.py (cloud build, checks, STEP/STL export) and the Fusion script Hermes_Spearhead5_4_TW1.py,
so both build the same shapes from the same operation list.

Axes (same as Spearhead 5.0-5.3): X aft from the nose tip, Y starboard, Z up, mm.

Spearhead 5.4 = 5.3 with removable outer wing panels.  The F2/F3 joint at y = +-120..136 is already a plug-in
sleeve with 3 x M3 countersunk screws into heat-set inserts and 2 x 4 mm dowels.  Two rods crossed the joint and
made it permanent; in 5.4 each rod belongs to the outer panel and slides into the inner wing:
  - front rod (was 5 mm) at x 470, z 0: now 6 mm CF rod; bores reamed to 6.2 in the nacelle rail, F2 ribs, F3 ribs
  - rear spar 6 mm at x 576, z 0: glued in the outer panel only, slides in the existing 6.2 bore in F2
Nothing else on the aircraft changes.

TW1 test panel (one per side) plugs into the same joint instead of F3:
  - plug copied from F3 (y 120-136): the same sleeve fit, dowel holes and M3 insert holes, plus rod bosses
  - outer panel y 136 -> TIP_Y: root section = the 5.3 outer surface at the joint face, tip = NACA 231xx reflex
  - hollow skin with ribs, both rods continuous, ES08MD II bay with servo-carrying cover (5.3 style),
    full-span elevon (bevel hinge), larger fin.
ops(T) returns the operation list; each op is a dict
  {"name", "kind", "geo", "act": "new"|"cut"|"join"|"intersect", "target", "group", ["clip"]}
kinds: box, cyl (p0, p1, r), cyly, loftspline (open spline + TE line, sections on y planes),
       loftpoly (closed polylines on y or z planes, ruled), prismy (xz polygon extruded along y), frombody.
"clip": the tool is first intersected with a copy of that body (used to keep bosses inside the outer skin).
"""
import math

P = dict(
    # ------------------------------------------------ joint (existing 5.3 geometry, measured from the STEP)
    Y_JOINT=120.0, Y_FACE=136.0,          # F3 plug starts at y 120, F2 sleeve ends (outer shoulder) at y 136
    ROD_F_X=470.0, ROD_F_Z=0.0, ROD_F_D=6.0,   # front rod (was 5 mm)
    ROD_R_X=576.0, ROD_R_Z=0.0, ROD_R_D=6.0,   # rear spar
    ROD_CLR=0.2,                          # bore = rod + 0.2 (slip fit where it slides, epoxy where it is glued)
    ROD_F_Y0=55.7,                        # front rod stops against the inner wall of the nacelle side rail
    # ------------------------------------------------ TW1 planform (right wing; left is the mirror)
    TIP_Y=500.0,                          # semi-span 500 -> span 1000 mm
    TIP_X_LE=410.0, TIP_X_TE=560.0,       # tip chord 150, TE swept forward to keep the NP near the CG range
    TIP_T=0.11,                           # tip thickness/chord
    TIP_CAMB_P=3,                         # NACA 231xx reflex camber line (p = 0.15, design CL 0.3, Cm ~ 0)
    TIP_TWIST=0.0,                        # deg, + = nose up, about the tip quarter chord
    # ------------------------------------------------ structure
    SKIN=1.0,                             # printed skin (ASA Aero, 2 lines)
    RIBS=(200.0, 260.0, 318.0, 380.0, 440.0),   # rib centre planes; 318 is the print split (rib 2 x RIB_T)
    RIB_T=1.2, Y_SPLIT=318.0,
    BOSS_F_R=5.0, BOSS_R_R=4.7,           # rod bosses (radius)
    ROD_R_Y1=205.0,                       # rear spar end in TW1 (must stay ahead of the hinge line)
    # ------------------------------------------------ elevon (bevel hinge, CA hinges)
    ELEV_CF=0.25,                         # elevon chord / local chord
    ELEV_Y0=140.0, ELEV_Y1=485.0, ELEV_GAP=0.5, BEVEL_DEG=45.0, CAV_AFT=3.5,
    STIFF_D=3.0, STIFF_OFS=6.0,           # 3 mm CF rod in the elevon, 6 mm aft of the hinge
    # ------------------------------------------------ servo bay (EMAX ES08MD II lying flat, 5.3 layout)
    Y_ARM=230.0, X_OUT=535.0,
    SV_L=23.0, SV_T=11.5, SV_H=24.0, SV_EAR_SPAN=32.3, SV_EAR_T=2.0, SV_EAR_FROM_TOP=7.5,
    SV_HOLE_PITCH=27.6, SV_OUT_FROM_AFT=5.75, SV_ARM_FROM_TOP=4.0,
    COVER_T=1.6, FP_CLR=0.15, POST_DEPTH=6.0, POST_PILOT_D=1.6,
    BOSS_CV_R=3.0, INSERT_D=3.2, INSERT_L=4.5, COVER_SCREW_D=2.2, COVER_CSK_D=4.2,
    ARM_R=10.0, HORN_R=14.8, LINK_OFS=4.3, HORN_T=2.6,
    ARM_SLOT_IN=2.5, ARM_SLOT_OUT=8.0, ARM_SLOT_FWD=12.0,
    # ------------------------------------------------ fin (on the panel, 5.3 fin position)
    FIN_Y=160.0, FIN_Z0=2.5, FIN_H=150.0, FIN_CR=125.0, FIN_CT=70.0, FIN_X0=465.0, FIN_SWEEP=35.0, FIN_TC=0.07,
    FIN_TAB_X=(476.0, 566.0), FIN_SLOT_CLR=0.15,
)

ROOT = {}          # filled from tables: {"xs": [...], "top": [...], "bot": [...]} at y = Y_FACE (right wing)
NPTS = 71          # points per surface (cosine spacing)


# ------------------------------------------------------------------ airfoils
def naca_t(xc, t):
    return 5 * t * (0.2969 * math.sqrt(max(xc, 0)) - 0.1260 * xc - 0.3516 * xc ** 2 + 0.2843 * xc ** 3 - 0.1036 * xc ** 4)


def camber_231(xc, p=3):
    """NACA 5-digit reflexed camber line (L=2, Q=1)."""
    r, k1, k21 = {2: (0.1300, 51.99, 0.000764), 3: (0.2170, 15.793, 0.00677),
                  4: (0.3180, 6.520, 0.0303), 5: (0.4410, 3.191, 0.1355)}[p]
    if xc < r:
        return k1 / 6 * ((xc - r) ** 3 - k21 * (1 - r) ** 3 * xc - r ** 3 * xc + r ** 3)
    return k1 / 6 * (k21 * (xc - r) ** 3 - k21 * (1 - r) ** 3 * xc - r ** 3 * xc + r ** 3)


def cos_stations(n=NPTS):
    return [(1 - math.cos(math.pi * i / (n - 1))) / 2 for i in range(n)]


def tip_section(p=P):
    """returns (xs, top, bot) lists at the tip, same x/c stations as the root."""
    c = p["TIP_X_TE"] - p["TIP_X_LE"]; xs = []; top = []; bot = []
    tw = math.radians(p["TIP_TWIST"]); xq = p["TIP_X_LE"] + 0.25 * c
    for u in cos_stations():
        zc = camber_231(u, int(p["TIP_CAMB_P"])) * c; zt = naca_t(u, p["TIP_T"]) * c
        if u > 0.999: zt = max(zt, 0.04)
        x = p["TIP_X_LE"] + u * c
        # twist about the quarter chord (small angles)
        dz = -(x - xq) * math.tan(tw)
        xs.append(x); top.append(zc + zt + dz); bot.append(zc - zt + dz)
    return xs, top, bot


def root_section():
    return ROOT["xs"], ROOT["top"], ROOT["bot"]


def frac(y, p=P):
    """0 at the joint face, 1 at the tip (|y|)."""
    return (abs(y) - p["Y_FACE"]) / (p["TIP_Y"] - p["Y_FACE"])


def section(y, p=P):
    """blended (ruled) section at |y|: lists xs, top, bot."""
    s = min(max(frac(y, p), 0.0), 1.0)
    xr, tr, br = root_section(); xt, tt, bt = tip_section(p)
    return ([a + (b - a) * s for a, b in zip(xr, xt)], [a + (b - a) * s for a, b in zip(tr, tt)],
            [a + (b - a) * s for a, b in zip(br, bt)])


def interp(xs, vs, x):
    if x <= xs[0]: return vs[0]
    if x >= xs[-1]: return vs[-1]
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            f = (x - xs[i]) / (xs[i + 1] - xs[i]); return vs[i] + (vs[i + 1] - vs[i]) * f
    return vs[-1]


def surf(y, x, which, p=P):
    xs, t, b = section(y, p)
    return interp(xs, t if which == "top" else b, x)


def le_te(y, p=P):
    xs, _, _ = section(y, p); return xs[0], xs[-1]


def hinge(y, p=P):
    """hinge apex (x, z) at |y|: ELEV_CF of the local chord, at mid thickness."""
    le, te = le_te(y, p); x = te - p["ELEV_CF"] * (te - le)
    return x, 0.5 * (surf(y, x, "top", p) + surf(y, x, "bot", p))


def spline_pts(y, s, p=P):
    """outer section points TE(top) -> LE -> TE(bottom) at |y|, mirrored by s."""
    xs, t, b = section(y, p); yy = s * abs(y)
    up = [(x, yy, z) for x, z in zip(xs, t)][::-1]
    lo = [(x, yy, z) for x, z in zip(xs, b)][1:]
    return up + lo


def inner_poly(y, s, x_aft, p=P, n=34):
    """inner skin offset polygon at |y| (skin measured vertically/normally, approx), cut flat at x_aft.
    Same point structure at every station so ruled lofts stay clean."""
    xs, t, b = section(y, p); k = p["SKIN"]
    le = xs[0]
    # normal offset approximation: vertical offset scaled by the local slope
    def zt(x):
        d = 0.6
        sl = (interp(xs, t, x + d) - interp(xs, t, x - d)) / (2 * d)
        return interp(xs, t, x) - k * math.sqrt(1 + sl * sl)
    def zb(x):
        d = 0.6
        sl = (interp(xs, b, x + d) - interp(xs, b, x - d)) / (2 * d)
        return interp(xs, b, x) + k * math.sqrt(1 + sl * sl)
    # find the forward point where the offsets meet
    x0 = le + 4.0 * k + 1.0
    while zt(x0) - zb(x0) < 2.5 and x0 < x_aft - 5:
        x0 += 0.25
    yy = s * abs(y)
    pts_t = []; pts_b = []
    for i in range(n + 1):
        u = (1 - math.cos(math.pi * i / n * 0.5))  # denser at the nose
        x = x0 + (x_aft - x0) * u
        pts_t.append((x, yy, zt(x))); pts_b.append((x, yy, zb(x)))
    return pts_t + pts_b[::-1]


def cavity_bays(p=P):
    y0 = p["Y_FACE"] + p["RIB_T"]; y1 = p["TIP_Y"] - p["RIB_T"]
    edges = [y0]
    for r in p["RIBS"]:
        h = p["RIB_T"] if r != p["Y_SPLIT"] else p["RIB_T"]  # split rib = 2 x RIB_T total
        edges += [r - h, r + h] if r == p["Y_SPLIT"] else [r - h / 2, r + h / 2]
    edges.append(y1)
    return [(edges[i], edges[i + 1]) for i in range(0, len(edges), 2)]


def servo_layout(p=P):
    """servo, ears, posts, bay opening and cover top for the right wing."""
    ya = p["Y_ARM"]; xo = p["X_OUT"]
    y_face = ya - p["SV_ARM_FROM_TOP"]; y_body0 = y_face - p["SV_H"]
    x_aft = xo + p["SV_OUT_FROM_AFT"]; x_fwd = x_aft - p["SV_L"]; xc = 0.5 * (x_aft + x_fwd)
    bx = 0.5 * p["SV_EAR_SPAN"] + 1.0 + p["BOSS_CV_R"]
    fp = (xc - bx - p["BOSS_CV_R"] - 0.5, xc + bx + p["BOSS_CV_R"] + 0.5, y_body0 - 3.0, ya + p["ARM_SLOT_OUT"] + 1.0)
    # cover top: flat, COVER_T above the highest point of the lower surface in the opening
    zb = max(surf(y, x, "bot", p) for x in (fp[0], 0.5 * (fp[0] + fp[1]), fp[1]) for y in (fp[2], fp[3]))
    z_cov = zb + p["COVER_T"]
    zs0 = z_cov; zs1 = z_cov + p["SV_T"]; z_out = 0.5 * (zs0 + zs1)
    y_ear1 = y_face - p["SV_EAR_FROM_TOP"]; y_ear0 = y_ear1 - p["SV_EAR_T"]
    top_room = min(surf(y, x, "top", p) for x in (x_fwd, xc, x_aft) for y in (y_body0, y_face)) - p["SKIN"] - zs1
    return dict(ya=ya, xo=xo, y_face=y_face, y_body0=y_body0, x_fwd=x_fwd, x_aft=x_aft, xc=xc, fp=fp, z_cov=z_cov,
                zs=(zs0, zs1), z_out=z_out, y_ear=(y_ear0, y_ear1), boss_x=(xc - bx, xc + bx),
                boss_y=0.5 * (fp[2] + fp[3]), top_room=top_room)


def linkage(p=P):
    L = servo_layout(p); ya = p["Y_ARM"]
    xh, zh = hinge(ya, p)
    horn = (xh, zh - p["HORN_R"])
    # arm perpendicular to the rod at neutral (iterate)
    phi = 0.0
    for _ in range(30):
        arm = (L["xo"] + p["ARM_R"] * math.sin(phi), L["z_out"] - p["ARM_R"] * math.cos(phi))
        dx, dz = horn[0] - arm[0], horn[1] - arm[1]
        rod_ang = math.atan2(dz, dx)
        phi = rod_ang  # arm direction (sin phi, -cos phi) is perpendicular to (cos a, sin a) when phi = a
    arm = (L["xo"] + p["ARM_R"] * math.sin(phi), L["z_out"] - p["ARM_R"] * math.cos(phi))
    rod_len = math.hypot(horn[0] - arm[0], horn[1] - arm[1])
    return dict(xh=xh, zh=zh, horn=horn, arm=arm, phi=math.degrees(phi), rod_len=rod_len, ratio=p["HORN_R"] / p["ARM_R"])


def fin_section(z, s, p=P, extra_t=0.0):
    """fin aerofoil (NACA 00xx) at height z (from the fin root plane), closed polyline in the plane z."""
    h = (z - p["FIN_Z0"]) / p["FIN_H"]; h = min(max(h, 0.0), 1.0)
    c = p["FIN_CR"] + (p["FIN_CT"] - p["FIN_CR"]) * h
    x0 = p["FIN_X0"] + h * p["FIN_H"] * math.tan(math.radians(p["FIN_SWEEP"]))
    yf = s * p["FIN_Y"]; pts_u = []; pts_l = []
    n = 30
    for i in range(n + 1):
        u = (1 - math.cos(math.pi * i / n)) / 2
        t = naca_t(u, p["FIN_TC"]) * c + extra_t / 2
        if i == n: t = max(t, 0.3 + extra_t / 2)
        pts_u.append((x0 + u * c, yf + t, z)); pts_l.append((x0 + u * c, yf - t, z))
    return pts_u + pts_l[::-1][1:-1]


# ------------------------------------------------------------------ operation list
def ops(T=None, p=P, sides=(+1, -1)):
    if T is not None:
        ROOT.update(T["ROOT"])
    O = []
    def op(name, kind, geo, act="new", target=None, group="", clip=None):
        d = dict(name=name, kind=kind, geo=geo, act=act, target=target, group=group)
        if clip: d["clip"] = clip
        O.append(d)
    rcl = p["ROD_CLR"]; rf = (p["ROD_F_D"] + rcl) / 2; rr = (p["ROD_R_D"] + rcl) / 2
    YJ, YF, YT = p["Y_JOINT"], p["Y_FACE"], p["TIP_Y"]
    for s in sides:
        S = "R" if s > 0 else "L"
        def yr(a, b):
            return sorted((s * a, s * b))
        def Y(v):
            return s * v
        # ============ Spearhead 5.4: removable outer panels (ream the front rod bores to 6.2)
        g = "5.4 - Removable outer panels"
        op(f"Bore_FrontRod_Nacelle_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(p["ROD_F_Y0"], 64.2), r=rf), "cut", "D_Nacelle_5.1", g)
        op(f"Bore_FrontRod_F2_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(63.8, YJ + 0.5), r=rf), "cut", f"F2_Wing_{S}_5.3", g)
        op(f"Bore_FrontRod_F3_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(YJ - 0.2, 163.0), r=rf), "cut", f"F3_Wing_{S}_5.3", g)
        # ============ TW1 panel
        g = f"TW1 - Test panel {S}"
        W = f"TW1_Panel_{S}"
        sec_root = spline_pts(YF, s); sec_tip = spline_pts(YT, s)
        op(f"TW1_Outer_{S}", "loftpoly", dict(axis="y", secs=[sec_root, sec_tip]), "new", None, g)
        op(W, "loftpoly", dict(axis="y", secs=[sec_root, sec_tip]), "new", None, g)
        # hollow: one ruled loft per bay, cut flat CAV_AFT ahead of the hinge line
        for i, (a, b) in enumerate(cavity_bays(p)):
            pa = inner_poly(a, s, hinge(a, p)[0] - p["CAV_AFT"], p); pb = inner_poly(b, s, hinge(b, p)[0] - p["CAV_AFT"], p)
            op(f"TW1_Bay{i + 1}_{S}", "loftpoly", dict(axis="y", secs=[pa, pb]), "cut", W, g)
        # plug: copy of the 5.3 F3 plug (sleeve fit, dowel and M3 insert holes) + rod bosses
        op(f"TW1_Plug_{S}", "frombody", dict(src=f"F3_Wing_{S}_5.3", b=(380, 660, *yr(YJ - 0.5, YF), -30, 30)), "new", None, g)
        op(f"TW1_PlugBossF_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(YJ, YF), r=p["BOSS_F_R"]), "join", f"TW1_Plug_{S}", g)
        op(f"TW1_PlugBossR_{S}", "cyly", dict(c=(p["ROD_R_X"], p["ROD_R_Z"]), y=yr(YJ, YF), r=p["BOSS_R_R"] - 0.4), "join", f"TW1_Plug_{S}", g)
        op(f"TW1_JoinPlug_{S}", "frombody", dict(src=f"TW1_Plug_{S}", b=(380, 660, *yr(YJ - 1, YF + 0.01), -30, 30)), "join", W, g)
        # rod bosses inside the skin (clipped to the outer loft) and bores
        op(f"TW1_BossF_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(YF, YT - 0.5), r=p["BOSS_F_R"]), "join", W, g, clip=f"TW1_Outer_{S}")
        op(f"TW1_BossR_{S}", "cyly", dict(c=(p["ROD_R_X"], p["ROD_R_Z"]), y=yr(YF, p["ROD_R_Y1"] + 1.5), r=p["BOSS_R_R"]), "join", W, g, clip=f"TW1_Outer_{S}")
        op(f"TW1_BoreF_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(YJ - 1, YT - 2.0), r=rf), "cut", W, g)
        op(f"TW1_BoreR_{S}", "cyly", dict(c=(p["ROD_R_X"], p["ROD_R_Z"]), y=yr(YJ - 1, p["ROD_R_Y1"] + 0.5), r=rr), "cut", W, g)
        # ---------------- servo bay + cover (5.3 style: the cover carries the servo)
        L = servo_layout(p); fp = L["fp"]; c = p["FP_CLR"]
        op(f"TW1_Cover_{S}", "frombody", dict(src=f"TW1_Outer_{S}", b=(fp[0] + c, fp[1] - c, *yr(fp[2] + c, fp[3] - c), -40, L["z_cov"])), "new", None, g)
        op(f"TW1_BayCut_{S}", "box", dict(b=(fp[0], fp[1], *yr(fp[2], fp[3]), -40, L["zs"][1] + 1.2)), "cut", W, g)
        for j, bx in enumerate(L["boss_x"]):
            op(f"TW1_CoverBoss{j + 1}_{S}", "cyl", dict(p0=(bx, Y(L["boss_y"]), L["z_cov"] + 0.05), p1=(bx, Y(L["boss_y"]), 40), r=p["BOSS_CV_R"]),
               "join", W, g, clip=f"TW1_Outer_{S}")
            op(f"TW1_CoverInsert{j + 1}_{S}", "cyl", dict(p0=(bx, Y(L["boss_y"]), L["z_cov"] - 0.1), p1=(bx, Y(L["boss_y"]), L["z_cov"] + p["INSERT_L"]), r=p["INSERT_D"] / 2),
               "cut", W, g)
            op(f"TW1_CoverScrew{j + 1}_{S}", "cyl", dict(p0=(bx, Y(L["boss_y"]), -40), p1=(bx, Y(L["boss_y"]), L["z_cov"] + 0.1), r=p["COVER_SCREW_D"] / 2),
               "cut", f"TW1_Cover_{S}", g)
        # ear posts on the cover, pilot holes along y
        ye0, ye1 = L["y_ear"]; zs0, zs1 = L["zs"]
        for j, sx in enumerate((-1, 1)):
            xa = L["xc"] + sx * (p["SV_L"] / 2 + 0.2); xb = L["xc"] + sx * (p["SV_EAR_SPAN"] / 2 + 0.6)
            op(f"TW1_Post{j + 1}_{S}", "box", dict(b=(min(xa, xb), max(xa, xb), *yr(ye0 - p["POST_DEPTH"], ye0), zs0 - 0.6, zs1)), "join", f"TW1_Cover_{S}", g)
            hx = L["xc"] + sx * p["SV_HOLE_PITCH"] / 2
            op(f"TW1_Pilot{j + 1}_{S}", "cyly", dict(c=(hx, 0.5 * (zs0 + zs1)), y=yr(ye0 - p["POST_DEPTH"] - 0.1, ye1 + 0.1), r=p["POST_PILOT_D"] / 2), "cut", f"TW1_Cover_{S}", g)
        # arm slot through the cover
        op(f"TW1_ArmSlot_{S}", "box", dict(b=(p["X_OUT"] - p["ARM_SLOT_FWD"], p["X_OUT"] + p["ARM_SLOT_FWD"],
                                              *yr(p["Y_ARM"] - p["ARM_SLOT_IN"], p["Y_ARM"] + p["ARM_SLOT_OUT"]), -40, L["z_cov"] + 1)), "cut", f"TW1_Cover_{S}", g)
        # ---------------- elevon (bevel hinge: V nose, apex on the hinge line, CA hinges)
        y0, y1 = p["ELEV_Y0"], p["ELEV_Y1"]; gp = p["ELEV_GAP"]; tb = math.tan(math.radians(p["BEVEL_DEG"]))
        def vreg(y, yy):
            xh, zh = hinge(y, p); a = xh + gp
            return [(a, yy, zh), (a + 40, yy, zh + 40 * tb), (a + 200, yy, zh + 40 * tb), (a + 200, yy, zh - 40 * tb), (a + 40, yy, zh - 40 * tb)]
        def creg(y, yy):
            xh, zh = hinge(y, p); a = xh - gp
            return [(a, yy, zh - 40), (a + 200, yy, zh - 40), (a + 200, yy, zh + 40), (a, yy, zh + 40)]
        op(f"TW1_Elevon_{S}", "frombody", dict(src=f"TW1_Outer_{S}", b=(380, 900, *yr(y0 + gp, y1 - gp), -40, 40)), "new", None, g)
        op(f"TW1_ElevonV_{S}", "loftpoly", dict(axis="y", secs=[vreg(y0 + gp, Y(y0 + gp)), vreg(y1 - gp, Y(y1 - gp))]), "intersect", f"TW1_Elevon_{S}", g)
        op(f"TW1_ElevonCut_{S}", "loftpoly", dict(axis="y", secs=[creg(y0, Y(y0)), creg(y1, Y(y1))]), "cut", W, g)
        # elevon stiffener bore (3 mm CF rod along the hinge)
        xa, za = hinge(y0 + 6, p); xb, zb = hinge(y1 - 6, p)
        op(f"TW1_ElevonStiff_{S}", "cyl", dict(p0=(xa + p["STIFF_OFS"], Y(y0 + 6), za), p1=(xb + p["STIFF_OFS"], Y(y1 - 6), zb), r=p["STIFF_D"] / 2 + 0.1), "cut", f"TW1_Elevon_{S}", g)
        # horn (printed, glued in a slot in the elevon)
        K = linkage(p); xh, zh = K["xh"], K["zh"]
        horn_poly = [(xh + 3.0, zh + 1.0), (xh + 17, zh + 1.0), (xh + 17, zh - 3.0), (xh + 3.5, zh - p["HORN_R"] - 3.5),
                     (xh - 3.5, zh - p["HORN_R"] - 3.5), (xh - 3.5, zh - 13.0)]
        op(f"TW1_Horn_{S}", "prismy", dict(poly=horn_poly, y=yr(p["Y_ARM"] - p["HORN_T"] / 2, p["Y_ARM"] + p["HORN_T"] / 2)), "new", None, g)
        op(f"TW1_HornSlot_{S}", "prismy", dict(poly=horn_poly, y=yr(p["Y_ARM"] - p["HORN_T"] / 2 - 0.05, p["Y_ARM"] + p["HORN_T"] / 2 + 0.05)), "cut", f"TW1_Elevon_{S}", g)
        op(f"TW1_HornHole_{S}", "cyly", dict(c=K["horn"], y=yr(p["Y_ARM"] - 3, p["Y_ARM"] + 3), r=1.0), "cut", f"TW1_Horn_{S}", g)
        # the 3 mm elevon stiffener passes through a hole in the horn (locks the horn in its slot)
        op(f"TW1_HornStiff_{S}", "cyl", dict(p0=(xa + p["STIFF_OFS"], Y(y0 + 6), za), p1=(xb + p["STIFF_OFS"], Y(y1 - 6), zb), r=p["STIFF_D"] / 2 + 0.1), "cut", f"TW1_Horn_{S}", g)
        # ---------------- fin + socket
        fz = [p["FIN_Z0"], p["FIN_Z0"] + p["FIN_H"]]
        op(f"TW1_Fin_{S}", "loftpoly", dict(axis="z", secs=[fin_section(fz[0], s), fin_section(fz[1], s)]), "new", None, g)
        op(f"TW1_FinTrim_{S}", "frombody", dict(src=f"TW1_Outer_{S}", b=(380, 900, *yr(p["FIN_Y"] - 15, p["FIN_Y"] + 15), -40, 40)), "cut", f"TW1_Fin_{S}", g)
        tx = p["FIN_TAB_X"]
        op(f"TW1_FinTab_{S}", "loftpoly", dict(axis="z", secs=[fin_section(fz[0], s), fin_section(fz[0] + 12, s)]), "new", None, g)
        op(f"TW1_FinTabBox_{S}", "box", dict(b=(tx[0], tx[1], *yr(p["FIN_Y"] - 15, p["FIN_Y"] + 15), -40, 40)), "intersect", f"TW1_FinTab_{S}", g)
        op(f"TW1_FinJoinTab_{S}", "frombody", dict(src=f"TW1_FinTab_{S}", b=(380, 900, *yr(p["FIN_Y"] - 15, p["FIN_Y"] + 15), -40, 40)), "join", f"TW1_Fin_{S}", g)
        op(f"TW1_FinBlock_{S}", "box", dict(b=(tx[0] - 2, tx[1] + 2, *yr(p["FIN_Y"] - 6, p["FIN_Y"] + 6), 0.0, 40)), "join", W, g, clip=f"TW1_Outer_{S}")
        op(f"TW1_FinSlotTool_{S}", "loftpoly", dict(axis="z", secs=[fin_section(fz[0] - 0.4, s, extra_t=2 * p["FIN_SLOT_CLR"]),
                                                                   fin_section(fz[0] + 25, s, extra_t=2 * p["FIN_SLOT_CLR"])]), "new", None, g)
        op(f"TW1_FinSlotBox_{S}", "box", dict(b=(tx[0] - p["FIN_SLOT_CLR"], tx[1] + p["FIN_SLOT_CLR"], *yr(p["FIN_Y"] - 15, p["FIN_Y"] + 15), -40, 40)), "intersect", f"TW1_FinSlotTool_{S}", g)
        op(f"TW1_FinSlot_{S}", "frombody", dict(src=f"TW1_FinSlotTool_{S}", b=(380, 900, *yr(p["FIN_Y"] - 15, p["FIN_Y"] + 15), -40, 40)), "cut", W, g)
        # ---------------- print split at Y_SPLIT
        op(f"TW1_PanelOut_{S}", "frombody", dict(src=W, b=(380, 900, *yr(p["Y_SPLIT"], YT + 5), -40, 40)), "new", None, g)
        op(f"TW1_SplitIn_{S}", "box", dict(b=(380, 900, *yr(p["Y_SPLIT"], YT + 5), -40, 40)), "cut", W, g)
    return O


# ------------------------------------------------------------------ mock-ups (bought parts) for mass / CG / clash
def mockups(p=P, sides=(+1, -1)):
    """list of (name, kind, geo, mass_g)."""
    out = []
    L = servo_layout(p); K = linkage(p)
    for s in sides:
        S = "R" if s > 0 else "L"
        def yr(a, b): return sorted((s * a, s * b))
        out.append((f"TW1_MU_Rod6_Front_{S}", "cyly", dict(c=(p["ROD_F_X"], p["ROD_F_Z"]), y=yr(p["ROD_F_Y0"], p["TIP_Y"] - 2.5), r=p["ROD_F_D"] / 2), None))
        out.append((f"TW1_MU_Rod6_Rear_{S}", "cyly", dict(c=(p["ROD_R_X"], p["ROD_R_Z"]), y=yr(64.0, p["ROD_R_Y1"]), r=p["ROD_R_D"] / 2), None))
        xa, za = hinge(p["ELEV_Y0"] + 6, p); xb, zb = hinge(p["ELEV_Y1"] - 6, p)
        out.append((f"TW1_MU_Rod3_Elevon_{S}", "cyl", dict(p0=(xa + p["STIFF_OFS"], s * (p["ELEV_Y0"] + 6), za), p1=(xb + p["STIFF_OFS"], s * (p["ELEV_Y1"] - 6), zb), r=p["STIFF_D"] / 2), None))
        out.append((f"TW1_MU_Servo_ES08MDII_{S}", "box", dict(b=(L["x_fwd"], L["x_aft"], *yr(L["y_body0"], L["y_face"]), L["zs"][0], L["zs"][1])), 13.0))
        out.append((f"TW1_MU_ServoEars_{S}", "box", dict(b=(L["xc"] - p["SV_EAR_SPAN"] / 2, L["xc"] + p["SV_EAR_SPAN"] / 2, *yr(*L["y_ear"]), L["zs"][0] + 1, L["zs"][1] - 1)), 0.0))
        # arm (as a thin bar from the output to the ball), rod and link plane
        ya = p["Y_ARM"]
        out.append((f"TW1_MU_ServoArm_{S}", "cyl", dict(p0=(L["xo"], s * (ya - 0.9), L["z_out"]), p1=(K["arm"][0], s * (ya - 0.9), K["arm"][1]), r=1.0), 0.5))
        yl = ya + p["LINK_OFS"]
        out.append((f"TW1_MU_Rod_M2_{S}", "cyl", dict(p0=(K["arm"][0], s * yl, K["arm"][1]), p1=(K["horn"][0], s * yl, K["horn"][1]), r=1.0), 1.2))
    return out
