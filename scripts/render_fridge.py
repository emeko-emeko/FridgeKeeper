"""3D-холодильник для первого экрана лендинга: 60 кадров по кругу, WEBP.

Рендер (Blender 5.x), диапазон кадров можно делить между процессами:
    blender -b -P scripts/render_fridge.py -- <папка> <первый> <последний> [шаг] [процент размера] [сэмплы]
Передний план (помидоры):
    blender -b -P scripts/render_fridge.py -- <папка> front
Сборка WEBP в static/img/fridge3d:
    uv run --with pillow --with numpy scripts/render_fridge.py <папка>
"""

import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FRAMES = 60
REST_YAW = -6  # поворот в кадре 0: открытая сторона смотрит на слоган слева
SIZE = (1200, 880)
TILE, COLS = (240, 176), 10  # свет и тень на полу: один лист маленьких кадров


def render(out, args):
    import bpy
    from mathutils import Vector

    front = args[0] == "front"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    def rgb(h):
        c = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)

    def mat(color, rough=0.35, emit=0, metal=0, coat=0):
        m = bpy.data.materials.new("m")
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (*rgb(color), 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Emission Color"].default_value = (*rgb(color), 1)
        b.inputs["Emission Strength"].default_value = emit
        return m

    def empty(parent=None, loc=(0, 0, 0)):
        o = bpy.data.objects.new("e", None)
        scene.collection.objects.link(o)
        o.parent, o.location = parent, loc
        return o

    root = empty()
    parts = []

    def finish(m, parent, bevel=0, seg=5):
        o = bpy.context.object
        o.data.materials.append(m)
        if bevel:
            b = o.modifiers.new("b", "BEVEL")
            b.width, b.segments, b.limit_method = bevel, seg, "ANGLE"
        for p in o.data.polygons:
            p.use_smooth = True
        o.parent = parent
        parts.append(o)
        return o

    def box(size, loc, m, bevel=0.02, parent=root):
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
        bpy.context.object.scale = size
        bpy.ops.object.transform_apply(location=False, scale=True)
        return finish(m, parent, bevel)

    def cyl(r, h, loc, m, bevel=0.01, parent=root, top=None):
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r if top is None else top, depth=h, location=loc, vertices=64)
        return finish(m, parent, bevel, 3)

    def ball(r, loc, m, scale=(1, 1, 1), parent=root):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=48, ring_count=24)
        bpy.context.object.scale = scale
        return finish(m, parent)

    white, red = mat("#fffdf5", 0.25), mat("#dc3a20", 0.22, coat=0.5)
    green, stem = mat("#7fae3c", 0.35, coat=0.3), mat("#3f6b2f", 0.6)
    yellow, blue, orange = mat("#f2bf3c", 0.45), mat("#2f6f9f"), mat("#e9913f", 0.4)

    def tomato(x, y, z, r=0.14, parent=root):
        ball(r, (x, y, z), red, (1, 1, 0.84), parent)
        for k in range(5):
            a = k * 2 * math.pi / 5
            leaf = ball(r * 0.34, (x + math.cos(a) * r * 0.3, y + math.sin(a) * r * 0.3, z + r * 0.8), stem, (1, 0.34, 0.16), parent)
            leaf.rotation_euler = (0, 0.25, a)
        cyl(r * 0.07, r * 0.4, (x, y, z + r * 0.95), stem, 0.004, parent)

    def light(kind, loc, energy, size, color, to=None, parent=None):
        d = bpy.data.lights.new("l", kind)
        d.energy, d.color = energy, rgb(color)
        if kind == "AREA":
            d.size = size
        else:
            d.shadow_soft_size = size
        o = bpy.data.objects.new("l", d)
        scene.collection.objects.link(o)
        o.location, o.parent = loc, parent
        if to:
            o.rotation_euler = (Vector(to) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        return o

    lamps = []
    if front:
        tomato(-0.62, 0, 0.42, 0.5)
        tomato(0.5, -0.25, 0.38, 0.45)
        # тот же свет, что на странице: тёплый из холодильника справа сзади и слабое заполнение
        light("AREA", (3.2, 1.6, 2.2), 420, 1.2, "#ffd48a", (0, 0, 0.4))
        light("AREA", (-2, -6, 4), 90, 4, "#ffe6cc", (0, 0, 0.4))
    else:
        body = mat("#c8472c", 0.26, coat=0.6)
        inner, chrome = mat("#fff6e6", 0.5), mat("#e8e2d6", 0.2, metal=1)
        dark = mat("#3a2a24", 0.5)
        W, D, H, t = 1.5, 1.2, 2.9, 0.09
        for size, loc in (
            ((t, D, H), (-W / 2 + t / 2, 0, H / 2)),
            ((t, D, H), (W / 2 - t / 2, 0, H / 2)),
            ((W, t, H), (0, D / 2 - t / 2, H / 2)),
            ((W, D, t), (0, 0, t / 2)),
            ((W, D, t), (0, 0, H - t / 2)),
            ((W, D, t), (0, 0, 2.05)),
        ):
            box(size, loc, body, 0.035)
        box((W - 2 * t, 0.02, 1.9), (0, D / 2 - t - 0.01, 1.05), inner, 0)
        for x in (-1, 1):
            box((0.02, D - t, 1.9), (x * (W / 2 - t - 0.01), 0, 1.05), inner, 0)
        for z in (0.12, 0.72, 1.35):
            box((W - 2 * t, D - 0.2, 0.03), (0, 0.04, z), inner, 0.01)
        box((W - 0.5, D - 0.5, 0.02), (0, 0.05, 1.995), mat("#ffe2a8", 0.5, emit=5), 0)
        # задняя стенка: решётка, чтобы при повороте спина не была пустой
        for k in range(9):
            box((W - 0.4, 0.03, 0.03), (0, D / 2 + 0.03, 0.55 + k * 0.17), dark, 0.01)
        for x in (-0.45, 0.45):
            box((0.03, 0.03, 1.5), (x, D / 2 + 0.05, 1.23), dark, 0.01)
        # морозилка закрыта, нижняя дверца распахнута вправо, от слогана
        box((W, 0.1, H - 2.09), (0, -D / 2 - 0.05, 2.09 + (H - 2.09) / 2), body, 0.045)
        box((0.05, 0.06, 0.34), (-W / 2 + 0.16, -D / 2 - 0.15, 2.36), chrome)
        hinge = empty(root, (W / 2, -D / 2 - 0.05, 0))
        hinge.rotation_euler = (0, 0, math.radians(112))
        box((W, 0.1, 1.98), (-W / 2, 0, 1.03), body, 0.045, hinge)
        box((W - 0.16, 0.03, 1.8), (-W / 2, 0.06, 1.03), inner, 0.01, hinge)
        box((0.05, 0.06, 0.6), (-W + 0.16, -0.1, 1.3), chrome, 0.02, hinge)
        for z in (0.45, 1.15):
            box((W - 0.24, 0.17, 0.12), (-W / 2, 0.15, z), inner, 0.02, hinge)
        for x, h, m in ((0.3, 0.32, green), (0.5, 0.3, red), (0.7, 0.26, white)):
            cyl(0.06, h, (-W * x, 0.15, 0.51 + h / 2), m, parent=hinge)
        for x, h, m in ((0.35, 0.22, orange), (0.62, 0.26, blue)):
            cyl(0.06, h, (-W * x, 0.15, 1.21 + h / 2), m, parent=hinge)
        for x in (-1, 1):
            for y in (-1, 1):
                cyl(0.06, 0.12, (x * (W / 2 - 0.15), y * (D / 2 - 0.15), -0.05), chrome)
        # продукты без марок
        cyl(0.13, 0.36, (0.42, -0.1, 0.92), white)
        cyl(0.13, 0.14, (0.42, -0.1, 1.17), white, top=0.06)
        cyl(0.065, 0.05, (0.42, -0.1, 1.26), blue)
        for x, m in ((0.1, blue), (-0.18, orange)):
            cyl(0.1, 0.2, (x, -0.2, 0.84), white, top=0.125)
            cyl(0.13, 0.02, (x, -0.2, 0.95), m)
        bpy.ops.mesh.primitive_cylinder_add(vertices=3, radius=0.24, depth=0.2, location=(-0.46, -0.05, 0.84))
        finish(yellow, root, 0.015)
        for x, y in ((-0.42, -0.2), (-0.13, -0.25), (-0.27, 0.05)):
            tomato(x, y, 0.26)
        for x, y in ((0.18, -0.22), (0.45, -0.16), (0.32, 0.08)):
            ball(0.13, (x, y, 0.26), green, (1, 1, 0.94))
            cyl(0.01, 0.07, (x, y, 0.4), stem, 0.002)
        egg = mat("#e6b98a", 0.5)
        for k in range(4):
            ball(0.075, (0.48 - k * 0.17, -0.2, 1.46), egg, (1, 1, 1.28))
        cyl(0.14, 0.28, (-0.4, -0.1, 1.51), orange)
        cyl(0.145, 0.05, (-0.4, -0.1, 1.67), white)
        # один источник: лампа холодильника, поворачивается вместе с ним
        lamps = [
            light("POINT", (0, -0.3, 1.88), 56, 0.16, "#ffd48a", parent=root),
            light("POINT", (0, -0.42, 1.2), 18, 0.12, "#ffd48a", parent=root),
            light("POINT", (0, -0.42, 0.6), 18, 0.12, "#ffd48a", parent=root),
        ]
        # слабое заполнение, чтобы корпус читался в темноте
        light("AREA", (-3, -9, 5), 620, 5, "#ffdcc0", (0, 0, 1.4))
        light("AREA", (7, -1, 4), 420, 2.5, "#9fd8c4", (0, 0, 1.6))

    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (*rgb("#5f8577"), 1)
    bg.inputs[1].default_value = 0.4

    cam_data = bpy.data.cameras.new("c")
    cam = bpy.data.objects.new("c", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    r = scene.render
    if front:
        cam.location, cam_data.lens, target = (0, -9, 2.4), 100, (0, 0, 0.42)
        r.resolution_x, r.resolution_y = 640, 360
    else:
        cam.location, cam_data.lens, target = (0, -16, 3.6), 104, (0, 0, 1.2)
        r.resolution_x, r.resolution_y = SIZE
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()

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

    def shoot(name, samples, percent, look):
        scene.cycles.samples = samples
        r.resolution_percentage = percent
        scene.view_settings.view_transform = "AgX" if look else "Standard"
        scene.view_settings.look = "AgX - Punchy" if look else "None"
        scene.view_settings.exposure = 0.35 if look else 0
        r.filepath = str(Path(out) / name)
        bpy.ops.render.render(write_still=True)

    if front:
        shoot("front.png", 96, 100, True)
        return

    first, last = int(args[0]), int(args[1])
    step = int(args[2]) if len(args) > 2 else 1
    percent = int(args[3]) if len(args) > 3 else 100
    samples = int(args[4]) if len(args) > 4 else 64

    # Пол снимаем отдельно: по нему считаем тень и пятно света от лампы
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, -0.11))
    floor = bpy.context.object
    floor.data.materials.append(mat("#808080", 1))

    if first == 0:
        for o in parts + lamps:
            o.hide_render = True
        shoot("floor_base.png", 32, percent // 2, False)
        for o in parts + lamps:
            o.hide_render = False
    for i in range(first, last + 1, step):
        root.rotation_euler = (0, 0, math.radians(REST_YAW + i * 360 / FRAMES))
        floor.hide_render = True
        shoot(f"obj_{i:02}.png", samples, percent, True)
        floor.hide_render = False
        for o in parts:
            o.visible_camera = False
        shoot(f"floor_{i:02}.png", 32, percent // 2, False)
        for o in parts:
            o.visible_camera = True


def pack(src, dst):
    import numpy as np
    from PIL import Image, ImageFilter

    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)

    def linear(path, size):
        a = np.asarray(Image.open(path).convert("RGB").resize(size, Image.BICUBIC), np.float32) / 255
        return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4).mean(2)

    def smooth(v):
        v = np.clip(v, 0, 1)
        return v * v * (3 - 2 * v)

    def ground(path, size):
        """Тень и пятно света на полу: RGBA от 0 до 1, к краям кадра гаснет."""
        w, h = size
        ratio = linear(path, size) / np.maximum(linear(src / "floor_base.png", size), 1e-4)
        shade = np.clip(1 - ratio, 0, 1) * 0.75
        glow = np.clip((ratio - 1) / 7, 0, 1) ** 0.7 * 0.7
        x = np.minimum(np.arange(w), np.arange(w)[::-1]) / (w * 0.22)
        y = np.arange(h)[::-1] / (h * 0.14)
        far = (np.arange(h) / h - 0.76) / 0.1  # пол на странице начинается под холодильником, выше только стена
        a = np.maximum(shade, glow) * smooth(y)[:, None] * smooth(x)[None] * smooth(far)[:, None]
        tint = np.where((glow > shade)[..., None], np.array([255, 205, 120]) / 255, 0.02)
        return np.dstack([tint, a])

    def image(a):
        return Image.fromarray((a.clip(0, 1) * 255 + 0.5).astype(np.uint8))

    sheet = Image.new("RGBA", (TILE[0] * COLS, TILE[1] * -(-FRAMES // COLS)))

    def frame(path):
        i = int(path.stem[4:])
        im = Image.open(path).convert("RGBA")
        # одиночные яркие точки рендера заменяем медианой соседей
        calm = im.filter(ImageFilter.MedianFilter(5))
        a, b = np.asarray(im).astype(int), np.asarray(calm)
        spark = (a[..., :3].min(2) - b[..., :3].max(2)) > 60
        im = Image.fromarray(np.where(spark[..., None], b, a).astype(np.uint8))
        obj = np.asarray(im, np.float32) / 255
        alpha = obj[..., 3]
        edge = max(alpha[0].max(), alpha[-1].max(), alpha[:, 0].max(), alpha[:, -1].max())
        assert edge == 0, f"{path.name}: холодильник обрезан краем кадра"
        im.save(dst / f"{i:02}.webp", quality=80, method=4)
        floor = src / f"floor_{i:02}.png"
        sheet.paste(image(ground(floor, TILE)), (i % COLS * TILE[0], i // COLS * TILE[1]))
        if i == 0:  # первый кадр виден сразу, до загрузки остальных: холодильник вместе с полом
            g = ground(floor, im.size)
            a = alpha + (1 - alpha) * g[..., 3]
            color = obj[..., :3] * alpha[..., None] + g[..., :3] * (g[..., 3] * (1 - alpha))[..., None]
            image(np.dstack([color / np.maximum(a, 1e-4)[..., None], a])).save(dst / "poster.webp", quality=80, method=4)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(frame, sorted(src.glob("obj_*.png"))))
    sheet.save(dst / "floor.webp", quality=70, method=4)
    if (src / "front.png").exists():
        im = Image.open(src / "front.png")
        im.crop(im.getbbox()).save(dst / "front.webp", quality=74, method=4)
    total = sum(f.stat().st_size for f in dst.glob("*.webp"))
    print(f"{len(list(dst.glob('[0-9]*.webp')))} кадров, всего {total / 1024:.0f} КБ")
    assert total <= 2 * 1024 * 1024, "кадры вместе больше 2 МБ"


if __name__ == "__main__":
    if "--" in sys.argv:
        a = sys.argv[sys.argv.index("--") + 1 :]
        render(a[0], a[1:])
    else:
        pack(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent.parent / "static/img/fridge3d")
