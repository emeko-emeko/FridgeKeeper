"""Пустой холодильник и модельки продуктов для /app: рендер в Blender 5.x, сборка в WEBP.

Рендер:
    blender -b -P scripts/render_app_fridge.py -- <папка> fridge
    blender -b -P scripts/render_app_fridge.py -- <папка> products [milk cheese ...]
Сборка в static/img/products:
    uv run --with pillow scripts/render_app_fridge.py <папка>

Ключ модельки (milk, cheese...) совпадает с ключами в core/product_models.py.
Камера всегда смотрит горизонтально (сдвиг объектива вместо наклона), поэтому
полки на картинке лежат ровно и места для продуктов в app.css считаются из чисел ниже.
"""

import math
import sys
from pathlib import Path

PX = 480  # пикселей на единицу длины, одинаково для всех моделек
W, DEPTH = 2.2, 0.95  # внутренняя ширина и глубина холодильника
FLOOR, PITCH, SHELVES, RAIL = 0.30, 0.88, 4, 0.16
VIEW = (-1.3, 2.3, -0.95, 4.35)  # x0, x1, z0, z1 кадра холодильника
CAM = 12


def render(out, args):
    import bpy
    from mathutils import Matrix, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    made = []

    def rgb(h):
        c = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)

    def mat(color, rough=0.4, metal=0, coat=0, soft=0):
        m = bpy.data.materials.new("m")
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (*rgb(color), 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Subsurface Weight"].default_value = soft
        b.inputs["Subsurface Scale"].default_value = 0.03
        return m

    def finish(o, m, bevel=0, angle=40):
        o.data.materials.append(m)
        o.data.shade_smooth()
        if bevel:
            b = o.modifiers.new("b", "BEVEL")
            b.width, b.segments, b.limit_method = bevel, 5, "ANGLE"
            o.modifiers.new("n", "WEIGHTED_NORMAL")
        else:
            o.data.set_sharp_from_angle(angle=math.radians(angle))
        made.append(o)
        return o

    def mesh(verts, faces, m, bevel=0, angle=40):
        d = bpy.data.meshes.new("m")
        d.from_pydata(verts, [], faces)
        d.update()
        o = bpy.data.objects.new("m", d)
        scene.collection.objects.link(o)
        return finish(o, m, bevel, angle)

    def box(size, loc, m, bevel=0.012, rot=0):
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
        o = bpy.context.object
        o.scale = size
        bpy.ops.object.transform_apply(location=False, scale=True)
        o.rotation_euler = (0, 0, rot)
        return finish(o, m, bevel)

    def lathe(profile, m, loc=(0, 0, 0), rot=(0, 0, 0), angle=35, n=96):
        """Тело вращения по точкам (радиус, высота) снизу вверх."""
        verts = [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), z) for r, z in profile for k in range(n)]
        faces = [(i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k) for i in range(len(profile) - 1) for k in range(n)]
        faces += [tuple(range(n))[::-1], tuple((len(profile) - 1) * n + k for k in range(n))]
        o = mesh(verts, faces, m, 0, angle)
        o.location, o.rotation_euler = loc, rot
        bpy.context.view_layer.update()
        return o

    def can(r, h, m, loc=(0, 0, 0), top=None, e=0.012, rot=(0, 0, 0)):
        """Цилиндр или конус со скруглёнными кромками."""
        t = r if top is None else top
        arc = [(math.cos(a), math.sin(a)) for a in (x * math.pi / 12 for x in range(7))]
        low = [(r - e + e * s, e - e * c) for c, s in arc]
        high = [(t - e + e * c, h - e + e * s) for c, s in arc]
        return lathe(low + high, m, loc, rot, 60)

    def ball(r, loc, m, scale=(1, 1, 1), rot=(0, 0, 0), warp=None):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, rotation=rot, segments=64, ring_count=32)
        o = bpy.context.object
        if warp:
            for v in o.data.vertices:
                v.co = warp(v.co / r) * r
        o.scale = scale
        return finish(o, m, 0, 180)

    def tube(points, radii, m, loc=(0, 0, 0)):
        """Гладкая трубка через точки с разной толщиной."""
        c = bpy.data.curves.new("c", "CURVE")
        c.dimensions, c.bevel_depth, c.bevel_resolution, c.use_fill_caps = "3D", 1, 12, True
        s = c.splines.new("NURBS")
        s.points.add(len(points) - 1)
        for p, xyz, r in zip(s.points, points, radii):
            p.co, p.radius = (*xyz, 1), r
        s.use_endpoint_u, s.order_u, s.resolution_u = True, min(4, len(points)), 16
        o = bpy.data.objects.new("c", c)
        scene.collection.objects.link(o)
        o.location = loc
        c.materials.append(m)
        made.append(o)
        return o

    def prism(outline, depth, m, bevel=0.01, loc=(0, 0, 0), rot=(0, 0, 0)):
        """Плоская фигура (x, z), вытянутая вглубь."""
        n = len(outline)
        verts = [(x, y, z) for y in (-depth / 2, depth / 2) for x, z in outline]
        faces = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]] + [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
        o = mesh(verts, faces, m, bevel)
        o.location, o.rotation_euler = loc, rot
        return o

    def light(loc, energy, size, color, to):
        d = bpy.data.lights.new("l", "AREA")
        d.energy, d.color, d.size = energy, rgb(color), size
        o = bpy.data.objects.new("l", d)
        scene.collection.objects.link(o)
        o.location = loc
        o.rotation_euler = (Vector(to) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    # палитра сайта и цвета еды
    white, cream = mat("#fbf6ea", 0.35, coat=0.2), mat("#f4e3c0", 0.5)
    blue, terra = mat("#2f6f9f", 0.35, coat=0.3), mat("#b84b34", 0.35, coat=0.3)
    sun, mint, orange = mat("#efb52a", 0.4, coat=0.2), mat("#6fb894", 0.4, coat=0.2), mat("#ea7f2f", 0.4, coat=0.2)
    red, green, stem = mat("#cf2a17", 0.22, coat=0.5, soft=0.1), mat("#4f8f2f", 0.4, coat=0.2), mat("#3f6b2f", 0.6)
    lime, brown, crust = mat("#8dbb3f", 0.35, coat=0.3), mat("#5a3018", 0.4, coat=0.3), mat("#b8702c", 0.6)
    steel, ink = mat("#d8d4cb", 0.25, metal=1), mat("#2b221e", 0.5)
    meat, fat = mat("#b8322b", 0.35, coat=0.3, soft=0.15), mat("#f6dccb", 0.45, soft=0.1)
    skin = mat("#c97b33", 0.32, coat=0.4, soft=0.1)

    def leaf(m, loc, size, rot):
        ball(1, loc, m, (size, size * 0.42, size * 0.08), rot)

    def bottle(body, cap, r=0.115, h=0.5, label=None, neck=0.045):
        lathe([(r - 0.02, 0), (r - 0.006, 0.006), (r, 0.02), (r, h * 0.56), (r * 0.96, h * 0.63), (r * 0.8, h * 0.71), (neck + 0.012, h * 0.8), (neck, h * 0.85), (neck, h * 0.9)], body, angle=50)
        can(neck + 0.014, h * 0.13, cap, (0, 0, h * 0.87), e=0.008)
        if label:
            can(r + 0.003, h * 0.3, label, (0, 0, h * 0.14), e=0.002)

    def cup(body, lid, r=0.13, h=0.2, band=None):
        can(r * 0.78, h, body, top=r)
        can(r + 0.012, 0.022, lid, (0, 0, h - 0.006), e=0.009)
        if band:
            lathe([(r * 0.8 + 0.012, h * 0.2), (r * 0.94 + 0.006, h * 0.72)], band)

    def jar(fill, lid, r=0.13, h=0.24):
        lathe([(r - 0.03, 0), (r - 0.008, 0.008), (r, 0.03), (r, h * 0.78), (r - 0.01, h * 0.88), (r - 0.03, h * 0.95), (r - 0.03, h)], fill, angle=60)
        can(r - 0.012, 0.055, lid, (0, 0, h - 0.01), e=0.01)
        can(r + 0.003, h * 0.4, white, (0, 0, h * 0.22), e=0.002)

    def squeeze(body, cap, label):
        """Мягкий флакон соуса крышкой вверх."""
        o = lathe([(0.085, 0), (0.1, 0.01), (0.105, 0.03), (0.092, 0.18), (0.1, 0.3), (0.09, 0.36), (0.05, 0.39), (0.042, 0.4)], body, angle=60)
        o.scale = (1.12, 0.8, 1)
        can(0.05, 0.05, cap, (0, 0, 0.395))
        can(0.028, 0.08, cap, (0, 0, 0.43), top=0.012, e=0.006)
        can(0.1, 0.12, label, (0, 0, 0.13), e=0.002).scale = (1.14, 0.84, 1)

    def carton(body, accent, spout, h=0.36, turn=0.45):
        a, top = 0.115, h + 0.1
        box((2 * a, 2 * a, h), (0, 0, h / 2), body, 0.006, turn)
        box((2 * a + 0.004, 2 * a + 0.004, h * 0.42), (0, 0, h * 0.24), accent, 0.004, turn)
        roof = mesh([(-a, -a, h), (a, -a, h), (a, a, h), (-a, a, h), (-a, 0, top), (a, 0, top)], [(0, 1, 5, 4), (2, 3, 4, 5), (0, 4, 3), (1, 2, 5), (3, 2, 1, 0)], accent, 0.004)
        roof.rotation_euler = (0, 0, turn)
        box((2 * a, 0.018, 0.055), (0, 0, top + 0.018), body, 0.005, turn)
        n = Vector((math.sin(turn), -math.cos(turn), 0)) * a * 0.55
        can(0.034, 0.035, spout, (n.x, n.y, h + 0.045), rot=(math.radians(41), 0, turn), e=0.006)

    def tomato(x, y, r=0.125):
        ball(r, (x, y, r * 0.82), red, (1, 1, 0.84))
        for k in range(5):
            a = k * 2 * math.pi / 5 + 0.3
            leaf(stem, (x + math.cos(a) * r * 0.32, y + math.sin(a) * r * 0.32, r * 1.62), r * 0.36, (0, 0.3, a))
        can(r * 0.07, r * 0.35, stem, (x, y, r * 1.55), e=0.002)

    def apple(x, y, m, r=0.125):
        def warp(v):
            d = math.hypot(v.x, v.y)
            dent = 0.32 * math.exp(-((d / 0.3) ** 2)) if v.z > 0 else -0.18 * math.exp(-((d / 0.25) ** 2))
            return Vector((v.x * (1 + 0.1 * v.z), v.y * (1 + 0.1 * v.z), v.z * 0.92 - dent))

        ball(r, (x, y, r * 0.86), m, warp=warp)
        tube([(x, y, r * 1.45), (x + 0.005, y, r * 1.7), (x + 0.02, y, r * 2.05)], [0.007, 0.006, 0.008], brown)
        leaf(green, (x + 0.055, y, r * 1.9), 0.05, (0.3, -0.35, 0.2))

    def rod(m, r, y, z, turn):
        """Вытянутый предмет со скруглёнными концами: огурец, сосиска."""
        pts = [(-0.17, 0, 0.012), (-0.165, 0, 0.012), (-0.06, 0, 0), (0.06, 0, 0), (0.165, 0, 0.014), (0.17, 0, 0.014)]
        tube(pts, [0.01, r * 0.85, r, r, r * 0.85, 0.01], m, (0, y, z)).rotation_euler = (0, 0, turn)

    carrot_m = mat("#e8701c", 0.45, coat=0.2, soft=0.1)

    def carrot(x, y, lean, h=0.32):
        o = lathe([(0.004, 0), (0.012, 0.01), (0.03, h * 0.4), (0.048, h * 0.85), (0.045, h * 0.96), (0.015, h)], carrot_m, (x, y, 0.005), (0, lean, 0), 180)
        tip = o.matrix_world @ Vector((0, 0, h))
        for k in range(5):
            a = k * 1.25
            d = Vector((math.cos(a) * 0.05 + lean * 0.12, math.sin(a) * 0.04, 0.13))
            tube([tip, tip + d * 0.5, tip + d], [0.009, 0.012, 0.018], green)

    def drumstick(x, y, lean):
        o = lathe([(0.02, 0), (0.06, 0.012), (0.09, 0.06), (0.092, 0.11), (0.07, 0.18), (0.036, 0.25), (0.026, 0.28)], skin, (x, y, 0.045), (0, lean, 0), 180)
        can(0.018, 0.1, fat, o.matrix_world @ Vector((0, 0, 0.26)), rot=(0, lean, 0), e=0.006)
        for s in (-1, 1):
            ball(0.024, o.matrix_world @ Vector((s * 0.016, 0, 0.365)), fat)

    def eggs():
        box((0.4, 0.2, 0.075), (0, 0, 0.04), mat("#9aa79a", 0.85), 0.02)
        for i in range(4):
            for y, m in ((-0.045, "#d9a273"), (0.045, "#e8c39c")):
                ball(0.045, (-0.138 + i * 0.092, y, 0.105), mat(m, 0.5, soft=0.1), (1, 1, 1.28))

    def cheese():
        m = mat("#f0b429", 0.42, soft=0.15)
        w = mesh([(-0.2, -0.05, 0), (0.17, -0.15, 0), (0.17, 0.17, 0), (-0.2, -0.05, 0.19), (0.17, -0.15, 0.19), (0.17, 0.17, 0.19)], [(2, 1, 0), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], m, 0.014)
        w.modifiers.clear()
        for t, z, r in ((0.35, 0.12, 0.026), (0.62, 0.06, 0.034), (0.82, 0.135, 0.022)):
            hole = ball(r, (-0.2 + 0.37 * t, -0.05 - 0.1 * t, z), m)
            hole.hide_render = True
            cut = w.modifiers.new("h", "BOOLEAN")
            cut.object, cut.operation, cut.solver = hole, "DIFFERENCE", "EXACT"
        w.data.shade_flat()
        b = w.modifiers.new("b", "BEVEL")
        b.width, b.segments, b.limit_method, b.angle_limit = 0.006, 3, "ANGLE", math.radians(50)

    def broccoli():
        lathe([(0.05, 0), (0.055, 0.01), (0.045, 0.1), (0.07, 0.2)], mat("#a9c46c", 0.5), angle=180)
        head = mat("#3f7d2c", 0.7)
        for k in range(150):  # спираль Фибоначчи: соцветия по куполу
            t = k / 149
            phi, th = math.acos(1 - 1.15 * t), k * 2.39996
            r = 0.155 + 0.012 * math.sin(k * 7.3)
            ball(0.028, (r * math.sin(phi) * math.cos(th), r * math.sin(phi) * math.sin(th) * 0.85, 0.23 + 0.115 * math.cos(phi)), head)

    def cabbage():
        core = mat("#a8c66a", 0.5, soft=0.1)
        ball(0.145, (0, 0, 0.142), core, (1, 1, 0.96))
        for k in range(6):
            a = k * math.pi / 3 + 0.4

            def warp(v, k=k):
                w = 1 + 0.035 * math.sin(math.atan2(v.z, v.y) * 9 + k)
                return Vector((v.x, v.y * w, v.z * w))

            ball(0.12, (math.cos(a) * 0.058, math.sin(a) * 0.058, 0.13), (core, lime)[k % 2], (0.85, 1.02, 1), (0, 0.18, a), warp)

    def pepper(x, y, m, r=0.115):
        def warp(v):
            a, d = math.atan2(v.y, v.x), math.hypot(v.x, v.y)
            k = (1 + 0.09 * math.cos(4 * a)) * (1 + 0.14 * v.z)
            return Vector((v.x * k, v.y * k, v.z * 1.18 - 0.3 * math.exp(-((d / 0.35) ** 2)) * (1 if v.z > 0 else -0.6)))

        ball(r, (x, y, r * 1.08), m, warp=warp)
        tube([(x, y, r * 1.9), (x, y, r * 2.2), (x + 0.02, y, r * 2.55)], [0.024, 0.013, 0.016], stem)

    def greens():
        """Пучок зелени, перевязанный лентой."""
        for k in range(20):
            a, d = k * 2.39996, math.sqrt((k + 0.5) / 20)
            x, y = math.cos(a) * d, math.sin(a) * d
            top = Vector((x * 0.15, y * 0.11, 0.42 - 0.13 * d))
            tube([(x * 0.05, y * 0.05, 0), (x * 0.028, y * 0.028, 0.1), top * 0.75 + Vector((0, 0, 0.03)), top], [0.006, 0.006, 0.005, 0.004], stem)
            for j in range(5):
                b = a + (j - 2) * 0.9
                ball(0.03, top + Vector((math.cos(b) * 0.03, math.sin(b) * 0.025, 0.012 * (j % 2))), green, (1, 0.8, 0.45), (0.5 * math.sin(b), 0.5, b))
        can(0.042, 0.03, terra, (0, 0, 0.09), e=0.006)

    def berries():
        box((0.34, 0.22, 0.1), (0, 0, 0.052), mint, 0.02)
        for k, (x, y, z) in enumerate(((-0.11, -0.05, 0.13), (0, -0.06, 0.135), (0.11, -0.05, 0.13), (-0.06, 0.04, 0.17), (0.06, 0.04, 0.17), (0, -0.02, 0.24))):
            ball(0.062, (x, y, z), red, (1, 1, 1.3), (0, 0, 0), lambda v: Vector((v.x * (1 + 0.45 * v.z), v.y * (1 + 0.45 * v.z), v.z)))
            for j in range(26):  # зёрнышки
                u, a = 0.75 - 1.5 * j / 25, j * 2.39996
                w = math.sqrt(1 - u * u) * (1 + 0.45 * u) * 0.062
                ball(0.0045, (x + math.cos(a) * w, y + math.sin(a) * w, z + u * 0.0806), sun, (1, 1, 1.6))
            for j in range(5):
                a = j * 1.2566 + k
                leaf(green, (x + math.cos(a) * 0.024, y + math.sin(a) * 0.024, z + 0.078), 0.032, (0, 0.25, a))

    def grapes():
        g = mat("#9cb84a", 0.25, coat=0.4, soft=0.2)
        for row, n in enumerate((1, 3, 5, 6, 5)):
            for k in range(n):
                a = k * 2 * math.pi / n + row * 0.7
                r = 0 if n == 1 else 0.03 + n * 0.011
                ball(0.042, (math.cos(a) * r, math.sin(a) * r * 0.8, 0.042 + row * 0.062), g, (1, 1, 1.1))
        tube([(0, 0, 0.28), (0, 0, 0.35), (0.035, 0, 0.4)], [0.01, 0.009, 0.011], brown)

    def fish():
        body, belly = mat("#6f97a6", 0.25, coat=0.5), mat("#dfe6e2", 0.3, coat=0.4)

        def warp(v):
            t = (v.x + 1) / 2
            k = min(1.6, math.sin(math.pi * min(1, t * 0.92 + 0.06)) ** 0.8 / max(0.15, math.sqrt(max(1e-4, 1 - v.x * v.x))))
            return Vector((v.x, v.y * k, v.z * k))

        ball(0.18, (-0.02, 0, 0.115), body, (1, 0.34, 0.5), warp=warp)
        ball(0.176, (-0.03, -0.006, 0.098), belly, (0.93, 0.34, 0.42), warp=warp)
        prism([(0.13, 0.115), (0.2, 0.21), (0.18, 0.115), (0.2, 0.02)], 0.016, body, 0.006)
        prism([(-0.06, 0.19), (0.07, 0.185), (0.04, 0.235), (-0.01, 0.24)], 0.014, body, 0.006)
        ball(0.017, (-0.142, -0.041, 0.13), white)
        ball(0.009, (-0.144, -0.056, 0.13), ink)
        box((0.42, 0.2, 0.02), (0, 0, 0.01), white, 0.008)

    def sausage():
        s, cut, d = mat("#a83a2a", 0.35, coat=0.3), mat("#e59a86", 0.45, soft=0.1), 0.62
        rot = (math.pi / 2, 0, -d)
        can(0.088, 0.3, s, (0.13, 0.15, 0.088), rot=rot, e=0.03)
        fx, fy = 0.13 - math.sin(d) * 0.3, 0.15 - math.cos(d) * 0.3
        can(0.08, 0.008, cut, (fx, fy, 0.088), rot=rot, e=0.003)
        for k in range(9):
            a, r = k * 2.4, 0.062 * math.sqrt((k + 0.5) / 9)
            u, z = math.cos(a) * r, math.sin(a) * r
            ball(0.009, (fx - math.sin(d) * 0.007 + u * math.cos(d), fy - math.cos(d) * 0.007 - u * math.sin(d), 0.088 + z), fat)

    def bread():
        def warp(v):
            return Vector((math.copysign(abs(v.x) ** 0.75, v.x), math.copysign(abs(v.y) ** 0.85, v.y), max(-0.55, v.z)))

        ball(0.19, (0, 0, 0.082), crust, (1, 0.62, 0.78), (0, 0, 0.18), warp)
        for x in (-0.095, 0, 0.095):
            ball(0.05, (x, -0.02 + x * 0.18, 0.208), cream, (0.42, 1.5, 0.5), (0, 0, -0.35))

    def cake():
        sponge, frost = mat("#d99a52", 0.7), mat("#f7e6d2", 0.45, soft=0.1)
        tri = [(-0.19, -0.06), (0.16, -0.15), (0.16, 0.15)]
        for z0, z1, m, k in ((0, 0.07, sponge, 1), (0.07, 0.095, terra, 0.99), (0.095, 0.165, sponge, 1), (0.165, 0.2, frost, 1.02)):
            v = [(x * k, y * k, z) for z in (z0, z1) for x, y in tri]
            mesh(v, [(2, 1, 0), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)], m, 0.006)
        box((0.03, 0.31, 0.2), (0.17, 0, 0.1), frost, 0.01)
        ball(0.036, (0.08, -0.02, 0.23), red)

    def banana():
        y = mat("#f0c02c", 0.4, coat=0.2)
        for k, dy in enumerate((-0.05, 0.02, 0.08)):
            t = 1 - k * 0.08
            pts = [(-0.165 * t, dy, 0.25), (-0.16 * t, dy, 0.2), (-0.12 * t, dy, 0.09), (0, dy, 0.04), (0.12 * t, dy, 0.075), (0.18 * t, dy, 0.15), (0.186 * t, dy, 0.165)]
            tube(pts, [0.012, 0.02, 0.042, 0.047, 0.042, 0.018, 0.012], y)
            ball(0.014, (0.186 * t, dy, 0.166), brown)
        ball(0.026, (-0.155, 0.015, 0.255), brown, (1, 2.6, 1))

    def half(x, m, pulp, r):
        """Половинка цитруса срезом к зрителю."""
        rot = (math.pi / 2 - 0.25, 0, 0.15)
        c = Vector((x, -0.1, r * 0.95))
        can(r, 0.05, m, c, rot=rot, e=0.02)
        spin = Matrix.Rotation(rot[2], 3, "Z") @ Matrix.Rotation(rot[0], 3, "X")
        n = spin @ Vector((0, 0, 1))
        can(r * 0.93, 0.004, white, c + n * 0.049, rot=rot, e=0.001)
        for k in range(8):
            a = k * math.pi / 4 + 0.2
            along = spin @ Vector((math.cos(a), math.sin(a), 0))
            turn = Matrix((along, n.cross(along), n)).transposed().to_euler()
            ball(r * 0.36, c + n * 0.053 + along * r * 0.5, pulp, (1, 0.6, 0.12), turn)

    def melon():
        rind, flesh = mat("#3c7a35", 0.35, coat=0.3), mat("#d93a2b", 0.4, soft=0.2)
        arc = [(0.2 * math.cos(a), 0.2 - 0.2 * math.sin(a)) for a in (k * math.pi / 24 for k in range(25))]
        for m, k, d in ((rind, 1.0, 0.1), (cream, 0.93, 0.104), (flesh, 0.86, 0.108)):
            prism([(x * k, 0.2 - (0.2 - z) * k) for x, z in arc], d, m, 0.004, (0, 0, 0.004), (0, 0, 0.25))
        for x, z in ((-0.09, 0.15), (-0.03, 0.1), (0.04, 0.13), (0.1, 0.15), (0, 0.165)):
            ball(0.011, (x * math.cos(0.25) + 0.054 * math.sin(0.25), x * math.sin(0.25) - 0.054 * math.cos(0.25), z), ink, (0.7, 0.5, 1.2))

    def pot():
        lathe([(0.12, 0), (0.15, 0.01), (0.16, 0.04), (0.16, 0.19), (0.168, 0.2), (0.168, 0.21)], terra, angle=60)
        lathe([(0.17, 0.212), (0.168, 0.222), (0.12, 0.255), (0.05, 0.27), (0.01, 0.272)], terra, angle=60)
        can(0.02, 0.03, steel, (0, 0, 0.265), e=0.004)
        ball(0.03, (0, 0, 0.31), steel, (1, 1, 0.7))
        for s in (-1, 1):
            tube([(s * 0.155, -0.035, 0.15), (s * 0.2, -0.035, 0.155), (s * 0.2, 0.035, 0.155), (s * 0.155, 0.035, 0.15)], [0.013] * 4, steel)

    def dumplings():
        dough = mat("#f0dcb8", 0.5, soft=0.15)
        lathe([(0.09, 0), (0.1, 0.008), (0.19, 0.045), (0.2, 0.055), (0.19, 0.056), (0.1, 0.02)], blue, angle=60)
        for x, y, z, a in ((-0.09, -0.06, 0.075, 0.3), (0.03, -0.09, 0.075, -0.2), (0.11, 0, 0.075, 0.8), (-0.04, 0.05, 0.08, 0), (0.01, -0.02, 0.135, 0.5)):
            ball(0.055, (x, y, z), dough, (1.15, 0.8, 0.75), (0, 0, a))
            tube([(x + math.cos(a + t) * 0.06, y + math.sin(a + t) * 0.042, z + 0.012 + 0.018 * math.sin(t)) for t in (0, 0.8, 1.57, 2.3, 3.14)], [0.01] * 5, dough)

    def chocolate():
        for i in range(3):
            for j in range(4):
                box((0.075, 0.03, 0.062), (-0.08 + i * 0.08, 0, 0.17 + j * 0.067), brown, 0.012)
        box((0.24, 0.018, 0.4), (0, 0.008, 0.21), brown, 0.004)
        box((0.262, 0.05, 0.22), (0, 0, 0.11), terra, 0.008)
        box((0.266, 0.054, 0.05), (0, 0, 0.1), sun, 0.004)

    def icecream():
        cup(sun, sun, 0.13, 0.15)
        for x, y, z, m in ((-0.06, 0, 0.21, "#f6e3c4"), (0.065, 0.01, 0.21, "#e58a8a"), (0, -0.02, 0.29, "#7a4526")):
            ball(0.078, (x, y, z), mat(m, 0.55, soft=0.15))

    def mushrooms():
        cap, leg = mat("#c79a6b", 0.5), mat("#f3e7d2", 0.6)
        for x, y, r, h in ((-0.08, 0.02, 0.085, 0.1), (0.085, 0, 0.075, 0.08), (0, -0.09, 0.055, 0.05)):
            can(r * 0.42, h + 0.02, leg, (x, y, 0), top=r * 0.36)
            ball(r, (x, y, h), cap, (1, 1, 0.8), warp=lambda v: Vector((v.x, v.y, max(-0.12, v.z))))

    def butter():
        b = mat("#f6d674", 0.45, soft=0.2)
        box((0.4, 0.2, 0.022), (0, 0, 0.012), white, 0.01, 0.2)
        box((0.27, 0.13, 0.11), (0.03, 0.004, 0.078), b, 0.012, 0.2)
        box((0.028, 0.128, 0.108), (-0.14, -0.03, 0.076), b, 0.01, 0.05)

    def steak():
        shape = [(0.17 * math.cos(a) * (1 + 0.16 * math.cos(a - 0.6)), 0.15 + 0.13 * math.sin(a) * (1 + 0.12 * math.sin(2 * a))) for a in (k * math.pi / 24 for k in range(48))]
        tilt, loc = -0.28, (0, 0.03, 0.02)
        prism(shape, 0.055, fat, 0.02, loc, (tilt, 0, 0))
        prism([(x * 0.88, 0.15 + (z - 0.15) * 0.88) for x, z in shape], 0.067, meat, 0.012, loc, (tilt, 0, 0))
        spin = Matrix.Rotation(tilt, 3, "X")
        for x, z, u, w in ((0.1, 0.2, 0.035, 0.026), (-0.05, 0.12, 0.05, 0.006), (-0.08, 0.19, 0.034, 0.006), (0.03, 0.08, 0.04, 0.006)):
            ball(1, Vector(loc) + spin @ Vector((x, -0.034, z)), fat, (u, 0.005, w), (tilt, 0.4, 0))
        box((0.4, 0.22, 0.02), (0, 0.02, 0.01), white, 0.008)

    def container():
        """Нейтральный контейнер: любой продукт, которого нет в словаре."""
        box((0.34, 0.24, 0.17), (0, 0, 0.087), white, 0.028, 0.2)
        box((0.365, 0.262, 0.04), (0, 0, 0.183), mint, 0.016, 0.2)
        box((0.14, 0.012, 0.03), (0.026, -0.13, 0.165), mint, 0.006, 0.2)

    def tin():
        can(0.125, 0.17, steel, e=0.01)
        can(0.127, 0.115, terra, (0, 0, 0.028), e=0.002)
        can(0.12, 0.012, steel, (0, 0, 0.166), e=0.004)
        tube([(-0.02, -0.04, 0.184), (0.02, -0.075, 0.186), (0.05, -0.04, 0.186), (0.0, -0.01, 0.184)], [0.007] * 4, steel)

    def onion(x, y, m, r):
        ball(r, (x, y, r * 0.86), m, warp=lambda v: Vector((v.x, v.y, v.z * 0.88 + 0.55 * math.exp(-((math.hypot(v.x, v.y) / 0.2) ** 2)) * (v.z > 0))))

    franks_m = mat("#c8573a", 0.3, coat=0.4, soft=0.1)

    def franks():
        for y, z, t in ((-0.09, 0.045, 0.08), (0.0, 0.045, 0.0), (0.09, 0.045, -0.06), (-0.045, 0.122, 0.12), (0.045, 0.122, 0.02)):
            rod(franks_m, 0.042, y, z, t)

    def curd():
        lathe([(0.08, 0), (0.09, 0.006), (0.16, 0.09), (0.172, 0.13), (0.165, 0.132), (0.15, 0.1)], blue, angle=60)
        for k in range(46):
            a, d = k * 2.39996, math.sqrt(k / 46)
            ball(0.03 + 0.007 * math.sin(k * 5), (math.cos(a) * d * 0.125, math.sin(a) * d * 0.125, 0.12 + 0.085 * (1 - d * d)), white)

    def soda():
        lathe([(0.075, 0), (0.09, 0.02), (0.098, 0.04), (0.098, 0.27), (0.085, 0.3), (0.082, 0.31)], red, angle=60)
        can(0.084, 0.012, steel, (0, 0, 0.306), e=0.004)
        can(0.1, 0.05, white, (0, 0, 0.13), e=0.002)
        ball(0.02, (0, -0.02, 0.32), steel, (1, 1.4, 0.15))

    potato_m, onion_m = mat("#c69a5b", 0.65), mat("#c9822f", 0.3, coat=0.4)

    def potato(x, y, s, a):
        ball(0.085 * s, (x, y, 0.066 * s), potato_m, (1.25, 0.95, 0.8), (0, 0, a), lambda v: v * (1 + 0.05 * math.sin(4 * v.x + 3 * v.y) + 0.04 * math.sin(5 * v.z + 2)))

    def lemon():
        ball(0.095, (-0.06, 0.05, 0.092), sun, (1.25, 1, 0.97), (0, 0.2, 0.3), lambda v: Vector((v.x * (1 + 0.16 * abs(v.x) ** 8), v.y, v.z)))
        half(0.1, sun, mat("#f7dc5a", 0.35, coat=0.3, soft=0.2), 0.08)

    def oranges():
        ball(0.12, (-0.07, 0.05, 0.116), orange, (1, 1, 0.97))
        can(0.012, 0.008, stem, (-0.07, 0.05, 0.23), e=0.002)
        half(0.1, orange, mat("#f6a637", 0.35, coat=0.3, soft=0.2), 0.095)

    build = {
        "milk": lambda: carton(white, blue, terra),
        "kefir": lambda: bottle(white, green, label=mint),
        "yogurt": lambda: cup(white, terra, 0.125, 0.19, orange),
        "sourcream": lambda: cup(white, blue, 0.15, 0.15, blue),
        "curd": curd,
        "cheese": cheese,
        "butter": butter,
        "eggs": eggs,
        "sausage": sausage,
        "franks": franks,
        "meat": steak,
        "chicken": lambda: (drumstick(-0.09, 0.05, 0.45), drumstick(-0.03, -0.07, 0.75)),
        "fish": fish,
        "bread": bread,
        "cake": cake,
        "juice": lambda: carton(orange, sun, green, turn=-0.45),
        "water": lambda: bottle(mat("#a9d3e6", 0.12, coat=0.6), blue, 0.1, 0.52, white, 0.04),
        "soda": soda,
        "oil": lambda: bottle(mat("#d99a16", 0.12, coat=0.6), green, 0.095, 0.52, white, 0.032),
        "cucumber": lambda: (rod(green, 0.05, -0.06, 0.052, 0.12), rod(green, 0.05, 0.05, 0.052, -0.05), rod(green, 0.05, -0.005, 0.135, 0.2)),
        "tomato": lambda: (tomato(-0.1, 0.03), tomato(0.11, 0.0, 0.11), tomato(0, -0.13, 0.09)),
        "broccoli": broccoli,
        "carrot": lambda: (carrot(-0.05, 0, -0.12), carrot(0.01, -0.04, 0.02), carrot(0.06, 0, 0.16)),
        "potato": lambda: (potato(-0.085, 0.04, 1.05, 0.3), potato(0.1, 0.03, 0.95, -0.5), potato(0, -0.1, 0.9, 0.1)),
        "cabbage": cabbage,
        "pepper": lambda: (pepper(-0.075, 0.03, red), pepper(0.1, -0.03, sun, 0.095)),
        "onion": lambda: (onion(-0.08, 0.02, onion_m, 0.105), onion(0.1, -0.03, white, 0.08)),
        "greens": greens,
        "apple": lambda: (apple(-0.08, 0.02, red), apple(0.1, -0.05, lime, 0.1)),
        "banana": banana,
        "orange": oranges,
        "lemon": lemon,
        "berries": berries,
        "grapes": grapes,
        "melon": melon,
        "mushrooms": mushrooms,
        "jam": lambda: jar(mat("#a01f2c", 0.15, coat=0.6), sun),
        "honey": lambda: jar(mat("#d98a12", 0.12, coat=0.6), brown),
        "mayo": lambda: squeeze(white, blue, sun),
        "ketchup": lambda: squeeze(red, white, white),
        "pot": pot,
        "dumplings": dumplings,
        "chocolate": chocolate,
        "icecream": icecream,
        "tin": tin,
        "box": container,
    }

    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (*rgb("#ffe9cf"), 1)

    cam_data = bpy.data.cameras.new("c")
    cam = bpy.data.objects.new("c", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.rotation_euler = (math.pi / 2, 0, 0)

    def frame(x0, x1, z0, z1, eye, px):
        """Кадр x0..x1, z0..z1 в плоскости y = 0; камера на высоте eye смотрит горизонтально."""
        w, h = x1 - x0, z1 - z0
        big = max(w, h)
        cam.location = ((x0 + x1) / 2, -CAM, eye)
        cam_data.sensor_width = 36
        cam_data.lens = 36 * CAM / big
        cam_data.shift_y = ((z0 + z1) / 2 - eye) / big
        scene.render.resolution_x, scene.render.resolution_y = round(w * px), round(h * px)

    r = scene.render
    r.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    scene.cycles.device = "GPU"
    scene.cycles.use_denoising = True
    r.film_transparent = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"

    def shoot(name, samples):
        scene.cycles.samples = samples
        r.filepath = str(Path(out) / name)
        bpy.ops.render.render(write_still=True)

    if args[0] == "products":
        bg.inputs[1].default_value = 0.75
        bpy.ops.mesh.primitive_plane_add(size=40)
        bpy.context.object.is_shadow_catcher = True
        scene.view_settings.exposure = 0.5
        # свет как в холодильнике: тёплая лампа сверху, мягкое заполнение спереди
        light((-0.5, -0.5, 2.4), 56, 0.7, "#ffe6bd", (0, 0, 0.1))
        light((1.8, -3.4, 1.4), 62, 1.6, "#fff4e4", (0, 0, 0.2))
        frame(-0.36, 0.36, -0.1, 0.66, 1.9, PX)
        for name in args[1:] or build:
            for o in made:
                bpy.data.objects.remove(o)
            made.clear()
            build[name]()
            shoot(f"{name}.png", 64)
        return

    body, inner, rail = mat("#c23d22", 0.26, coat=0.6), mat("#fffaf0", 0.55), mat("#efe0c2", 0.4)
    chrome, dark = mat("#e8e2d6", 0.18, metal=1), mat("#3a2a24", 0.5)
    t = 0.12
    top = FLOOR + SHELVES * PITCH - RAIL  # потолок верхней полки
    height = top + 0.1 + 0.46
    side, mid, outer = W / 2 + t / 2, DEPTH / 2, W + 2 * t
    for x in (-side, side):
        box((t, DEPTH + t, top), (x, mid, top / 2 + 0.05), body, 0.03)
    box((outer, t, height - 0.1), (0, DEPTH + t / 2, height / 2), body, 0.045)
    box((outer + 0.01, DEPTH + t + 0.01, FLOOR - RAIL), (0, mid, (FLOOR - RAIL) / 2), body, 0.03)
    box((outer + 0.01, DEPTH + t + 0.01, 0.1), (0, mid, top + 0.05), body, 0.03)
    # морозилка: короткая дверца с длинной ручкой
    box((outer, DEPTH + t, 0.44), (0, mid, top + 0.32), body, 0.06)
    box((outer, 0.09, 0.42), (0, -0.05, top + 0.32), body, 0.04)
    z = top + 0.2
    tube([(-0.5, -0.09, z), (-0.5, -0.17, z), (-0.4, -0.17, z), (0.4, -0.17, z), (0.5, -0.17, z), (0.5, -0.09, z)], [0.022] * 6, chrome)
    # светлая камера и полки
    box((W, 0.02, top), (0, DEPTH - 0.01, top / 2 + 0.05), inner, 0)
    for x in (-1, 1):
        box((0.02, DEPTH, top - 0.1), (x * (W / 2 - 0.005), mid, top / 2 + 0.08), inner, 0)
    box((W, DEPTH, 0.02), (0, mid, top - 0.005), inner, 0)
    for k in range(SHELVES):
        z = FLOOR + k * PITCH
        box((W, DEPTH - 0.04, 0.035), (0, mid + 0.02, z - 0.0175), inner, 0.005)
        box((W, 0.04, RAIL), (0, 0.02, z - RAIL / 2), rail, 0.012)  # планка для ценников
        light((0, 0.3, z + PITCH - RAIL - 0.05), 42, 1.6, "#ffe9c8", (0, 0.45, z))
    # распахнутая дверца справа
    hinge = bpy.data.objects.new("e", None)
    scene.collection.objects.link(hinge)
    hinge.location = (W / 2 + t, -0.02, 0)
    start = len(made)
    box((outer, 0.11, top), (-outer / 2, 0, top / 2 + 0.02), body, 0.045)
    box((outer - 0.16, 0.03, top - 0.18), (-outer / 2, 0.06, top / 2 + 0.02), inner, 0.01)
    for z in (0.5, 1.5, 2.5):
        box((outer - 0.5, 0.14, 0.2), (-outer / 2 - 0.08, 0.13, z), rail, 0.03)
    for o in made[start:]:
        o.parent = hinge
    hinge.rotation_euler = (0, 0, math.radians(103))
    for x in (-1, 1):
        for y in (0.1, DEPTH - 0.1):
            can(0.07, 0.14, dark, (x * (side - 0.08), y, -0.13))
    bg.inputs[1].default_value = 0.5
    scene.view_settings.exposure = 0.25
    light((-3.5, -8, 6), 520, 4, "#ffe2c4", (0, 0, 1.8))
    light((6, -4, 5), 160, 2.5, "#a9dcc8", (0, 0, 1.8))
    frame(*VIEW, 3.25, 400)
    shoot("fridge.png", 160)


def pack(src, dst):
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(src.glob("*.png")):
        im = Image.open(path).convert("RGBA")
        if path.stem != "fridge":
            # слабую тень по краям отбрасываем; низ у всех один, чтобы модельки стояли на одной линии
            solid = im.getchannel("A").point(lambda a: 255 if a > 40 else 0)
            x0, y0, x1, _ = solid.getbbox()
            assert x0 > 0 and y0 > 0 and x1 < im.width, f"{path.name}: моделька обрезана краем кадра"
            # AgX не даёт чистого белого: чуть поднимаем светлое, чтобы молоко не было серым
            r, g, b, alpha = im.split()
            im = Image.merge("RGBA", [c.point(lambda v: min(255, round(v * 1.1))) for c in (r, g, b)] + [alpha])
            half = max(im.width / 2 - x0, x1 - im.width / 2) + 30
            im = im.crop((round(im.width / 2 - half), y0 - 4, round(im.width / 2 + half), im.height - 12))
            # тень к краям картинки сходит на нет, иначе на ровном фоне виден обрез; сам продукт не трогаем
            fade = Image.new("L", im.size, 0)
            ImageDraw.Draw(fade).rectangle((13, 0, im.width - 14, im.height - 9), fill=255)
            fade = fade.filter(ImageFilter.GaussianBlur(5))
            alpha = im.getchannel("A")
            shadow = ImageChops.multiply(alpha.point(lambda a: max(0, a - 14)), fade)
            im.putalpha(Image.composite(alpha, shadow, alpha.point(lambda a: 255 if a > 215 else 0)))
        im.save(dst / f"{path.stem}.webp", quality=86, method=6)
    files = list(dst.glob("*.webp"))
    print(f"{len(files)} файлов, всего {sum(f.stat().st_size for f in files) / 1024:.0f} КБ")


if __name__ == "__main__":
    if "--" in sys.argv:
        a = sys.argv[sys.argv.index("--") + 1 :]
        render(a[0], a[1:])
    else:
        pack(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent.parent / "static/img/products")
