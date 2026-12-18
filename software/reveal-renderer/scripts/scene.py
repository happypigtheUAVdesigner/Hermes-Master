import bpy, math, sys
from mathutils import Vector
STL="/Users/jayden/Talaria/HermesReveal/spearhead3.stl"

HAZE=0.0
def build(res=(1920,1080), samples=24, haze=0.0):
    global HAZE; HAZE=haze
    for x in list(bpy.data.objects): bpy.data.objects.remove(x)
    sc=bpy.context.scene
    bpy.ops.wm.stl_import(filepath=STL, global_scale=0.001)
    ac=bpy.context.selected_objects[0]; ac.name="Hermes"
    me=ac.data
    me.shade_smooth()
    try: me.set_sharp_from_angle(angle=math.radians(35))
    except Exception as e: print("sharp", e)
    # centre: origin at mid body
    ac.location=(-0.333,0,-0.0)
    bpy.ops.object.transform_apply(location=True)
    # material: dark graphite anodised metal
    m=bpy.data.materials.new("Graphite"); m.use_nodes=True
    b=m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value=(0.055,0.058,0.064,1)
    b.inputs["Metallic"].default_value=1.0
    b.inputs["Roughness"].default_value=0.26
    try: b.inputs["Coat Weight"].default_value=0.35; b.inputs["Coat Roughness"].default_value=0.08
    except: pass
    me.materials.append(m)
    # floor: black glossy
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0,0,-0.16))
    fl=bpy.context.object; fm=bpy.data.materials.new("Floor"); fm.use_nodes=True
    fb=fm.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value=(0.0018,0.0018,0.002,1); fb.inputs["Roughness"].default_value=0.9
    fb.inputs["Specular IOR Level"].default_value=0.0
    fl.data.materials.append(fm)
    # world: near black
    w=bpy.data.worlds.new("W"); sc.world=w; w.use_nodes=True
    w.node_tree.nodes["Background"].inputs[0].default_value=(0.002,0.002,0.0025,1)
    w.node_tree.nodes["Background"].inputs[1].default_value=1
    # lights
    def area(name, loc, size, power, color=(1,1,1), shape='RECTANGLE', sy=None, spread=180):
        L=bpy.data.lights.new(name,'AREA'); L.energy=power; L.size=size; L.color=color
        L.shape=shape
        if sy: L.size_y=sy
        L.spread=math.radians(spread)
        o=bpy.data.objects.new(name,L); sc.collection.objects.link(o); o.location=loc
        t=o.constraints.new('TRACK_TO'); t.target=ac; t.track_axis='TRACK_NEGATIVE_Z'; t.up_axis='UP_Y'
        return o
    key=area("Key",(0.5,-0.9,1.3),1.0,45,(1,0.96,0.92),'RECTANGLE',0.3,40)
    rimL=area("RimL",(-1.3,1.1,0.75),0.12,300,(0.72,0.84,1.0),'RECTANGLE',1.0,70)
    rimR=area("RimR",(1.4,0.9,0.7),0.12,240,(1,0.93,0.86),'RECTANGLE',1.0,70)
    top=area("Top",(0,0,1.8),1.6,18,(1,1,1),'RECTANGLE',0.08,25)
    # camera
    cd=bpy.data.cameras.new("Cam"); cam=bpy.data.objects.new("Cam",cd); sc.collection.objects.link(cam); sc.camera=cam
    cd.lens=50; cd.sensor_width=36
    cd.dof.use_dof=True; cd.dof.aperture_fstop=2.8
    tgt=bpy.data.objects.new("Tgt",None); sc.collection.objects.link(tgt)
    tc=cam.constraints.new('TRACK_TO'); tc.target=tgt; tc.track_axis='TRACK_NEGATIVE_Z'; tc.up_axis='UP_Y'
    cd.dof.focus_object=tgt
    # render
    r=sc.render; r.engine='CYCLES'; r.resolution_x,r.resolution_y=res; r.resolution_percentage=100
    sc.cycles.samples=samples; sc.cycles.use_denoising=True
    try: sc.cycles.denoiser='OPENIMAGEDENOISE'
    except: pass
    sc.cycles.max_bounces=4; sc.render.use_persistent_data=True; sc.cycles.adaptive_threshold=0.03; sc.cycles.device='GPU'
    try:
        pr=bpy.context.preferences.addons['cycles'].preferences; pr.compute_device_type='METAL'; pr.get_devices()
        for dv in pr.devices: dv.use=True
        print('DEVICES',[(dv.name,dv.type,dv.use) for dv in pr.devices])
    except Exception as e: print('GPU fail',e)
    if HAZE>0:
        vn=w.node_tree.nodes.new('ShaderNodeVolumePrincipled'); vn.inputs['Density'].default_value=HAZE
        vn.inputs['Anisotropy'].default_value=0.55
        w.node_tree.links.new(vn.outputs[0], w.node_tree.nodes['World Output'].inputs['Volume'])
        sc.cycles.volume_step_rate=4.0
    sc.view_settings.view_transform='AgX'
    try: sc.view_settings.look='AgX - High Contrast'
    except: pass
    r.film_transparent=False
    r.image_settings.file_format='PNG'
    return dict(ac=ac,cam=cam,tgt=tgt,key=key,rimL=rimL,rimR=rimR,top=top,floor=fl)
