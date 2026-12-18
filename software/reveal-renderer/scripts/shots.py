import sys, time, math, os; sys.path.insert(0,'/Users/jayden/Talaria/HermesReveal/scripts')
import bpy, scene
from mathutils import Vector
OUT='/Users/jayden/Talaria/HermesReveal/final' if 'final' in sys.argv else '/Users/jayden/Talaria/HermesReveal/frames'
mode=sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else 'preview'
only=sys.argv[sys.argv.index('--')+2].split(',') if '--' in sys.argv and len(sys.argv)>sys.argv.index('--')+2 else None
res=(1920,804) if mode=='final' else (960,402)
d=scene.build(res=res, samples=int(os.environ.get('SAMPLES','48')), haze=float(os.environ.get('HAZE','0.12')))
bpy.context.scene.render.use_motion_blur=True; bpy.context.scene.render.motion_blur_shutter=0.5
sc=bpy.context.scene; cam=d['cam']; tgt=d['tgt']; ac=d['ac']; cd=cam.data
L={k:d[k] for k in ('key','rimL','rimR','top')}
base={k:v.data.energy for k,v in L.items()}
def orbit(deg, r, z, cx=0.0):
    a=math.radians(deg); return (cx-r*math.cos(a), -r*math.sin(a), z)
# name, frames, cam0, cam1, tgt0, tgt1, lens, fstop, key0x, key1x, extra
SH=[
 ('A',72,(-0.80,-0.36,0.035),(-0.76,-0.33,0.045),(-0.24,0,0.0),(-0.18,0,0.0),85,3.5, dict(rot=0, energy=dict(key=(0.0,0.9),rimL=(0.3,1.0),rimR=(0.0,0.6),top=(0,0.3)), keyx=(-0.9,0.4))),
 ('B',72,(-0.30,-1.55,0.00),(0.12,-1.55,0.02),(-0.30,0,0.0),(0.12,0,0.0),50,4.0, dict(rot=0, keyx=(0.2,-0.2))),
 ('C',72,orbit(42,1.30,0.015),orbit(36,1.02,0.05),(0.02,0,0.0),(0.0,0,0.0),40,3.2, dict(rot=0, keyx=(0.6,0.2))),
 ('D',60,(0.0,0.0,1.95),(0.0,0.0,1.80),(0.0,0,0),(0.0,0,0),50,6.0, dict(rot=(-10,-1), up=True, energy=dict(top=(0.05,0.05),key=(0.35,0.35)), keyx=(-0.4,0.4))),
 ('E',60,orbit(-150,0.95,0.20,0.10),orbit(-128,0.92,0.16,0.10),(0.14,0,0.0),(0.12,0,0.0),45,3.2, dict(rot=0, keyx=(0.3,-0.3))),
 ('F',60,(-1.50,0.0,0.005),(-1.12,0.0,0.012),(0.0,0,0.0),(0.0,0,0.0),70,4.0, dict(rot=0, keyx=(-0.3,0.3))),
 ('G',84,orbit(30,1.30,0.30),orbit(26,1.75,0.42),(0.0,0,0.0),(0.03,0,-0.02),35,5.0, dict(rot=0, energy=dict(key=(1.0,0.0),top=(1.0,0.0),rimL=(1.0,1.0),rimR=(1.0,0.9)), keyx=(0.2,0.0))),
]
def ease(t): return t*t*(3-2*t)
def lerp(a,b,t): return tuple(a[i]+(b[i]-a[i])*t for i in range(len(a)))
keyhome=Vector(L['key'].location)
for name,n,c0,c1,t0,t1,lens,fs,ex in SH:
    if only and name not in only: continue
    cd.lens=lens; cd.dof.aperture_fstop=fs
    tc=cam.constraints[0]; tc.mute=(name=='D'); cam.rotation_euler=(0,0,0)
    frames=range(n) if mode=='final' else [0,n-1]
    for f in frames:
        t=f/(n-1); e=ease(t) if name!='A' else t
        # gentle linear-ish drift w/ ease
        e=0.15*t+0.85*ease(t)
        cam.location=lerp(c0,c1,e); tgt.location=lerp(t0,t1,e)
        if name=='D':
            cam.location=(cam.location[0]+0.0001,cam.location[1],cam.location[2])
        r=ex.get('rot',0)
        ac.rotation_euler=(0,0,math.radians(r[0]+(r[1]-r[0])*e) if isinstance(r,tuple) else 0)
        kx=ex.get('keyx',(0,0)); L['key'].location=(keyhome.x+kx[0]+(kx[1]-kx[0])*t, keyhome.y, keyhome.z)
        en=ex.get('energy',{})
        for k,lt in L.items():
            a,b=en.get(k,(1,1)); lt.data.energy=base[k]*(a+(b-a)*ease(t))
        sc.render.filepath=f'{OUT}/{name}_{f:04d}.png'
        t_=time.time(); bpy.ops.render.render(write_still=True); print('F',name,f,round(time.time()-t_,1),flush=True)
