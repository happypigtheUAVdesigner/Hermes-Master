"""Hermes & Perseus spec film. Run: Blender -b --factory-startup -P scripts/spec.py -- <preview|final> SHOT[,SHOT]"""
import sys, os, math, random
sys.path.insert(0, '/Users/jayden/Talaria/HermesReveal/scripts')
_argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['preview']
MODE = _argv[0]; SHOTS = _argv[1].split(',') if len(_argv) > 1 else []
sys.argv = [sys.argv[0], '--', MODE]
import bpy, bmesh
import numpy as np
from mathutils import Vector, Euler, Matrix
from mathutils.bvhtree import BVHTree
import film
FINAL = MODE == 'final'
film.FINAL = FINAL
film.RES = (1600, 670) if FINAL else (800, 335)
film.OUT = film.BASE + ('/spec/final' if FINAL else '/spec/preview')
os.makedirs(film.OUT, exist_ok=True)
FPS = 24
BAR = 60 / 109 * 4 * FPS          # 52.84 frames per bar at 109 BPM

def emission_mat(name, color, strength):
    m = bpy.data.materials.new(name); m.use_nodes = True
    N = m.node_tree.nodes; N.remove(N['Principled BSDF'])
    e = N.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (*color, 1); e.inputs['Strength'].default_value = strength
    m.node_tree.links.new(e.outputs[0], N['Material Output'].inputs['Surface'])
    return m, e

# ------------------------------------------------------------------ WIND TUNNEL
def streamlines(ac, n_y=27, n_z=11, x0=-0.75, x1=0.95, step=0.004, clear=0.016):
    dg = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(ac, dg)
    mw = ac.matrix_world
    lines = []
    rnd = random.Random(3)
    seeds = []
    for zz in (-0.035, 0.012, 0.05):                      # three horizontal smoke sheets
        for iy in range(17):
            seeds.append((-0.32 + 0.64 * iy / 16 + rnd.uniform(-0.003, 0.003), zz))
    for k in range(14):                                   # a ring around the fuselage axis
        a = 2 * math.pi * k / 14
        seeds.append((0.075 * math.cos(a), 0.075 * math.sin(a) + 0.005))
    for (y, z) in seeds:
            p = Vector((x0, y, z)); pts = [p.copy()]
            while p.x < x1:
                q = p + Vector((step, 0, 0))
                loc, nrm, idx, d = bvh.find_nearest(q)
                if loc is not None and d < clear:
                    nrm = nrm.normalized()
                    if (q - loc).dot(nrm) < 0: nrm = -nrm
                    q = loc + nrm * clear
                    q.x = max(q.x, p.x + step * 0.25)
                elif loc is not None and d > 0.06:
                    q.y += (y - q.y) * 0.004; q.z += (z - q.z) * 0.004
                pts.append(q.copy()); p = q
            lines.append(pts[::2])
    cu = bpy.data.curves.new('Stream', 'CURVE'); cu.dimensions = '3D'
    cu.bevel_depth = 0.0004; cu.bevel_resolution = 1
    for pts in lines:
        sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
        for i, v in enumerate(pts): sp.points[i].co = (v.x, v.y, v.z, 1)
    ob = bpy.data.objects.new('Stream', cu); bpy.context.scene.collection.objects.link(ob)
    # emission: faint line + bright pulses travelling downstream (+X), brighter near the body
    m = bpy.data.materials.new('StreamGlow'); m.use_nodes = True
    N = m.node_tree.nodes; L = m.node_tree.links; N.remove(N['Principled BSDF'])
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    tval = N.new('ShaderNodeValue'); tval.name = 'TIME'
    sub = N.new('ShaderNodeMath'); sub.operation = 'SUBTRACT'; L.new(sep.outputs['X'], sub.inputs[0]); L.new(tval.outputs[0], sub.inputs[1])
    div = N.new('ShaderNodeMath'); div.operation = 'DIVIDE'; div.inputs[1].default_value = 0.42; L.new(sub.outputs[0], div.inputs[0])
    fr = N.new('ShaderNodeMath'); fr.operation = 'FRACT'; L.new(div.outputs[0], fr.inputs[0])
    pw = N.new('ShaderNodeMath'); pw.operation = 'POWER'; pw.inputs[1].default_value = 22; L.new(fr.outputs[0], pw.inputs[0])
    st = N.new('ShaderNodeMath'); st.operation = 'MULTIPLY_ADD'; st.inputs[1].default_value = 7.0; st.inputs[2].default_value = 0.22
    L.new(pw.outputs[0], st.inputs[0])
    # fade the ends of the tunnel
    ax = N.new('ShaderNodeMath'); ax.operation = 'ABSOLUTE'; L.new(sep.outputs['X'], ax.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.95; mr.inputs['From Max'].default_value = 0.55
    L.new(ax.outputs[0], mr.inputs['Value'])
    mul = N.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; L.new(st.outputs[0], mul.inputs[0]); L.new(mr.outputs['Result'], mul.inputs[1])
    em = N.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (0.78, 0.88, 1.0, 1)
    L.new(mul.outputs[0], em.inputs['Strength']); L.new(em.outputs[0], N['Material Output'].inputs['Surface'])
    cu.materials.append(m)
    return ob, tval

def pressure_glow(ac):
    """Add a faint stagnation glow (where the flow rams the surface) to the matte-black paint."""
    m = ac.data.materials[0]; N = m.node_tree.nodes; L = m.node_tree.links
    b = N['Principled BSDF']
    geo = N.new('ShaderNodeNewGeometry')
    dot = N.new('ShaderNodeVectorMath'); dot.operation = 'DOT_PRODUCT'; dot.inputs[1].default_value = (-1, 0, 0)
    L.new(geo.outputs['Normal'], dot.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.55; mr.inputs['From Max'].default_value = 1.0
    mr.inputs['To Max'].default_value = 1.4
    L.new(dot.outputs['Value'], mr.inputs['Value'])
    b.inputs['Emission Color'].default_value = (0.75, 0.86, 1.0, 1)
    L.new(mr.outputs['Result'], b.inputs['Emission Strength'])

def build_tunnel():
    film.reset()
    sc = bpy.context.scene
    film.render_setup(samples=int(os.environ.get('S_TUN', 24)), mblur=False)
    rig, ac = film.load_drone()
    pressure_glow(ac)
    # world: black
    w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[0].default_value = (0.0008, 0.0009, 0.001, 1)
    # floor grid (emissive lines) + soft overhead strip lights
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, -0.32)); fl = bpy.context.object
    fm = bpy.data.materials.new('Grid'); fm.use_nodes = True
    N = fm.node_tree.nodes; L = fm.node_tree.links; b = N['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.003, 0.003, 0.0035, 1); b.inputs['Roughness'].default_value = 0.7; b.inputs['Specular IOR Level'].default_value = 0.15
    tc = N.new('ShaderNodeTexCoord'); br = N.new('ShaderNodeTexBrick')
    br.inputs['Scale'].default_value = 1.0
    gm = N.new('ShaderNodeMapping'); gm.inputs['Scale'].default_value = (6, 12, 1)
    L.new(tc.outputs['Object'], gm.inputs['Vector'])
    wv = N.new('ShaderNodeTexWave'); wv2 = N.new('ShaderNodeTexWave')
    for t_, ax in ((wv, 'X'), (wv2, 'Y')):
        t_.wave_type = 'BANDS'; t_.bands_direction = ax; t_.inputs['Scale'].default_value = 1.6; t_.wave_profile = 'SAW'
        L.new(tc.outputs['Object'], t_.inputs['Vector'])
    mx = N.new('ShaderNodeMath'); mx.operation = 'MAXIMUM'
    r1 = N.new('ShaderNodeMath'); r1.operation = 'GREATER_THAN'; r1.inputs[1].default_value = 0.985
    r2 = N.new('ShaderNodeMath'); r2.operation = 'GREATER_THAN'; r2.inputs[1].default_value = 0.985
    L.new(wv.outputs['Fac'], r1.inputs[0]); L.new(wv2.outputs['Fac'], r2.inputs[0])
    L.new(r1.outputs[0], mx.inputs[0]); L.new(r2.outputs[0], mx.inputs[1])
    gs = N.new('ShaderNodeMath'); gs.operation = 'MULTIPLY'; gs.inputs[1].default_value = 0.06
    L.new(mx.outputs[0], gs.inputs[0])
    b.inputs['Emission Color'].default_value = (0.7, 0.8, 1.0, 1); L.new(gs.outputs[0], b.inputs['Emission Strength'])
    fl.data.materials.append(fm)
    for i, x in enumerate((-1.2, 0.0, 1.2)):
        Lt = bpy.data.lights.new(f'Strip{i}', 'AREA'); Lt.shape = 'RECTANGLE'; Lt.size = 0.05; Lt.size_y = 3.0
        Lt.energy = 6; Lt.color = (0.85, 0.92, 1.0)
        o = bpy.data.objects.new(f'Strip{i}', Lt); sc.collection.objects.link(o); o.location = (x, 0, 1.4)
        o.rotation_euler = (0, 0, math.radians(90))
    rim = bpy.data.lights.new('Rim', 'AREA'); rim.size = 0.1; rim.shape = 'RECTANGLE'; rim.size_y = 1.2; rim.energy = 22; rim.color = (0.8, 0.88, 1.0)
    ro = bpy.data.objects.new('Rim', rim); sc.collection.objects.link(ro); ro.location = (0.9, 0.9, 0.5)
    t = ro.constraints.new('TRACK_TO'); t.target = rig; t.track_axis = 'TRACK_NEGATIVE_Z'; t.up_axis = 'UP_Y'
    sl, tval = streamlines(ac)
    tgt = bpy.data.objects.new('Tgt', None); sc.collection.objects.link(tgt)
    cam = film.make_camera(52, 5.6, tgt); film.track(cam, tgt)
    return dict(rig=rig, ac=ac, cam=cam, tgt=tgt, tval=tval)

def shot_tunnel(name='W1', n=106):
    d = build_tunnel()
    cam, tgt, tval = d['cam'], d['tgt'], d['tval']
    for f in range(n):
        t = f / (n - 1); e = film.drift(t)
        a0, a1 = math.radians(28), math.radians(62)
        a = a0 + (a1 - a0) * e; r = 1.7 - 0.2 * e
        cam.location = (-r * math.cos(a), -r * math.sin(a), 0.36 - 0.14 * e)
        tgt.location = (0.02, 0, -0.01)
        tval.outputs[0].default_value = f / FPS * 1.2   # pulse speed (scene metres per second, slowed for readability)
        tval.outputs[0].keyframe_insert('default_value', frame=f)
        film.key_obj(cam, f); film.key_obj(tgt, f, rot=False)
    film.render_shot(name, n)

JOBS = {'W1': shot_tunnel}

# ================================================================== ENVIRONMENTS
H = film.BASE + '/hdri/'
PERSEUS_STL = os.environ.get('PERSEUS_STL', '')
_SUNCACHE = {}

def sky(path, sun_az_deg, energy=3.0, color=(1.0, 0.82, 0.62), min_el=3.0, strength=1.0):
    if path not in _SUNCACHE: _SUNCACHE[path] = film.sun_azimuth_elev(path)
    az0, el0 = _SUNCACHE[path]
    rot = math.radians(sun_az_deg) - az0
    film.world_env(path, strength, rot_z=-rot)
    sl = bpy.data.lights.new('Sun', 'SUN'); sl.energy = energy; sl.color = color; sl.angle = math.radians(0.8)
    so = bpy.data.objects.new('Sun', sl); bpy.context.scene.collection.objects.link(so)
    el = max(math.degrees(el0), min_el); az = math.radians(sun_az_deg); e = math.radians(el)
    so.rotation_euler = Vector((math.cos(e) * math.cos(az), math.cos(e) * math.sin(az), math.sin(e))).to_track_quat('Z', 'Y').to_euler()
    return so

def haze_box(center, size, density, color=(0.85, 0.9, 1.0), aniso=0.6):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center); hz = bpy.context.object; hz.name = 'Haze'; hz.scale = size
    m = bpy.data.materials.new('Haze'); m.use_nodes = True; N = m.node_tree.nodes; N.remove(N['Principled BSDF'])
    v = N.new('ShaderNodeVolumePrincipled'); v.inputs['Density'].default_value = density; v.inputs['Anisotropy'].default_value = aniso
    v.inputs['Color'].default_value = (*color, 1)
    m.node_tree.links.new(v.outputs[0], N['Material Output'].inputs['Volume']); hz.data.materials.append(m)
    hz.visible_shadow = False
    return hz

def principled(name, color, rough, **kw):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough
    for k, v in kw.items(): b.inputs[k].default_value = v
    return m, b

def terrain(size, res, tex_specs, z=0.0, name='Ground', weights=None):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=res, y_subdivisions=res, size=size, location=(0, 0, z))
    g = bpy.context.object; g.name = name
    if weights is not None:
        vg = g.vertex_groups.new(name='W')
        for v in g.data.vertices: vg.add([v.index], float(weights(v.co.x, v.co.y)), 'REPLACE')
    for i, (ttype, nsize, strength, extra) in enumerate(tex_specs):
        t = bpy.data.textures.new(f'{name}T{i}', ttype); t.noise_scale = nsize
        for k, v in extra.items(): setattr(t, k, v)
        d = g.modifiers.new(f'D{i}', 'DISPLACE'); d.texture = t; d.strength = strength; d.texture_coords = 'LOCAL'
        d.mid_level = 0.5
        if weights is not None and i == 0: d.vertex_group = 'W'
    bpy.ops.object.shade_smooth()
    return g

def ground_fn(g):
    dg = bpy.context.evaluated_depsgraph_get(); bvh = BVHTree.FromObject(g, dg); mw = g.matrix_world
    def h(x, y):
        hit = bvh.ray_cast(mw.inverted() @ Vector((x, y, 5000)), Vector((0, 0, -1)))
        return (mw @ hit[0]).z if hit[0] is not None else 0.0
    return h

def load_perseus(scale=3.0):
    """Perseus stand-in until the real STL arrives: Hermes geometry scaled up (same matte black)."""
    if PERSEUS_STL and os.path.exists(PERSEUS_STL):
        film.STL, keep = PERSEUS_STL, film.STL
        rig, ac = film.load_drone(); film.STL = keep
        return rig, ac
    rig, ac = film.load_drone(); ac.scale = (scale, scale, scale)
    return rig, ac

def smooth_series(v, k=9):
    v = np.array(v, float); out = np.copy(v)
    for i in range(len(v)): out[i] = v[max(0, i - k):i + k + 1].mean()
    return out

def fly(name, n, rig, cam, start, heading_deg, speed, clearance, hfun, off0, off1, shake=0.02, wob=1.0, bank=0.0):
    hd = math.radians(heading_deg); dirv = Vector((math.cos(hd), math.sin(hd), 0))
    side = Vector((-dirv.y, dirv.x, 0))
    xs = [Vector(start) + dirv * (speed * f / FPS) for f in range(n)]
    ground = smooth_series([hfun(p.x, p.y) if hfun else 0.0 for p in xs], 12)
    for f in range(n):
        t = f / (n - 1); e = film.drift(t)
        p = xs[f].copy(); p.z = ground[f] + clearance
        rig.location = p
        w = film.wobble(f, 3)
        rig.rotation_euler = Euler((w.x * wob + math.radians(bank), w.y * wob, hd + math.pi + w.z * wob))   # model nose is -X
        o = Vector(off0).lerp(Vector(off1), e)
        cam.location = p + dirv * o.x + side * o.y + Vector((0, 0, o.z)) + film.shake(f, shake, 2)
        film.key_obj(rig, f); film.key_obj(cam, f, rot=False)

def base_scene(samples, mblur=True):
    film.reset(); film.render_setup(samples=samples, mblur=mblur)
    bpy.context.scene.render.motion_blur_shutter = 0.3

# ---- desert
def env_desert():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'syferfontein_6d_clear_puresky_4k.hdr', 20, energy=3.5, color=(1.0, 0.78, 0.55))
    g = terrain(4000, 700, [('MARBLE', 300, 38, dict(marble_type='SOFT', noise_basis='BLENDER_ORIGINAL', turbulence=1.6, noise_depth=1)),
                            ('CLOUDS', 650, 55, dict(noise_depth=2)), ('CLOUDS', 90, 6, dict(noise_depth=1))])
    m, b = principled('Sand', (0.62, 0.40, 0.22), 0.88)
    N = m.node_tree.nodes; L = m.node_tree.links
    tc = N.new('ShaderNodeTexCoord'); wv = N.new('ShaderNodeTexWave'); wv.inputs['Scale'].default_value = 1.6; wv.inputs['Distortion'].default_value = 3
    L.new(tc.outputs['Object'], wv.inputs['Vector'])
    bp = N.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = 0.07; L.new(wv.outputs['Fac'], bp.inputs['Height']); L.new(bp.outputs['Normal'], b.inputs['Normal'])
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 0.004; L.new(tc.outputs['Object'], nz.inputs['Vector'])
    ramp = N.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].color = (0.56, 0.36, 0.20, 1); ramp.color_ramp.elements[1].color = (0.66, 0.45, 0.26, 1)
    L.new(nz.outputs['Fac'], ramp.inputs['Fac']); L.new(ramp.outputs['Color'], b.inputs['Base Color'])
    g.data.materials.append(m)
    haze_box((0, 0, 150), (4000, 4000, 300), 0.00035, (1.0, 0.85, 0.7), 0.7)
    return ground_fn(g)

# ---- Alaska: snowy valley between mountains
def env_snow():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'snow_field_puresky_4k.hdr', 130, energy=4.5, color=(1.0, 0.88, 0.76), min_el=9.0)
    def wfun(x, y):
        t = min(1.0, max(0.0, (abs(y) - 1300) / 1600)); return t * t * (3 - 2 * t)
    g = terrain(9000, 700, [('CLOUDS', 1300, 2200, dict(noise_depth=5, noise_basis='IMPROVED_PERLIN')),
                            ('CLOUDS', 300, 45, dict(noise_depth=3)), ('CLOUDS', 1200, 60, dict(noise_depth=2))], weights=wfun)
    m, b = principled('Snow', (0.82, 0.86, 0.92), 0.45)
    b.inputs['Subsurface Weight'].default_value = 0.08
    N = m.node_tree.nodes; L = m.node_tree.links
    geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sep.inputs[0])
    ramp = N.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position = 0.62; ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[0].color = (0.06, 0.06, 0.07, 1); ramp.color_ramp.elements[1].color = (0.82, 0.86, 0.92, 1)
    L.new(sep.outputs['Z'], ramp.inputs['Fac']); L.new(ramp.outputs['Color'], b.inputs['Base Color'])
    g.data.materials.append(m)
    haze_box((0, 0, 700), (9000, 9000, 1400), 0.00022, (0.82, 0.9, 1.0), 0.5)
    tree = conifer(); tm = tree.data.materials[0]; tb = tm.node_tree.nodes['Principled BSDF']
    for l in list(tb.inputs['Base Color'].links): tm.node_tree.links.remove(l)
    tb.inputs['Base Color'].default_value = (0.05, 0.07, 0.06, 1)
    hf = ground_fn(g); rnd = random.Random(9); verts, faces = [], []
    sv = [v.co.copy() for v in tree.data.vertices]; sp = [list(q.vertices) for q in tree.data.polygons]
    for i in range(9000):
        x = rnd.uniform(-1600, 1600); y = rnd.uniform(-1100, 1100)
        z = hf(x, y); s_ = rnd.uniform(0.6, 1.3); r_ = rnd.uniform(0, 6.283); c, s2 = math.cos(r_), math.sin(r_); base = len(verts)
        for v in sv: verts.append((x + s_ * (v.x * c - v.y * s2), y + s_ * (v.x * s2 + v.y * c), z - 0.5 + s_ * v.z))
        faces.extend([[base + k for k in f_] for f_ in sp])
    me = bpy.data.meshes.new('Pines'); me.from_pydata(verts, [], faces); me.update(); me.materials.append(tm)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new('Pines', me))
    return hf

# ---- forest: hills + instanced conifers + morning mist
def conifer():
    bm = bmesh.new()
    for i, (r, z0, h) in enumerate(((3.2, 2, 7), (2.5, 6, 6.5), (1.7, 10, 6), (0.9, 14, 5))):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=7, radius1=r, radius2=0.05, depth=h,
                              matrix=Matrix.Translation((0, 0, z0 + h / 2)))
    bmesh.ops.create_cone(bm, cap_ends=True, segments=5, radius1=0.35, radius2=0.25, depth=3, matrix=Matrix.Translation((0, 0, 1.5)))
    me = bpy.data.meshes.new('Conifer'); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new('Conifer', me); bpy.context.scene.collection.objects.link(ob)
    m, b = principled('Needles', (0.025, 0.05, 0.03), 0.8)
    N = m.node_tree.nodes; L = m.node_tree.links
    oi = N.new('ShaderNodeObjectInfo'); ramp = N.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.015, 0.035, 0.02, 1); ramp.color_ramp.elements[1].color = (0.05, 0.08, 0.035, 1)
    L.new(oi.outputs['Random'], ramp.inputs['Fac']); L.new(ramp.outputs['Color'], b.inputs['Base Color'])
    me.materials.append(m)
    ob.hide_render = True; ob.location = (0, 0, -1000)
    return ob

def env_forest():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'kloofendal_misty_morning_puresky_4k.hdr', 30, energy=2.0, color=(1.0, 0.86, 0.7))
    g = terrain(3000, 400, [('CLOUDS', 420, 140, dict(noise_depth=3))])
    m, b = principled('Floor', (0.03, 0.04, 0.025), 0.9); g.data.materials.append(m)
    tree = conifer()
    # scatter trees into one merged mesh (reliable orientation, fast to render)
    hf = ground_fn(g); rnd = random.Random(5)
    src = tree.data; sv = [v.co.copy() for v in src.vertices]; sp = [list(p.vertices) for p in src.polygons]
    verts, faces, rnds = [], [], []
    for i in range(int(os.environ.get('TREES', 45000))):
        x = rnd.uniform(-1450, 1450); y = rnd.uniform(-1450, 1450)
        if rnd.random() < 0.08: continue
        z = hf(x, y); s_ = rnd.uniform(0.7, 1.45); rot = rnd.uniform(0, 6.283); c, s2 = math.cos(rot), math.sin(rot)
        base = len(verts)
        for v in sv:
            verts.append((x + s_ * (v.x * c - v.y * s2), y + s_ * (v.x * s2 + v.y * c), z - 0.5 + s_ * v.z))
        faces.extend([[base + k for k in f_] for f_ in sp])
    me = bpy.data.meshes.new('Forest'); me.from_pydata(verts, [], faces); me.update()
    fo = bpy.data.objects.new('Forest', me); bpy.context.scene.collection.objects.link(fo)
    me.materials.append(src.materials[0])
    haze_box((0, 0, 60), (3000, 3000, 160), 0.0035, (0.92, 0.95, 1.0), 0.5)
    haze_box((0, 0, 300), (3000, 3000, 300), 0.0006, (0.9, 0.93, 1.0), 0.6)
    return ground_fn(g)

# ---- city at dusk
def env_city():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'industrial_sunset_puresky_4k.hdr', 200, energy=1.2, color=(1.0, 0.65, 0.4), strength=0.8)
    rnd = random.Random(11); bm = bmesh.new()
    blk, street, half = 70, 24, 1300
    x = -half
    while x < half:
        y = -half
        while y < half:
            for sx in range(2):
                for sy in range(2):
                    if rnd.random() < 0.12: continue
                    w = (blk - 6) / 2; cx = x + 3 + w * (sx + 0.5); cy = y + 3 + w * (sy + 0.5)
                    dist = math.hypot(cx, cy)
                    hmax = 40 + 220 * math.exp(-(dist / 600) ** 2)
                    h = max(12, rnd.lognormvariate(math.log(hmax * 0.45), 0.45))
                    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((cx, cy, h / 2)) @ Matrix.Diagonal((w * rnd.uniform(0.7, 0.95), w * rnd.uniform(0.7, 0.95), h, 1)))
            y += blk + street
        x += blk + street
    me = bpy.data.meshes.new('City'); bm.to_mesh(me); bm.free()
    city = bpy.data.objects.new('City', me); bpy.context.scene.collection.objects.link(city)
    m, b = principled('Facade', (0.012, 0.014, 0.017), 0.18, **{'Specular IOR Level': 0.8})
    N = m.node_tree.nodes; L = m.node_tree.links
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    addxy = N.new('ShaderNodeMath'); addxy.operation = 'ADD'; L.new(sep.outputs['X'], addxy.inputs[0]); L.new(sep.outputs['Y'], addxy.inputs[1])
    def frac_lt(src, period, lim):
        d = N.new('ShaderNodeMath'); d.operation = 'DIVIDE'; d.inputs[1].default_value = period; L.new(src, d.inputs[0])
        f = N.new('ShaderNodeMath'); f.operation = 'FRACT'; L.new(d.outputs[0], f.inputs[0])
        c = N.new('ShaderNodeMath'); c.operation = 'LESS_THAN'; c.inputs[1].default_value = lim; L.new(f.outputs[0], c.inputs[0])
        fl = N.new('ShaderNodeMath'); fl.operation = 'FLOOR'; L.new(d.outputs[0], fl.inputs[0])
        return c, fl
    cz, fz = frac_lt(sep.outputs['Z'], 3.6, 0.45)
    cxy, fxy = frac_lt(addxy.outputs[0], 2.2, 0.55)
    win = N.new('ShaderNodeMath'); win.operation = 'MULTIPLY'; L.new(cz.outputs[0], win.inputs[0]); L.new(cxy.outputs[0], win.inputs[1])
    cmb = N.new('ShaderNodeCombineXYZ'); L.new(fz.outputs[0], cmb.inputs['X']); L.new(fxy.outputs[0], cmb.inputs['Y'])
    wn = N.new('ShaderNodeTexWhiteNoise'); wn.noise_dimensions = '3D'; L.new(cmb.outputs[0], wn.inputs['Vector'])
    lit = N.new('ShaderNodeMath'); lit.operation = 'GREATER_THAN'; lit.inputs[1].default_value = 0.72; L.new(wn.outputs['Value'], lit.inputs[0])
    on = N.new('ShaderNodeMath'); on.operation = 'MULTIPLY'; L.new(win.outputs[0], on.inputs[0]); L.new(lit.outputs[0], on.inputs[1])
    geo = N.new('ShaderNodeNewGeometry'); sn = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sn.inputs[0])
    vert = N.new('ShaderNodeMath'); vert.operation = 'LESS_THAN'; vert.inputs[1].default_value = 0.5
    absz = N.new('ShaderNodeMath'); absz.operation = 'ABSOLUTE'; L.new(sn.outputs['Z'], absz.inputs[0]); L.new(absz.outputs[0], vert.inputs[0])
    em = N.new('ShaderNodeMath'); em.operation = 'MULTIPLY'; L.new(on.outputs[0], em.inputs[0]); L.new(vert.outputs[0], em.inputs[1])
    ems = N.new('ShaderNodeMath'); ems.operation = 'MULTIPLY'; ems.inputs[1].default_value = 2.2; L.new(em.outputs[0], ems.inputs[0])
    b.inputs['Emission Color'].default_value = (1.0, 0.72, 0.42, 1); L.new(ems.outputs[0], b.inputs['Emission Strength'])
    city.data.materials.append(m)
    bpy.ops.mesh.primitive_plane_add(size=6000, location=(0, 0, 0)); gr = bpy.context.object
    gm, gb = principled('Asphalt', (0.012, 0.012, 0.013), 0.6); gr.data.materials.append(gm)
    haze_box((0, 0, 200), (6000, 6000, 400), 0.0006, (0.75, 0.75, 0.85), 0.7)
    return None

# ---- ocean-based: open ocean, beach, oil rig
def env_ocean(sun_az, sky_path=None, n=2):
    rig, ac, sea = film.build_ocean(sun_az_deg=sun_az, n=n)
    bpy.data.objects.remove(ac, do_unlink=True); bpy.data.objects.remove(rig, do_unlink=True)
    bpy.context.scene.cycles.samples = int(os.environ.get('S_ENV', 20))
    if sky_path:
        w = bpy.context.scene.world
        for nd in w.node_tree.nodes:
            if nd.type == 'TEX_ENVIRONMENT': nd.image = bpy.data.images.load(sky_path, check_existing=True)
    return sea

def env_beach(n):
    sea = env_ocean(150, H + 'qwantani_afternoon_puresky_4k.hdr', n)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=500, y_subdivisions=120, size=1, location=(0, 0, 0))
    s = bpy.context.object; s.name = 'Beach'
    s.scale = (2400, 700, 1); bpy.ops.object.transform_apply(scale=True)
    for v in s.data.vertices:
        yy = v.co.y + 350 + 30                         # shoreline near y = 30
        v.co.y = yy; v.co.z = -1.2 + max(0.0, yy - 30) * 0.035 + 0.6 * math.sin(v.co.x / 37.0) * min(1, max(0, (yy - 60) / 80))
    m, b = principled('BeachSand', (0.72, 0.6, 0.45), 0.8)
    N = m.node_tree.nodes; L = m.node_tree.links
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    ramp = N.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position = 0.0; ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[0].color = (0.10, 0.08, 0.055, 1); ramp.color_ramp.elements[1].color = (0.27, 0.21, 0.14, 1)
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = -0.6; mr.inputs['From Max'].default_value = 1.2
    L.new(sep.outputs['Z'], mr.inputs['Value']); L.new(mr.outputs['Result'], ramp.inputs['Fac']); L.new(ramp.outputs['Color'], b.inputs['Base Color'])
    rr = N.new('ShaderNodeMapRange'); rr.inputs['From Min'].default_value = -0.6; rr.inputs['From Max'].default_value = 1.2
    rr.inputs['To Min'].default_value = 0.15; rr.inputs['To Max'].default_value = 0.85
    L.new(sep.outputs['Z'], rr.inputs['Value']); L.new(rr.outputs['Result'], b.inputs['Roughness'])
    s.data.materials.append(m)
    return None

def steel(name, color, rough=0.55):
    m, b = principled(name, color, rough, **{'Metallic': 0.35}); return m

def env_rig(n):
    sea = env_ocean(230, H + 'kloofendal_overcast_puresky_4k.hdr', n)
    W = steel('White', (0.55, 0.56, 0.55)); Y = steel('Yellow', (0.6, 0.38, 0.03)); R = steel('Rust', (0.12, 0.05, 0.03), 0.8)
    G = steel('Grey', (0.18, 0.19, 0.2))
    parts = []
    def box(loc, dims, mat):
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc); o = bpy.context.object; o.scale = dims; o.data.materials.append(mat); parts.append(o); return o
    def cyl(p0, p1, r, mat, seg=12):
        p0, p1 = Vector(p0), Vector(p1); d = p1 - p0
        bpy.ops.mesh.primitive_cylinder_add(vertices=seg, radius=r, depth=d.length, location=(p0 + p1) / 2)
        o = bpy.context.object; o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler(); o.data.materials.append(mat); parts.append(o); return o
    C = Vector((0, 160, 0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            cyl(C + Vector((sx * 18, sy * 14, -8)), C + Vector((sx * 18, sy * 14, 28)), 2.4, Y)
            cyl(C + Vector((sx * 18, sy * 14, -1)), C + Vector((sx * 18, sy * 14, 2)), 2.6, R)
    for z in (6, 16):
        for sx in (-1, 1): cyl(C + Vector((sx * 18, -14, z)), C + Vector((sx * 18, 14, z)), 0.7, Y)
        for sy in (-1, 1): cyl(C + Vector((-18, sy * 14, z)), C + Vector((18, sy * 14, z)), 0.7, Y)
    box(C + Vector((0, 0, 30)), (54, 42, 4), G); box(C + Vector((0, 0, 37)), (50, 38, 8), W); box(C + Vector((-8, 4, 45)), (26, 20, 8), W)
    for k in range(10): box(C + Vector((14 + (k % 2) * 6.5, -14 + (k // 2) * 6.2, 42.6)), (6, 2.5, 2.6), steel(f'Box{k}', [(0.5, 0.1, 0.05), (0.05, 0.2, 0.45), (0.6, 0.4, 0.05)][k % 3]))
    # derrick: tapered lattice tower
    base = C + Vector((12, 8, 41)); top = 58
    for sx in (-1, 1):
        for sy in (-1, 1): cyl(base + Vector((sx * 5, sy * 5, 0)), base + Vector((sx * 1.4, sy * 1.4, top)), 0.28, W, 6)
    for i in range(1, 12):
        z = top * i / 12; r = 5 - 3.6 * i / 12
        for (a, b2) in (((-r, -r), (r, -r)), ((r, -r), (r, r)), ((r, r), (-r, r)), ((-r, r), (-r, -r))):
            cyl(base + Vector((a[0], a[1], z)), base + Vector((b2[0], b2[1], z)), 0.12, W, 5)
            z2 = top * (i - 1) / 12; r2 = 5 - 3.6 * (i - 1) / 12; sc_ = r2 / r
            cyl(base + Vector((a[0] * sc_, a[1] * sc_, z2)), base + Vector((b2[0], b2[1], z)), 0.09, W, 5)
    # helideck
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=13, depth=1.2, location=C + Vector((-34, -6, 46))); hd_ = bpy.context.object
    hm, hb = principled('Helideck', (0.12, 0.25, 0.12), 0.7); hd_.data.materials.append(hm); parts.append(hd_)
    cyl(C + Vector((-24, -6, 44)), C + Vector((-34, -6, 45.5)), 0.6, Y)
    # flare boom + flame
    fb0 = C + Vector((24, -18, 40)); fb1 = C + Vector((62, -52, 64)); cyl(fb0, fb1, 0.8, W, 8)
    flame, fe = emission_mat('Flame', (1.0, 0.36, 0.06), 9.0)
    bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=2.6, radius2=0.2, depth=11, location=fb1 + Vector((1.5, -1.5, 5.5))); fl = bpy.context.object
    fl.rotation_euler = (math.radians(-12), math.radians(14), 0)
    dm = fl.modifiers.new('Sub', 'SUBSURF'); dm.levels = 2; dm.render_levels = 2
    tx = bpy.data.textures.new('FlameN', 'CLOUDS'); tx.noise_scale = 1.4
    dd = fl.modifiers.new('Lick', 'DISPLACE'); dd.texture = tx; dd.strength = 1.6
    fl.data.materials.append(flame)
    pl = bpy.data.lights.new('FlameLight', 'POINT'); pl.energy = 1.5e5; pl.color = (1.0, 0.5, 0.2); plo = bpy.data.objects.new('FlameLight', pl)
    bpy.context.scene.collection.objects.link(plo); plo.location = fb1 + Vector((1, -1, 4))
    # crane
    cyl(C + Vector((-20, 16, 41)), C + Vector((-20, 16, 52)), 1.2, Y); cyl(C + Vector((-20, 16, 52)), C + Vector((-52, 30, 60)), 0.45, Y, 6)
    haze_box((0, 160, 120), (3000, 3000, 240), 0.0012, (0.8, 0.84, 0.9), 0.5)
    return None

def env_open_ocean(n):
    env_ocean(195, None, n)
    return None

def studio_perseus(name='P0', n=53):
    d = film.build_studio(); bpy.data.objects.remove(d['ac'], do_unlink=True)
    rig = d['rig']; r2, ac = load_perseus(1.0); ac.parent = rig; bpy.data.objects.remove(r2, do_unlink=True)
    cam, tgt = d['cam'], d['tgt']; cam.data.lens = 40
    for f in range(n):
        t = f / (n - 1); e = film.drift(t)
        a = math.radians(205 + 30 * e); r = 1.55 - 0.15 * e
        cam.location = (r * math.cos(a), r * math.sin(a), 0.22 - 0.1 * e); tgt.location = (0, 0, 0)
        film.key_obj(cam, f); film.key_obj(tgt, f, rot=False)
    film.render_shot(name, n)

def flight(name, env, n, **kw):
    """Generic chase shot of Perseus (or Hermes with HERMES=1) in an environment."""
    if env in ('beach', 'rig', 'ocean'):
        hfun = {'beach': env_beach, 'rig': env_rig, 'ocean': env_open_ocean}[env](n)
    else:
        hfun = {'desert': env_desert, 'snow': env_snow, 'forest': env_forest, 'city': env_city}[env]()
    rig, ac = film.load_drone() if kw.pop('hermes', False) else load_perseus(kw.pop('scale', 3.0))
    tgt = rig
    cam = film.make_camera(kw.pop('lens', 35), kw.pop('fstop', 8.0), tgt); film.track(cam, tgt)
    cam.data.clip_end = 20000
    fly(name, n, rig, cam, hfun=hfun, **kw)
    film.render_shot(name, n)

B = lambda k: int(round(BAR * k))
FLIGHTS = {
    # name: (env, frames, kwargs)
    'D1': ('desert', B(2), dict(start=(-300, 0, 0), heading_deg=0, speed=55, clearance=18, off0=(-14, -9, 3.5), off1=(-9, -7, 1.5), lens=32)),
    'O1': ('ocean', B(2), dict(start=(160, 0, 0), heading_deg=180, speed=55, clearance=6, off0=(-8, -6, 1.0), off1=(-5, -4.5, 0.4), lens=32)),
    'F1': ('forest', B(1), dict(start=(-200, 40, 0), heading_deg=10, speed=50, clearance=45, off0=(-12, -8, 6), off1=(-9, -6, 4), lens=30)),
    'S1': ('snow', B(1), dict(start=(-500, -200, 0), heading_deg=6, speed=60, clearance=40, off0=(-15, -12, 1), off1=(-11, -9, 0.5), lens=24)),
    'C1': ('city', B(1), dict(start=(-450, 6, 0), heading_deg=0, speed=50, clearance=150, off0=(-14, -10, 5), off1=(-10, -8, 3), lens=26)),
    'R1': ('rig', B(1), dict(start=(-130, 20, 0), heading_deg=12, speed=40, clearance=40, off0=(-15, -13, -1.5), off1=(-12, -11, -2), lens=24)),
    'B1': ('beach', B(1), dict(start=(-200, -10, 0), heading_deg=0, speed=45, clearance=14, off0=(-9, -9, 2), off1=(-7, -7, 1), lens=30)),
}
for _k, (_env, _n, _kw) in FLIGHTS.items():
    JOBS[_k] = (lambda e=_env, n=_n, kw=_kw, k=_k: flight(k, e, n, **dict(kw)))
JOBS['P0'] = studio_perseus

# ================================================================== REALISM PASS (photo-scanned assets, Poly Haven CC0)
PH = '/Users/jayden/Talaria/ph_assets'

def _img(path, noncolor=False):
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor: im.colorspace_settings.name = 'Non-Color'
    return im

def pbr(name, tex, scale_m, detail=None, detail_scale=None, tint=(1, 1, 1), bump=0.6, macro=0.25, rough_mul=1.0):
    """Scanned PBR material mapped in world metres, anti-tiled (two rotated samplings blended by noise),
    with large-scale colour variation and an optional close-up detail texture."""
    m = bpy.data.materials.new(name); m.use_nodes = True
    N = m.node_tree.nodes; L = m.node_tree.links; b = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    def sample(tname, sc, rot):
        mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / sc, 1 / sc, 1 / sc)
        mp.inputs['Rotation'].default_value = (0, 0, rot)
        L.new(tc.outputs['Object'], mp.inputs['Vector'])
        out = {}
        for key, nc in (('diff', False), ('rough', True), ('nor', True), ('disp', True)):
            f = None
            for ext in ('jpg', 'png'):
                pth = f'{PH}/tex/{tname}/{key}.{ext}'
                if os.path.exists(pth): f = pth; break
            if not f: continue
            t = N.new('ShaderNodeTexImage'); t.image = _img(f, nc); t.projection = 'BOX'; t.projection_blend = 0.3
            L.new(mp.outputs['Vector'], t.inputs['Vector']); out[key] = t
        return out
    A = sample(tex, scale_m, 0.0); B2 = sample(tex, scale_m * 1.37, 1.1)
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 0.02; nz.inputs['Detail'].default_value = 4
    L.new(tc.outputs['Object'], nz.inputs['Vector'])
    msk = N.new('ShaderNodeMapRange'); msk.inputs['From Min'].default_value = 0.42; msk.inputs['From Max'].default_value = 0.58
    L.new(nz.outputs['Fac'], msk.inputs['Value'])
    def mix(a, b_, typ='RGBA'):
        mx = N.new('ShaderNodeMix'); mx.data_type = typ
        L.new(msk.outputs['Result'], mx.inputs['Factor'])
        ia, ib = (6, 7) if typ == 'RGBA' else (2, 3)
        L.new(a, mx.inputs[ia]); L.new(b_, mx.inputs[ib]); return mx.outputs[2 if typ == 'RGBA' else 0]
    col = mix(A['diff'].outputs['Color'], B2['diff'].outputs['Color'])
    if detail:
        D = sample(detail, detail_scale, 0.4)
        ov = N.new('ShaderNodeMix'); ov.data_type = 'RGBA'; ov.blend_type = 'OVERLAY'; ov.inputs['Factor'].default_value = 0.35
        L.new(col, ov.inputs[6]); L.new(D['diff'].outputs['Color'], ov.inputs[7]); col = ov.outputs[2]
    # macro variation
    mn = N.new('ShaderNodeTexNoise'); mn.inputs['Scale'].default_value = 0.0025; mn.inputs['Detail'].default_value = 3
    L.new(tc.outputs['Object'], mn.inputs['Vector'])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['To Min'].default_value = 1 - macro; mr.inputs['To Max'].default_value = 1 + macro * 0.6
    L.new(mn.outputs['Fac'], mr.inputs['Value'])
    mul = N.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs['Factor'].default_value = 1.0
    L.new(col, mul.inputs[6]); L.new(mr.outputs['Result'], mul.inputs[7])
    tn = N.new('ShaderNodeMix'); tn.data_type = 'RGBA'; tn.blend_type = 'MULTIPLY'; tn.inputs['Factor'].default_value = 1.0
    tn.inputs[7].default_value = (*tint, 1); L.new(mul.outputs[2], tn.inputs[6])
    L.new(tn.outputs[2], b.inputs['Base Color'])
    if 'rough' in A:
        r = mix(A['rough'].outputs['Color'], B2['rough'].outputs['Color'])
        rm = N.new('ShaderNodeMath'); rm.operation = 'MULTIPLY'; rm.inputs[1].default_value = rough_mul
        L.new(r, rm.inputs[0]); L.new(rm.outputs[0], b.inputs['Roughness'])
    if 'disp' in A:
        h = mix(A['disp'].outputs['Color'], B2['disp'].outputs['Color'])
        bp = N.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = bump; bp.inputs['Distance'].default_value = scale_m * 0.01
        L.new(h, bp.inputs['Height']); L.new(bp.outputs['Normal'], b.inputs['Normal'])
    return m, b

def load_model(name, scale=1.0):
    """Import a scanned glTF model, join its meshes into one hidden source object."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=f'{PH}/mod/{name}/{name}.gltf')
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == 'MESH']
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes: o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    for o in meshes:
        if o.parent: mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = mw
    keep = meshes[0].name
    other = [o.name for o in new if o.type != 'MESH']
    if len(meshes) > 1: bpy.ops.object.join()
    src = bpy.data.objects[keep]
    for nm in other:
        o = bpy.data.objects.get(nm)
        if o is not None: bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    src.scale = (scale, scale, scale); src.name = 'SRC_' + name
    src.hide_render = True; src.hide_viewport = True
    return src

def scatter(src, n, hfun, area, rnd, smin=0.7, smax=1.3, avoid=None, sink=0.3):
    """Linked duplicates (instanced by Cycles) placed on the terrain."""
    coll = bpy.data.collections.new('Scatter_' + src.name); bpy.context.scene.collection.children.link(coll)
    (x0, x1), (y0, y1) = area; k = 0
    while k < n:
        x = rnd.uniform(x0, x1); y = rnd.uniform(y0, y1)
        if avoid and avoid(x, y): continue
        o = bpy.data.objects.new(src.name[4:], src.data); coll.objects.link(o)
        s_ = rnd.uniform(smin, smax) * src.scale.x; o.scale = (s_, s_, s_)
        o.location = (x, y, (hfun(x, y) if hfun else 0) - sink * s_); o.rotation_euler = (0, 0, rnd.uniform(0, 6.283)); k += 1
    dims = src.dimensions
    print('SCATTER', src.name, n, 'dims', tuple(round(d_, 1) for d_ in dims), 'hide', src.hide_render, flush=True)
    return coll

def snow_dust(mat, amount=0.75):
    """Settle snow on upward-facing parts of a scanned material."""
    N = mat.node_tree.nodes; L = mat.node_tree.links; b = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sep.inputs[0])
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 3
    add = N.new('ShaderNodeMath'); add.operation = 'ADD'; L.new(sep.outputs['Z'], add.inputs[0]); L.new(nz.outputs['Fac'], add.inputs[1])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.35; mr.inputs['From Max'].default_value = 0.85
    mr.inputs['To Max'].default_value = amount; L.new(add.outputs[0], mr.inputs['Value'])
    src = b.inputs['Base Color'].links[0].from_socket if b.inputs['Base Color'].links else None
    mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; L.new(mr.outputs['Result'], mx.inputs['Factor'])
    if src: L.new(src, mx.inputs[6])
    else: mx.inputs[6].default_value = b.inputs['Base Color'].default_value
    mx.inputs[7].default_value = (0.86, 0.9, 0.95, 1); L.new(mx.outputs[2], b.inputs['Base Color'])

# ---- desert (real)
def env_desert():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'syferfontein_6d_clear_puresky_4k.hdr', 105, energy=4.2, color=(1.0, 0.72, 0.46))
    g = terrain(4000, 1000, [('MARBLE', 340, 44, dict(marble_type='SHARP', noise_basis='BLENDER_ORIGINAL', turbulence=2.0, noise_depth=0)),
                            ('CLOUDS', 650, 55, dict(noise_depth=2)), ('CLOUDS', 90, 6, dict(noise_depth=1))])
    m, b = pbr('DesertSand', 'sand_02', 3.2, tint=(1.7, 1.25, 0.86), bump=0.4, macro=0.14)
    g.data.materials.append(m)
    hf = ground_fn(g)
    rnd = random.Random(21)
    try:
        rocks = load_model('namaqualand_boulder_02', 1.0)
        scatter(rocks, 140, hf, ((-1200, 1200), (-900, 900)), rnd, 0.8, 3.5, avoid=lambda x, y: abs(y) < 30)
    except Exception as e: print('rocks skipped', e)
    haze_box((0, 0, 150), (4000, 4000, 300), 0.00045, (1.0, 0.83, 0.66), 0.75)
    return hf

# ---- Alaska (real)
def env_snow():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'snow_field_puresky_4k.hdr', 130, energy=4.5, color=(1.0, 0.88, 0.76), min_el=9.0)
    def wfun(x, y):
        t = min(1.0, max(0.0, (abs(y) - 1300) / 1600)); return t * t * (3 - 2 * t)
    g = terrain(9000, 900, [('CLOUDS', 1300, 2200, dict(noise_depth=5, noise_basis='IMPROVED_PERLIN')),
                            ('CLOUDS', 300, 45, dict(noise_depth=3)), ('CLOUDS', 1200, 60, dict(noise_depth=2))], weights=wfun)
    snow, sb = pbr('Snow', 'snow_field_aerial', 60.0, detail='snow_02', detail_scale=3.0, bump=0.35, macro=0.08)
    sb.inputs['Subsurface Weight'].default_value = 0.06
    rock, rb = pbr('Rock', 'rock_face', 14.0, bump=0.9, macro=0.2)
    m = bpy.data.materials.new('SnowRock'); m.use_nodes = True; N = m.node_tree.nodes; L = m.node_tree.links
    N.remove(N['Principled BSDF'])
    g1 = N.new('ShaderNodeGroup')  # placeholder not used
    N.remove(g1)
    # build mixed material by copying the two node trees as shader outputs
    def as_shader(src_mat):
        grp = bpy.data.node_groups.new(src_mat.name + 'G', 'ShaderNodeTree')
        grp.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
        return grp
    # simpler: use snow material, and mix rock colour on steep slopes inside it
    m = snow; N = m.node_tree.nodes; L = m.node_tree.links; b = sb
    geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sep.inputs[0])
    st = N.new('ShaderNodeMapRange'); st.inputs['From Min'].default_value = 0.66; st.inputs['From Max'].default_value = 0.8
    L.new(sep.outputs['Z'], st.inputs['Value'])
    rcol = rock.node_tree.nodes['Principled BSDF'].inputs['Base Color'].links[0].from_node
    # recreate rock albedo inside the snow material
    rt = N.new('ShaderNodeTexImage'); rt.image = _img(f'{PH}/tex/rock_face/diff.jpg'); rt.projection = 'BOX'; rt.projection_blend = 0.4
    tc = N.new('ShaderNodeTexCoord'); mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / 14, 1 / 14, 1 / 14)
    L.new(tc.outputs['Object'], mp.inputs['Vector']); L.new(mp.outputs['Vector'], rt.inputs['Vector'])
    dk = N.new('ShaderNodeMix'); dk.data_type = 'RGBA'; dk.blend_type = 'MULTIPLY'; dk.inputs['Factor'].default_value = 1; dk.inputs[7].default_value = (0.35, 0.35, 0.38, 1)
    L.new(rt.outputs['Color'], dk.inputs[6])
    cur = b.inputs['Base Color'].links[0].from_socket
    mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; L.new(st.outputs['Result'], mx.inputs['Factor'])
    L.new(dk.outputs[2], mx.inputs[6]); L.new(cur, mx.inputs[7]); L.new(mx.outputs[2], b.inputs['Base Color'])
    g.data.materials.append(m)
    hf = ground_fn(g); rnd = random.Random(9)
    try:
        fir = load_model('fir_tree_01', 1.0)
        for ms in fir.data.materials: snow_dust(ms, 0.92)
        scatter(fir, int(os.environ.get('SNOWTREES', 2500)), hf, ((-1500, 1500), (-1000, 1000)), rnd, 0.6, 1.4,
                avoid=lambda x, y: abs(y + 200 - x * 0.1) < 25)
    except Exception as e: print('firs skipped', e)
    haze_box((0, 0, 700), (9000, 9000, 1400), 0.00022, (0.82, 0.9, 1.0), 0.5)
    return hf

# ---- forest (real)
def env_forest():
    base_scene(int(os.environ.get('S_ENV', 20)))
    sky(H + 'kloofendal_misty_morning_puresky_4k.hdr', 30, energy=2.4, color=(1.0, 0.86, 0.7))
    g = terrain(3000, 500, [('CLOUDS', 420, 140, dict(noise_depth=3))])
    m, b = pbr('ForestFloor', 'forest_ground_04', 4.0, bump=0.6, macro=0.3, tint=(0.8, 0.85, 0.75))
    g.data.materials.append(m)
    hf = ground_fn(g); rnd = random.Random(5)
    n_tr = int(os.environ.get('TREES', 9000))
    for nm, frac in (('fir_tree_01', 0.6), ('pine_tree_01', 0.4)):
        try:
            src = load_model(nm, 1.0)
            scatter(src, int(n_tr * frac), hf, ((-700, 900), (-500, 600)), rnd, 0.75, 1.35)
        except Exception as e: print('trees skipped', nm, e)
    haze_box((0, 0, 60), (3000, 3000, 160), 0.0028, (0.92, 0.95, 1.0), 0.5)
    haze_box((0, 0, 300), (3000, 3000, 300), 0.0006, (0.9, 0.93, 1.0), 0.6)
    return hf

# ---- beach (real)
def env_beach(n):
    sea = env_ocean(150, H + 'qwantani_afternoon_puresky_4k.hdr', n)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=700, y_subdivisions=180, size=1, location=(0, 0, 0))
    s_ = bpy.context.object; s_.name = 'Beach'
    s_.scale = (2400, 700, 1); bpy.ops.object.transform_apply(scale=True)
    for v in s_.data.vertices:
        yy = v.co.y + 350 + 30
        v.co.y = yy; v.co.z = -1.2 + max(0.0, yy - 30) * 0.035 + 0.6 * math.sin(v.co.x / 37.0) * min(1, max(0, (yy - 60) / 80))
    m, b = pbr('BeachSand', 'coast_sand_01', 3.0, bump=0.4, macro=0.18, tint=(0.95, 0.9, 0.82))
    N = m.node_tree.nodes; L = m.node_tree.links
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    wet = N.new('ShaderNodeMapRange'); wet.inputs['From Min'].default_value = 0.9; wet.inputs['From Max'].default_value = -0.3
    L.new(sep.outputs['Z'], wet.inputs['Value'])
    cur = b.inputs['Base Color'].links[0].from_socket
    dk = N.new('ShaderNodeMix'); dk.data_type = 'RGBA'; dk.blend_type = 'MULTIPLY'; L.new(wet.outputs['Result'], dk.inputs['Factor'])
    L.new(cur, dk.inputs[6]); dk.inputs[7].default_value = (0.42, 0.4, 0.38, 1); L.new(dk.outputs[2], b.inputs['Base Color'])
    rcur = b.inputs['Roughness'].links[0].from_socket if b.inputs['Roughness'].links else None
    rmx = N.new('ShaderNodeMix'); rmx.data_type = 'FLOAT'; L.new(wet.outputs['Result'], rmx.inputs['Factor'])
    if rcur: L.new(rcur, rmx.inputs[2])
    rmx.inputs[3].default_value = 0.12; L.new(rmx.outputs[0], b.inputs['Roughness'])
    s_.data.materials.append(m)
    rnd = random.Random(3)
    try:
        cliff = None
        for i in range(0):
            o = bpy.data.objects.new('Cliff', cliff.data); bpy.context.scene.collection.objects.link(o)
            sc_ = 6.0 * rnd.uniform(0.9, 1.4); o.scale = (sc_, sc_, sc_)
            o.location = (-900 + i * 300 + rnd.uniform(-60, 60), 760 + rnd.uniform(-40, 40), 12); o.rotation_euler = (0, 0, rnd.uniform(0, 6.28))
        rocks = load_model('coast_rocks_01', 1.5)
        scatter(rocks, 14, None, ((200, 600), (-20, 25)), rnd, 1.0, 2.6, sink=0.7)
    except Exception as e: print('coast skipped', e)
    return None

# ---- oil rig (real materials)
def steel(name, color, rough=0.55):
    tex = 'rusty_painted_metal' if 'Rust' not in name else 'rusty_metal_02'
    m, b = pbr(name, tex, 2.5, bump=0.4, macro=0.15)
    if 'Rust' in name: return m
    N = m.node_tree.nodes; L = m.node_tree.links
    cur = b.inputs['Base Color'].links[0].from_socket
    mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.inputs['Factor'].default_value = 0.22
    mx.inputs[6].default_value = (*color, 1); L.new(cur, mx.inputs[7]); L.new(mx.outputs[2], b.inputs['Base Color'])
    return m

# ---- city (real facades)
_old_env_city = env_city
def env_city():
    r = _old_env_city()
    city = bpy.data.objects.get('City'); fac = city.data.materials[0]
    N = fac.node_tree.nodes; L = fac.node_tree.links; b = N['Principled BSDF']
    t = N.new('ShaderNodeTexImage'); t.image = _img(f'{PH}/tex/concrete_wall_008/diff.jpg'); t.projection = 'BOX'; t.projection_blend = 0.2
    tc = N.new('ShaderNodeTexCoord'); mp = N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (1 / 6, 1 / 6, 1 / 6)
    L.new(tc.outputs['Object'], mp.inputs['Vector']); L.new(mp.outputs['Vector'], t.inputs['Vector'])
    dk = N.new('ShaderNodeMix'); dk.data_type = 'RGBA'; dk.blend_type = 'MULTIPLY'; dk.inputs['Factor'].default_value = 1; dk.inputs[7].default_value = (0.22, 0.22, 0.24, 1)
    L.new(t.outputs['Color'], dk.inputs[6]); L.new(dk.outputs[2], b.inputs['Base Color'])
    gr = bpy.data.objects.get('Plane')
    if gr:
        am, ab = pbr('Asphalt', 'aerial_asphalt_01', 12.0, bump=0.3); gr.data.materials.clear(); gr.data.materials.append(am)
    return r

# ================================================================== SAR SCENES
def temp_mat(name, t, var=0.0, var_scale=3.0):
    """'Thermal' material: emission strength = temperature (0 cold .. 1 hot), optional noise variation."""
    m = bpy.data.materials.new(name); m.use_nodes = True; N = m.node_tree.nodes; L = m.node_tree.links
    N.remove(N['Principled BSDF'])
    e = N.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (1, 1, 1, 1)
    if var:
        tc = N.new('ShaderNodeTexCoord'); nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = var_scale
        L.new(tc.outputs['Object'], nz.inputs['Vector'])
        mr = N.new('ShaderNodeMapRange'); mr.inputs['To Min'].default_value = t - var; mr.inputs['To Max'].default_value = t + var
        L.new(nz.outputs['Fac'], mr.inputs['Value']); L.new(mr.outputs['Result'], e.inputs['Strength'])
    else: e.inputs['Strength'].default_value = t
    L.new(e.outputs[0], N['Material Output'].inputs['Surface']); return m

def person_proxy(loc):
    """Head + shoulders of a person floating upright in a life jacket (thermal shot only)."""
    objs = []
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.11, location=(loc[0], loc[1], loc[2] + 0.22)); objs.append(bpy.context.object)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, location=(loc[0], loc[1], loc[2] + 0.0)); o = bpy.context.object; o.scale = (1.0, 0.6, 0.45); objs.append(o)
    for sx in (-1, 1):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.05, depth=0.4, location=(loc[0] + sx * 0.3, loc[1] + 0.08, loc[2] - 0.12))
        a = bpy.context.object; a.rotation_euler = (math.radians(82), 0, math.radians(sx * 40)); objs.append(a)
    return objs

def shot_thermal(name='T1', n=None):
    n = n or B(2)
    base_scene(16, mblur=False)
    sc = bpy.context.scene
    w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[1].default_value = 0.0
    # sea: ocean modifier for real wave shape, cold with slight variation; brighter where waves face up (sky reflection in LWIR is cold, so keep low)
    bpy.ops.mesh.primitive_plane_add(size=2); sea = bpy.context.object
    m = sea.modifiers.new('Ocean', 'OCEAN'); m.geometry_mode = 'GENERATE'; m.spatial_size = 40; m.repeat_x = m.repeat_y = 3
    m.resolution = 12; m.wave_scale = 0.6; m.choppiness = 1.0; m.wind_velocity = 7; m.random_seed = 4
    m.repeat_x = m.repeat_y = 6
    for f in range(n): m.time = 2.0 + f / FPS; m.keyframe_insert('time', frame=f)
    sea.location = (-120, -120, 0)
    wm = bpy.data.materials.new('SeaT'); wm.use_nodes = True; N = wm.node_tree.nodes; L = wm.node_tree.links; N.remove(N['Principled BSDF'])
    geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Normal'], sep.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.85; mr.inputs['From Max'].default_value = 1.0
    mr.inputs['To Min'].default_value = 0.24; mr.inputs['To Max'].default_value = 0.14; L.new(sep.outputs['Z'], mr.inputs['Value'])
    e = N.new('ShaderNodeEmission'); L.new(mr.outputs['Result'], e.inputs['Strength']); L.new(e.outputs[0], N['Material Output'].inputs['Surface'])
    sea.data.materials.append(wm)
    P = (0.0, 0.0, -0.05)
    hot = temp_mat('Skin', 0.95, 0.05, 12)
    for o in person_proxy(P): o.data.materials.append(hot)
    try:
        lj = load_model('life_jacket', 1.0); lj.hide_render = False; lj.hide_viewport = False
        d = max(lj.dimensions); s_ = 0.62 / d; lj.scale = (s_, s_, s_); lj.location = (P[0], P[1] + 0.03, P[2] - 0.05)
        lj.data.materials.clear(); lj.data.materials.append(temp_mat('Jacket', 0.5, 0.06, 20))
        lb = load_model('lifebuoy', 1.0); lb.hide_render = False; lb.hide_viewport = False
        dm_ = lb.dimensions; d = max(dm_); s_ = 0.75 / d; lb.scale = (s_, s_, s_); lb.location = (1.6, -0.7, 0.02)
        th = min(range(3), key=lambda i: dm_[i])
        lb.rotation_euler = [(0, math.radians(90), 0.4), (math.radians(90), 0, 0.4), (0, 0, 0.4)][th]
        lb.data.materials.clear(); lb.data.materials.append(temp_mat('Buoy', 0.36, 0.03, 8))
    except Exception as ex: print('sar models skipped', ex)
    # gimbal camera: looks almost straight down from ~60 m, slow push-in and lock-on
    tgt = bpy.data.objects.new('Tgt', None); sc.collection.objects.link(tgt)
    cam = film.make_camera(35, 16, tgt); film.track(cam, tgt); cam.data.dof.use_dof = False
    for f in range(n):
        t = f / (n - 1); e_ = film.ease(min(1, t * 1.4))
        cam.location = Vector((-14 + 6 * t, -10 + 4 * t, 62)) + film.shake(f, 0.25, 7, 1.5)
        tgt.location = Vector((8 * (1 - e_), -5 * (1 - e_), 0)) + film.shake(f, 0.05, 9, 2.0)
        cam.data.lens = 28 + 150 * e_ ** 1.6; cam.data.keyframe_insert('lens', frame=f)
        film.key_obj(cam, f, rot=False); film.key_obj(tgt, f, rot=False)
    sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'
    film.render_shot(name, n)

def rescue_boat():
    """~9 m search-and-rescue boat from primitives: white hull, orange tubes, cabin, radar arch."""
    parts = []
    bm = bmesh.new()
    prof = [(-4.5, 0.0), (-4.5, 1.25), (2.6, 1.25), (4.6, 0.0)]
    verts = []
    for z, sc_ in ((0.0, 0.62), (1.2, 1.0)):
        ring = [bm.verts.new((x, y * sc_, z)) for x, y in prof] + [bm.verts.new((x, -y * sc_, z)) for x, y in reversed(prof[1:-1])]
        verts.append(ring)
    for i in range(len(verts[0])):
        j = (i + 1) % len(verts[0]); bm.faces.new((verts[0][i], verts[0][j], verts[1][j], verts[1][i]))
    bm.faces.new(verts[1]); bm.faces.new(list(reversed(verts[0])))
    me = bpy.data.meshes.new('Hull'); bm.to_mesh(me); bm.free()
    hull = bpy.data.objects.new('Hull', me); bpy.context.scene.collection.objects.link(hull); parts.append(hull)
    hm, hb = principled('HullWhite', (0.75, 0.76, 0.78), 0.35); me.materials.append(hm)
    om, ob_ = principled('Orange', (0.9, 0.25, 0.03), 0.5)
    for sy in (-1, 1):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.28, depth=7.2, location=(-0.6, sy * 1.28, 1.1)); t = bpy.context.object
        t.rotation_euler = (0, math.radians(90), 0); t.data.materials.append(om); parts.append(t)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(-0.6, 0, 1.9)); c = bpy.context.object; c.scale = (2.6, 1.7, 1.3)
    cm, cb = principled('Cabin', (0.08, 0.09, 0.1), 0.2); c.data.materials.append(cm); parts.append(c)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(-2.4, 0, 3.0)); a = bpy.context.object; a.scale = (0.25, 2.2, 0.15); a.data.materials.append(hm); parts.append(a)
    root = bpy.data.objects.new('Boat', None); bpy.context.scene.collection.objects.link(root)
    for p_ in parts: p_.parent = root
    # wake: foamy streak behind the boat
    bpy.ops.mesh.primitive_plane_add(size=1, location=(-30, 0, 0.12)); wk = bpy.context.object; wk.scale = (50, 6, 1); wk.parent = root
    wkm = bpy.data.materials.new('Wake'); wkm.use_nodes = True; N = wkm.node_tree.nodes; L = wkm.node_tree.links; b = N['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.85, 0.88, 0.9, 1); b.inputs['Roughness'].default_value = 0.6
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Generated'], sep.inputs[0])
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 8; nz.inputs['Detail'].default_value = 8; L.new(tc.outputs['Generated'], nz.inputs['Vector'])
    yv = N.new('ShaderNodeMath'); yv.operation = 'PINGPONG'; yv.inputs[1].default_value = 0.5; L.new(sep.outputs['Y'], yv.inputs[0])
    vee = N.new('ShaderNodeMapRange'); vee.inputs['From Min'].default_value = 0.0; vee.inputs['From Max'].default_value = 0.5; L.new(yv.outputs[0], vee.inputs['Value'])
    fade = N.new('ShaderNodeMath'); fade.operation = 'MULTIPLY'; L.new(sep.outputs['X'], fade.inputs[0]); L.new(vee.outputs['Result'], fade.inputs[1])
    a2 = N.new('ShaderNodeMath'); a2.operation = 'MULTIPLY'; L.new(fade.outputs[0], a2.inputs[0]); L.new(nz.outputs['Fac'], a2.inputs[1])
    pw = N.new('ShaderNodeMath'); pw.operation = 'POWER'; pw.inputs[1].default_value = 1.6; L.new(a2.outputs[0], pw.inputs[0])
    L.new(pw.outputs[0], b.inputs['Alpha']); wk.data.materials.append(wkm)
    return root

def shot_simultaneous(name='M1', n=None):
    n = n or B(1)
    env_ocean(220, H + 'kloofendal_overcast_puresky_4k.hdr', n)
    sc = bpy.context.scene
    boat = rescue_boat(); rig, ac = load_perseus(3.0)
    tgt = bpy.data.objects.new('Tgt', None); sc.collection.objects.link(tgt)
    cam = film.make_camera(24, 22, tgt); cam.data.dof.use_dof = False; cam.data.clip_end = 5000
    cam.constraints.clear() if hasattr(cam.constraints, 'clear') else None
    for f in range(n):
        t = f / (n - 1)
        boat.location = (-90 + 9 * f / FPS, -40, 0); boat.rotation_euler = (0, 0, 0)
        rig.location = (60 + 55 * f / FPS * math.cos(0.6), 40 + 55 * f / FPS * math.sin(0.6), 25); rig.rotation_euler = (0, 0, 0.6 + math.pi)
        cam.location = Vector((-15 + 6 * t, 0, 200)); cam.rotation_euler = (0, 0, 0)
        film.key_obj(boat, f); film.key_obj(rig, f); film.key_obj(cam, f)
    film.render_shot(name, n)

JOBS['T1'] = shot_thermal
JOBS['M1'] = shot_simultaneous

for s in SHOTS:
    JOBS[s]()
print('SPEC DONE', flush=True)
