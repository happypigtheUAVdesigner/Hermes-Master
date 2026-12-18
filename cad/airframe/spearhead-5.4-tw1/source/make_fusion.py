import json, os, sys
here=os.path.dirname(os.path.abspath(__file__))
geom=open(os.path.join(here,"geomTW.py")).read()
tpl=open(os.path.join(here,"fusion_tw_template.py")).read()
T={"ROOT":json.load(open(os.path.join(here,"root_tables.json")))["R"]}
out=tpl.replace("##GEOM##",geom).replace("##TABLES##",json.dumps(T))
d=sys.argv[1]; os.makedirs(d,exist_ok=True)
open(os.path.join(d,"Hermes_Spearhead5_4_TW1.py"),"w").write(out)
open(os.path.join(d,"Hermes_Spearhead5_4_TW1.manifest"),"w").write(json.dumps({
 "autodeskProduct":"Fusion","type":"script","author":"Jayden (Talaria)",
 "description":{"":"Hermes Spearhead 5.4 removable outer panels + TW1 low-stall test wing"},
 "supportedOS":"windows|mac","editEnabled":True},indent=1))
print("ok", len(out))
