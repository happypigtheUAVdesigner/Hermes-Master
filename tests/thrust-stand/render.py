import pyvista as pv, glob, os
pv.OFF_SCREEN = True
D = os.path.dirname(os.path.abspath(__file__))
FAN = "DS51-DIA-HST"
col = {"Base":"#3a3d42","Tower":"#5a5e66","Rocker":"#d9731a","Cap":"#d9731a","Arm":"#d9731a",
       "Adapter":"#f2c230","Bellmouth":"#c8ccd2","Nozzle":"#c8ccd2","Tray":"#3a3d42","Pulley":"#2f8fd8",
       "MOCK_FAN":"#1b1b1d","Scale":"#e8e8e8","Axle":"#999999","Foot":"#bbbbbb","Bearing":"#777777"}
files = glob.glob(f"{D}/STL/stand/*.stl") + glob.glob(f"{D}/STL/mocks/*.stl")
files = [f for f in files if "MOCK_FAN" not in f or FAN in f]
files += [f for f in glob.glob(f"{D}/STL/fans/{FAN}/*.stl") if "Cal_Plug" not in f and ("Nozzle" not in f or "D75" in f)]
def scene(view, fn, hide=()):
    p = pv.Plotter(off_screen=True, window_size=(1600,1100)); p.set_background("white")
    for f in files:
        n = os.path.basename(f)
        if any(h in n for h in hide): continue
        c = next((v for k,v in col.items() if k in n), "#888888")
        p.add_mesh(pv.read(f), color=c, specular=0.25, opacity=0.35 if "Scale" in n else 1.0)
    p.enable_anti_aliasing("ssaa")
    if view=="iso": p.camera_position=[(520,-600,440),(110,0,110),(0,0,1)]
    if view=="front": p.view_yz(); p.camera.parallel_projection=True
    if view=="side": p.view_xz(); p.camera.parallel_projection=True
    if view=="open": p.camera_position=[(330,-330,420),(0,0,175),(0,0,1)]
    p.screenshot(f"{D}/renders/{fn}.png"); p.close()
os.makedirs(f"{D}/renders", exist_ok=True)
scene("iso","TS2_iso"); scene("front","TS2_front"); scene("side","TS2_side")
scene("open","TS2_cradle_open", hide=("Cap","Upper","MOCK_FAN","Bellmouth","Nozzle"))
