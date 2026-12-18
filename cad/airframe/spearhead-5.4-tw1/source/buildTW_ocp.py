"""Cloud build of Hermes Spearhead 5.4 + TW1 test wing (OpenCascade/CadQuery), same op list as the Fusion script.
usage: python3 buildTW_ocp.py <brep dir of the 5.3 STEP> <tables json> <out dir>
"""
import sys, os, json, math, glob
import cadquery as cq
from OCP.BRepTools import BRepTools
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Shape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geomTW as G

BDIR, TJ, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
T = {"ROOT": json.load(open(TJ))["R"]}


def load(p):
    s = TopoDS_Shape(); BRepTools.Read_s(s, p, BRep_Builder()); return cq.Shape.cast(s)


def box(b):
    x0, x1, y0, y1, z0, z1 = b
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0))


def cyl(p0, p1, r):
    v = cq.Vector(*p1) - cq.Vector(*p0)
    return cq.Solid.makeCylinder(r, v.Length, cq.Vector(*p0), v.normalized())


def wire_spline(pts):
    vs = [cq.Vector(*p) for p in pts]
    e1 = cq.Edge.makeSpline(vs)
    e2 = cq.Edge.makeLine(vs[-1], vs[0])
    return cq.Wire.assembleEdges([e1, e2])


def wire_poly(pts):
    return cq.Wire.makePolygon([cq.Vector(*p) for p in pts], close=True)


def make(op, bodies):
    g = op["geo"]; k = op["kind"]
    if k == "box": return box(g["b"])
    if k == "cyly":
        c = g["c"]; return cyl((c[0], g["y"][0], c[1]), (c[0], g["y"][1], c[1]), g["r"])
    if k == "cyl": return cyl(g["p0"], g["p1"], g["r"])
    if k == "loftspline": return cq.Solid.makeLoft([wire_spline(s) for s in g["secs"]], True)
    if k == "loftpoly": return cq.Solid.makeLoft([wire_poly(s) for s in g["secs"]], True)
    if k == "prismy":
        y0, y1 = g["y"]
        w = cq.Wire.makePolygon([cq.Vector(x, y0, z) for x, z in g["poly"]], close=True)
        return cq.Solid.extrudeLinear(cq.Face.makeFromWires(w), cq.Vector(0, y1 - y0, 0))
    if k == "frombody":
        return bodies[g["src"]].intersect(box(g["b"]))
    raise ValueError(k)


def vol(s):
    try: return sum(abs(x.Volume()) for x in s.Solids())
    except Exception: return -1.0


def boolean(a, op, t):
    va, vt = vol(a), vol(t)
    def ok(r):
        if r is None: return False
        v = vol(r)
        if v <= 0 or not r.Solids(): return False
        e = 5 + 0.003 * va
        if op == "cut" and not (va - vt - e <= v <= va + e): return False
        if op == "join" and not (va - e <= v <= va + vt + e): return False
        if op == "intersect" and not (v <= min(va, vt) + e): return False
        return True
    tries = []
    for tol in (None, 1e-4, 1e-3, 1e-2):
        try:
            f = {"cut": a.cut, "join": a.fuse, "intersect": a.intersect}[op]
            r = f(t, tol=tol) if tol else f(t)
        except Exception:
            r = None
        if ok(r):
            if r.isValid(): return r, f"tol={tol}"
            tries.append((r, tol))
    if tries:
        r, tol = tries[0]
        try:
            fx = r.fix()
            if ok(fx) and fx.isValid(): return fx, f"tol={tol}+fix"
        except Exception: pass
        return r, f"tol={tol} (INVALID kept)"
    raise RuntimeError(f"boolean {op} failed")


def run(bodies, oplist, log):
    for op in oplist:
        t = make(op, bodies)
        if op.get("clip"):
            t, _ = boolean(t, "intersect", bodies[op["clip"]])
        a = op["act"]; note = ""
        if a == "new":
            bodies[op["name"]] = t
        else:
            bodies[op["target"]], note = boolean(bodies[op["target"]], a, t)
        tg = op["name"] if a == "new" else op["target"]
        log.write(f"{op['group']:30s} {op['name']:26s} {a:9s} -> {tg:22s} valid={bodies[tg].isValid()} V={vol(bodies[tg]) / 1000:.2f}cm3 {note}\n")
        log.flush()
    return bodies


if __name__ == "__main__":
    only = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
    names = ["F2_Wing_R_5.3", "F2_Wing_L_5.3", "F3_Wing_R_5.3", "F3_Wing_L_5.3", "D_Nacelle_5.1"]
    bodies = {n: load(f"{BDIR}/{n}.brep") for n in names}
    log = open(f"{OUT}/build_log.txt", "w")
    sides = (+1,) if only and "R" in only else (+1, -1)
    oplist = G.ops(T, sides=sides)
    json.dump(oplist, open(f"{OUT}/opsTW.json", "w"))
    bodies = run(bodies, oplist, log)
    for m in G.mockups(sides=sides):
        bodies[m[0]] = make(dict(kind=m[1], geo=m[2]), bodies)
    for n in list(bodies):
        if n.startswith(("TW1_Outer", "TW1_FinTab", "TW1_FinSlotTool", "TW1_Plug_")):
            bodies.pop(n)
    os.makedirs(f"{OUT}/brep", exist_ok=True)
    for n, s in bodies.items():
        BRepTools.Write_s(s.wrapped, f"{OUT}/brep/{n}.brep")
    log.close()
    print(open(f"{OUT}/build_log.txt").read())
