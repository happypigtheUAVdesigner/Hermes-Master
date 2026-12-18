import sys, time, math; sys.path.insert(0,'/Users/jayden/Talaria/HermesReveal/scripts')
import bpy, scene
mode=sys.argv[sys.argv.index('--')+1]
only=sys.argv[sys.argv.index('--')+2].split(',') if len(sys.argv)>sys.argv.index('--')+2 else None
res=(1080,1350) if mode=='final' else (360,450)
d=scene.build(res=res, samples=28 if mode=='final' else 6)
cam=d['cam']; tgt=d['tgt']; ac=d['ac']; cd=cam.data; key=d['key']
def orbit(deg,r,z,cx=0.0): a=math.radians(deg); return (cx-r*math.cos(a), -r*math.sin(a), z)
# name, cam, tgt, lens, fstop, aircraft z-rot, cam roll(top only), key dx, energies
V={
 'cover':(orbit(30,1.0,0.03),(0.0,0,0.08),45,4.0,0,None,0.3,{}),
 'side':((0.0,-1.25,0.02),(0.0,0,0.07),42,5.6,0,None,0.0,{}),
 'top':((0,0,1.75),(0,0,0),50,6.0,-90,'top',0.0,{'top':0.05,'key':0.35}),
 'rear':(orbit(-140,0.85,0.16,0.1),(0.10,0,0.03),45,4.0,0,None,-0.2,{}),
 'head':((-1.35,0,0.01),(0,0,0.04),90,5.0,0,None,0.0,{}),
 'nose':((-0.66,-0.30,0.03),(-0.22,0,0.02),85,2.8,0,None,-0.5,{'key':0.6,'top':0.3}),
}
base={k:d[k].data.energy for k in ('key','rimL','rimR','top')}
kh=tuple(key.location)
for n,(c,t,lens,fs,rot,roll,kdx,en) in V.items():
    if only and n not in only: continue
    cam.location=c; tgt.location=t; cd.lens=lens; cd.dof.aperture_fstop=fs
    cam.constraints[0].mute=(roll=='top'); cam.rotation_euler=(0,0,0)
    ac.rotation_euler=(0,0,math.radians(rot))
    key.location=(kh[0]+kdx,kh[1],kh[2])
    for k in base: d[k].data.energy=base[k]*en.get(k,1)
    bpy.context.scene.render.filepath=f'/Users/jayden/Talaria/HermesReveal/ig/{mode}_{n}.png'
    t0=time.time(); bpy.ops.render.render(write_still=True); print('S',n,round(time.time()-t0,1),flush=True)
