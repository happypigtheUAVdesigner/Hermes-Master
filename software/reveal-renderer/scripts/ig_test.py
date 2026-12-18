import sys, os, math
sys.path.insert(0, '/Users/jayden/Talaria/HermesReveal/scripts')
sys.argv = [sys.argv[0], '--', 'final']
import bpy
import film
from mathutils import Vector
film.RES = (108, 135)
OUT = film.BASE + '/igtest'; os.makedirs(OUT, exist_ok=True)
only = os.environ.get('ONLY', '').split(',') if os.environ.get('ONLY') else None
def shoot(name):
    bpy.context.scene.render.filepath = f'{OUT}/{name}.png'
    bpy.ops.render.render(write_still=True); print('S', name, flush=True)
def studio(name, cam, tgt, lens, fs, rot=0, top=False):
    d = film.build_studio(); bpy.context.scene.cycles.samples = 2
    d['cam'].location = cam; d['tgt'].location = tgt; d['cam'].data.lens = lens; d['cam'].data.dof.aperture_fstop = fs
    d['rig'].rotation_euler = (0, 0, math.radians(rot))
    if top:
        d['cam'].constraints[0].mute = True; d['cam'].rotation_euler = (0, 0, 0)
        d['L']['top'].data.energy *= 0.05; d['L']['key'].data.energy *= 0.35
    shoot(name)
def ocean(name, sun, off, lens, fs):
    rig, ac, sea = film.build_ocean(sun_az_deg=sun, n=2); bpy.context.scene.cycles.samples = 2
    bpy.context.scene.render.use_motion_blur = False
    rig.location = (60, 0, 2.3); rig.rotation_euler = film.wobble(10, 2)
    cam = film.make_camera(lens, fs, rig); film.track(cam, rig)
    cam.location = Vector(rig.location) + Vector(off)
    bpy.context.scene.frame_set(0); shoot(name)
J = {
  'cover': lambda: ocean('cover', 62, (-0.80, -1.05, 0.10), 30, 4.0),
  'record': lambda: ocean('record', 196, (1.55, 0.55, 0.22), 30, 4.0),
  'top': lambda: studio('top', (0, 0, 1.75), (0, 0, 0), 50, 6.0, rot=-90, top=True),
  'rear': lambda: studio('rear', film.orbit(-140, 0.85, 0.16, 0.1), (0.10, 0, 0.03), 45, 4.0),
  'head': lambda: studio('head', (-1.35, 0, 0.01), (0, 0, 0.04), 90, 5.0),
  'nose': lambda: studio('nose', (-0.66, -0.30, 0.03), (-0.22, 0, 0.02), 85, 2.8),
}
for k, fn in J.items():
    if only and k not in only: continue
    fn()
print('IG DONE', flush=True)
