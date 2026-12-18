import sys, glob, os, json, cadquery as cq, numpy as np
sys.path.insert(0,'.'); sys.path.insert(0,'.')
from OCP.BRepTools import BRepTools
from OCP.BRep import BRep_Builder
from OCP.TopoDS import TopoDS_Shape
def load(p):
    s=TopoDS_Shape(); BRepTools.Read_s(s,p,BRep_Builder()); return cq.Shape.cast(s)
OUT='outB/brep'
# material rules: (density g/cm3, method) method solid | shell(t)+infill
RULES={"TW1_Panel":(0.78,"solid","ASA Aero (240 C)"),"TW1_PanelOut":(0.78,"solid","ASA Aero (240 C)"),
       "TW1_Elevon":(0.92,"shell1.6","ASA Aero (230 C), 1.6 wall + 15 %"),"TW1_Fin":(0.78,"shell1.6","ASA Aero (240 C), 1.6 wall + 15 %"),
       "TW1_Cover":(1.05,"solid","ABS"),"TW1_Horn":(1.14,"solid","PA6-GF"),
       "TW1_MU_Rod6":(1.60,"solid","CF rod (pultruded)"),"TW1_MU_Rod3":(1.60,"solid","CF rod (pultruded)")}
rows=[]
for f in sorted(glob.glob(OUT+"/TW1_*.brep")):
    n=os.path.basename(f)[:-5]
    key=None
    for k in sorted(RULES,key=len,reverse=True):
        if n.startswith(k+"_") : key=k; break
    s=load(f); V=s.Volume()/1000; c=s.Center(); A=s.Area()/100  # cm2
    if key:
        rho,meth,mat=RULES[key]
        if meth=="solid": m=rho*V
        else:
            t=float(meth[5:])/10; sh=min(V,A*t*0.5)  # A counts both faces -> wall t means A*t/2 per... use half
            m=rho*(sh+0.15*max(V-sh,0))
    else:
        mat="bought"; m=None
    rows.append([n,mat,V,m,c.x,c.y,c.z])
# bought masses from geomTW.mockups
import geomTW as G
G.ROOT.update(json.load(open('root_tables.json'))['R'])
bm={nm:mm for nm,k,g,mm in G.mockups()}
for r in rows:
    if r[3] is None: r[3]=bm.get(r[0]) or 0.0
extras=[("Ball links x2, studs x2, nuts (per side)",3.6,555,230),("M2 screws + inserts, M3 joint screws (per side)",3.0,520,170),
        ("CA hinges x5 + epoxy (per side)",6.0,540,300)]
for nm,m,x,y in extras:
    for s in (1,-1): rows.append([nm+(" R" if s>0 else " L"),"bought",0,m,x,s*y,0])
tw=sum(r[3] for r in rows); X=sum(r[3]*r[4] for r in rows)/tw
print("TW1 added parts: %.1f g at x %.1f"%(tw,X))
for r in rows: print(f"  {r[0]:42s} {r[1]:34s} V={r[2]:7.2f} m={r[3]:6.1f} x={r[4]:6.1f}")
# removed 5.3 outer parts per side (5.3 mass table): F3, H2, fin, tip light, outboard cover, M2 horn, outboard rod;
# outboard servo/arm/ball links are re-used in TW1 (counted in TW1 as mock-ups+extras, so remove them here too)
rem=[("F3_Wing",95.05,537.4),("H2_Elevon",12.2,622.3),("G_Fin",16.8,551.3),("S_TipLight",5.95,599.45),("J_ServoCover_Out",4.0,544.6),
     ("M2_Horn",0.5,613.2),("HW_Rod_M2_Out",1.0,581.5),("Servo out",13.0,550.3),("Arm out",0.5,555.7),("Ball links+studs out",3.6,580),
     ("Old rods: 5 mm x470 (y 56-162) + 6 mm x576 (y 64-200), approx",8.3,520)]
rm=2*sum(m for _,m,_ in rem); RX=2*sum(m*x for _,m,x in rem)/rm
print("removed: %.1f g at x %.1f"%(rm,RX))
json.dump(dict(rows=rows,tw=tw,X=X,rm=rm,RX=RX),open('checks/mass_tw1.json','w'))
