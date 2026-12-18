"""Hermes Spearhead 3.0 — photoreal reveal. Run: Blender -b --factory-startup -P film.py -- <preview|final> [SHOTS]"""
import bpy, math, sys, os, time
import numpy as np
from mathutils import Vector, Quaternion, Euler

BASE = '/Users/jayden/Talaria/HermesReveal'
STL = BASE + '/spearhead3.stl'
HDRI_SKY = BASE + '/hdri/belfast_sunset_puresky_4k.hdr'
HDRI_STUDIO = BASE + '/hdri/studio_small_09_4k.hdr'
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['preview']
MODE = argv[0]
ONLY = argv[1].split(',') if len(argv) > 1 else None
FINAL = MODE == 'final'
OUT = BASE + ('/final' if FINAL else '/frames')
os.makedirs(OUT, exist_ok=True)
RES = (1600, 670) if FINAL else (960, 402)
FPS = 24

# ------------------------------------------------------------------ helpers
def reset():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.worlds, bpy.data.actions):
        for b in list(coll):
            if b.users == 0: coll.remove(b)

def render_setup(samples, mblur):
    sc = bpy.context.scene
    r = sc.render
    r.engine = 'CYCLES'; r.resolution_x, r.resolution_y = RES; r.resolution_percentage = 100
    r.fps = FPS; r.use_persistent_data = True
    r.use_motion_blur = mblur; r.motion_blur_shutter = 0.5
    r.image_settings.file_format = 'PNG'; r.image_settings.color_depth = '16'
    c = sc.cycles
    c.samples = samples; c.use_adaptive_sampling = True; c.adaptive_threshold = 0.015
    c.use_denoising = True
    try: c.denoiser = 'OPENIMAGEDENOISE'
    except Exception: pass
    c.max_bounces = 8; c.glossy_bounces = 4; c.transmission_bounces = 4; c.volume_bounces = 0
    c.caustics_reflective = False; c.caustics_refractive = False
    c.blur_glossy = 1.0
    c.volume_step_rate = 2.0
    c.device = 'GPU'
    pr = bpy.context.preferences.addons['cycles'].preferences
    pr.compute_device_type = 'METAL'; pr.get_devices()
    for dv in pr.devices: dv.use = True
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Medium High Contrast'
    sc.view_settings.exposure = 0.0

def paint_material():
    """Matte black: no metal, no clear coat; fine powder texture and a faint grazing sheen."""
    m = bpy.data.materials.new('HermesMatteBlack'); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; Lk = nt.links
    b = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    b.inputs['Base Color'].default_value = (0.016, 0.016, 0.018, 1)
    b.inputs['Metallic'].default_value = 0.0
    b.inputs['Specular IOR Level'].default_value = 0.45
    b.inputs['Coat Weight'].default_value = 0.0
    b.inputs['Sheen Weight'].default_value = 0.2; b.inputs['Sheen Roughness'].default_value = 0.35
    b.inputs['Sheen Tint'].default_value = (0.55, 0.57, 0.6, 1)
    # roughness breakup (handling marks)
    n1 = N.new('ShaderNodeTexNoise'); n1.inputs['Scale'].default_value = 14; n1.inputs['Detail'].default_value = 8
    mr = N.new('ShaderNodeMapRange'); mr.inputs['To Min'].default_value = 0.52; mr.inputs['To Max'].default_value = 0.68
    Lk.new(tc.outputs['Object'], n1.inputs['Vector']); Lk.new(n1.outputs['Fac'], mr.inputs['Value'])
    Lk.new(mr.outputs['Result'], b.inputs['Roughness'])
    # fine powder-coat grain + bevelled edges
    n2 = N.new('ShaderNodeTexNoise'); n2.inputs['Scale'].default_value = 2500; n2.inputs['Detail'].default_value = 1
    Lk.new(tc.outputs['Object'], n2.inputs['Vector'])
    bev = N.new('ShaderNodeBevel'); bev.samples = 8; bev.inputs['Radius'].default_value = 0.0015
    bump = N.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 0.06; bump.inputs['Distance'].default_value = 0.00005
    Lk.new(n2.outputs['Fac'], bump.inputs['Height']); Lk.new(bev.outputs['Normal'], bump.inputs['Normal'])
    Lk.new(bump.outputs['Normal'], b.inputs['Normal'])
    return m

def load_drone():
    bpy.ops.wm.stl_import(filepath=STL, global_scale=0.001)
    ac = bpy.context.selected_objects[0]; ac.name = 'Hermes'
    me = ac.data; me.shade_smooth()
    try: me.set_sharp_from_angle(angle=math.radians(35))
    except Exception: pass
    ac.location = (-0.333, 0, 0)
    bpy.ops.object.transform_apply(location=True)
    me.materials.append(paint_material())
    # rig: empty carries flight path, drone parented for attitude wobble
    rig = bpy.data.objects.new('Rig', None); bpy.context.scene.collection.objects.link(rig)
    ac.parent = rig
    return rig, ac

def world_env(path, strength, rot_z=0.0, camera_black=False, haze=0.0, haze_color=(1, 1, 1), aniso=0.6):
    w = bpy.data.worlds.new('W'); bpy.context.scene.world = w; w.use_nodes = True
    nt = w.node_tree; N = nt.nodes; Lk = nt.links
    bg = N['Background']; out = N['World Output']
    tc = N.new('ShaderNodeTexCoord'); mp = N.new('ShaderNodeMapping')
    mp.inputs['Rotation'].default_value = (0, 0, rot_z)
    env = N.new('ShaderNodeTexEnvironment'); env.image = bpy.data.images.load(path, check_existing=True)
    Lk.new(tc.outputs['Generated'], mp.inputs['Vector']); Lk.new(mp.outputs['Vector'], env.inputs['Vector'])
    Lk.new(env.outputs['Color'], bg.inputs['Color']); bg.inputs['Strength'].default_value = strength
    if camera_black:
        lp = N.new('ShaderNodeLightPath'); mix = N.new('ShaderNodeMixShader'); blk = N.new('ShaderNodeBackground')
        blk.inputs['Color'].default_value = (0.0015, 0.0015, 0.0018, 1)
        Lk.new(lp.outputs['Is Camera Ray'], mix.inputs['Fac'])
        Lk.new(bg.outputs[0], mix.inputs[1]); Lk.new(blk.outputs[0], mix.inputs[2])
        Lk.new(mix.outputs[0], out.inputs['Surface'])
    if haze > 0:
        v = N.new('ShaderNodeVolumePrincipled')
        v.inputs['Density'].default_value = haze; v.inputs['Anisotropy'].default_value = aniso
        v.inputs['Color'].default_value = (*haze_color, 1)
        Lk.new(v.outputs[0], out.inputs['Volume'])
    return env

def sun_azimuth_elev(path):
    """Brightest pixel of an equirect HDRI -> (azimuth, elevation) in Blender world space (no rotation)."""
    img = bpy.data.images.load(path, check_existing=True)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32); img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4); lum = px[..., 0] * 0.2126 + px[..., 1] * 0.7152 + px[..., 2] * 0.0722
    y, x = np.unravel_index(np.argmax(lum), lum.shape)
    u = (x + 0.5) / w; v = (y + 0.5) / h
    phi = (u - 0.5) * 2 * math.pi; theta = (v - 0.5) * math.pi
    d = Vector((-math.cos(phi) * math.cos(theta), -math.sin(phi) * math.cos(theta), math.sin(theta)))
    return math.atan2(d.y, d.x), theta

def make_camera(lens, fstop, focus_obj=None):
    cd = bpy.data.cameras.new('Cam'); cam = bpy.data.objects.new('Cam', cd)
    bpy.context.scene.collection.objects.link(cam); bpy.context.scene.camera = cam
    cd.lens = lens; cd.sensor_width = 36; cd.clip_start = 0.02; cd.clip_end = 3000
    cd.dof.use_dof = True; cd.dof.aperture_fstop = fstop; cd.dof.aperture_blades = 7
    if focus_obj: cd.dof.focus_object = focus_obj
    return cam

def track(cam, target):
    t = cam.constraints.new('TRACK_TO'); t.target = target; t.track_axis = 'TRACK_NEGATIVE_Z'; t.up_axis = 'UP_Y'

def shake(f, amp, seed=0, speed=1.0):
    t = f / FPS * speed
    def s(k): return sum(math.sin(t * fr + seed * 1.7 + k * 2.3 + i) / (i + 1) for i, fr in enumerate((1.3, 2.9, 6.1, 11.7)))
    return Vector((s(0), s(1), s(2))) * amp

def ease(t): t = min(max(t, 0), 1); return t * t * (3 - 2 * t)
def drift(t): return 0.15 * t + 0.85 * ease(t)

def key_obj(o, f, rot=True):
    o.keyframe_insert('location', frame=f)
    if rot: o.keyframe_insert('rotation_euler', frame=f)

def render_shot(name, n):
    sc = bpy.context.scene
    frames = range(min(n, int(os.environ.get('MAXF', n))) if name != 'G' else n) if FINAL else ([n // 2] if os.environ.get('MID') else sorted({0, n // 2, n - 1}))
    for f in frames:
        if FINAL and os.path.exists(f'{OUT}/{name}_{f:04d}.png') and os.environ.get('RESUME'):
            continue
        sc.frame_set(f)
        if os.environ.get('DBG'):
            for o in sc.objects:
                info = o.data.energy if o.type == 'LIGHT' else [ms.name for ms in getattr(o.data, 'materials', [])] if o.data else ''
                print('DBG', o.name, o.type, info, tuple(round(x, 2) for x in o.location), flush=True)
            print('DBG view', sc.view_settings.view_transform, sc.view_settings.look, sc.view_settings.exposure, sc.cycles.samples, flush=True)
        sc.render.filepath = f'{OUT}/{name}_{f:04d}.png'
        t0 = time.time(); bpy.ops.render.render(write_still=True)
        print('F', name, f, round(time.time() - t0, 1), flush=True)

# ------------------------------------------------------------------ studio
def build_studio(haze=None):
    if haze is None: haze = float(os.environ.get('STUDIO_HAZE', '0.0035'))
    reset()
    sc = bpy.context.scene
    render_setup(samples=int(os.environ.get('S_STUDIO', 40)), mblur=False)
    rig, ac = load_drone()
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, -0.16))
    fl = bpy.context.object; fm = bpy.data.materials.new('Floor'); fm.use_nodes = True
    fb = fm.node_tree.nodes['Principled BSDF']
    fb.inputs['Base Color'].default_value = (0.004, 0.004, 0.0045, 1); fb.inputs['Roughness'].default_value = 0.55
    fb.inputs['Specular IOR Level'].default_value = 0.12
    # subtle concrete breakup
    N = fm.node_tree.nodes; Lk = fm.node_tree.links
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 6; nz.inputs['Detail'].default_value = 12
    mr = N.new('ShaderNodeMapRange'); mr.inputs['To Min'].default_value = 0.45; mr.inputs['To Max'].default_value = 0.75
    Lk.new(nz.outputs['Fac'], mr.inputs['Value']); Lk.new(mr.outputs['Result'], fb.inputs['Roughness'])
    fl.data.materials.append(fm)
    img = bpy.data.images.load(HDRI_STUDIO, check_existing=True)
    px = np.empty(img.size[0] * img.size[1] * 4, np.float32); img.pixels.foreach_get(px)
    mean = float((px.reshape(-1, 4)[:, :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean())
    st = float(os.environ.get('STUDIO_ENV', '0.012')) / max(mean, 1e-6)
    print('STUDIO hdri mean', mean, 'strength', st, flush=True)
    world_env(HDRI_STUDIO, st, camera_black=True, haze=haze, aniso=0.5)
    def area(name, loc, size, power, color, sy, spread):
        L = bpy.data.lights.new(name, 'AREA'); L.energy = power * float(os.environ.get('LIGHT_K', '0.02')); L.size = size; L.color = color
        L.shape = 'RECTANGLE'; L.size_y = sy; L.spread = math.radians(spread)
        o = bpy.data.objects.new(name, L); sc.collection.objects.link(o); o.location = loc
        t = o.constraints.new('TRACK_TO'); t.target = rig; t.track_axis = 'TRACK_NEGATIVE_Z'; t.up_axis = 'UP_Y'
        return o
    lights = dict(
        key=area('Key', (0.5, -0.9, 1.3), 1.0, 70, (1, 0.96, 0.92), 0.3, 40),
        rimL=area('RimL', (-1.3, 1.1, 0.75), 0.12, 650, (0.72, 0.84, 1.0), 1.0, 70),
        rimR=area('RimR', (1.4, 0.9, 0.7), 0.12, 520, (1, 0.93, 0.86), 1.0, 70),
        top=area('Top', (0, 0, 1.8), 1.6, 40, (1, 1, 1), 0.08, 25))
    tgt = bpy.data.objects.new('Tgt', None); sc.collection.objects.link(tgt)
    cam = make_camera(50, 4, tgt); track(cam, tgt)
    return dict(rig=rig, ac=ac, cam=cam, tgt=tgt, L=lights)

def orbit(deg, r, z, cx=0.0):
    a = math.radians(deg); return (cx - r * math.cos(a), -r * math.sin(a), z)

STUDIO = {
    # name: frames, cam0, cam1, tgt0, tgt1, lens, fstop, extra
    'A': (72, (-0.80, -0.36, 0.035), (-0.76, -0.33, 0.045), (-0.24, 0, 0.0), (-0.18, 0, 0.0), 85, 3.5,
          dict(energy=dict(key=(0.0, 0.9), rimL=(0.3, 1.0), rimR=(0.0, 0.6), top=(0, 0.3)), keyx=(-0.9, 0.4))),
    'B': (72, (-0.30, -1.55, 0.00), (0.12, -1.55, 0.02), (-0.30, 0, 0.0), (0.12, 0, 0.0), 50, 4.0, dict(keyx=(0.2, -0.2))),
    'D': (73, (0.0, 0.0, 1.95), (0.0, 0.0, 1.80), (0, 0, 0), (0, 0, 0), 50, 6.0,
          dict(rot=(-10, -1), top_view=True, energy=dict(top=(0.05, 0.05), key=(0.35, 0.35)), keyx=(-0.4, 0.4))),
    'F': (73, (-1.50, 0.0, 0.005), (-1.12, 0.0, 0.012), (0, 0, 0), (0, 0, 0), 70, 4.0, dict(keyx=(-0.3, 0.3))),
}

def run_studio(name):
    n, c0, c1, t0, t1, lens, fs, ex = STUDIO[name]
    d = build_studio()
    cam, tgt, rig, L = d['cam'], d['tgt'], d['rig'], d['L']
    cam.data.lens = lens; cam.data.dof.aperture_fstop = fs
    base = {k: v.data.energy for k, v in L.items()}
    kh = Vector(L['key'].location)
    if ex.get('top_view'):
        cam.constraints[0].mute = True; cam.rotation_euler = (0, 0, 0)
    for f in range(n):
        t = f / (n - 1); e = drift(t)
        cam.location = [c0[i] + (c1[i] - c0[i]) * e for i in range(3)]
        tgt.location = [t0[i] + (t1[i] - t0[i]) * e for i in range(3)]
        r = ex.get('rot', (0, 0)); rig.rotation_euler = (0, 0, math.radians(r[0] + (r[1] - r[0]) * e))
        kx = ex.get('keyx', (0, 0)); L['key'].location = (kh.x + kx[0] + (kx[1] - kx[0]) * t, kh.y, kh.z)
        for k, lt in L.items():
            a, b = ex.get('energy', {}).get(k, (1, 1)); lt.data.energy = base[k] * (a + (b - a) * ease(t))
            lt.data.keyframe_insert('energy', frame=f); key_obj(lt, f, rot=False)
        key_obj(cam, f); key_obj(tgt, f, rot=False); key_obj(rig, f)
    render_shot(name, n)

# ------------------------------------------------------------------ ocean
SUN_AZ, SUN_EL = None, None
def build_ocean(sun_az_deg, n, haze=0.00015):
    """sun_az_deg: where the sun should sit (world azimuth, degrees). Drone flies toward -X."""
    global SUN_AZ, SUN_EL
    reset()
    sc = bpy.context.scene
    render_setup(samples=int(os.environ.get('S_OCEAN', 56)), mblur=True)
    sc.render.motion_blur_shutter = 0.3
    sc.frame_start, sc.frame_end = 0, n - 1
    if SUN_AZ is None: SUN_AZ, SUN_EL = sun_azimuth_elev(HDRI_SKY); print('SUN el deg', math.degrees(SUN_EL), flush=True)
    rot = math.radians(sun_az_deg) - SUN_AZ
    world_env(HDRI_SKY, 1.0, rot_z=-rot)
    sl = bpy.data.lights.new('Sun', 'SUN'); sl.energy = float(os.environ.get('SUN_E', 3.0))
    sl.color = (1.0, 0.70, 0.45); sl.angle = math.radians(0.9)
    so = bpy.data.objects.new('Sun', sl); sc.collection.objects.link(so)
    az = math.radians(sun_az_deg); el = math.radians(3.5)
    dvec = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    so.rotation_euler = dvec.to_track_quat('Z', 'Y').to_euler()
    # bounded aerial-perspective haze (a world volume is infinite and would black out the sky)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(20, 0, 150)); hz = bpy.context.object; hz.name = 'Haze'
    hz.scale = (3000, 3000, 300)
    hm = bpy.data.materials.new('Haze'); hm.use_nodes = True
    hm.node_tree.nodes.remove(hm.node_tree.nodes['Principled BSDF'])
    v = hm.node_tree.nodes.new('ShaderNodeVolumePrincipled')
    v.inputs['Density'].default_value = haze; v.inputs['Anisotropy'].default_value = 0.7
    v.inputs['Color'].default_value = (0.86, 0.9, 0.97, 1)
    hm.node_tree.links.new(v.outputs[0], hm.node_tree.nodes['Material Output'].inputs['Volume'])
    hz.data.materials.append(hm)
    hz.visible_shadow = False
    # sea
    bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 0))
    sea = bpy.context.object; sea.name = 'Sea'
    m = sea.modifiers.new('Ocean', 'OCEAN')
    m.geometry_mode = 'GENERATE'; m.spatial_size = 60; m.repeat_x = m.repeat_y = 10
    m.resolution = 12 if FINAL else 8; m.viewport_resolution = 4
    m.wave_scale = 0.9; m.choppiness = 1.15; m.wind_velocity = 10; m.wave_alignment = 0.4; m.random_seed = 7
    m.use_normals = True; m.use_foam = True; m.foam_layer_name = 'foam'; m.foam_coverage = 0.25
    for f in range(n):
        m.time = 1.0 + f / FPS; m.keyframe_insert('time', frame=f)
    # centre the generated tile on the flight corridor
    dg = bpy.context.evaluated_depsgraph_get(); ev = sea.evaluated_get(dg)
    xs = [v[0] for v in ev.bound_box]; ys = [v[1] for v in ev.bound_box]
    sea.location = (20 - (min(xs) + max(xs)) / 2, -(min(ys) + max(ys)) / 2, 0)
    print('SEA bbox', min(xs), max(xs), min(ys), max(ys), 'verts', len(ev.data.vertices), flush=True)
    wm = bpy.data.materials.new('Sea'); wm.use_nodes = True
    N = wm.node_tree.nodes; Lk = wm.node_tree.links; b = N['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.004, 0.018, 0.022, 1)
    b.inputs['Roughness'].default_value = 0.06; b.inputs['IOR'].default_value = 1.333
    # capillary ripples + chop that the simulation grid can't resolve
    tcw = N.new('ShaderNodeTexCoord')
    r1 = N.new('ShaderNodeTexNoise'); r1.inputs['Scale'].default_value = 0.9; r1.inputs['Detail'].default_value = 10; r1.inputs['Roughness'].default_value = 0.62
    wv = N.new('ShaderNodeTexWave'); wv.inputs['Scale'].default_value = 0.35; wv.inputs['Distortion'].default_value = 9; wv.inputs['Detail'].default_value = 6
    r2 = N.new('ShaderNodeTexNoise'); r2.inputs['Scale'].default_value = 9; r2.inputs['Detail'].default_value = 6; r2.inputs['Roughness'].default_value = 0.7
    Lk.new(tcw.outputs['Object'], r2.inputs['Vector'])
    mx2 = N.new('ShaderNodeMath'); mx2.operation = 'MULTIPLY_ADD'; mx2.inputs[1].default_value = 0.35
    mxh = N.new('ShaderNodeMath'); mxh.operation = 'ADD'
    Lk.new(tcw.outputs['Object'], r1.inputs['Vector']); Lk.new(tcw.outputs['Object'], wv.inputs['Vector'])
    Lk.new(r1.outputs['Fac'], mxh.inputs[0]); Lk.new(wv.outputs['Fac'], mxh.inputs[1]); Lk.new(r2.outputs['Fac'], mx2.inputs[0]); Lk.new(mxh.outputs[0], mx2.inputs[2])
    bw = N.new('ShaderNodeBump'); bw.inputs['Strength'].default_value = 0.8; bw.inputs['Distance'].default_value = 0.05
    Lk.new(mx2.outputs[0], bw.inputs['Height']); Lk.new(bw.outputs['Normal'], b.inputs['Normal'])
    b.inputs['Specular IOR Level'].default_value = 0.5
    attr = N.new('ShaderNodeAttribute'); attr.attribute_name = 'foam'
    cr = N.new('ShaderNodeMapRange'); cr.inputs['From Min'].default_value = 0.35; cr.inputs['From Max'].default_value = 0.9
    foam = N.new('ShaderNodeBsdfPrincipled'); foam.inputs['Base Color'].default_value = (0.75, 0.78, 0.8, 1); foam.inputs['Roughness'].default_value = 0.6
    mix = N.new('ShaderNodeMixShader')
    Lk.new(attr.outputs['Fac'], cr.inputs['Value']); Lk.new(cr.outputs['Result'], mix.inputs['Fac'])
    Lk.new(b.outputs[0], mix.inputs[1]); Lk.new(foam.outputs[0], mix.inputs[2])
    Lk.new(mix.outputs[0], N['Material Output'].inputs['Surface'])
    sea.data.materials.append(wm)
    bpy.ops.mesh.primitive_plane_add(size=30000, location=(0, 0, -0.9))
    far = bpy.context.object; far.name = 'FarSea'; far.data.materials.append(wm)
    rig, ac = load_drone()
    return rig, ac, sea

def wobble(f, seed):
    t = f / FPS
    return Euler((math.radians(1.6 * math.sin(t * 2.1 + seed) + 0.6 * math.sin(t * 5.3)),
                  math.radians(0.8 * math.sin(t * 1.7 + seed * 2)),
                  math.radians(0.5 * math.sin(t * 1.3 + seed))))

def run_ocean(name):
    if name == 'C':   # air-to-air chase, front three-quarter, sun behind the drone
        n, V, alt = 72, 45.0, 2.4
        rig, ac, sea = build_ocean(sun_az_deg=60, n=n)
        cam = make_camera(38, 4.0, rig); track(cam, rig)
        for f in range(n):
            t = f / (n - 1); e = drift(t)
            p = Vector((140 - V * f / FPS, 0, alt + 0.15 * math.sin(f / FPS * 1.4)))
            rig.location = p; rig.rotation_euler = wobble(f, 1)
            off = Vector((-1.05, -1.35, 0.14)).lerp(Vector((-0.66, -1.0, 0.05)), e)
            cam.location = p + off + shake(f, 0.006, 1)
            key_obj(rig, f); key_obj(cam, f, rot=False)
    elif name == 'E':  # rear chase toward the sunset
        n, V, alt = 73, 45.0, 2.0
        rig, ac, sea = build_ocean(sun_az_deg=196, n=n)
        cam = make_camera(45, 4.0, rig); track(cam, rig)
        for f in range(n):
            t = f / (n - 1); e = drift(t)
            p = Vector((120 - V * f / FPS, 0, alt + 0.1 * math.sin(f / FPS * 1.1)))
            rig.location = p; rig.rotation_euler = wobble(f, 4)
            off = Vector((1.9, 0.75, 0.30)).lerp(Vector((1.45, 0.45, 0.18)), e)
            cam.location = p + off + shake(f, 0.006, 3)
            key_obj(rig, f); key_obj(cam, f, rot=False)
    elif name == 'G':  # low flyby past a fixed camera, then away into the sun
        n, V, alt = 163, 24.0, 1.9
        rig, ac, sea = build_ocean(sun_az_deg=182, n=n)
        cam = make_camera(35, 5.6, rig); track(cam, rig)
        cam_pos = Vector((0.0, -1.9, 1.55))
        for f in range(n):
            x = V * (53 - f) / FPS      # closest pass at frame 53 (on the bar line at 109 BPM)
            p = Vector((x, 0, alt + 0.06 * math.sin(f / FPS * 2)))
            rig.location = p; rig.rotation_euler = wobble(f, 6)
            cam.location = cam_pos + shake(f, 0.004, 5, 0.7)
            key_obj(rig, f); key_obj(cam, f, rot=False)
    render_shot(name, n)

ORDER = ['A', 'B', 'C', 'D', 'E', 'F', 'G']
for s in (ORDER if __name__ == '__main__' else []):
    if ONLY and s not in ONLY: continue
    (run_studio if s in STUDIO else run_ocean)(s)
print('ALL DONE', flush=True)
