"""Export every visible body of the open Perseus design as its own binary STL (mm) for Blender rendering.
Writes to ~/Talaria/HermesReveal/perseus_stl/ and a log next to it. Does not modify the design."""
import adsk.core, adsk.fusion, traceback, os, re

OUTDIR = os.path.expanduser('~/Talaria/HermesReveal/perseus_stl')
LOG = os.path.expanduser('~/Talaria/HermesReveal/perseus_export_log.txt')

def run(context):
    app = adsk.core.Application.get(); lines = []
    try:
        os.makedirs(OUTDIR, exist_ok=True)
        target = None
        for d in app.documents:
            lines.append('doc: ' + d.name)
            if 'perseus' in d.name.lower(): target = d
        if target is None:
            target = app.activeDocument; lines.append('no Perseus document found; using active: ' + target.name)
        target.activate()
        design = adsk.fusion.Design.cast(target.products.itemByProductType('DesignProductType'))
        root = design.rootComponent; em = design.exportManager
        bodies = []
        for b in root.bRepBodies: bodies.append(('root', b))
        for occ in root.allOccurrences:
            for b in occ.bRepBodies: bodies.append((occ.fullPathName, b))
        n = 0
        for path, b in bodies:
            vis = b.isVisible
            name = re.sub(r'[^A-Za-z0-9_\-]+', '_', (path + '__' + b.name))[:120]
            bb = b.boundingBox
            lines.append(f'{"VIS" if vis else "hid"} {name} vol={b.volume:.1f}cm3 bbox={[round(v,2) for v in bb.minPoint.asArray()]}..{[round(v,2) for v in bb.maxPoint.asArray()]}')
            if not vis: continue
            opts = em.createSTLExportOptions(b, os.path.join(OUTDIR, name + '.stl'))
            opts.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
            opts.isBinaryFormat = True
            opts.sendToPrintUtility = False
            em.execute(opts); n += 1
        lines.append(f'EXPORTED {n} bodies to {OUTDIR}')
    except Exception:
        lines.append(traceback.format_exc())
    with open(LOG, 'w') as f: f.write('\n'.join(lines))
