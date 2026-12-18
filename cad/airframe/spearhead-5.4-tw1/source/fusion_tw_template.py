"""Hermes_Spearhead5_4_TW1.py  -  Autodesk Fusion script

Hermes Spearhead 5.4 (removable outer wing panels) + TW1, a larger low-stall-speed test wing that plugs into the
same joint.  For first flights: if the 5.3 wing will not fly, swap to TW1 to find out what kind of problem it is.

What it does (new document every run, so your existing designs are never touched):
  1. Imports Hermes_Spearhead5_3.step (looked for next to this script, then one folder up, else asks you to pick it).
  2. Creates User Parameters (group "TW1") for the test wing and the joint, in mm.  To change one: Modify >
     Change Parameters in the built design, keep that design active and run the script again; it rebuilds a
     fresh design with your values.
  3. 5.4 - Removable outer panels: front rod bores reamed to 6.2 mm (nacelle rail, F2 and F3 ribs) on both sides.
  4. TW1 - Test panel R / L: plug (copied from F3), hollow skin with ribs, rod bosses and bores, ES08MD II bay with a
     servo-carrying cover, elevon with bevel hinge and 3 mm stiffener, horn, fin and fin socket, print split at y 318.
  5. TW1 - Bought parts: CF rods, servo, arm and linkage rod as mock-ups.
  6. Hides the original F3/H2/fins/tip lights (the TW1 panel replaces them; show them again to compare),
     exports Hermes_Spearhead5_4_TW1_fromFusion.step next to this script and writes build_log.txt there.

Axes: X aft from the nose tip, Y starboard, Z up, mm (the Fusion API works in cm, so everything is /10).
The geometry functions below are identical to geomTW.py used for the cloud build and checks.
"""
import adsk.core, adsk.fusion, traceback, os, json, math, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "build_log.txt")
T0 = time.time()

# ======================================================================= geometry (geomTW.py)
##GEOM##
# ======================================================================= measured table (5.3 outer surface at the joint face)
TABLES = json.loads(r'''##TABLES##''')


def log(msg, mode="a"):
    with open(LOG, mode) as f:
        f.write(f"[{time.time() - T0:7.1f}s] {msg}\n")


def cm(v):
    return v / 10.0


def P3(x, y, z):
    return adsk.core.Point3D.create(cm(x), cm(y), cm(z))


HIDE_53 = ("F3_Wing_R_5.3", "F3_Wing_L_5.3", "H2_Elevon_R_5.3", "H2_Elevon_L_5.3", "G_Fin_R", "G_Fin_L",
           "S_TipLight_R", "S_TipLight_L", "J_ServoCover_Out_R", "J_ServoCover_Out_L", "M2_Horn_5.3_R", "M2_Horn_5.3_L",
           "MU_Servo_ES08MDII_Out_R", "MU_Servo_ES08MDII_Out_L", "MU_ServoArm_stock_Out_R", "MU_ServoArm_stock_Out_L",
           "HW_Rod_M2_Out_R_L31", "HW_Rod_M2_Out_L_L31", "HW_BallLink_M2_Out_R_arm", "HW_BallLink_M2_Out_R_horn",
           "HW_BallLink_M2_Out_L_arm", "HW_BallLink_M2_Out_L_horn", "HW_BallStud_M2_Out_R_arm", "HW_BallStud_M2_Out_R_horn",
           "HW_BallStud_M2_Out_L_arm", "HW_BallStud_M2_Out_L_horn")
HELPERS = ("TW1_Outer_R", "TW1_Outer_L", "TW1_FinTab_R", "TW1_FinTab_L", "TW1_FinSlotTool_R", "TW1_FinSlotTool_L",
           "TW1_Plug_R", "TW1_Plug_L")


class Builder:
    def __init__(self, app, design):
        self.app = app
        self.design = design
        self.root = design.rootComponent
        self.tb = adsk.fusion.TemporaryBRepManager.get()
        self.bodies = {}
        self.comps = {}
        self.planes = {}

    def index_bodies(self):
        self.bodies = {}
        for occ in self.root.allOccurrences:
            comp = occ.component
            for b in comp.bRepBodies:
                for nm in (comp.name, b.name):
                    key = nm.split(":")[0].strip()
                    if key and key not in self.bodies:
                        self.bodies[key] = b
        for b in self.root.bRepBodies:
            self.bodies.setdefault(b.name, b)

    def body(self, name):
        b = self.bodies.get(name)
        if b is None or not b.isValid:
            for k, v in self.bodies.items():
                if k.startswith(name) and v.isValid:
                    return v
            raise RuntimeError("body not found: " + name)
        return b

    def new_comp(self, name):
        if name in self.comps:
            return self.comps[name]
        occ = self.root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        occ.component.name = name
        self.comps[name] = occ.component
        return occ.component

    # ------------------------------------------------------------- temporary solids
    def t_box(self, b):
        x0, x1, y0, y1, z0, z1 = b
        c = P3((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        obb = adsk.core.OrientedBoundingBox3D.create(c, adsk.core.Vector3D.create(1, 0, 0), adsk.core.Vector3D.create(0, 1, 0),
                                                     cm(x1 - x0), cm(y1 - y0), cm(z1 - z0))
        return self.tb.createBox(obb)

    def t_cyl(self, p0, p1, r):
        return self.tb.createCylinderOrCone(P3(*p0), cm(r), P3(*p1), cm(r))

    def add_temp(self, comp, temps, name):
        bf = comp.features.baseFeatures.add()
        bf.startEdit()
        for t in temps:
            comp.bRepBodies.add(t, bf)
        bf.finishEdit()
        bf.name = name
        return [bf.bodies.item(i) for i in range(bf.bodies.count)]

    # ------------------------------------------------------------- sketch-based solids
    def plane_at(self, comp, axis, value):
        key = (comp.name, axis, round(value, 4))
        if key in self.planes:
            return self.planes[key]
        base = {"y": comp.xZConstructionPlane, "z": comp.xYConstructionPlane, "x": comp.yZConstructionPlane}[axis]
        for sign in (1, -1):
            pi = comp.constructionPlanes.createInput()
            pi.setByOffset(base, adsk.core.ValueInput.createByReal(sign * cm(value)))
            pl = comp.constructionPlanes.add(pi)
            o = pl.geometry.origin
            got = {"x": o.x, "y": o.y, "z": o.z}[axis] * 10
            if abs(got - value) < 1e-3:
                pl.isLightBulbOn = False
                self.planes[key] = pl
                return pl
            pl.deleteMe()
        raise RuntimeError("plane direction")

    def poly_sketch(self, comp, plane, pts3):
        sk = comp.sketches.add(plane)
        sk.isComputeDeferred = True
        lines = sk.sketchCurves.sketchLines
        sp = [sk.modelToSketchSpace(P3(*p)) for p in pts3]
        first = prev = None
        for i in range(len(sp)):
            a = prev.endSketchPoint if prev else sp[i]
            b = sp[(i + 1) % len(sp)] if i < len(sp) - 1 else first.startSketchPoint
            ln = lines.addByTwoPoints(a, b)
            if first is None:
                first = ln
            prev = ln
        sk.isComputeDeferred = False
        sk.isVisible = False
        return sk

    def loft_body(self, comp, g, name):
        li = comp.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        ax = g["axis"]; idx = {"x": 0, "y": 1, "z": 2}[ax]
        for sec in g["secs"]:
            pl = self.plane_at(comp, ax, sec[0][idx])
            sk = self.poly_sketch(comp, pl, sec)
            if sk.profiles.count < 1:
                raise RuntimeError(f"{name}: section sketch has no profile")
            li.loftSections.add(sk.profiles.item(0))
        li.isSolid = True
        lf = comp.features.loftFeatures.add(li)
        lf.name = name
        return [lf.bodies.item(i) for i in range(lf.bodies.count)]

    def prismy_body(self, comp, g, name):
        y0, y1 = g["y"]
        pl = self.plane_at(comp, "y", y0)
        sk = self.poly_sketch(comp, pl, [(x, y0, z) for x, z in g["poly"]])
        for sign in (1, -1):
            ei = comp.features.extrudeFeatures.createInput(sk.profiles.item(0), adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            ei.setDistanceExtent(False, adsk.core.ValueInput.createByReal(sign * cm(y1 - y0)))
            ef = comp.features.extrudeFeatures.add(ei)
            b = ef.bodies.item(0)
            if abs(b.boundingBox.maxPoint.y * 10 - y1) < 0.05:
                ef.name = name
                return [b]
            ef.deleteMe()
        raise RuntimeError("prismy direction")

    # ------------------------------------------------------------- one op
    def temp_of(self, op):
        """the op's tool as a temporary BRep where possible (box, cyl, frombody); else None."""
        k, g = op["kind"], op["geo"]
        if k == "box":
            return self.t_box(g["b"])
        if k == "cyly":
            c = g["c"]; return self.t_cyl((c[0], g["y"][0], c[1]), (c[0], g["y"][1], c[1]), g["r"])
        if k == "cyl":
            return self.t_cyl(g["p0"], g["p1"], g["r"])
        if k == "frombody":
            t = self.tb.copy(self.body(g["src"]))
            self.tb.booleanOperation(t, self.t_box(g["b"]), adsk.fusion.BooleanTypes.IntersectionBooleanType)
            return t
        return None

    def tool_bodies(self, op, comp):
        k, g, nm = op["kind"], op["geo"], op["name"]
        t = self.temp_of(op)
        if t is not None:
            if op.get("clip"):
                self.tb.booleanOperation(t, self.tb.copy(self.body(op["clip"])), adsk.fusion.BooleanTypes.IntersectionBooleanType)
            return self.add_temp(comp, [t], nm)
        if k == "loftpoly":
            bs = self.loft_body(comp, g, nm)
        elif k == "prismy":
            bs = self.prismy_body(comp, g, nm)
        else:
            raise RuntimeError("kind " + k)
        if op.get("clip"):
            t = self.tb.copy(bs[0])
            self.tb.booleanOperation(t, self.tb.copy(self.body(op["clip"])), adsk.fusion.BooleanTypes.IntersectionBooleanType)
            for b in bs:
                b.deleteMe()
            bs = self.add_temp(comp, [t], nm + "_clip")
        return bs

    def run_op(self, op):
        a = op["act"]
        if a == "new":
            comp = self.new_comp(op["name"])
            bs = self.tool_bodies(op, comp)
            bs[0].name = op["name"]
            self.bodies[op["name"]] = bs[0]
            return f"new {op['name']}"
        target = self.body(op["target"])
        comp = target.parentComponent
        tools = self.tool_bodies(op, comp)
        col = adsk.core.ObjectCollection.create()
        for t in tools:
            col.add(t)
        ci = comp.features.combineFeatures.createInput(target, col)
        ci.operation = {"cut": adsk.fusion.FeatureOperations.CutFeatureOperation,
                        "join": adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        "intersect": adsk.fusion.FeatureOperations.IntersectFeatureOperation}[a]
        ci.isKeepToolBodies = False
        cf = comp.features.combineFeatures.add(ci)
        cf.name = op["name"]
        nb = cf.bodies.count
        if nb:
            # keep the largest result body as the target
            best = max((cf.bodies.item(i) for i in range(nb)), key=lambda b: b.volume)
            self.bodies[op["target"]] = best
        v = self.bodies[op["target"]].volume * 1000
        return f"{a} -> {op['target']} V={v / 1000:.2f} cm3 bodies={nb}"

    def mockups(self):
        comp = self.new_comp("TW1 - Bought parts")
        temps = []; names = []
        for nm, k, g, m in mockups():
            t = self.temp_of(dict(kind=k, geo=g))
            temps.append(t); names.append(nm)
        bs = self.add_temp(comp, temps, "TW1 mock-ups")
        for b, nm in zip(bs, names):
            b.name = nm


# ======================================================================= parameters
def flat_params():
    out = []
    for k, v in P.items():
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            out.append((k, float(v), None))
        elif isinstance(v, (tuple, list)):
            for i, e in enumerate(v):
                out.append((f"{k}_{i}", float(e), (k, i)))
    return out


def unit_of(name):
    return "deg" if name.endswith("_DEG") or name in ("TIP_TWIST", "FIN_SWEEP") else (
        "" if name in ("TIP_T", "ELEV_CF", "FIN_TC", "TIP_CAMB_P") else "mm")


def set_p(name, val, tup):
    if tup is None:
        P[name] = val
    else:
        k, i = tup; lst = list(P[k]); lst[i] = val; P[k] = tuple(lst)


def read_user_values(app):
    try:
        des = adsk.fusion.Design.cast(app.activeProduct)
        if des is None or des.userParameters.itemByName("TIP_Y") is None:
            return False
        for name, val, tup in flat_params():
            p = des.userParameters.itemByName(name)
            if p is None:
                continue
            u = unit_of(name)
            v = p.value * 10.0 if u == "mm" else (math.degrees(p.value) if u == "deg" else p.value)
            set_p(name, v, tup)
        log("took parameter values from the active design")
        return True
    except Exception:
        log("read_user_values: " + traceback.format_exc())
        return False


def write_params(design):
    ups = design.userParameters
    for name, val, tup in flat_params():
        u = unit_of(name)
        expr = f"{val:.6g} {u}".strip()
        if ups.itemByName(name) is None:
            ups.add(name, adsk.core.ValueInput.createByString(expr), u, "TW1")


# ======================================================================= main
def find_step(ui):
    for p in (os.path.join(HERE, "Hermes_Spearhead5_3.step"), os.path.join(HERE, "..", "Hermes_Spearhead5_3.step"),
              os.path.join(HERE, "Hermes_Spearhead5.3.step"), os.path.join(HERE, "..", "Hermes_Spearhead5.3.step")):
        if os.path.exists(p):
            return os.path.abspath(p)
    dlg = ui.createFileDialog()
    dlg.title = "Pick Hermes_Spearhead5_3.step"
    dlg.filter = "STEP (*.step;*.stp)"
    if dlg.showOpen() == adsk.core.DialogResults.DialogOK:
        return dlg.filename
    return None


def run(context):
    ui = None
    log("Hermes Spearhead 5.4 + TW1 build", "w")
    try:
        app = adsk.core.Application.get(); ui = app.userInterface
        read_user_values(app)
        step = find_step(ui)
        if not step:
            log("no STEP picked - stopped"); return
        log("STEP: " + step)
        doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
        design = adsk.fusion.Design.cast(app.activeProduct)
        design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        im = app.importManager
        opt = im.createSTEPImportOptions(step)
        im.importToTarget(opt, design.rootComponent)
        log("imported")
        write_params(design)
        B = Builder(app, design)
        B.index_bodies()
        log(f"indexed {len(B.bodies)} bodies")
        oplist = ops(TABLES)
        nfail = 0
        for i, op in enumerate(oplist):
            try:
                msg = B.run_op(op)
                log(f"{i + 1:3d}/{len(oplist)} {op['group']:28s} {op['name']:26s} {msg}")
            except Exception:
                nfail += 1
                log(f"{i + 1:3d}/{len(oplist)} FAILED {op['name']}\n" + traceback.format_exc())
            adsk.doEvents()
        B.mockups()
        log("mock-ups added")
        # tidy: helpers and replaced 5.3 parts hidden, printable parts named
        for nm in HELPERS:
            try:
                b = B.body(nm); b.isLightBulbOn = False
            except Exception:
                pass
        for nm in HIDE_53:
            try:
                b = B.body(nm); b.isLightBulbOn = False
            except Exception:
                pass
        for nm in ("TW1_Panel_R", "TW1_Panel_L"):
            try:
                B.body(nm).name = nm.replace("TW1_Panel_", "TW1_PanelIn_")
            except Exception:
                pass
        try:
            design.rootComponent.isConstructionFolderLightBulbOn = False
            design.rootComponent.isSketchFolderLightBulbOn = False
        except Exception:
            pass
        # export
        try:
            out = os.path.join(HERE, "Hermes_Spearhead5_4_TW1_fromFusion.step")
            eo = design.exportManager.createSTEPExportOptions(out, design.rootComponent)
            design.exportManager.execute(eo)
            log("exported " + out)
        except Exception:
            log("export failed\n" + traceback.format_exc())
        app.activeViewport.fit()
        log(f"DONE: {len(oplist)} ops, {nfail} failed")
        ui.messageBox(f"Hermes Spearhead 5.4 + TW1 built.\n{len(oplist)} operations, {nfail} failed.\nSee build_log.txt next to the script.")
    except Exception:
        log("FATAL\n" + traceback.format_exc())
        if ui:
            ui.messageBox("Build failed - see build_log.txt\n" + traceback.format_exc())
