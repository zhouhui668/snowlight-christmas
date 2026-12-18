"""Model and render the original Snowlight card artwork in Blender 4.5.

blender -b -t 8 -P source/render.py -- village /path/to/renders [preview]
Other subjects: gift, rabbit. Use the same camera for both states of each scene.
"""

import json
import math
from math import cos, pi, sin, sqrt
from pathlib import Path
import random
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import noise
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
subject, output = args[0], Path(args[1])
preview = 'preview' in args
output.mkdir(parents=True, exist_ok=True)
rng = random.Random(37326)
TAU = 2 * pi


def linear(rgb):
    rgb = rgb.lstrip('#')
    channels = [int(rgb[i:i+2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c < .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels)


def rgba(rgb):
    return (*linear(rgb), 1.)


def mat(name, color, roughness=.62, metal=0, emission=0, bump=0, scale=12, subsurface=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = rgba(color)
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = rgba(color)
    shader.inputs['Roughness'].default_value = roughness
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Subsurface Weight'].default_value = subsurface
    if emission:
        shader.inputs['Emission Color'].default_value = rgba(color)
        shader.inputs['Emission Strength'].default_value = emission
    if bump:
        noise = nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = scale
        noise.inputs['Detail'].default_value = 4.
        coordinate = nodes.new('ShaderNodeTexCoord')
        links.new(coordinate.outputs['Object'], noise.inputs['Vector'])
        b = nodes.new('ShaderNodeBump')
        b.inputs['Strength'].default_value = bump
        b.inputs['Distance'].default_value = .035
        links.new(noise.outputs['Fac'], b.inputs['Height'])
        links.new(b.outputs['Normal'], shader.inputs['Normal'])
    return m


def decorate(obj, name, material, smooth=False):
    obj.name = name
    if material:
        obj.data.materials.append(material)
    if smooth:
        for face in obj.data.polygons:
            face.use_smooth = True
    return obj


def bevel(obj, width, segments=3):
    mod = obj.modifiers.new('Soft hand-shaped edges', 'BEVEL')
    mod.width = width
    mod.segments = segments
    mod.affect = 'EDGES'
    mod = obj.modifiers.new('Weighted normals', 'WEIGHTED_NORMAL')
    mod.keep_sharp = True


def box(name, origin, size, material, edge=.03, angle=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=origin)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.rotation_euler.z = angle
    decorate(o, name, material)
    if edge:
        bevel(o, edge)
    return o


def mesh(name, verts, faces, material, smooth=False):
    m = bpy.data.meshes.new(name)
    m.from_pydata(verts, [], faces)
    m.update()
    o = bpy.data.objects.new(name, m)
    bpy.context.collection.objects.link(o)
    return decorate(o, name, material, smooth)


sphere_cache = {}


def ellipsoid(name, origin, radii, material, angle=(0, 0, 0)):
    # Share mesh data for the many snowcaps and light bulbs in the scene.
    if material.name not in sphere_cache:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12)
        template = decorate(bpy.context.object, name, material, True)
        sphere_cache[material.name] = template.data
        bpy.data.objects.remove(template, do_unlink=True)
    o = bpy.data.objects.new(name, sphere_cache[material.name])
    bpy.context.collection.objects.link(o)
    o.location, o.scale, o.rotation_euler = origin, radii, angle
    return o


def line(name, pts, width, material, cyclic=False):
    data = bpy.data.curves.new(name, 'CURVE')
    data.dimensions = '3D'
    data.resolution_u = 1
    data.bevel_depth = width
    data.bevel_resolution = 2
    data.use_fill_caps = True
    spline = data.splines.new('POLY')
    spline.points.add(len(pts) - 1)
    for p, xyz in zip(spline.points, pts):
        p.co = (*xyz, 1)
    spline.use_cyclic_u = cyclic
    data.materials.append(material)
    o = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(o)
    return o


def move_into(objects, coll):
    for o in objects:
        others = list(o.users_collection)
        coll.objects.link(o)
        for c in others:
            c.objects.unlink(o)


def collection(name):
    coll = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(coll)
    return coll


def area(name, pos, target, power, color, size, shape='DISK', size_y=None):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy, data.color, data.shape, data.size = power, linear(color), shape, size
    if size_y is not None:
        data.size_y = size_y
    ob = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat('-Z', 'Y').to_euler()
    return ob


def point(name, pos, power, color, softness):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy, d.color, d.shadow_soft_size = power, linear(color), softness
    ob = bpy.data.objects.new(name, d)
    bpy.context.collection.objects.link(ob)
    ob.location = pos
    return ob


def camera(pos, target, lens=42, ortho=None):
    d = bpy.data.cameras.new('Camera')
    c = bpy.data.objects.new('Camera', d)
    bpy.context.collection.objects.link(c)
    c.location = pos
    c.rotation_euler = (Vector(target) - c.location).to_track_quat('-Z', 'Y').to_euler()
    d.lens, d.clip_end = lens, 500
    if ortho:
        d.type, d.ortho_scale = 'ORTHO', ortho
    bpy.context.scene.camera = c
    bpy.context.view_layer.update()
    return c


def project(c, point, digits=5):
    p = world_to_camera_view(bpy.context.scene, c, Vector(point))
    return [round(p.x, digits), round(1 - p.y, digits)]


def setup(width, height, transparent=True, world='7a91b8', strength=.27, samples=48):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sphere_cache.clear()
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = min(16, samples) if preview else samples
    scene.cycles.use_denoising = True
    scene.cycles.adaptive_threshold = .045 if preview else .018
    scene.cycles.max_bounces = 7
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 52 if preview else 100
    scene.render.film_transparent = transparent
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = .35
    scene.world = bpy.data.worlds.new('Atmosphere')
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = rgba(world)
    bg.inputs['Strength'].default_value = strength
    if 'metal' in args:
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'METAL'
        prefs.refresh_devices()
        for device in prefs.devices:
            device.use = device.type == 'METAL'
        scene.cycles.device = 'GPU'
    return scene


def render(name):
    bpy.context.scene.render.filepath = str(output / f'{name}.png')
    bpy.ops.render.render(write_still=True)


def star(name, origin, radius, depth, material, plane='xz', tips=5, angle=pi/2):
    verts = []
    x, y, z = origin
    for side in (-1, 1):
        for k in range(tips * 2):
            a = angle + k * pi / tips
            r = radius if k % 2 == 0 else radius * .44
            if plane == 'xz':
                verts.append((x + cos(a)*r, y + side*depth/2, z + sin(a)*r))
            else:
                verts.append((x + cos(a)*r, y + sin(a)*r, z + side*depth/2))
    n = 2*tips
    faces = [tuple(reversed(range(n))), tuple(range(n, 2*n))]
    faces += [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)]
    o = mesh(name, verts, faces, material)
    bevel(o, depth * .21, 3)
    return o


def cloth(name, centerline, material, width, thickness):
    # Sweep a satin ribbon along a curve, varying the twist and curled edges.
    verts, faces = [], []
    rows = len(centerline)
    cross = 8
    for i, (x, y, z, twist) in enumerate(centerline):
        width_scale = .65 + .35 * sin(pi * i / (rows - 1))
        for j in range(cross + 1):
            s = (j / cross * 2 - 1)
            edge = s * width * width_scale / 2
            verts.append((x, y + edge*cos(twist), z + edge*sin(twist) + .060*s*s))
            if i and j:
                k = len(verts)-1
                faces.append((k-cross-2, k-cross-1, k, k-1))
    o = mesh(name, verts, faces, material, True)
    n = o.modifiers.new('Satin thickness', 'SOLIDIFY')
    n.thickness = thickness
    bevel(o, thickness*.55, 2)
    return o


def gift():
    scene = setup(1080, 1080, world='d9aac4', strength=.38, samples=64)
    scene.view_settings.exposure = .4
    c = camera((5.5, -8.4, 5.25), (0,0,1.37), ortho=5.5)
    area('Soft cider key', (-3,-4,7), (0,0,1.6), 880, 'ffd5ae', 5)
    area('Icy silk edge', (3,3,5), (0,0,1.5), 1470, '9be9ff', 3)
    area('Long satin reflection', (-5,1.5,3), (0,0,1.5), 530, 'ff78a2', 4, 'RECTANGLE', 2)
    area('Front bounce', (2,-6,2), (0,0,1), 230, 'ffe7d9', 4)
    velvet = mat('Ruby velvet paper', '781331', .59, .05, bump=.15, scale=94)
    velvet.node_tree.nodes.get('Principled BSDF').inputs['Sheen Weight'].default_value = .36
    crimson = mat('Cerise lid velvet', '921a3a', .54, .06, bump=.13, scale=91)
    inner = mat('Inside dark cherry', '461128', .82)
    gold = mat('Champagne satin', 'ffbc68', .34, .70, bump=.09, scale=185)
    gold.node_tree.nodes.get('Principled BSDF').inputs['Anisotropic'].default_value = .52
    seam = mat('Stamped gold', 'd38b4e', .32, .72)
    ink = mat('Blind embossed motif', 'ab2c48', .55, .28)
    white = mat('Ivory card stock', 'ffe3ad', .46)
    wax = mat('Ruby wax', 'b22036', .36, .12)
    base, lid = collection('Box body'), collection('Lid and bow')
    before = set(bpy.data.objects)
    box('Base', (0,0,.12), (2.91,2.50,.24), velvet, .07)
    for y in (-1.20,1.20):
        box('Paper wall', (0,y,.82), (2.91,.115,1.54), velvet, .06)
        box('Inside wall', (0,y-math.copysign(.068,y),.86), (2.69,.048,1.37), inner, .018)
    for x in (-1.395,1.395):
        box('Paper wall', (x,0,.82), (.129,2.40,1.54), velvet, .057)
        box('Inside wall', (x-math.copysign(.073,x),0,.86), (.055,2.27,1.37), inner, .018)
    box('Interior floor', (0,0,.27), (2.71,2.29,.17), inner, .035)
    box('Satin front', (0,-1.265,.82), (.47,.026,1.53), gold, .012)
    box('Satin side', (1.462,0,.82), (.022,.47,1.53), gold, .01)
    box('Bottom gilding', (0,-1.261,.16), (2.76,.013,.022), seam, .005)
    box('Bottom gilding', (1.461,0,.16), (.014,2.33,.022), seam, .005)
    box('Satin edge', (.197,-1.281,.82), (.014,.008,1.51), white, .003)
    box('Satin edge', (-.197,-1.281,.82), (.014,.008,1.51), seam, .003)
    for i in range(25):
        x, z = rng.uniform(-1.34,1.34), rng.uniform(.26,1.54)
        if abs(x) > .31:
            star('Pressed star', (x,-1.263,z), rng.uniform(.022,.072), .012, ink if i%4 else seam, tips=4)
    for i in range(9):
        y, z = rng.choice((-1,1))*rng.uniform(.34,1.07), rng.uniform(.25,1.53)
        ellipsoid('Foil pinprick', (1.464,y,z), (.007,.016,.018), seam)
    move_into(set(bpy.data.objects)-before, base)

    before = set(bpy.data.objects)
    box('Velvet lid', (0,0,1.783), (3.08,2.67,.43), crimson, .105)
    box('Gilded inset', (0,-1.337,1.688), (2.88,.018,.024), gold, .006)
    box('Gilded inset', (1.54,0,1.688), (.018,2.48,.024), gold, .006)
    box('Lid front ribbon', (0,-1.344,1.788), (.47,.031,.40), gold, .014)
    box('Lid side ribbon', (1.546,0,1.788), (.026,.47,.40), gold, .012)
    box('Top ribbon', (0,0,2.004), (.47,2.61,.043), gold, .017)
    box('Top ribbon', (0,0,2.019), (3.02,.47,.040), gold, .016)
    for side in (-1,1):
        for stratum, reach, rise, width in [(0,1.23,.74,.51),(1,.88,.87,.38)]:
            knots = []
            for i in range(66):
                t = i/65
                a = t*TAU
                x = side*reach*(.5-.5*cos(a))
                z = 2.10 + rise*sin(pi*t)**.82 + .16*sin(a)
                y = .02 + .28*sin(a)*(1 if stratum==0 else -1) + stratum*.06
                knots.append((x, y, z, side*(.08 + sin(a)*.95) + stratum*.29))
            cloth('Satin bow loop', knots, gold, width, .027)
        knots = []
        for i in range(49):
            t = i/48
            knots.append((side*(.10+1.12*t), -.08-.66*t, 2.12+.31*sin(pi*t)-.24*t**7, side*(.30+sin(pi*t)*.92)))
        cloth('Curled ribbon tail', knots, gold, .45, .024)
    ellipsoid('Gathered bow knot', (0,-.045,2.15), (.31,.34,.21), gold, (.2,0,.13))
    for j in range(5):
        x = -.19 + .094*j
        line('Pleated silk', [(x,-.32+u*.026,2.24+.09*sin(pi*u/19)) for u in range(20)], .012, seam)
    # Gift tag hangs over the lid on a gold cord.
    tag = box('Gift tag', (-.66,-1.361,1.51), (.50,.048,.73), white, .072)
    tag.rotation_euler.y = -.25
    ellipsoid('Wax star seal', (-.638,-1.398,1.51), (.153,.036,.145), wax)
    star('Wax impression', (-.638,-1.428,1.51), .095, .022, gold, tips=4)
    line('Twisted tag string', [(-.14,-.27,2.18),(-.37,-.75,2.11),(-.58,-1.25,2.035),(-.74,-1.382,1.87)], .019, seam)
    move_into(set(bpy.data.objects)-before, lid)
    lid.hide_render = True
    render('box')
    lid.hide_render = False
    base.hide_render = True
    render('lid')
    (output/'gift-layout.json').write_text(json.dumps({'mouth':project(c, (0,0,1.60))}, separators=(',',':')))


def terrain_height(x,y):
    path_x = .88*sin((y+2)*.24)
    return (-.12 + (.68+.28*sin(.52*x+.18*y)+.19*cos(.72*y-.42*x)) *
            (1-math.exp(-max(0.,abs(x-path_x)-1.0)**2/4)) + .07*sin(.82*y)
            + .062 * noise.fractal(Vector((x*.66,y*.63,.21)), .85, 2., 3))


def mountain_range(name, y, base, height, material, peaks, step, seed):
    gen = random.Random(seed)
    top = []
    # Irregular ridge with high shoulders and gullies.
    for i in range(-peaks*3,peaks*3+1):
        x = i * step
        zz = base + height*(.52 + .22*sin(i*.93) + .24*sin(i*.32) + .13*gen.random())
        top.append((x, y + gen.uniform(-1.5,1.5), max(base+.8,zz)))
    verts, faces = [], []
    for i, (x,yy,zz) in enumerate(top):
        verts.extend([(x,yy,zz), (x+.8,yy-3.2,base+(zz-base)*.50), (x+1.2,yy-5.8,base-1.6)])
        if i:
            j=3*i
            faces.extend([(j-3,j,j+1), (j-3,j+1,j-2), (j-2,j+1,j+2), (j-2,j+2,j-1)])
    return mesh(name, verts, faces, material)


def pine_tier(name, origin, radius, height, material, snow, phase, cap=.80, detail=44):
    x,y,z = origin
    verts, faces = [], []
    # The outer edge rises and falls with individual curved boughs.
    rings = [(0.01,.99),(.20,.82),(.51,.56),(.83,.23),(1.,.04),(.78,-.03),(.05,-.02)]
    for ir, (r, h) in enumerate(rings):
        for i in range(detail):
            a = TAU*i/detail
            lobes = .51*sin(7*a+phase) + .29*sin(11*a-phase) + .20*cos(3*a+phase)
            rr = r*radius*(1+(.085+.12*r)*lobes)
            zz = height*(h+.16*r*lobes) + .04*radius*sin(a+phase)
            verts.append((x+cos(a)*rr,y+sin(a)*rr,z+zz))
            if ir:
                k = ir*detail+i
                m = ir*detail+(i+1)%detail
                faces.append((k-detail,k,m,m-detail))
    mesh(name, verts, faces, material, True)
    if snow:
        verts, faces = [], []
        def surface_h(r):
            for (r0,h0),(r1,h1) in zip(rings[:4],rings[1:5]):
                if r <= r1:
                    return h0 + (h1-h0) * max(0.,(r-r0)/(r1-r0))
            return rings[4][1]
        for ir,(r,h) in enumerate(rings[:5]):
            for i in range(detail):
                a = TAU*i/detail
                lobes = .51*sin(7*a+phase) + .29*sin(11*a-phase) + .20*cos(3*a+phase)
                lobed_edge = (.5+.5*sin(a*5+phase*2))**1.3
                u = r * min(.99,cap+.11*lobed_edge*r)
                rr = u*radius*(1+(.085+.12*u)*lobes)
                zz = height*(surface_h(u)+.16*u*lobes) + .04*radius*sin(a+phase) + .07*radius*(1-.58*u)
                verts.append((x+cos(a)*rr,y+sin(a)*rr,z+zz))
                if ir:
                    k = ir*detail+i
                    m = ir*detail+(i+1)%detail
                    faces.append((k-detail,k,m,m-detail))
        snowcap = mesh('Sculpted frosting', verts, faces, snow, True)
        solidify = snowcap.modifiers.new('Overhanging soft edge', 'SOLIDIFY')
        solidify.thickness = max(.025,.075*radius)


def forest_tree(x,y,scale, greens,snow, phase=0, back=False):
    z = terrain_height(x,y) - .10
    for k in range(4):
        r=(.83-.16*k)*scale
        pine_tier('Pine boughs', (x+sin(k*.58+phase)*.07*scale,y,z+(.45+.49*k)*scale), r,
                  (1.35-.13*k)*scale, greens[k%len(greens)], snow, phase+k*1.1,
                  .79 + .035*k, detail=18 if back else 38)


def cottage(x,y,s,angle,wood,roof,snow,trim,window,window_cold, lamps, smokes, snow_mats,
            accents, garland, design=0):
    g = terrain_height(x,y) - .10
    def loc(x1,y1,z1):
        return (x + (x1*cos(angle)-y1*sin(angle))*s, y + (x1*sin(angle)+y1*cos(angle))*s,g+z1*s)
    def shape(name,x1,y1,z1,a,b,c,palette,edge=.035):
        return box(name,loc(x1,y1,z1),(a*s,b*s,c*s),palette,edge*s,angle)
    w = 1.2
    d = 1.00
    wallh = 1.69
    ridge = 2.77 if design!=2 else 3.06
    shape('Stone foundation',0,0,.11,2.47,2.02,.29,trim,.09)
    shape('Cottage walls',0,0,.98,2.36,1.91,1.69,wood,.058)
    for yy in (-d,d):
        mesh('Gable', [loc(-w,yy,wallh),loc(w,yy,wallh),loc(.035,yy,ridge),
              loc(-w,yy+.10,wallh),loc(w,yy+.10,wallh),loc(.035,yy+.10,ridge)],
             [(0,2,1),(3,4,5),(0,1,4,3),(0,3,5,2),(1,2,5,4)],wood)
    for side in (-1,1):
        for material, lift, thick in [(roof,0,.10), (snow,.12,.17)]:
            verts, faces = [], []
            for i in range(11):
                t = i/10
                for j in range(15):
                    u = j/14
                    y1 = (u-.5)*2.37
                    wave = (sin(36*u+side)+sin(23*u))*t**4
                    x1 = side*t*(1.46+.022*wave)
                    z1 = ridge-(ridge-1.56)*t+lift - .051*sin(pi*t) + .023*wave
                    verts.append(loc(x1,y1,z1))
                    if i and j:
                        a = len(verts)-1
                        faces.append((a-16,a-15,a,a-1) if side==1 else (a-1,a,a-15,a-16))
            o=mesh('Snow on pitched roof' if lift else 'Carved roof',verts,faces,material,True)
            solid = o.modifiers.new('Deep roof edge', 'SOLIDIFY')
            solid.thickness = thick*s
            bevel(o,.045*s,3)
        line('Front fascia', [loc(.01,-1.174,ridge-.011),loc(side*1.45,-1.18,1.55)], .061*s, trim)
        line('Wood beam', [loc(side*1.11,-.995,.24),loc(side*1.11,-.995,1.58)], .055*s, trim)
        for j in range(5):
            f = rng.uniform(.28,.92)
            length = rng.uniform(.076,.30)
            shape('Icicle', side*f*1.44,-1.171,ridge-(ridge-1.56)*f-.42*length,.025,.033,length,snow,.013)
    shape('Carved lower crossbar',0,-.987,.42,2.19,.065,.09,trim,.016)
    shape('Gable crossbeam',0,-1.027,1.60,2.38,.111,.14,trim,.022)
    if design!=2:
        for k in range(7):
            h=.267+k*.182
            for side in (-1,1):
                line('Fine wood siding',[loc(side*.29,-.964,h),loc(side*1.12,-.964,h)],.008*s,trim)
            line('Fine side siding',[loc(1.183,-.89,h),loc(1.183,.90,h)],.008*s,trim)
    shape('Chimney',.82,.38,2.22,.39,.39,1.02,roof,.055)
    shape('Chimney cap',.82,.38,2.71,.51,.51,.14,trim,.049)
    shape('Chimney snow',.82,.38,2.80,.55,.50,.11,snow,.049)
    smokes.append(loc(.82,.38,2.85))
    for xw, zw, ww, hh in [(-.64,1.10,.47,.55),(.64,1.10,.47,.55),(.016,2.12,.34,.43)]:
        shape('Deep window casing',xw,-.999,zw,ww+.12,.15,hh+.14,trim,.055)
        pane = shape('Honey light behind glass',xw,-1.076,zw,ww,.026,hh,window,.047)
        lamps.append((pane,window_cold))
        shape('Window sill',xw,-1.101,zw-hh*.48,ww+.13,.20,.079,trim,.022)
        shape('Snow on sill',xw,-1.112,zw-hh*.48+.050,ww+.125,.18,.057,snow,.021)
        shape('Window mullion',xw,-1.101,zw,.039,.037,hh,trim,.010)
        shape('Window rail',xw,-1.102,zw+.015,ww,.032,.046,trim,.009)
    shape('Swept arch door',0,-1.035,.63,.54,.11,.93,trim,.109)
    shape('Door panel',0,-1.107,.66,.40,.038,.78,roof,.08)
    ellipsoid('Knob',loc(.125,-1.148,.59),(.042*s,.036*s,.043*s),window_cold)
    shape('Snowy step',0,-1.20,.20, .84,.45,.16,snow,.076)
    spruce, berry, foil = accents
    if garland:
        for side in (-1,1):
            for j in range(15):
                t=.032+j*.065
                x1=side*t*1.42
                z1=ridge-(ridge-1.56)*t-.045*sin(pi*t)-.102
                o=ellipsoid('Festive eave lights',loc(x1,-1.214,z1),
                            (.032*s,.037*s,.041*s),window if j%3 else berry)
                lamps.append((o,window_cold))
        for j in range(18):
            a=j*TAU/18
            ellipsoid('Pine wreath',loc(.126*cos(a),-1.139,.83+.113*sin(a)),
                      (.048*s,.041*s,.042*s),spruce,(0,a,angle))
        for j in range(6):
            a=j*TAU/6
            ellipsoid('Wreath berry',loc(.122*cos(a),-1.172,.83+.106*sin(a)),
                      (.023*s,.026*s,.024*s),berry)
        star('Gilded wreath tie',loc(0,-1.181,.742),.045*s,.022*s,foil,tips=4)
    for j in range(5):
        side=rng.choice((-1,1)); a=rng.uniform(.25,.87)
        ellipsoid('Drift at doorstep', loc(side*a,-1.22+rng.uniform(-.11,.07),.19),
                  (rng.uniform(.14,.28)*s,.24*s,rng.uniform(.09,.18)*s),snow_mats[j%len(snow_mats)])
    if design!=2 or garland:
        p=point('Firelight on snow',loc(0,-1.43,1.17),s*s*(47 if garland else 16),'ffb174',.62*s)
        lamps.append((p,0.))
        if garland:
            for xw in (-.65,.65):
                lamps.append((area('Window light spill',loc(xw,-1.22,1.09),loc(xw,-2.7,.13),
                                   s*s*31,'ffc285',.32*s),0.))
    return loc(0,-1.09,2.12)


def village():
    scene = setup(1728, 900, world='adc6fa', strength=.32, samples=56)
    c = camera((0,-26.0,7.30), (0,6.0,3.80), lens=34)
    scene.view_settings.exposure = .20
    moon = area('Blue moon on snowy roofs', (-8,7.2,16), (1,1,0), 3860, 'afcaff', 14)
    blue = area('Soft lavender sky bounce', (10,-10,14), (0,5,0), 2190, 'c0a9f8', 20)
    area('Moon haze on ridges', (-18,35,15), (0,30,2), 10000, 'b0aae7', 24)
    snow = mat('Pearlescent snow', 'dbdafa', .69, bump=.19, scale=23, subsurface=.09)
    ice = mat('Compacted snowy lane', 'c8d0e9', .51, .073, bump=.19, scale=25)
    drifts = [mat('Soft snow shadow','c2ceef',.7,subsurface=.07), snow, mat('Lavender snow','ccd0f6',.72)]
    greens = [mat('Balsam evergreen','105251',.64,bump=.2,scale=18),mat('Blue spruce','1e6661',.69,bump=.13,scale=26),mat('Deep spruce','104047',.61)]
    distant = [mat('Distant silver fir','5873a1',.82),mat('Distant blue fir','435c85',.83)]
    trunks = mat('Milled walnut','533448',.68,bump=.23,scale=24)
    trunks2 = mat('Painted fir trim','16494b',.62,bump=.22,scale=21)
    warm = mat('Honey pane', 'ffb55b', .36, emission=3.0)
    cold = mat('Unlit cool glass','495a8c',.33,metal=.12)
    wood = [mat('Rosewood cottage','894353',.58,bump=.23,scale=15),mat('Spiced gingerbread','a15a4b',.69,bump=.19,scale=19),mat('Cream and peach plaster','bf8876',.63,bump=.18,scale=22),mat('Spruce green cottage','386060',.62,bump=.17,scale=25)]
    roofs = [mat('Terracotta shingles','704454',.69,bump=.16,scale=31),mat('Warm slate','4d4674',.72,bump=.16,scale=41),mat('Navy shake roof','333959',.69,bump=.22,scale=39)]
    gold = mat('Brushed gold foil','ecab54',.31,.60)
    silver = mat('Frosted silver foil','778aaa',.48,.52)
    cherry = mat('Cranberry lacquer','bb2f50',.32,.22)
    verts, faces = [], []
    nx, ny = 155, 122
    for j in range(ny):
        y = -13 + j*58/(ny-1)
        for i in range(nx):
            x=-38+76*i/(nx-1)
            verts.append((x,y,terrain_height(x,y)))
            if j and i:
                a=len(verts)-1
                faces.append((a-nx-1,a-nx,a,a-1))
    mesh('Wind-sculpted blanket of snow',verts,faces,snow,True)
    verts, faces = [], []
    for j in range(101):
        y=-13+24.9*j/100
        for i in range(13):
            u=(i-6)/6
            w=1.47-.88*j/100 + .13*sin(.7*y+.6*u)
            x=.88*sin((y+2)*.24)+u*w
            verts.append((x,y,terrain_height(x,y)+.026-.018*(abs(u)**3)))
            if j and i:
                a=len(verts)-1
                faces.append((a-14,a-13,a,a-1))
    mesh('Snowy lane winds through the village',verts,faces,ice,True)
    mountain_range('Far alpine silhouettes', 65, .21,12.5,mat('Hazy periwinkle ridges','646384',.91,emission=.13),10,4.7,1)
    mountain_range('Lower alpine silhouettes', 47, .03,7.5,mat('Soft blue ridges','415a76',.89,emission=.09),14,2.9,12)
    for i in range(136):
        x=rng.uniform(-36,36)
        y=rng.uniform(14,39)
        s=rng.uniform(.57,2.02)
        forest_tree(x,y,s,distant,drifts[0] if i%3==0 else None,rng.random()*TAU,True)
    for x,y,s in [(-8,-3.3,2.41),(8.05,-2.3,2.38),(-8.6,2.0,1.93),(7.7,4.3,1.64),
                  (-9.1,7.4,1.85),(9.5,6.1,1.91),(-6.3,4.0,1.14),(5.5,6.7,1.34),
                  (-6.7,9.0,1.63),(8.0,9.1,1.81),(-3.75,9.9,1.39),(3.75,10,1.38),
                  (-10.9,-1,2.3),(10.2,-.55,2.14),(-5.65,7,1.25),(6.66,9.6,1.4),
                  (-1.7,11.2,1.63),(2.2,12.5,1.37)]:
        forest_tree(x,y,s,greens,snow,rng.random()*TAU)
    for k in range(83):
        x=rng.uniform(-12,12)
        y=rng.uniform(-9,18)
        px=.88*sin((y+2)*.24)
        if abs(x-px)<1.9:
            continue
        s=rng.uniform(.12,.62)
        ellipsoid('Snow wind-pile',(x,y,terrain_height(x,y)-.015),(s,s*rng.uniform(.7,1.64),s*rng.uniform(.14,.36)),drifts[k%3])

    lamps, smokes, windows = [], [], []
    for i,(x,y,sc,a,dsg) in enumerate([(-4.05,-.4,1.22,-.19,0),(4.38,.6,1.28,.19,2),
           (-5.85,4.45,1.04,-.24,2),(5.9,5.55,.97,.20,0),(-3.65,6.9,.86,-.13,0),
           (3.35,7.5,.84,.12,1),(-7.12,8.35,.96,-.3,0),(7.85,8.8,.89,.26,1),
           (-1.61,10.15,.66,-.16,2),(1.6,11.2,.72,.13,1)]):
        windows.append(cottage(x,y,sc,a,wood[i%4],roofs[i%3],snow,trunks if i%4!=3 else trunks2,
                               warm,cold,lamps,smokes,drifts,(greens[1],cherry,gold),i in (0,1,3),dsg))
    # Old fences, low lanterns and their reflected pools on the snow.
    for side in (-1,1):
        for ii in range(8):
            x=side*(2.14 + .64*ii)
            y=(-.75 if side==-1 else .27)+.046*ii*ii
            z=terrain_height(x,y)
            box('Fence post',(x,y,z+.23),(.104,.12,.64),trunks,.033)
            ellipsoid('Post snowcap',(x,y,z+.56),(.072,.083,.061),snow)
            if ii:
                for h in (.18,.39):
                    line('Split rail',[(last[0],last[1],last[2]+h),(x,y,z+h)],.032,trunks)
                    line('Snow on split rail',[(last[0],last[1],last[2]+h+.033),(x,y,z+h+.033)],.026,snow)
            last=(x,y,z)
    for x,y in [(-2.31,-3.9),(2.15,-3.0),(-1.61,1.12),(2.02,2.7),(-1.29,6.45),(1.37,7.5)]:
        z=terrain_height(x,y)
        box('Cast iron lantern post',(x,y,z+.52),(.09,.09,1.04),trunks2,.026)
        box('Lantern base',(x,y,z+1.05),(.26,.26,.10),trunks2,.025)
        o=box('Small lantern',(x,y,z+1.18),(.197,.197,.26),warm,.037)
        lamps.append((o,cold))
        box('Lantern top',(x,y,z+1.35),(.26,.26,.105),trunks2,.045)
        ellipsoid('Snow on lantern',(x,y,z+1.407),(.13,.141,.058),snow)
        lamps.append((point('Lantern pool',(x,y-.08,z+1.20),20,'ffb473',.24),0.))
        windows.append((x,y,z+1.23))

    # Layered tree with its distinctive bent tip, baubles and helical ribbon.
    tx,ty,tz = .07,5.05,terrain_height(.07,5.05)
    ellipsoid('Trunk', (tx,ty,tz+.64), (.27,.27,.87),trunks)
    tiers=[]
    for j in range(9):
        z=tz+.62+.69*j
        rr=2.63*(1-j/10)**1.17
        tw=(j/8)**2*.23
        hh=2.06-.107*j
        pine_tier('Celebration spruce',(tx+tw,ty,z),rr,hh,greens[j%3],snow,j*1.28,.80+j*.010,detail=64)
        tiers.append((z,rr,hh,tw))
    color_specs=[('Golden firefly','ffca74',3.8),('Blush firefly','ff805f',2.2),('Jade firefly','8bf5d0',2.3),('White firefly','fff2cb',3.3)]
    bulbs=[mat(n,col,.29,.12,e) for n,col,e in color_specs]
    baubles=[mat('Ornament red','b72451',.21,.55),mat('Opal bauble','b0eef0',.24,.47),mat('Ornament gold','eaa258',.21,.61)]
    glints=[]
    for j,(z,r,h,tw) in enumerate(tiers):
        count=round(34-2.7*j)
        for i in range(count):
            a=TAU*(i+rng.random()*.6)/count +j*.4
            rr=r*(.91+.105*rng.random())
            zz=z+h*rng.uniform(.20,.38)
            x1,y1=tx+tw+cos(a)*rr,ty+sin(a)*rr
            color=rng.choices(range(4),weights=(5,2,1,2))[0]
            rad=rng.uniform(.038,.076)*(1-.05*j)
            o=ellipsoid('Tree light',(x1,y1,zz),(rad,rad,rad*1.09),bulbs[color])
            lamps.append((o,cold))
            if sin(a)<.14:
                glints.append([*project(c,(x1,y1,zz)), color])
            if i%4==0:
                p=(tx+tw+cos(a+.065)*rr*.99,ty+sin(a+.065)*rr*.99,zz-.135)
                o=ellipsoid('Shiny bauble',p,(rad*1.70,rad*1.7,rad*1.90),baubles[(i+j)%3])
                lamps.append((o,silver))
    pts=[]
    for i in range(466):
        t=i/465
        a=TAU*5.25*t-1.02
        r=2.82*(1-t)**1.18+.08
        pts.append((tx+.22*t*t+r*cos(a),ty+r*sin(a),tz+.96+6.32*t+.05*sin(2*a)))
    ribbon=line('Gold garland',pts,.031,gold)
    lamps.append((ribbon,silver))
    topper=(tx+.28,ty-.04,tz+7.61)
    star_mat=mat('Filament of the star','ffcf77',.27,.23,3.0)
    lamps.append((star('Star over the village',topper,.51,.18,star_mat),silver))
    lamps.append((point('Golden star glow',(topper[0],topper[1]-.33,topper[2]),120,'ffcf7e',.44),0.))
    lamps.append((point('Warm snowy clearing',(tx,ty-1.3,2.46),340,'ffac60',1.25),0.))
    lamps.append((area('Warm tree spill',(.3,5,6),(.2,2,0),460,'ffb37b',6),0.))
    lamps.append((area('Windows on the lane',(-1,-1.1,3.5),(.1,-2,0),260,'f19b8a',6),0.))
    # Miniature parcels nestle together at the base of the tree.
    gifts=[mat('Copper gift wrap','b75047',.47,.17),mat('Pine gift wrap','317d78',.4,.16),
           mat('Plum gift wrap','8c4a6b',.45,.18),mat('Ivory gift wrap','f3c995',.42,.16)]
    for k,(x,y,s,a) in enumerate([(.62,3.38,.40,.22),(.14,3.01,.36,-.19),
                                 (-.46,3.39,.50,-.12),(-.89,3.42,.29,.31),
                                 (1.04,3.65,.28,-.23)]):
        z=terrain_height(x,y)
        box('Wrapped surprise',(x,y,z+.42*s),(s,s*.91,s*.84),gifts[k%4],.047,a)
        box('Gold ribbon crosswise',(x,y,z+.84*s),(.18*s,.94*s,.034),gold,.007,a)
        box('Gold ribbon lengthwise',(x,y,z+.86*s),(s*1.04,.19*s,.029),gold,.007,a)
        for side in (-1,1):
            ellipsoid('Ribbon knot',(x+side*s*.1,y,z+s),(.14*s,.14*s,.086*s),gold,(0,side*.31,a))
    # Lower snowy rock where a very faint track can appear after the thaw.
    trail_world=(4.66,-3.65,terrain_height(4.66,-3.65)+.16)
    layout={'star':project(c,topper),'treeFoot':project(c,(tx,ty-.55,tz+.65)),
            'bulbs':glints,'smoke':[project(c,p) for p in smokes],
            'windows':[project(c,p) for p in windows], 'track':project(c,trail_world)}
    (output/'village-layout.json').write_text(json.dumps(layout,separators=(',',':')))
    render('village')
    for o, cold_version in lamps:
        if o.type=='LIGHT':
            o.data.energy = cold_version
        else:
            o.material_slots[0].link = 'OBJECT'
            o.material_slots[0].material = cold_version
    moon.data.energy *= .81
    blue.data.energy *= .83
    scene.view_settings.exposure = .15
    render('village-frost')


def rabbit():
    scene = setup(920, 1024, world='d4cfff', strength=.4, samples=62)
    scene.view_settings.exposure = .42
    camera((4.1,-9.6,4.26),(0,0,1.75),ortho=4.72)
    area('Soft snow key', (-3,-5,6), (0,0,1.7), 640, 'ffdeb6', 5)
    area('Strawberry rim', (3,2,6), (0,0,2), 970, 'ff9cae', 4)
    area('Winter blue fill', (4,-2,3), (0,0,2), 315, 'badaff', 4)
    fur = mat('Marshmallow coat','f0dfda',.76,bump=.16,scale=128,subsurface=.09)
    fur.node_tree.nodes.get('Principled BSDF').inputs['Sheen Weight'].default_value = .59
    white = mat('Warmer muzzle','fff0dd',.68,bump=.12,scale=132,subsurface=.09)
    rose = mat('Pink ear fur','e49aab',.69,bump=.18,scale=80,subsurface=.12)
    dark = mat('Dark chocolate eyes','2a152d',.15,.03)
    pupil = mat('Soft blackberry nose','8b435b',.31,.04,subsurface=.07)
    scarf = mat('Raspberry knitted scarf','a9224c',.71,bump=.46,scale=69)
    red = mat('Berry stitch highlights','d25a69',.68,bump=.27,scale=73)
    cream = mat('Gold-edged envelope','ffeece',.56,bump=.14,scale=57)
    line_dark = mat('Stamped crease','c89d70',.61)
    seal = mat('Ribbon ink','a72a50',.42,.09)
    gold = mat('Letter star','ffc377',.35,.54)
    ellipsoid('Plump torso',(0,.04,1.04),(.71,.55,.80),fur,(0,-.09,0))
    ellipsoid('Cotton tail',(.56,.51,.67),(.31,.27,.30),white)
    for x in (-.43,.43):
        ellipsoid('Hind paw',(x,-.30,.38),(.37,.52,.245),fur,(.16,.09 if x<0 else -.10,-.1))
        for dx in (-.105,0,.104):
            ellipsoid('Tiny toe', (x+dx,-.686,.381),(.086,.125,.103),white)
    head=(.02,-.10,2.03)
    ellipsoid('Round head',head,(.805,.616,.678),fur,(0,.075,.08))
    for x,tilt,r0 in [(-.338,-.32,1),( .384,.22,.93)]:
        ellipsoid('Velvet ear',(x+(tilt*.46),.065,3.01),(.261,.217,.85*r0),fur,(-.12,tilt,.02))
        ellipsoid('Inner ear',(x+(tilt*.51),-.118,3.08),(.153,.087,.646*r0),rose,(-.11,tilt,.03))
        ellipsoid('Warm cheek',(x*1.33,-.60,1.96),(.257,.157,.211),white,(0,-tilt*.55,0))
    for x,y,z,rz in [(-.334,-.648,2.198,-.24),(.357,-.65,2.23,.23)]:
        ellipsoid('Black glass eye',(x,y,z),(.120,.082,.140),dark,(.1,.07,rz))
        ellipsoid('Broad eye highlight',(x-.034,y-.073,z+.055),(.028,.014,.032),white)
        ellipsoid('Secondary eye highlight',(x+.036,y-.071,z-.033),(.011,.010,.012),white)
    ellipsoid('Nose',(.018,-.777,2.058),(.116,.069,.069),pupil,(-.21,.09,0))
    line('Tiny smile',[(.01,-.773,2.022),(.01,-.775,1.974),(-.036,-.748,1.937),(-.088,-.745,1.947)],.014,pupil)
    line('Tiny smile',[(.01,-.772,1.974),(.052,-.747,1.935),(.115,-.735,1.959)],.014,pupil)
    for side in (-1,1):
        for i in range(3):
            ellipsoid('Whisker follicle',(side*(.265+i*.06),-.742+.012*i,1.992-.029*i),(.015,.011,.014),rose)
    ellipsoid('Round scarf collar',(0,-.036,1.53),(.71,.573,.222),scarf,(.07,.04,-.18))
    for i in range(37):
        aa=i*TAU/37
        line('Scarf stitches',[(.675*cos(aa),-.041+.548*sin(aa),1.43),(.717*cos(aa+.04),-.042+.572*sin(aa+.04),1.54),(.671*cos(aa),-.042+.535*sin(aa),1.65)],.013,red)
    box('Hanging wool scarf',( .53,-.42,1.02),(.317,.138,.76),scarf,.11).rotation_euler.y = -.21
    for i in range(6):
        xx=.44+i*.046
        line('Scarf tassel',[(xx,-.43,.686),(xx-.012,-.453,.547+.036*sin(i))],.014,red)
    # A paper envelope, scored flap and wax seal.
    env=box('Personal letter',(-.045,-.675,1.036),(1.053,.081,.695),cream,.066)
    env.rotation_euler.y=-.09
    def paper(x,z):
        a=-.09
        return (-.045+x*cos(a)+z*sin(a),-.722,1.036-x*sin(a)+z*cos(a))
    line('Envelope flap', [paper(-.481,.248),paper(-.281,.10),paper(0,-.083),paper(.25,.10),paper(.481,.247)],.012,line_dark)
    line('Envelope fold',[paper(-.475,-.296),paper(-.16,-.015)],.008,line_dark)
    line('Envelope fold',[paper(.48,-.288),paper(.172,-.018)],.008,line_dark)
    xx,yy,zz=paper(0,-.078)
    ellipsoid('Wax seal on letter',(xx,yy-.014,zz),(.144,.034,.138),seal)
    star('Star stamped in wax',(xx,yy-.041,zz),.083,.022,gold,tips=4)
    ellipsoid('Front right paw',(.451,-.733,1.11),(.204,.226,.199),fur,(.32,0,-.12))
    ellipsoid('Front left paw',(-.524,-.70,1.11),(.204,.212,.193),fur,(.33,0,.10))
    render('rabbit')


{'village': village, 'gift': gift, 'rabbit': rabbit}[subject]()
