"""
空の教室 (Empty classroom) — Blender Python script
Blender 4.x / 5.x で動作。Scripting タブで開いて「Run Script」を押すだけ。

寸法 (メートル, 実寸):
  室内 9.0m (X, 長辺) x 8.0m (Y) x 天井高 3.0m
  南側の長い壁 (-Y) に窓4つ、北側 (+Y) に前後2つの出入口
  原点 = 床の中心、Z が上

シーンは2つ (画面上部のシーン切替で選ぶ):
  "Normal"   … 昼の通常モード
  "Twilight" … 黄昏モード (窓の外に夕焼けの背景画、低い西日が差し込む)
教室の形 (Room コレクション) は両シーンで共有。窓の外の景色は1枚の静止画。
"""
import bpy
import math
import numpy as np

# ---------------- パラメータ ----------------
ROOM_W = 9.0      # X 方向 (長辺)
ROOM_D = 8.0      # Y 方向
ROOM_H = 3.0      # 天井高
WALL_T = 0.15     # 壁厚
SLAB_T = 0.20     # 床・天井スラブ厚

WIN_COUNT = 4
WIN_W = 1.70      # 窓1か所の幅
WIN_H = 1.70      # 窓の高さ
WIN_SILL = 0.90   # 床から窓下端
FRAME_T = 0.05    # サッシ見付け
FRAME_D = 0.08    # サッシ奥行き
GLASS_T = 0.006

DOOR_W = 1.00
DOOR_H = 2.10
DOOR_X = [-3.2, 3.2]   # 出入口の中心 X (前と後ろ)
DOOR_FRAME_T = 0.05

# ---------------- ユーティリティ ----------------
def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for sc in list(bpy.data.scenes):
        if sc != bpy.context.scene:
            bpy.data.scenes.remove(sc)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.lights, bpy.data.cameras, bpy.data.worlds):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)

def get_collection(name, parent=None):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(coll)
    return coll

def make_material(name, color, roughness=0.6, metallic=0.0, alpha=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 1.0
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = 'BLENDED'
        elif hasattr(mat, "blend_method"):
            mat.blend_method = 'BLEND'
    return mat

def box(name, x0, x1, y0, y1, z0, z1, mat, coll):
    """軸平行の直方体を min/max 座標で作る (原点は箱の中心)"""
    sx, sy, sz = x1 - x0, y1 - y0, z1 - z0
    if sx <= 1e-6 or sy <= 1e-6 or sz <= 1e-6:
        return None
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    verts = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
             (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    obj.data.materials.append(mat)
    coll.objects.link(obj)
    return obj

def wall_with_openings(name, axis, fixed0, fixed1, length0, length1, openings, mat, coll):
    """
    開口つきの壁を直方体の組み合わせで作る (ブーリアン不要で綺麗なメッシュ)。
    axis='X' なら壁は X 方向に伸び、Y は fixed0..fixed1 (厚み)。
    openings = [(a0, a1, z0, z1), ...] 壁方向の範囲と高さ範囲。
    """
    def add(sub, a0, a1, z0, z1):
        if axis == 'X':
            return box(f"{name}_{sub}", a0, a1, fixed0, fixed1, z0, z1, mat, coll)
        return box(f"{name}_{sub}", fixed0, fixed1, a0, a1, z0, z1, mat, coll)

    ops = sorted(openings)
    cursor = length0
    i = 0
    for (a0, a1, z0, z1) in ops:
        add(f"pier{i}", cursor, a0, 0, ROOM_H)          # 開口の間の柱部分
        add(f"below{i}", a0, a1, 0, z0)                  # 腰壁
        add(f"above{i}", a0, a1, z1, ROOM_H)             # 垂れ壁
        cursor = a1
        i += 1
    add(f"pier{i}", cursor, length1, 0, ROOM_H)

# ---------------- 生成 ----------------
clear_scene()
scene_normal = bpy.context.scene
scene_normal.name = "Normal"
scene_normal.unit_settings.system = 'METRIC'

ROOM = get_collection("Room")                 # 両シーンで共有する教室本体
coll_room = get_collection("Classroom", ROOM)

m_floor   = make_material("Floor_Wood",    (0.55, 0.36, 0.20), roughness=0.45)
m_wall    = make_material("Wall_Plaster",  (0.92, 0.90, 0.85), roughness=0.85)
m_ceiling = make_material("Ceiling_Board", (0.96, 0.96, 0.94), roughness=0.9)
m_frame   = make_material("Window_Frame",  (0.75, 0.77, 0.80), roughness=0.3, metallic=0.8)
m_glass   = make_material("Window_Glass",  (0.80, 0.90, 0.95), roughness=0.05, alpha=0.25)
m_skirt   = make_material("Baseboard",     (0.30, 0.22, 0.16), roughness=0.5)

hx, hy = ROOM_W / 2, ROOM_D / 2
t = WALL_T

# 床・天井
box("Floor",   -hx - t, hx + t, -hy - t, hy + t, -SLAB_T, 0, m_floor, coll_room)
box("Ceiling", -hx - t, hx + t, -hy - t, hy + t, ROOM_H, ROOM_H + SLAB_T, m_ceiling, coll_room)

# 窓の位置 (南壁 -Y に等間隔)
gap = (ROOM_W - WIN_COUNT * WIN_W) / (WIN_COUNT + 1)
win_ranges = []
for k in range(WIN_COUNT):
    a0 = -hx + gap + k * (WIN_W + gap)
    win_ranges.append((a0, a0 + WIN_W, WIN_SILL, WIN_SILL + WIN_H))

door_ranges = [(dx - DOOR_W / 2, dx + DOOR_W / 2, 0.0, DOOR_H) for dx in DOOR_X]

# 壁 (角は東西の壁が南北の壁の厚みまで伸びて閉じる)
wall_with_openings("Wall_South", 'X', -hy - t, -hy, -hx, hx, win_ranges, m_wall, coll_room)
wall_with_openings("Wall_North", 'X',  hy, hy + t, -hx, hx, door_ranges, m_wall, coll_room)
box("Wall_West", -hx - t, -hx, -hy - t, hy + t, 0, ROOM_H, m_wall, coll_room)
box("Wall_East",  hx, hx + t, -hy - t, hy + t, 0, ROOM_H, m_wall, coll_room)

# 幅木
sk_h, sk_t = 0.08, 0.012
box("Baseboard_West", -hx, -hx + sk_t, -hy, hy, 0, sk_h, m_skirt, coll_room)
box("Baseboard_East",  hx - sk_t, hx, -hy, hy, 0, sk_h, m_skirt, coll_room)
box("Baseboard_South", -hx, hx, -hy, -hy + sk_t, 0, sk_h, m_skirt, coll_room)
north_cuts = [-hx] + [v for (a0, a1, _, _) in door_ranges for v in (a0, a1)] + [hx]
for i in range(0, len(north_cuts), 2):
    box(f"Baseboard_North{i//2}", north_cuts[i], north_cuts[i + 1], hy - sk_t, hy, 0, sk_h, m_skirt, coll_room)

# 窓: 外枠 + 中央の召し合わせ (引き違い窓) + ガラス2枚
coll_win = get_collection("Windows", ROOM)
yc = -hy - t / 2              # 壁厚の中心
f0, f1 = yc - FRAME_D / 2, yc + FRAME_D / 2
for k, (a0, a1, z0, z1) in enumerate(win_ranges):
    n = f"Window{k+1}"
    box(f"{n}_Frame_Bottom", a0, a1, f0, f1, z0, z0 + FRAME_T, m_frame, coll_win)
    box(f"{n}_Frame_Top",    a0, a1, f0, f1, z1 - FRAME_T, z1, m_frame, coll_win)
    box(f"{n}_Frame_Left",   a0, a0 + FRAME_T, f0, f1, z0, z1, m_frame, coll_win)
    box(f"{n}_Frame_Right",  a1 - FRAME_T, a1, f0, f1, z0, z1, m_frame, coll_win)
    mid = (a0 + a1) / 2
    box(f"{n}_Mullion", mid - FRAME_T / 2, mid + FRAME_T / 2, f0, f1, z0, z1, m_frame, coll_win)
    # 引き違いなので2枚のガラスを前後にずらす
    gz0, gz1 = z0 + FRAME_T, z1 - FRAME_T
    box(f"{n}_Glass_L", a0 + FRAME_T, mid - FRAME_T / 2, yc - 0.015 - GLASS_T / 2, yc - 0.015 + GLASS_T / 2, gz0, gz1, m_glass, coll_win)
    box(f"{n}_Glass_R", mid + FRAME_T / 2, a1 - FRAME_T, yc + 0.015 - GLASS_T / 2, yc + 0.015 + GLASS_T / 2, gz0, gz1, m_glass, coll_win)

# 出入口の枠 (扉はなし、開口のみ)
coll_door = get_collection("Doorways", ROOM)
for k, (a0, a1, z0, z1) in enumerate(door_ranges):
    n = f"Doorway{k+1}"
    y0, y1 = hy - 0.01, hy + t + 0.01
    box(f"{n}_Frame_Left",  a0 - DOOR_FRAME_T, a0, y0, y1, 0, z1 + DOOR_FRAME_T, m_frame, coll_door)
    box(f"{n}_Frame_Right", a1, a1 + DOOR_FRAME_T, y0, y1, 0, z1 + DOOR_FRAME_T, m_frame, coll_door)
    box(f"{n}_Frame_Top",   a0, a1, y0, y1, z1, z1 + DOOR_FRAME_T, m_frame, coll_door)

# ---------------- 外の地面 (両シーン共有) ----------------
coll_out = get_collection("Outside", ROOM)
m_ground = make_material("Ground_Grass", (0.33, 0.42, 0.24), roughness=1.0)
box("Ground", -40, 40, -40, 40, -SLAB_T - 0.02, -SLAB_T - 0.01, m_ground, coll_out)

# ---------------- 窓の外の背景画 (numpy で描く1枚絵) ----------------
BD_W, BD_H = 2048, 640       # 画像サイズ
BD_R = 22.0                  # 背景の円筒の半径 (m)
BD_ARC = math.radians(140)   # 南側 140° を覆う
BD_BOTTOM = -1.5             # 円筒の下端 Z
HORIZON = 0.18               # 画像の下から何割が地平線か
SUN_U = 0.35                 # 黄昏の太陽の横位置 (0=左端)

def _lerp_stops(t, stops):
    """t (0..1 の配列) をカラーストップで補間"""
    out = np.zeros(t.shape + (3,))
    for (t0, c0), (t1, c1) in zip(stops[:-1], stops[1:]):
        m = (t >= t0) & (t <= t1)
        k = ((t - t0) / max(t1 - t0, 1e-6))[m][:, None]
        out[m] = np.array(c0) * (1 - k) + np.array(c1) * k
    return out

def _ridge(u, seed, base, amp, freqs):
    rng = np.random.default_rng(seed)
    h = np.full_like(u, base)
    for f in freqs:
        h += amp / f * np.sin(u * f * 2 * np.pi + rng.uniform(0, 6.28))
    return h

def paint_backdrop(mode):
    W, H = BD_W, BD_H
    u = np.linspace(0, 1, W)[None, :].repeat(H, 0)
    v = np.linspace(0, 1, H)[:, None].repeat(W, 1)      # 0 = 下端
    asp = W / H
    t = np.clip((v - HORIZON) / (1 - HORIZON), 0, 1)
    if mode == 'NORMAL':
        img = _lerp_stops(t, [(0, (0.86, 0.92, 0.97)), (0.35, (0.62, 0.78, 0.94)), (1, (0.33, 0.56, 0.86))])
        rng = np.random.default_rng(3)
        for _ in range(9):   # 雲
            cx, cy = rng.uniform(0.03, 0.97), rng.uniform(0.45, 0.85)
            sx, sy = rng.uniform(0.04, 0.09), rng.uniform(0.025, 0.05)
            for k in range(4):
                dx = (u - cx - k * sx * 0.6) * asp / (sx * asp)
                dy = (v - cy - 0.01 * (k % 2)) / sy
                a = np.exp(-(dx ** 2 + dy ** 2) * 2.2) * 0.75
                img = img * (1 - a[..., None]) + np.array((1, 1, 1)) * a[..., None]
        far, near, town, ground = (0.55, 0.68, 0.72), (0.32, 0.48, 0.34), (0.78, 0.76, 0.72), (0.45, 0.56, 0.32)
    else:
        img = _lerp_stops(t, [(0, (1.0, 0.70, 0.32)), (0.12, (0.99, 0.50, 0.22)), (0.35, (0.86, 0.30, 0.30)),
                              (0.65, (0.48, 0.20, 0.38)), (1, (0.16, 0.11, 0.30))])
        # 太陽とその光の輪
        du = (u - SUN_U) * asp
        dv = v - (HORIZON + 0.06)
        d = np.sqrt(du ** 2 + dv ** 2)
        glow = np.exp(-(d / 0.35) ** 2) * 0.55 + np.exp(-(d / 0.10) ** 2) * 0.6
        img = img + np.array((1.0, 0.55, 0.20)) * glow[..., None]
        disc = np.clip((0.045 - d) / 0.006, 0, 1)
        img = img * (1 - disc[..., None]) + np.array((1.0, 0.93, 0.70)) * disc[..., None]
        # たなびく雲 (逆光で赤紫)
        rng = np.random.default_rng(5)
        for _ in range(7):
            cx, cy = rng.uniform(0, 1), rng.uniform(0.38, 0.75)
            sx, sy = rng.uniform(0.08, 0.18), rng.uniform(0.008, 0.016)
            a = np.exp(-(((u - cx) / sx) ** 2 + ((v - cy) / sy) ** 2)) * 0.7
            img = img * (1 - a[..., None]) + np.array((0.62, 0.22, 0.30)) * a[..., None]
        far, near, town, ground = (0.50, 0.24, 0.32), (0.25, 0.11, 0.20), (0.16, 0.07, 0.14), (0.20, 0.10, 0.14)
    u1 = u[0]
    # 遠くの山並み
    hf = _ridge(u1, 11, HORIZON + 0.07, 0.10, [1.3, 3.1, 7.3])
    img[v < hf[None, :]] = far
    # 手前の丘と木
    hn = _ridge(u1, 12, HORIZON + 0.025, 0.05, [2.2, 5.7, 17, 41])
    img[v < hn[None, :]] = near
    # 町並み (四角い建物のシルエット)
    rng = np.random.default_rng(21)
    x = 0.0
    while x < 1:
        w = rng.uniform(0.008, 0.03)
        if rng.random() < 0.6:
            h = HORIZON + rng.uniform(0.01, 0.06)
            m = (u >= x) & (u < x + w) & (v < h)
            img[m] = town
        x += w + rng.uniform(0, 0.02)
    # 地面 (グラウンド)
    img[v < HORIZON] = ground
    if mode != 'NORMAL':   # 地面にうっすら夕日の反射
        r = np.exp(-(((u - SUN_U) * asp / 0.5) ** 2)) * np.clip((v / HORIZON), 0, 1) * 0.25
        img = img + np.array((1.0, 0.5, 0.2)) * r[..., None]
    img = np.clip(img, 0, 1)
    rgba = np.concatenate([img, np.ones(img.shape[:2] + (1,))], axis=2)
    im = bpy.data.images.new(f"Backdrop_{mode.title()}", W, H, alpha=False)
    im.pixels.foreach_set(rgba.astype(np.float32).ravel())
    im.pack()
    return im

def backdrop_mesh(name, image, coll):
    """南側に立てる円筒の一部 (内側から見て正しい向きになる UV)"""
    seg = 64
    height = BD_R * BD_ARC / (BD_W / BD_H)
    verts, faces, uvs = [], [], []
    for i in range(seg + 1):
        k = i / seg
        ang = math.radians(-20) - k * BD_ARC        # 東(-20°) から 西(-160°) へ
        x, y = BD_R * math.cos(ang), BD_R * math.sin(ang)
        verts += [(x, y, BD_BOTTOM), (x, y, BD_BOTTOM + height)]
    for i in range(seg):
        a = 2 * i
        faces.append((a, a + 2, a + 3, a + 1))
        uvs += [(i / seg, 0), ((i + 1) / seg, 0), ((i + 1) / seg, 1), (i / seg, 1)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uvl = mesh.uv_layers.new(name="UVMap")
    for li, uv in enumerate(uvs):
        uvl.data[li].uv = uv
    mat = bpy.data.materials.new(name + "_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage"); tex.image = image
    emi = nt.nodes.new("ShaderNodeEmission"); emi.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tex.outputs["Color"], emi.inputs["Color"])
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    obj.visible_shadow = False        # 太陽の光を遮らない
    coll.objects.link(obj)
    return obj

# ---------------- シーンごとのライト・空・背景 ----------------
def setup_scene(scene, mode):
    if ROOM.name not in scene.collection.children:
        scene.collection.children.link(ROOM)
    coll = get_collection(f"Lighting_{mode.title()}", scene.collection)
    if mode == 'NORMAL':
        sun_rot, sun_col, sun_e = (0.9, 0.0, 0.4), (1.0, 0.97, 0.92), 3.0
        area_col, area_e = (1.0, 0.98, 0.95), 250
        sky_col, sky_e = (0.55, 0.75, 0.95), 1.0
    else:
        # 低い西日: 高度約8°、絵の太陽の方向から差し込む
        sun_rot, sun_col, sun_e = (math.radians(82), 0.0, 0.37), (1.0, 0.45, 0.18), 5.5
        area_col, area_e = (1.0, 0.70, 0.45), 15           # 蛍光灯は消えかけ、ほんのり
        sky_col, sky_e = (0.70, 0.30, 0.30), 0.25
    sd = bpy.data.lights.new(f"Sun_{mode.title()}", type='SUN')
    sd.energy, sd.color, sd.angle = sun_e, sun_col, math.radians(1.5)
    sun = bpy.data.objects.new(sd.name, sd)
    sun.rotation_euler = sun_rot
    coll.objects.link(sun)
    ad = bpy.data.lights.new(f"Ceiling_Light_{mode.title()}", type='AREA')
    ad.energy, ad.color, ad.size = area_e, area_col, 6.0
    area = bpy.data.objects.new(ad.name, ad)
    area.location = (0, 0, ROOM_H - 0.05)
    coll.objects.link(area)
    backdrop_mesh(f"Backdrop_{mode.title()}", paint_backdrop(mode), coll)

    world = bpy.data.worlds.new(f"World_{mode.title()}")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (*sky_col, 1.0)
    bg.inputs["Strength"].default_value = sky_e

    cd = bpy.data.cameras.new(f"Camera_{mode.title()}")
    cd.lens = 18
    cam = bpy.data.objects.new(cd.name, cd)
    cam.location = (hx - 0.6, hy - 0.6, 1.6)
    cam.rotation_euler = (math.radians(88), 0.0, math.radians(140))
    coll.objects.link(cam)
    scene.camera = cam
    scene.view_settings.view_transform = 'AgX' if 'AgX' in [i.identifier for i in scene.view_settings.bl_rna.properties['view_transform'].enum_items] else 'Filmic'

setup_scene(scene_normal, 'NORMAL')
scene_tw = bpy.data.scenes.new("Twilight")
scene_tw.unit_settings.system = 'METRIC'
setup_scene(scene_tw, 'TWILIGHT')
if bpy.context.window_manager.windows:
    bpy.context.window_manager.windows[0].scene = scene_normal

print("Classroom built: %.1fm x %.1fm x %.1fm (scenes: Normal / Twilight)" % (ROOM_W, ROOM_D, ROOM_H))
