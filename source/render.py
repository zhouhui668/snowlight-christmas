"""Model and render the original Snowlight card artwork in Blender 4.5.

blender -b -t 8 -P source/render.py -- village /path/to/renders [preview]
Other subjects: gift, judy. Use the same camera for both states of each scene.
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


def lane_center(y):
    return .46 + 1.02*sin((y+1.17)*.235) + .048*y


def terrain_height(x,y):
    edge = 1-math.exp(-max(0.,abs(x-lane_center(y))-1.24)**2/5.2)
    banks = .69 + .30*sin(.48*x+.18*y) + .16*cos(.61*y-.42*x)
    rise = 1.59*math.exp(-((x-6.37)/7.4)**2-((y-21.5)/5.8)**2)
    return -.14 + banks*edge + rise + .066*sin(.74*y) + .047*noise.fractal(Vector((x*.66,y*.63,.21)),.85,2.,3)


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
    ridge=mesh(name,verts,faces,material,True)
    softened=ridge.modifiers.new('Distant rounded ridgeline','SUBSURF')
    softened.levels=softened.render_levels=2
    return ridge


def pine_tier(name, origin, radius, height, material, snow, phase, cap=.80, detail=44):
    x,y,z = origin
    verts, faces = [], []
    # The outer edge rises and falls with individual curved boughs.
    rings = [(0.01,1.0),(.22,.85),(.53,.56),(.83,.23),(1.,.019),(.82,-.063),(.05,-.055)]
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


def arch_points(x, z, width, height):
    half = width/2
    spring = z + height - half*.82
    return [(x-half,z),(x+half,z)] + [
        (x+half*cos(pi*i/18),spring+half*.82*sin(pi*i/18)) for i in range(19)
    ]


def arched_window(loc, x, z, width, height, depth, s, case, frame, warm, cold, lamps, crossed=True):
    def panel(name, f, dy, material):
        coords = arch_points(x,z + height*(1-f)*.48,width*f,height*f)
        return relief(name,[loc(xx,depth+dy,zz) for xx,zz in coords],.049*s,material,.013*s)
    panel('Wide carved window surround',1.21,.036,case)
    panel('Inner gold window bead',1.045,.008,frame)
    pane=panel('Arched stained glass',.951,-.021,warm)
    lamps.append((pane,cold))
    line('Tall dividing mullion',[loc(x,depth-.042,z+.018),loc(x,depth-.042,z+height-.026)],.016*s,case)
    if crossed:
        line('Crossbar in arched glass',[loc(x-width*.475,depth-.043,z+height*.46),
                                        loc(x+width*.475,depth-.043,z+height*.46)],.015*s,case)
        for side in (-1,1):
            line('Curving tracery',[loc(x,depth-.042,z+height*.620),loc(x+side*width*.154,depth-.042,z+height*.722),
                                    loc(x+side*width*.277,depth-.042,z+height*.754)],.010*s,frame)
    return pane


def belfry_roof(x,y,z,r,h,lean,roofs,snow,metal):
    # Gently flared tile spire. Small alternating bands catch light along the curve.
    count, levels = 40, 20
    verts, faces = [], []
    for k in range(levels+1):
        t = k/levels
        radius=r*(.025+.975*(1-t)**1.58+.13*math.exp(-22*t)*sin((1-t)*pi*.67))
        for i in range(count):
            a=TAU*i/count
            flare=radius*(1+.023*cos(10*a))
            zz=z+h*t+.055*sin(a*5)*(1-t)**6
            verts.append((x+lean*t*t+flare*cos(a),y+flare*sin(a),zz))
            if k:
                p=(k-1)*count+i
                q=(k-1)*count+(i+1)%count
                faces.append((p,q,q+count,p+count))
    o=mesh('Individually shaded bell-roof tiles',verts,faces,roofs[0],True)
    for material in roofs[1:]:
        o.data.materials.append(material)
    for i,face in enumerate(o.data.polygons):
        row,j = divmod(i,count)
        face.material_index = (0,0,0,1,1,2)[(row*13+j*7+(j//4)*3+(row//4))%6]
    solid=o.modifiers.new('Copper fascia thickness','SOLIDIFY')
    solid.thickness=.058
    line('Braided gilded eave',[(x+(r*1.12)*cos(i*TAU/64),y+(r*1.12)*sin(i*TAU/64),
                               z+.050*sin(i*TAU/64*5)-.021) for i in range(64)],.038,metal,True)
    for j in range(12):
        a=j*TAU/12+.125
        t=.043+.042*sin(a*9+.7)
        rr=r*(.025+.975*(1-t)**1.58+.13*math.exp(-22*t)*sin((1-t)*pi*.67))
        ellipsoid('Snow hanging along eaves',(x+rr*cos(a),y+rr*sin(a),z+h*t+.054),
                  (.23*r,.14*r,.084*r),snow,(0,-.06,a+pi/2))
    ellipsoid('Finial collar',(x+lean,y,z+h-.005),(.097*r,.097*r,.104*r),metal)
    ellipsoid('Turned copper finial',(x+lean,y,z+h+.141*r),(.069*r,.069*r,.160*r),metal)


def town_house(x,y,s,angle,facade,roof_tiles,snow,trim,frame,warm,cold,lamps,smokes,windows,
               greens,berry,gold,design=0,foreground=False):
    base=terrain_height(x,y)-.12
    def loc(x1,y1,z1):
        return (x+s*(x1*cos(angle)-y1*sin(angle)), y+s*(x1*sin(angle)+y1*cos(angle)),base+z1*s)
    def block(name,x1,y1,z1,a,b,c,material,edge=.035):
        return box(name,loc(x1,y1,z1),(a*s,b*s,c*s),material,edge*s,angle)
    wall=(2.46,2.54,2.62)[design]
    ridge=(4.02,3.83,4.39)[design]
    overhang, lean = (1.53,.08 if design!=1 else -.11)
    block('Soft stone base',0,0,.11,2.60,2.00,.37,trim,.10)
    block('Painted plaster townhouse',0,0,wall/2+.06,2.36,1.85,wall,facade,.134)
    block('Projecting timber storey',-.04,-.028,wall-.54,2.54,2.00,1.18,facade,.108)
    for yy in (-.99,.93):
        mesh('Curved plaster gable',[loc(-1.28,yy,wall-.17),loc(1.27,yy,wall-.17),
                                      loc(.73,yy,wall+.36),loc(lean,yy,ridge-.047),loc(-.75,yy,wall+.41)],
             [(0,1,2,3,4)],facade)
    def roof_at(side,t,u):
        sway = .05*sin(pi*(u+.12))*(.20+.80*t) + .03*sin(4*pi*u)*t**2
        zz = ridge-(ridge-wall+.11)*(1-(1-t)**1.56)-.105*sin(pi*t)+.13*t**5
        return (lean*(1-t)+side*(overhang*t + sway),2.28*(u-.5)-.055*sin(pi*t)+.048*side*t,zz+.064*sin(pi*u+.205)*t**1.3)
    for side in (-1,1):
        for layer, material, thickness in [(0,roof_tiles[0],.126),(1,snow,.155)]:
            verts,faces=[],[]
            nx,ny=21,33
            for i in range(nx):
                for j in range(ny):
                    u,t=j/(ny-1),i/(nx-1)
                    if layer:
                        t *= .69+.145*cos(9*pi*u+side)**2+.037*sin(21*pi*u)+.037*cos(23*pi*u+side)
                        u = (u-.50)*1.013+.50
                    xx,yy,zz=roof_at(side,t,u)
                    zz += layer*(.091+.06*sin(pi*t))
                    verts.append(loc(xx,yy,zz))
                    if i and j:
                        k=i*ny+j
                        faces.append((k-ny-1,k-1,k,k-ny) if side<0 else (k-ny,k,k-1,k-ny-1))
            o=mesh('Scalloped roof icing' if layer else 'Scraped painted roof tiles',verts,faces,material,True)
            if not layer:
                for p in roof_tiles[1:]:
                    o.data.materials.append(p)
                for k,face in enumerate(o.data.polygons):
                    i,j=divmod(k,ny-1)
                    face.material_index=((0,1,0,2,0,1,0,0)[(i*11+j//3*5)%8])
            body=o.modifiers.new('Rounded roof edge','SOLIDIFY')
            body.thickness=thickness*s
            bevel(o,.026*s,2)
        for n in range(4):
            t=.68+.083*n
            line('Hand laid shingle course',[loc(*roof_at(side,t,j/39)) for j in range(40)],
                 .015*s,roof_tiles[2])
        for dark,offset,width in [(trim,-.059,.072),(frame,-.028,.024),(gold,-.035,.009)]:
            points=[]
            for j in range(26):
                xx,yy,zz=roof_at(side,j/25,0)
                points.append(loc(xx,yy+offset,zz+(.046 if dark==gold else -.023)))
            line('Swept ornamental front fascia',points,width*s,dark)
        for j in range(5):
            t=.40+j*.135
            xx,yy,zz=roof_at(side,t,0)
            length=.075+.131*rng.random()
            ellipsoid('Short glass icicle',loc(xx,yy-.037,zz-.09-length*.40),
                      (.036*s,.030*s,length*s),snow,(0,-side*.12,0))
    # Painted supports, curved arch windows, carved panels and a few brass lamps.
    for side in (-1,1):
        line('Carved corner pillar', [loc(side*1.095,-.95,.2),loc(side*1.115,-.945,1.36),
                                       loc(side*1.174,-1.025,1.64),loc(side*1.18,-1.031,wall-.09)],.043*s,trim)
        for z in (.38,1.51,wall-.193):
            block('Carved pillar cap',side*1.119,-.972,z,.154,.104,.101,frame,.023)
        line('Scroll cut braces in timber', [loc(side*1.10,-1.032,1.652),loc(side*.963,-1.027,1.713),
                     loc(side*.887,-1.039,1.81),loc(side*.741,-1.03,1.912)],.041*s,trim)
    block('Raised shopfront beam',0,-1.02,1.542,2.39,.131,.143,trim,.030)
    block('Brass line in the shopfront',0,-1.098,1.584,2.357,.025,.022,gold,.006)
    block('Second-storey ledge',-.03,-1.015,wall-.29,2.37,.093,.092,frame,.026)
    for side in (-1,1):
        arched_window(loc,side*.687,.610,.456,.659,-.967,s,trim,frame,warm,cold,lamps)
        block('Deep stone sill',side*.687,-1.075,.637,.60,.23,.071,frame,.024)
        ellipsoid('Sill snow',loc(side*.687,-1.083,.687),(.297*s,.105*s,.051*s),snow)
        arched_window(loc,side*.568,1.827,.380,.486+(wall-2.46),-1.018,s,trim,frame,warm,cold,lamps,False)
    if design==1:
        for f, mat_ in [(1.,trim),(.85,frame),(.74,warm)]:
            o=ellipsoid('Round rose lantern',loc(lean,-1.045-f*.041,wall+.498),(.276*f*s,.044*s,.276*f*s),mat_,(0,0,angle))
            if mat_==warm:
                lamps.append((o,cold))
        for i in range(6):
            a=TAU*i/6
            line('Rose window lead',[loc(lean,-1.111,wall+.498),
                                     loc(lean+.187*cos(a),-1.108,wall+.498+.187*sin(a))],.014*s,trim)
        windows.append(loc(lean,-1.11,wall+.49))
    else:
        arched_window(loc,lean,wall+.267,.388,.599,-1.034,s,trim,gold,warm,cold,lamps)
        windows.append(loc(lean,-1.065,wall+.536))
    door = arch_points(0,.220,.53,1.06)
    relief('Recessed shop door',[loc(xx,-.964,zz) for xx,zz in door],.068*s,trim,.027*s)
    door = arch_points(0,.243,.404,.939)
    relief('Painted door',[loc(xx,-1.017,zz) for xx,zz in door],.050*s,roof_tiles[0],.021*s)
    arched_window(loc,0,.814,.230,.289,-1.036,s,frame,gold,warm,cold,lamps,False)
    ellipsoid('Round brass knob',loc(.132,-1.075,.587),(.040*s,.025*s,.033*s),gold)
    block('Weathered door step',0,-1.149,.196,.719,.491,.142,trim,.062)
    block('Snow on front step',-.039,-1.17,.262,.642,.435,.078,snow,.037)
    chimney=loc(.878,.536,ridge-.154)
    block('Leaning masonry chimney',.878,.536,ridge-.511,.402,.387,.761,trim,.065)
    block('Overhanging cap',.875,.538,ridge-.193,.507,.479,.142,roof_tiles[1],.039)
    block('Snow on chimney',.862,.546,ridge-.106,.465,.443,.083,snow,.032)
    smokes.append(chimney)
    if foreground:
        for side in (-1,1):
            points=[loc(side*(.08+.081*i),-1.205,z + .06*sin(i*.9))
                    for i,z in enumerate([ridge-(ridge-wall)*(.09+.052*i)**.73 for i in range(17)])]
            line('Fir garland along the roofline',points,.047*s,greens[(side+1)//2])
            for i, p in enumerate(points):
                xx,yy,zz=p
                o=ellipsoid('Golden eave bulbs',(xx,yy-.027,zz-.031),(.036*s,.034*s,.037*s),warm if i%5 else berry)
                lamps.append((o,cold))
        for i in range(20):
            a=i*TAU/20
            ellipsoid('Fir wreath on front door',loc(.136*cos(a),-1.079,.683+.090*sin(a)),
                      (.039*s,.025*s,.035*s),greens[i%len(greens)],(0,-a,angle))
            if i%3==0:
                ellipsoid('Holly berry on door wreath',loc(.136*cos(a),-1.106,.683+.092*sin(a)),
                          (.020*s,.019*s,.022*s),berry)
        # The hanging medallion is an emblem, with no tiny rasterized lettering.
        side=-1 if angle>0 else 1
        line('Curled bracket for inn sign',[loc(side*.92,-1.062,2.018),loc(side*1.10,-1.20,2.087),
                                            loc(side*1.36,-1.29,2.085),loc(side*1.54,-1.34,2.012),
                                            loc(side*1.54,-1.35,1.938)],.025*s,trim)
        line('Brass sign chain',[loc(side*1.38,-1.35,2.065),loc(side*1.38,-1.36,1.844)],.012*s,gold)
        ellipsoid('Enamel shop sign',loc(side*1.38,-1.37,1.70),(.182*s,.047*s,.176*s),gold,(0,0,angle))
        ellipsoid('Painted enamel ground',loc(side*1.38,-1.411,1.70),(.143*s,.023*s,.137*s),roof_tiles[1],(0,0,angle))
        star('Tiny star for the inn',loc(side*1.38,-1.441,1.70),.091*s,.027*s,gold,tips=4)
        for xw in (-.68,.68):
            light = area('Amber spill on the street',loc(xw,-1.12,1.013),loc(xw,-2.69,.079),51*s*s,'ffb771',.43*s)
            lamps.append((light,0.))
    p=point('Firelight on the facade',loc(.08,-1.42,1.38),(43 if foreground else 27)*s*s,'ffb175',.71*s)
    lamps.append((p,0.))


def clock_tower(x,y,z,r,h,top,lean,body,shade,roof,snow,trim,gold,warm,cold,lamps,windows,clock=False):
    rings=[(x,y,z,r*1.12,r*1.12),(x,y,z+.16,r*1.13,r*1.13),
           (x,y,z+.36,r,r),(x,y,z+.68,r*.92,r*.92),
           (x,y,z+h*.70,r*.82,r*.82),(x,y,z+h*.76,r*.88,r*.88),
           (x,y,z+h*.84,r*.99,r*.99),(x,y,z+h-.15,r*.97,r*.97),(x,y,z+h,r,r)]
    profile('Rounded masonry tower',rings,body,count=40)
    for dz,f,m in [(.35,1.04,shade),(h*.718,.91,shade),(h*.810,.99,trim),(h*.979,1.02,gold)]:
        line('Trim band around tower',[(x+f*r*cos(i*TAU/56),y+f*r*sin(i*TAU/56),z+dz) for i in range(56)],
             .048*r,m,True)
    for turn in (-.66,0,.66):
        def local(xx,yy,zz):
            return (x+cos(turn)*xx-sin(turn)*yy,y+sin(turn)*xx+cos(turn)*yy,z+zz)
        for f in (.42,.79):
            arched_window(local,0,h*f,.49*r,min(.47*h,.84*r),-r*(.86 if f<.7 else .97),1,
                          shade,trim,warm,cold,lamps,crossed=r>.8)
        if turn==0:
            windows.append(local(0,-r*.90,h*.50))
    if clock:
        face=mat('Pearlescent clock face','ffe0a0',.42,emission=1.25)
        where=z+h*.684
        ellipsoid('Cast brass clock rim',(x,y-r*.89,where),(.57*r,.088*r,.57*r),gold)
        o=ellipsoid('Clock face on the north tower',(x,y-r*.967,where),(.47*r,.042*r,.47*r),face)
        lamps.append((o,cold))
        for i in range(12):
            a=i*TAU/12
            xx=x+r*.369*sin(a)
            zz=where+r*.369*cos(a)
            ellipsoid('Clock hour mark',(xx,y-r*1.008,zz),(.026*r,.016*r,.039*r),shade,(0,a,0))
        for a,f in [(1.31,.260),(-.102,.361)]:
            line('Brass clock hand',[(x,y-r*1.016,where),
                                    (x+r*f*sin(a),y-r*1.015,where+r*f*cos(a))],.025*r,shade)
        ellipsoid('Clock hand pin',(x,y-r*1.030,where),(.048*r,.024*r,.048*r),gold)
    belfry_roof(x,y,z+h,r*1.052,top,lean,roof,snow,gold)


def winter_palace(roof,snow,body,shade,trim,gold,warm,cold,lamps,windows):
    x,y=6.67,20.25
    z=terrain_height(x,y)+.26
    box('Fortified plinth below the palace',(x,y,z+.49),(6.13,2.87,.94),shade,.24)
    box('Plaster in the three grand bays',(x,y,z+2.25),(4.78,2.37,3.81),body,.22)
    box('Snowy palace cornice',(x,y,z+3.99),(4.91,2.48,.20),snow,.086)
    rose=(x,y-1.244,z+2.69)
    ellipsoid('Round central rosette frame',rose,(.68,.129,.68),shade)
    pane=ellipsoid('Round central honey glass',(rose[0],rose[1]-.087,rose[2]),(.535,.066,.535),warm)
    lamps.append((pane,cold))
    for i in range(8):
        a=TAU*i/8
        line('Spokes of palace glass',[(rose[0],rose[1]-.128,rose[2]),
                                       (rose[0]+.493*cos(a),rose[1]-.127,rose[2]+.493*sin(a))],.022,gold)
    for dx in (-1.32,0,1.32):
        def local(xx,yy,zz):
            return (x+dx+xx,y+yy,z+zz)
        arched_window(local,0,.46,.89,1.33,-1.244,1,shade,gold,warm,cold,lamps)
        windows.append(local(0,-1.27,1.104))
    for offx,offy,r,h,spire,lean,clock in [
        (-2.31,-.43,1.04,3.29,2.07,-.17,False),(2.29,-.324,1.22,4.02,2.76,.24,False),
        (.15,.28,1.43,5.52,3.48,.18,True),(-1.74,1.50,.84,4.94,2.79,-.23,False),
        (1.94,1.22,1.14,5.13,3.05,.15,False),
    ]:
        clock_tower(x+offx,y+offy,z+.3,r,h,spire,lean,body,shade,roof,snow,trim,gold,warm,cold,lamps,windows,clock)
    lamps.append((area('Warm light along palace cornice',(x,y-2.61,z+1.78),(x,y-1,z+3),305,'ffd095',6.1),0.))


def village():
    scene = setup(1728,900,world='a8c9ff',strength=.30,samples=56)
    c = camera((0,-25.9,8.50),(0,6.5,4.42),lens=34)
    scene.view_settings.exposure = .32
    moon = area('Turquoise moon on the north roofs',(-10,7.8,17),(-1,2.6,0),4180,'adceff',13)
    blue = area('Periwinkle sky bounce',(11,-6.8,13),(0,8,0),1950,'c7b1ff',20)
    peach = area('Rose dusk across the valley',(-14,13,9),(0,6,3),1700,'ffbba9',12)
    area('Soft haze over the ridges',(-19,38,13),(0,35,2),8950,'baafe9',29)
    snow = mat('Smooth sugar-white snow','dcdff8',.70,bump=.10,scale=27,subsurface=.12)
    ice = mat('Compacted lavender ice','aabddd',.47,.093,bump=.16,scale=25)
    drifts = [mat('Blue shade in snow','b1c9f1',.71,subsurface=.09),snow,
              mat('Rosy snow sheltered from the wind','eadbf3',.73,subsurface=.10)]
    stones = [mat('Wet slate in the snow',p,.43,.091,bump=.16,scale=26) for p in
              ('8ca7c4','99b5cb','91b3ca','b0b2cd','a2b7cd','abbad5','b4bfd9')]
    greens = [mat('Forest spruce','12665d',.65,bump=.16,scale=28),mat('Fir with teal needles','217d71',.67,bump=.11,scale=32),
              mat('Deep balsam','124b56',.61,bump=.155,scale=25)]
    distant = [mat('Misty northern fir','7390c1',.76,emission=.10),mat('Distant velvet blue fir','5b77a4',.81,emission=.064)]
    walnut = mat('Wine-colored timber trim','4e284f',.68,bump=.12,scale=45)
    patrol = mat('Blue-green painted trim','174b5b',.57,bump=.13,scale=43)
    trunks = mat('Warm walnut tree trunk','59364b',.69,bump=.17,scale=28)
    warm = mat('Apricot and honey window glass','ffb562',.31,emission=3.36)
    cold = mat('Dim blue window sleeping behind the ice','4b608b',.36,metal=.13)
    gold = mat('Soft brass on the street','e9a95f',.34,.57)
    silver = mat('Icy silver foliage','7f97b8',.45,.42)
    cherry = mat('Red currant ornaments','bd3659',.32,.24)
    peach_plaster = mat('Painted peach plaster','df867d',.66,bump=.14,scale=35)
    apricot = mat('Honey-colored stucco','edb47b',.69,bump=.13,scale=38)
    lilac = mat('Plum stucco in the dusk','b184b9',.67,bump=.14,scale=44)
    jade = mat('Jade-blue plaster','559b9f',.66,bump=.13,scale=34)
    cream = mat('Pale biscuit window trim','efc797',.60,bump=.095,scale=31)
    shell = mat('Rosy stone frame','d5a1b2',.59,bump=.09,scale=38)
    palace_stone = mat('Lilac palace masonry','8e81af',.66,bump=.14,scale=44)
    palace_trim = mat('Dusk-blue stone trim','555787',.57,bump=.11,scale=36)
    def tiles(name, colors):
        return [mat(name+' '+str(i+1), color,.54,.041,bump=.16,scale=53) for i,color in enumerate(colors)]
    red_tiles=tiles('Mulberry roof tiles',('79395d','874166','5c3358'))
    teal_tiles=tiles('Turquoise glazed roof tiles',('2c6f85','3e849a','275672'))
    blue_tiles=tiles('Iris-blue glazed roof tiles',('5062a1','6474ac','394c86'))
    wine_tiles=tiles('Plum-glazed roof tiles',('73538b','9263a2','5a457e'))

    verts,faces=[],[]
    nx,ny=151,131
    for j in range(ny):
        y=-13+60*j/(ny-1)
        for i in range(nx):
            x=-36+72*i/(nx-1)
            verts.append((x,y,terrain_height(x,y)))
            if j and i:
                n=len(verts)-1
                faces.append((n-nx-1,n-nx,n,n-1))
    mesh('Rolling snowbanks',verts,faces,snow,True)
    verts,faces=[],[]
    for j in range(117):
        y=-13+30.0*j/116
        for i in range(13):
            u=(i-6)/6
            w=1.93-1.14*j/116+.15*sin(.78*y+.56*u)
            x=lane_center(y)+u*w
            verts.append((x,y,terrain_height(x,y)+.038-.024*abs(u)**3))
            if j and i:
                n=len(verts)-1
                faces.append((n-14,n-13,n,n-1))
    mesh('Ice winding past the tree and up to the towers',verts,faces,ice,True)
    verts,faces,tile_shades=[],[],[]
    for j in range(37):
        y=-10.5+j*.690
        w=1.75-.96*j/36+.08*sin(y*.71)
        for i in range(-2,3):
            if abs(i)==2 and rng.random()<.43:
                continue
            u=(i+.29*(j%2))*w*.37
            x=lane_center(y)+u
            span=w*rng.uniform(.158,.169)
            depth=rng.uniform(.284,.329)
            height=rng.uniform(.038,.063)
            footprint=[(-.62,-1),(.66,-1),(1,-.64),(1,.53),(.62,1),(-.66,1),(-1,.64),(-1,-.53)]
            k=len(verts)
            for xx,yy in footprint:
                x1,y1=x+xx*span+.105*yy,y+yy*depth
                verts.append((x1,y1,terrain_height(x1,y1)+height))
            faces.append(tuple(k+i1 for i1 in range(len(footprint))))
            tile_shades.append(rng.randrange(len(stones)))
    if faces:
        pavers=mesh('Hand set cobbles emerging from the snow',verts,faces,stones[0])
        for p in stones[1:]:
            pavers.data.materials.append(p)
        for i,face in enumerate(pavers.data.polygons):
            face.material_index=tile_shades[i]
        solid=pavers.modifiers.new('Shallow cobblestone sides','SOLIDIFY')
        solid.thickness=.046
        bevel(pavers,.034,2)
    mountain_range('Far violet alpine skyline',68,.3,12.6,mat('Evening lavender haze','85789e',.92,emission=.26),10,4.9,19)
    mountain_range('Closer silvery ridge',52,.02,7.3,mat('Periwinkle silhouette','5e729f',.90,emission=.15),14,3.10,72)
    for i in range(104):
        x=rng.uniform(-35,35)
        y=rng.uniform(23,43)
        s=rng.uniform(.61,1.86)
        forest_tree(x,y,s,distant,drifts[0] if i%2==0 else None,rng.random()*TAU,True)
    for x,y,s in [(-11.81,-.31,2.16),(11.58,.8,2.01),(-13.6,3.7,2.39),(15.3,5.0,2.41),
                  (-10.8,7.4,1.63),(11.4,7.7,1.87),(-12.3,9.45,2.08),(13.1,10.3,1.96),
                  (-7.1,9.3,1.21),(-5.4,14.3,1.43),(-9.7,14.4,1.88),(11.1,14.6,1.44),
                  (-3.1,17.3,1.56),(.6,16.66,1.14),(-1.6,19.0,1.31),(2.68,17.6,1.34),
                  (13.7,16.3,1.64),(9.7,16.7,1.02)]:
        forest_tree(x,y,s,greens,snow,rng.random()*TAU)
    for i in range(104):
        x=rng.uniform(-14,14)
        y=rng.uniform(-8,19)
        if abs(x-lane_center(y))<1.95:
            continue
        s=rng.uniform(.13,.60)
        ellipsoid('Wind-packed snow drifts',(x,y,terrain_height(x,y)-.01),(s,s*rng.uniform(.77,1.70),
                  s*rng.uniform(.14,.31)),drifts[i%3],(0,0,i*.17))

    lamps,smokes,windows=[],[],[]
    winter_palace(blue_tiles,snow,palace_stone,palace_trim,shell,gold,warm,cold,lamps,windows)
    for x,y,s,a,body,roof,wood,frame,design,fore in [
        (-10.18,1.35,1.24,-.25,lilac,blue_tiles,walnut,shell,1,True),
        (-5.93,-.29,1.38,-.238,peach_plaster,teal_tiles,walnut,cream,0,True),
        (6.23,.66,1.38,.240,jade,red_tiles,patrol,cream,2,True),
        (10.64,2.50,1.30,.23,apricot,wine_tiles,walnut,shell,1,True),
        (-8.39,6.32,1.16,-.13,apricot,wine_tiles,walnut,cream,0,False),
        (-4.63,6.76,.98,-.162,lilac,red_tiles,walnut,shell,2,False),
        (4.43,7.76,.97,.16,peach_plaster,teal_tiles,walnut,cream,1,False),
        (8.60,8.63,.95,.17,lilac,blue_tiles,patrol,shell,2,False),
        (-6.94,11.93,.83,-.18,jade,blue_tiles,patrol,cream,1,False),
        (-3.73,12.43,.79,-.12,apricot,teal_tiles,walnut,cream,0,False),
        (4.90,13.37,.89,.16,apricot,red_tiles,walnut,cream,2,False),
        (-9.07,15.3,.86,-.13,lilac,blue_tiles,patrol,shell,1,False),
    ]:
        town_house(x,y,s,a,body,roof,snow,wood,frame,warm,cold,lamps,smokes,windows,greens,cherry,gold,design,fore)
    tower_x,tower_y=10.48,6.07
    clock_tower(tower_x,tower_y,terrain_height(tower_x,tower_y)-.11,1.01,4.65,2.70,.26,
                apricot,walnut,teal_tiles,snow,cream,gold,warm,cold,lamps,windows,True)

    # Snow-covered ironwork follows the bends of the lane without hiding the trail.
    for side in (-1,1):
        last=None
        for i in range(8):
            y=(.74 if side==1 else -.22)+.47*i
            x=lane_center(y)+side*(2.30+.10*sin(i*.5))
            if 3 <= i <= 5:
                last=None
                continue
            z=terrain_height(x,y)
            box('Street rail post',(x,y,z+.253),(.098,.109,.55),patrol,.023)
            ellipsoid('Brass cap on street rail',(x,y,z+.563),(.084,.079,.070),gold)
            ellipsoid('Snow cap on street rail',(x,y,z+.612),(.075,.072,.041),snow)
            if last:
                for h in (.22,.425):
                    line('Two curved wrought iron rails',[(last[0],last[1],last[2]+h),(x,y,z+h)],.027,patrol)
                    line('Thin frost on iron',[(last[0],last[1],last[2]+h+.023),(x,y,z+h+.023)],.017,snow)
            last=(x,y,z)
    for i,(x,y) in enumerate([(-3.18,-3.85),(3.58,-3.08),(-2.37,.48),(3.66,2.32),(-2.12,6.38),
                              (3.57,6.37),(-1.48,9.91),(2.95,11.42),(-1.15,13.5),(3.0,14.6)]):
        side=1 if x<0 else -1
        z=terrain_height(x,y)
        box('Fluted lantern foot',(x,y,z+.115),(.28,.28,.26),patrol,.065)
        ellipsoid('Ring around iron base',(x,y,z+.278),(.15,.15,.076),gold)
        line('Long curled iron lamppost',[(x,y,z+.15),(x,y,z+1.34),(x+side*.04,y,z+1.53),
                     (x+side*.16,y,z+1.66),(x+side*.30,y,z+1.69),(x+side*.42,y,z+1.61),
                     (x+side*.44,y,z+1.50)],.046,patrol)
        xx=x+side*.448
        ellipsoid('Lantern top cap',(xx,y,z+1.45),(.172,.16,.098),gold)
        glass=ellipsoid('Soft amber lantern glass',(xx,y,z+1.24),(.116,.117,.187),warm)
        lamps.append((glass,cold))
        for k in range(5):
            a=k*TAU/5
            line('Lantern cage',[(xx+.119*cos(a),y+.119*sin(a),z+1.408),
                                 (xx+.123*cos(a),y+.123*sin(a),z+1.230),
                                 (xx+.10*cos(a),y+.100*sin(a),z+1.075)],.013,patrol)
        ellipsoid('Lantern base cap',(xx,y,z+1.071),(.130,.123,.053),gold)
        ellipsoid('Tiny flame below cage',(xx,y,z+1.004),(.034,.034,.081),gold)
        lamps.append((point('Amber pool on the snow',(xx,y-.096,z+1.23),43 if i<4 else 26,'ffb36b',.23),0.))
        windows.append((xx,y,z+1.234))

    # Layered tree with its distinctive bent tip, baubles and helical ribbon.
    tx,ty,tz = -.91,4.62,terrain_height(-.91,4.62)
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
    ribbon=line('Gold garland',pts,.046,gold)
    lamps.append((ribbon,silver))
    topper=(tx+.28,ty-.04,tz+7.74)
    star_mat=mat('Filament of the star','ffcf77',.27,.23,3.0)
    lamps.append((star('Star over the village',topper,.54,.19,star_mat),silver))
    lamps.append((point('Golden star glow',(topper[0],topper[1]-.33,topper[2]),120,'ffcf7e',.44),0.))
    lamps.append((point('Warm snowy clearing',(tx,ty-1.3,2.46),340,'ffac60',1.25),0.))
    lamps.append((area('Warm tree spill',(-.7,4.2,6),(-.3,1.4,0),530,'ffb37b',6),0.))
    lamps.append((area('Windows on the lane',(-.8,-2.8,3.8),(.6,-4,0),335,'ff9c92',6),0.))
    # Miniature parcels nestle together at the base of the tree.
    gifts=[mat('Copper gift wrap','b75047',.47,.17),mat('Pine gift wrap','317d78',.4,.16),
           mat('Plum gift wrap','8c4a6b',.45,.18),mat('Ivory gift wrap','f3c995',.42,.16)]
    for k,(dx,dy,s,a) in enumerate([(.62,-1.67,.40,.22),(.14,-2.04,.36,-.19),
                                  (-.46,-1.66,.50,-.12),(-.89,-1.63,.29,.31),
                                  (1.04,-1.40,.28,-.23)]):
        x,y=tx+dx,ty+dy
        z=terrain_height(x,y)
        box('Wrapped surprise',(x,y,z+.42*s),(s,s*.91,s*.84),gifts[k%4],.047,a)
        box('Gold ribbon crosswise',(x,y,z+.84*s),(.18*s,.94*s,.034),gold,.007,a)
        box('Gold ribbon lengthwise',(x,y,z+.86*s),(s*1.04,.19*s,.029),gold,.007,a)
        for side in (-1,1):
            ellipsoid('Ribbon knot',(x+side*s*.1,y,z+s),(.14*s,.14*s,.086*s),gold,(0,side*.31,a))
    # Place the footprints on the snowy lane beside the spruce.
    trail_x,trail_y=tx+2.10,ty-2.45
    trail_world=(trail_x,trail_y,terrain_height(trail_x,trail_y)+.06)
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
    moon.data.energy *= .87
    blue.data.energy *= .85
    peach.data.energy *= .25
    scene.view_settings.exposure = .14
    render('village-frost')


def profile(name, rings, material, count=48, smoothing=1, attribute=None):
    """Build a sculpted, closed form from horizontal elliptical cross-sections."""
    verts, faces = [], []
    for k, (x, y, z, rx, ry) in enumerate(rings):
        for i in range(count):
            a = TAU * i / count
            verts.append((x + rx*cos(a), y + ry*sin(a), z))
            if k:
                a, b = (k-1)*count+i, (k-1)*count+(i+1)%count
                faces.append((a, b, b+count, a+count))
    faces.extend([tuple(reversed(range(count))), tuple(range(len(verts)-count,len(verts)))])
    obj = mesh(name, verts, faces, material, True)
    if attribute:
        key, value = attribute
        weight = obj.data.attributes.new(key, 'FLOAT', 'POINT')
        for i, co in enumerate(verts):
            weight.data[i].value = value(*co)
    if smoothing:
        smooth = obj.modifiers.new('Soft silhouette', 'SUBSURF')
        smooth.levels = smooth.render_levels = smoothing
    return obj


def sweep(name, knots, material, detail=16):
    """An organic tapered shape through (x, y, z, radius) control points."""
    anchors = [Vector(p) for p in knots]
    steps = 5
    centers = []
    for i in range(len(anchors)-1):
        a,b,c,d = anchors[max(0,i-1)], anchors[i], anchors[i+1], anchors[min(i+2,len(anchors)-1)]
        for j in range(steps):
            t = j / steps
            centers.append(.5*((2*b) + (c-a)*t + (2*a-5*b+4*c-d)*t*t + (3*b-a-3*c+d)*t*t*t))
    centers.append(anchors[-1])
    verts, faces = [], []
    for k, center in enumerate(centers):
        axis = (centers[min(k+1,len(centers)-1)].xyz-centers[max(0,k-1)].xyz).normalized()
        across = axis.cross(Vector((0,1,0))).normalized()
        depth = axis.cross(across)
        for i in range(detail):
            a = i * TAU / detail
            verts.append(center.xyz + max(.003, center.w)*(across*cos(a)+depth*sin(a)))
            if k:
                a, b = (k-1)*detail+i, (k-1)*detail+(i+1)%detail
                faces.append((a,b,b+detail,a+detail))
    faces.extend([tuple(reversed(range(detail))), tuple(range(len(verts)-detail,len(verts)))])
    return mesh(name, verts, faces, material, True)


def relief(name, front, thickness, material, edge=.02):
    """A beveled panel whose outline is drawn on a front-facing plane."""
    n = len(front)
    verts = front + [(x,y+thickness,z) for x,y,z in front]
    faces = [tuple(range(n)), tuple(reversed(range(n,2*n)))]
    faces += [(i,i+n,(i+1)%n+n,(i+1)%n) for i in range(n)]
    if sum(a[0]*b[2]-b[0]*a[2] for a,b in zip(front,front[1:]+front[:1])) < 0:
        faces = [tuple(reversed(face)) for face in faces]
    o = mesh(name, verts, faces, material)
    if edge:
        bevel(o,edge,3)
    return o


def tinted(mat_, attribute, stops):
    nodes, links = mat_.node_tree.nodes, mat_.node_tree.links
    value = nodes.new('ShaderNodeAttribute')
    value.attribute_name = attribute
    ramp = nodes.new('ShaderNodeValToRGB')
    for element, (p, color) in zip(ramp.color_ramp.elements, (stops[0], stops[-1])):
        element.position, element.color = p, rgba(color)
    for p, color in stops[1:-1]:
        ramp.color_ramp.elements.new(p).color = rgba(color)
    ramp.color_ramp.interpolation = 'EASE'
    links.new(value.outputs['Fac'], ramp.inputs[0])
    links.new(ramp.outputs[0], nodes.get('Principled BSDF').inputs['Base Color'])
    return mat_


def fur_fibers(surface, materials, points, style, seed):
    """Short, tapered fibers on the exposed edges of the sculpted fur."""
    generator=random.Random(seed)
    evaluated=surface.evaluated_get(bpy.context.evaluated_depsgraph_get())
    skin=evaluated.to_mesh()
    skin.calc_loop_triangles()
    tris=skin.loop_triangles
    weights=[tri.area for tri in tris]
    curves=bpy.data.curves.new('Silhouette fur fibers','CURVE')
    curves.dimensions='3D'
    curves.resolution_u=1
    curves.bevel_depth=.00156
    curves.bevel_resolution=0
    for material in materials:
        curves.materials.append(material)
    try:
        for i in generator.choices(range(len(tris)),weights=weights,k=points):
            a,b,c=[skin.vertices[k] for k in tris[i].vertices]
            u,v=generator.random(),generator.random()
            if u+v>1:
                u,v=1-u,1-v
            p=a.co*(1-u-v)+b.co*u+c.co*v
            slot,length=style(p)
            if not length:
                continue
            n=(a.normal*(1-u-v)+b.normal*u+c.normal*v).normalized()
            tangent=Vector((p.x*.37+generator.uniform(-.15,.15),.28,-.70))
            tangent -= n*tangent.dot(n)
            direction=(n*.53+tangent.normalized()*.77).normalized()
            length*=generator.uniform(.56,1.47)
            spline=curves.splines.new('POLY')
            spline.material_index=slot
            spline.points.add(2)
            for j,(co,width) in enumerate([
                (p-n*.006,.86),(p+direction*length*.43,1),
                (p+direction*length+Vector((0,.001,-.004)),.09)
            ]):
                spline.points[j].co=(*co,1)
                spline.points[j].radius=width
    finally:
        evaluated.to_mesh_clear()
    fibers=bpy.data.objects.new('Fine fur along the silhouette',curves)
    bpy.context.collection.objects.link(fibers)
    return fibers


def judy():
    scene = setup(640,1024, world='c0cafa', strength=.39, samples=68)
    scene.view_settings.exposure = .37
    c=camera((1.14,-12.0,4.13),(.202,-.05,3.19),ortho=4.69)
    area('Warm letter light',(-3.9,-5.5,7.5),(0,0,2.8),950,'fff0d9',4.8)
    area('Periwinkle rear rim',(3.7,3.0,6.3),(0,0,2.5),1230,'adcaff',3.7)
    area('Snow bounce',(3.5,-4.2,3.0),(0,0,2.5),370,'d6e4ff',4.8)
    area('Rose side light',(-4,1.5,3.6),(0,0,2.9),410,'ffaaba',4.1)
    area('Eye catch light',(-.35,-6,5),(.1,0,3),48,'fff7ea',1.24)

    def velvet(name, color, bump=.17):
        skin = mat(name,color,.70,bump=bump,scale=104,subsurface=.08)
        skin.node_tree.nodes.get('Principled BSDF').inputs['Sheen Weight'].default_value = .40
        return skin

    fur = velvet('Soft blue-gray fur','777789')
    cheek = velvet('Silver chin and muzzle','d9d4d7',.11)
    head_fur = tinted(velvet('Gradual silver cheeks','878ba1'),'cheek',
                      [(0,'6e7082'),(.47,'9895a7'),(1,'d1cbd5')])
    ear_fur = tinted(velvet('Gray fur with graphite ear tips','85869f'),'height',
                     [(0,'78778b'),(.59,'77758a'),(.75,'5f586f'),(.875,'3d3649'),(1,'322b40')])
    ear_in = tinted(velvet('Mauve inner ear','b879a4',.12),'height',
                    [(0,'986887'),(.46,'c98d9e'),(.74,'ba7897'),(1,'705169')])
    roots = velvet('Fur of brows and lashes','352a3c',.065)
    nose = mat('Soft plum-gray nose','9b5b74',.37,bump=.06,scale=72,subsurface=.13)
    inside = mat('Open smile','372434',.62,subsurface=.04)
    mouth_line = mat('Smile crease','73576f',.65)
    tongue = mat('Pink tongue','db80a1',.55,subsurface=.10)
    teeth = mat('Ivory rabbit incisors','fff4dc',.34,subsurface=.07)
    eye_white = mat('Pearl of the eye','f4edf5',.22,subsurface=.06)
    iris_edge = mat('Deep violet iris edge','41336e',.27)
    iris = mat('Violet iris','8865c8',.20)
    iris_lower = mat('Lilac iris ring','ac88df',.29)
    pupil = mat('Blackberry pupil','141121',.17)
    reflection = mat('Crisp catchlight','fff6ef',.28,emission=.53)
    tiny = mat('Faint catchlight','dfdeff',.30,emission=.34)

    azure = mat('Blue patrol shirt','3c76bb',.66,bump=.27,scale=105)
    seam = mat('Light blue woven seam','619bcf',.54,bump=.14,scale=93)
    pants = mat('Night blue uniform trousers','234777',.68,bump=.21,scale=110)
    cuff = mat('Navy woven cuff','1b3157',.57,bump=.16,scale=94)
    vest = mat('Midnight navy patrol vest','172747',.67,bump=.20,scale=115)
    binding = mat('Indigo vest binding','2c476a',.52,bump=.17,scale=95)
    belt = mat('Graphite blue belt','202837',.47,bump=.16,scale=74)
    lining = mat('Berry red winter scarf','aa2e52',.76,bump=.26,scale=100)
    stitches = mat('Warm scarf stitches','eb7586',.72,bump=.14,scale=78)
    gold = mat('Brushed gold badge','efb662',.33,.57)
    bright_gold = mat('Badge highlights and wax','ffcf78',.29,.59)
    paper = mat('Ivory envelope','fff0c5',.57,bump=.09,scale=98)
    crease = mat('Embossed fold','c98e5e',.58)
    wax = mat('Cranberry wax','a4264b',.36,.10)

    profile('Fitted uniform',[
        (-.03,.055,.53,.22,.19),(-.03,.057,.77,.38,.30),(-.04,.055,1.04,.46,.33),
        (-.03,.065,1.34,.389,.29),(-.02,.065,1.63,.350,.265),(-.018,.055,1.87,.41,.273),
        (-.012,.047,2.08,.47,.263),(.011,.041,2.21,.39,.230),(.019,.026,2.34,.197,.17),
    ],azure, smoothing=2)
    profile('Shaped patrol vest',[
        (-.025,.053,1.00,.375,.28),(-.027,.047,1.12,.423,.335),(-.018,.042,1.37,.387,.321),
        (-.006,.037,1.61,.364,.305),(.002,.045,1.89,.431,.313),(.013,.049,2.09,.418,.29),
        (.013,.053,2.19,.296,.237),(.019,.042,2.28,.178,.165),
    ],vest,smoothing=2)
    profile('Utility belt',[
        (-.044,.053,.994,.402,.30),(-.038,.049,1.020,.455,.349),
        (-.036,.049,1.089,.456,.354),(-.031,.047,1.123,.394,.317),
    ],belt,smoothing=1)
    profile('Trousers below the belt',[(-.03,.055,.58,.259,.232),(-.035,.058,.75,.371,.295),
                (-.04,.053,.969,.455,.339),(-.037,.054,1.049,.421,.321)],pants,smoothing=2)
    box('Belt buckle',(-.065,-.294,1.052),(.16,.048,.111),binding,.024)
    box('Silver buckle inset',(-.065,-.319,1.054),(.108,.027,.065),gold,.012)
    box('Radio pouch',(-.413,-.111,1.126),(.134,.158,.224),belt,.028,-.33)
    box('Pouch tab',(-.432,-.179,1.183),(.075,.061,.052),binding,.016,.06)
    line('Binding around neckline',[
        (-.27,-.128,2.178),(-.22,-.177,2.12),(-.127,-.230,2.087),(.017,-.245,2.065),
        (.15,-.217,2.092),(.234,-.178,2.148),(.301,-.123,2.204)
    ],.018,binding)
    line('Vest zipper',[(.017,-.265,2.067),(.014,-.274,1.924),(.015,-.283,1.72),(.014,-.293,1.39)],.011,binding)
    box('Zipper pull',(.015,-.286,2.012),(.029,.027,.08),gold,.008)
    for side in (-1,1):
        line('Curved vest seam',[(side*.271,-.165,2.04),(side*.316,-.178,1.89),(side*.287,-.21,1.68),
                                (side*.265,-.222,1.43)],.013,binding)
    shield = [(-.088,.061),(-.075,-.034),(0,-.10),(.075,-.034),(.088,.06),(.050,.088),(0,.121),(-.052,.087)]
    for f, y, color in [(1.10,-.267,binding),(.92,-.285,gold),(.69,-.307,cuff)]:
        relief('Patrol shield',[(.247+x*f,y+x*.37,1.918+z*f) for x,z in shield],.024,color,.010)
    star('Badge star',(.247,-.325,1.934),.045,.019,bright_gold,angle=pi/2)

    ellipsoid('Cotton-soft tail',(-.32,.331,.96),(.214,.204,.214),cheek)
    for side, foot_z in [(-1,.164),(1,.222)]:
        ellipsoid('Tailored pant leg',(side*.235,.076,.693),(.228,.249,.398),pants,(.05,side*.13,0))
        ellipsoid('Shin guard',(side*.30,-.025,.395),(.151,.194,.253),binding,(-.22,side*.14,-side*.16))
        ellipsoid('Knee pad',(side*.288,-.185,.573),(.116,.064,.134),cuff,(.06,side*.19,-side*.24))
        ellipsoid('Long hind paw',(side*.366,-.196,foot_z),(.223,.354,.136),fur,(-.08,0,side*.28))
        for off in (-.075,.06):
            line('Divided toes',[(side*.37+off,-.514,foot_z+.035),
                                 (side*.37+off,-.485,foot_z+.083),
                                 (side*.37+off,-.451,foot_z+.109)],.007,mouth_line)

    sweep('Bent blue sleeve',[
        (-.303,.038,2.114,.163),(-.506,.013,2.054,.183),(-.640,-.063,1.847,.144),
        (-.642,-.254,1.677,.123),(-.544,-.442,1.565,.093)],azure)
    sweep('Left sleeve cuff',[(-.603,-.350,1.630,.121),(-.549,-.433,1.569,.116),(-.524,-.475,1.553,.114)],cuff)
    sweep('Raised blue sleeve',[
        (.326,.035,2.128,.159),(.507,.006,2.041,.164),(.710,-.047,1.995,.133),
        (.832,-.116,2.100,.132),(.902,-.155,2.294,.114),(.947,-.192,2.414,.094)],azure)
    sweep('Raised cuff',[(.904,-.158,2.277,.125),(.927,-.175,2.352,.121),(.945,-.186,2.419,.111)],cuff)
    line('Raised cuff seam',[(.839,-.192,2.386),(.868,-.258,2.386),(.930,-.287,2.367),(.994,-.263,2.345)],.016,seam)
    hand=collection('Judy’s waving paw')
    before=set(bpy.data.objects)
    ellipsoid('Waving paw',(.959,-.198,2.498),(.125,.087,.154),fur,(.095,-.21,0))
    for i,(x,z,dx,h) in enumerate([(.904,2.566,-.027,.208),(.972,2.597,.019,.225),(1.041,2.555,.066,.176)]):
        sweep('Raised finger',[(x,-.193,z,.047),(x+dx*.6,-.202,z+h*.56,.043),
                               (x+dx,-.214,z+h*.88,.036),(x+dx,-.220,z+h,.010)],fur,12)
    sweep('Waving thumb',[(.885,-.220,2.491,.064),(.843,-.244,2.532,.049),
                          (.810,-.252,2.574,.035),(.807,-.253,2.609,.009)],fur,12)
    move_into(set(bpy.data.objects)-before,hand)

    ellipsoid('Short gray neck',(.012,.03,2.36),(.244,.196,.278),fur)
    profile('Cranberry scarf at the collar',[
        (.013,.016,2.255,.23,.193),(.014,.019,2.29,.284,.23),
        (.023,.016,2.385,.279,.22),(.028,.015,2.429,.22,.180),
    ],lining,smoothing=2)
    for i in range(20):
        a = pi + pi * i / 19
        pts=[(.018+.269*cos(a+t*.17), .016+.213*sin(a+t*.17),2.29+.085*t) for t in (-.02,.36,.7,1)]
        line('Scarf knit detail',pts,.009,stitches)
    ellipsoid('Tied scarf knot',(-.155,-.202,2.306),(.141,.061,.076),lining,(.15,-.24,-.27))
    sweep('Short scarf tail',[(-.177,-.170,2.325,.092),(-.244,-.214,2.263,.076),
                             (-.267,-.254,2.184,.064),(-.281,-.262,2.152,.047)],lining)

    # Slightly splayed ears and a rounded, tapered head.
    face_objects=set(bpy.data.objects)
    gray_fiber=mat('Soft gray guard hairs','8c8a9a',.88)
    pale_fiber=mat('Pale cheek guard hairs','c8c3ce',.85)
    deep_fiber=mat('Darker ear guard hairs','51485d',.86)
    for side,height,lean in [(-1,1.72,.36),(1,1.62,.49)]:
        def ear(t, inset=False):
            x = side*(.267 + lean*t + .061*sin(pi*t))
            yc = .12 + .12*t*t + (.042 if side==1 else 0)
            z = 3.49+height*t
            shape = max(.012,sin(pi*t))**.44
            rx = (.219 - .027*t)*shape
            ry = (.135 - .026*t)*shape
            if inset:
                shape = max(.018,sin(pi*(t-.14)/.77))**.47
                return x-side*.018, yc-ry*.81-.012, z, rx*.73*shape, max(.007,ry*.26*shape)
            return x,yc,z,rx,ry
        signal = ('height',lambda x,y,z: (z-3.49)/height)
        outer=profile('Long graphite-tipped ear',[ear(i/32) for i in range(33)],ear_fur,count=36,attribute=signal)
        def ear_fibers(p):
            t=(p.z-3.49)/height
            if p.y < ear(t)[1]-.051 and t<.88:
                return 0,0
            return int(t>.71),.014+.011*max(0,t-.68)
        fur_fibers(outer,[gray_fiber,deep_fiber],8400,ear_fibers,39214+side)
        profile('Mauve ear interior',[ear(.14+.77*i/27,True) for i in range(28)],ear_in,count=32,attribute=signal)
    face = [
        (0,-.06,2.420,.13,.19),(0,-.076,2.478,.314,.36),
        (0,-.056,2.557,.532,.46),(.002,-.018,2.712,.675,.50),
        (.005,.014,2.894,.716,.538),(.013,.047,3.091,.715,.552),
        (.011,.069,3.26,.663,.517),(.017,.091,3.430,.578,.451),
        (.013,.110,3.546,.444,.369),(.009,.121,3.63,.279,.260),(.011,.129,3.671,.105,.105)
    ]
    def cheek_weight(x,y,z):
        below = (3.02 + .14*abs(x) - z)/.335
        at_front = (-y + .15)/.44
        return max(0,min(1,below))*max(0,min(.99,at_front))
    sculpt=profile('Sculpted silver and gray head',face,head_fur,count=72,smoothing=2,attribute=('cheek',cheek_weight))
    def face_fibers(p):
        if p.y < -.27 and abs(p.x)<.54 and 2.58 < p.z < 3.43:
            return 0,0
        return int(cheek_weight(*p)>.52), .017+.010*abs(p.x)
    fur_fibers(sculpt,[gray_fiber,pale_fiber],17200,face_fibers,28771)
    for side in (-1,1):
        for i,length in enumerate((.174,.149,.085)):
            x=.584+.009*i
            z=2.834-.074*i
            sweep('Swept cheek fur',[(side*x,-.007,z,.101-i*.013),
                                     (side*(x+length*.55),-.059,z-.024,.058-i*.007),
                                     (side*(x+length),-.074,z-.058,.008)],fur,14)
    for i in range(3):
        sweep('Brushed forehead forelock',[
            (-.215+i*.109,-.031,3.568,.105-i*.014),(-.156+i*.128,-.070,3.643,.081-i*.011),
            (-.097+i*.134,-.04,3.708-i*.024,.042-i*.006),
            (-.048+i*.125,-.005,3.718-i*.025,.009)],fur,14)

    for side in (-1,1):
        x = side*.303 + .011
        y = -.419 + (.018 if side == 1 else 0)
        z = 3.075 + (.034 if side == 1 else 0)
        ellipsoid('Soft gray eyelid',(x,y+.004,z),(.252,.125,.265),fur,(.019,side*.10,side*.23))
        ellipsoid('Large cream sclera',(x,y-.031,z),(.231,.139,.224),eye_white,(.016,side*.135,side*.20))
        ix, iy, iz = x+.013, y-.145, z+.011
        a = (0,side*.018,side*.19)
        ellipsoid('Dark iris limbal ring',(ix,iy,iz),(.148,.043,.168),iris_edge,a)
        ellipsoid('Amethyst iris',(ix+.001,iy-.015,iz-.003),(.134,.043,.155),iris,a)
        ellipsoid('Lavender hue around the pupil',(ix+.005,iy-.034,iz-.025),(.110,.029,.124),iris_lower,a)
        ellipsoid('Wide pupil',(ix+.004,iy-.058,iz+.018),(.089,.024,.109),pupil,a)
        ellipsoid('Primary eye catchlight',(ix-.035,iy-.078,iz+.075),(.031,.012,.032),reflection)
        ellipsoid('Secondary eye catchlight',(ix+.054,iy-.082,iz-.046),(.014,.009,.015),tiny)
        lashes=[]
        for k in range(17):
            a = .16+2.77*k/16
            dx = .218*cos(a)
            lashes.append((x+dx,y-.051+side*dx*.27-.058*sin(a),z+.214*sin(a)-side*dx*.14,
                           .006+.015*sin(a)**.57+.005*max(0,side*cos(a))))
        sweep('Upper lash line',lashes,roots,10)
        sweep('Outer eyelash',[(x+side*.190,y-.050,z+.091,.019),(x+side*.229,y-.036,z+.106,.012),
                               (x+side*.259,y-.022,z+.128,.004)],roots,10)
        sweep('Expressive eyebrow',[(x-side*.176,y+.011,z+.30,.019),(x-side*.096,y+.012,z+.341,.035),
                                      (x+side*.025,y+.048,z+.366+side*.012,.042),
                                      (x+side*.137,y+.073,z+.337,.029),(x+side*.202,y+.100,z+.291,.006)],roots,14)
    # Smile, incisors and a small tapered plum nose.
    ellipsoid('Silver jaw',(0,-.425,2.618),(.320,.153,.175),cheek)
    ellipsoid('Smile cavity',(.016,-.548,2.680),(.213,.090,.081),inside,(.12,-.08,-.035))
    ellipsoid('Tongue in the smile',(.031,-.620,2.641),(.097,.018,.024),tongue,(.17,-.05,-.07))
    for side in (-1,1):
        box('Visible incisor',(.014+side*.044,-.627,2.723),(.076,.032,.061),teeth,.017).rotation_euler.y=.07+side*.04
        ellipsoid('Light fur around the nose',(side*.125+.011,-.466,2.803),(.198,.157,.108),cheek,(.04,side*-.09,0))
        line('Lifted smile corner',[(side*.127,-.620,2.716),(side*.192,-.594,2.725),
                                   (side*.229,-.568,2.756)],.009,mouth_line)
        for i,(u,v) in enumerate(((.229,2.796),(.272,2.816),(.276,2.773))):
            ellipsoid('Whisker freckle',(side*u,-.586+(.020 if i else 0),v),(.013,.007,.011),nose)
    profile('Small inverted-triangle nose',[
        (.011,-.593,2.805,.011,.015),(.011,-.604,2.825,.046,.051),(.011,-.600,2.852,.097,.068),
        (.01,-.573,2.894,.145,.075),(.012,-.551,2.920,.120,.057),(.014,-.549,2.938,.065,.041),
    ],nose,smoothing=2)
    line('Muzzle philtrum',[(.012,-.637,2.82),(.013,-.630,2.788),(.016,-.624,2.769)],.007,mouth_line)

    pivot=(.015,.013,2.45)
    head_rig=bpy.data.objects.new('Tilt of Judy’s head',None)
    bpy.context.collection.objects.link(head_rig)
    head_rig.location=pivot
    for feature in set(bpy.data.objects)-face_objects-{head_rig}:
        feature.parent=head_rig
        feature.location-=Vector(pivot)
    head_rig.rotation_euler.y=.115
    head_rig.rotation_euler.z=-.043

    # One paw is holding the card, leaving the badge and the other paw visible.
    angle = -.19
    def post(x,z,dy=0):
        return (-.188+x*cos(angle)+z*sin(angle), -.592-.050*x+dy, 1.397-x*sin(angle)+z*cos(angle))
    env = box('Letter to Xiao Feng',post(0,0,.035),(.920,.071,.541),paper,.054)
    env.rotation_euler.y = angle
    env.rotation_euler.z = -.050
    line('Letter flap',[post(-.422,.202),post(-.25,.075),post(.021,-.094),post(.24,.063),post(.426,.207)],.011,crease)
    line('Fold at lower left',[post(-.414,-.216),post(-.159,.002)],.007,crease)
    line('Fold at lower right',[post(.418,-.221),post(.168,-.001)],.007,crease)
    for off in (-1,1):
        line('Gilded envelope edge',[post(-.389,off*.220,-.004),post(.394,off*.220,-.004)],.005,bright_gold)
    ellipsoid('Wax seal on the letter',post(.02,-.085,-.012),(.101,.025,.099),wax,(.05,.06,-.02))
    star('Seal impression',post(.02,-.084,-.035),.061,.014,bright_gold,tips=4)
    ellipsoid('Paw clasping the letter',(-.551,-.630,1.500),(.133,.105,.120),fur,(.38,-.34,-.12))
    for i in range(3):
        ellipsoid('Curled fingers on paper',(-.515+.041*i,-.695,1.543-.047*i),(.080,.047,.045),fur,(0,-.39,0))
    wrist=project(c,(.956,-.194,2.417))
    (output/'judy-layout.json').write_text(json.dumps({'wrist':wrist},separators=(',',':')))
    hand.hide_render=True
    render('judy')
    hand.hide_render=False
    for o in bpy.data.objects:
        if o.type in {'MESH','CURVE'} and hand not in o.users_collection:
            o.hide_render=True
    render('judy-wave')


{'village': village, 'gift': gift, 'judy': judy}[subject]()
