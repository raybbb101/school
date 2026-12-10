"""
雰囲気違いの教室 (ホラー / 水色) — Blender Python script

元の教室 (../classroom/classroom.blend) を開いて、別ファイルとして保存する。元ファイルは変更しない。
  blender -b -P classroom_mood.py -- horror  <出力フォルダ>  [--render 幅x高 サンプル数]
  blender -b -P classroom_mood.py -- blue    <出力フォルダ>  [--render 幅x高 サンプル数]
  blender -b -P classroom_mood.py -- daytwilight <出力フォルダ> [--render 幅x高 サンプル数]   (元の昼/黄昏の2シーンに霧と光の筋)
(pip の bpy でも:  python3 classroom_mood.py horror out/ --render 1920x1080 256)

共通: 外の景色 (背景画・地面) と黄昏シーンは削除、教室内に霧 (ボリューム) の箱を置く。
  horror … 夜。月明かりの細い光、1本だけ点いた青緑の蛍光灯、落ちかけた照明、赤い火災報知ランプ、
           汚れた壁、倒れた椅子・ずれた机、床に散らばったプリント、黒板の落書き
  blue   … 晴れた昼。水色の壁・机、強い日差しの光の筋 (ゴッドレイ)、漂うホコリの粒、ふんわりしたにじみ
"""
import bpy
import bmesh
import math
import os
import random
import sys
from mathutils import Vector, Euler

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
MODE = argv[0]
OUT = os.path.abspath(argv[1])
RENDER = None
if "--render" in argv:
    i = argv.index("--render")
    w, h = argv[i + 1].split("x")
    RENDER = (int(w), int(h), int(argv[i + 2]))
assert MODE in ("horror", "blue", "daytwilight")

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "classroom", "classroom.blend")
if not os.path.exists(SRC):
    SRC = "/mnt/project-files/school/classroom/classroom.blend"
bpy.ops.wm.open_mainfile(filepath=SRC)
rng = random.Random(13 if MODE == "horror" else 5)

# ------------------------------------------------------------ 片付け: 外の景色 (背景画・地面) を削除
for name in ("Backdrop_Normal", "Backdrop_Twilight", "Ground"):
    o = bpy.data.objects.get(name)
    if o:
        bpy.data.objects.remove(o)
ROOM = bpy.data.collections["Room"]
if MODE in ("horror", "blue"):
    # 黄昏シーンも削除して1シーンに
    sc = bpy.data.scenes["Normal"]
    if bpy.context.window:
        bpy.context.window.scene = sc
    for name in ("Sun_Twilight", "Camera_Twilight", "Clock_Hands_Twilight", "Camera_Photo_Twilight"):
        o = bpy.data.objects.get(name)
        if o:
            bpy.data.objects.remove(o)
    bpy.data.scenes.remove(bpy.data.scenes["Twilight"])
    sc.name = "Horror" if MODE == "horror" else "Blue"
    LIGHT_COLL = sc.collection.children["Lighting_Normal"]
    LIGHT_COLL.name = f"Lighting_{sc.name}"
    MOOD = bpy.data.collections.new(f"Mood_{sc.name}")
    sc.collection.children.link(MOOD)


def use_scene(name):
    """昼/黄昏モード用: 以降の関数が使うシーンを切り替える"""
    global sc, LIGHT_COLL, MOOD
    sc = bpy.data.scenes[name]
    if bpy.context.window:
        bpy.context.window.scene = sc
    LIGHT_COLL = sc.collection.children[f"Lighting_{name}"]
    MOOD = bpy.data.collections.new(f"Mood_{name}")
    sc.collection.children.link(MOOD)


# ------------------------------------------------------------ ユーティリティ
def nodes_of(mat):
    nt = mat.node_tree
    return nt, nt.nodes, nt.links, [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'][0]


def grade(mat_name, sat=1.0, val=1.0, tint=(1, 1, 1), hue=0.5, rough=None):
    """ベースカラーに 色相/彩度/明度 と 乗算の色 をかける (テクスチャ付きでも可)"""
    mat = bpy.data.materials.get(mat_name)
    if not mat:
        return
    nt, N, L, b = nodes_of(mat)
    bc = b.inputs["Base Color"]
    if bc.is_linked:
        src = bc.links[0].from_socket
    else:
        rgb = N.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = bc.default_value
        src = rgb.outputs[0]
    hsv = N.new("ShaderNodeHueSaturation")
    hsv.inputs["Hue"].default_value = hue
    hsv.inputs["Saturation"].default_value = sat
    hsv.inputs["Value"].default_value = val
    L.new(src, hsv.inputs["Color"])
    mix = N.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs["Factor"].default_value = 1.0
    L.new(hsv.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (*tint, 1.0)
    L.new(mix.outputs[2], bc)
    if rough is not None and not b.inputs["Roughness"].is_linked:
        b.inputs["Roughness"].default_value = rough
    return mat


def grime(mat_name, dirt=(0.16, 0.13, 0.09), amount=0.75, scale=1.6, streak=True):
    """汚れ: 世界座標のノイズでまだらに暗く。streak=True で上から垂れた縦スジ"""
    mat = bpy.data.materials.get(mat_name)
    nt, N, L, b = nodes_of(mat)
    bc = b.inputs["Base Color"]
    cur = bc.links[0].from_socket
    geo = N.new("ShaderNodeNewGeometry")
    # まだらのシミ
    n1 = N.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = scale
    n1.inputs["Detail"].default_value = 10
    n1.inputs["Roughness"].default_value = 0.62
    L.new(geo.outputs["Position"], n1.inputs["Vector"])
    r1 = N.new("ShaderNodeMapRange")
    r1.inputs["From Min"].default_value = 0.48
    r1.inputs["From Max"].default_value = 0.68
    L.new(n1.outputs["Fac"], r1.inputs["Value"])
    fac = r1.outputs["Result"]
    if streak:
        # 縦に引き伸ばしたノイズ = 雨だれのような垂れ跡 (上ほど濃い)
        sep = N.new("ShaderNodeSeparateXYZ")
        L.new(geo.outputs["Position"], sep.inputs[0])
        comb = N.new("ShaderNodeCombineXYZ")
        mx = N.new("ShaderNodeMath"); mx.operation = 'MULTIPLY'; mx.inputs[1].default_value = 9.0
        my = N.new("ShaderNodeMath"); my.operation = 'MULTIPLY'; my.inputs[1].default_value = 9.0
        mz = N.new("ShaderNodeMath"); mz.operation = 'MULTIPLY'; mz.inputs[1].default_value = 0.35
        L.new(sep.outputs[0], mx.inputs[0]); L.new(sep.outputs[1], my.inputs[0]); L.new(sep.outputs[2], mz.inputs[0])
        L.new(mx.outputs[0], comb.inputs[0]); L.new(my.outputs[0], comb.inputs[1]); L.new(mz.outputs[0], comb.inputs[2])
        n2 = N.new("ShaderNodeTexNoise")
        n2.inputs["Scale"].default_value = 1.0
        n2.inputs["Detail"].default_value = 4
        L.new(comb.outputs[0], n2.inputs["Vector"])
        r2 = N.new("ShaderNodeMapRange")
        r2.inputs["From Min"].default_value = 0.55
        r2.inputs["From Max"].default_value = 0.75
        r2.inputs["To Max"].default_value = 0.8
        L.new(n2.outputs["Fac"], r2.inputs["Value"])
        hz = N.new("ShaderNodeMapRange")          # 高さ: 天井近く 1, 床近く 0.2
        hz.inputs["From Min"].default_value = 0.0
        hz.inputs["From Max"].default_value = 3.0
        hz.inputs["To Min"].default_value = 0.2
        L.new(sep.outputs[2], hz.inputs["Value"])
        m = N.new("ShaderNodeMath"); m.operation = 'MULTIPLY'
        L.new(r2.outputs["Result"], m.inputs[0]); L.new(hz.outputs["Result"], m.inputs[1])
        mxx = N.new("ShaderNodeMath"); mxx.operation = 'MAXIMUM'
        L.new(fac, mxx.inputs[0]); L.new(m.outputs[0], mxx.inputs[1])
        fac = mxx.outputs[0]
    amt = N.new("ShaderNodeMath"); amt.operation = 'MULTIPLY'; amt.inputs[1].default_value = amount
    L.new(fac, amt.inputs[0])
    mix = N.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    L.new(amt.outputs[0], mix.inputs["Factor"])
    L.new(cur, mix.inputs[6])
    mix.inputs[7].default_value = (*dirt, 1.0)
    L.new(mix.outputs[2], bc)
    if not b.inputs["Roughness"].is_linked:
        L.new(amt.outputs[0], b.inputs["Roughness"])   # 汚れた所はざらつき…ではなく少しテカる (湿り気)
        inv = N.new("ShaderNodeMapRange")
        inv.inputs["To Min"].default_value = 0.92
        inv.inputs["To Max"].default_value = 0.55
        L.new(amt.outputs[0], inv.inputs["Value"])
        L.new(inv.outputs["Result"], b.inputs["Roughness"])


def emissive(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Emission Color"].default_value = (*color, 1)
    b.inputs["Emission Strength"].default_value = strength
    return m


def simple_mat(name, color, rough=0.6, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    return m


def set_slot(obj, old_name, new_mat):
    """このオブジェクトだけ材質を差し替える (共有メッシュは変更しない)"""
    for s in obj.material_slots:
        if s.material and s.material.name == old_name:
            s.link = 'OBJECT'
            s.material = new_mat


def add_light(name, kind, loc, energy, color, size=0.1, rot=(0, 0, 0), **kw):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if kind == 'AREA':
        ld.shape = kw.get("shape", 'RECTANGLE')
        ld.size = size
        ld.size_y = kw.get("size_y", size)
    elif kind in ('POINT', 'SPOT'):
        ld.shadow_soft_size = size
    if kind == 'SPOT':
        ld.spot_size = kw.get("spot", math.radians(60))
        ld.spot_blend = kw.get("blend", 0.6)
    if kind == 'SUN':
        ld.angle = kw.get("angle", math.radians(0.6))
    o = bpy.data.objects.new(name, ld)
    o.location = loc
    o.rotation_euler = rot
    LIGHT_COLL.objects.link(o)
    return o


def aim(obj, direction):
    obj.rotation_euler = Vector(direction).normalized().to_track_quat('-Z', 'Y').to_euler()


def floor_rest(obj):
    """回転させた家具の一番低い点を床 (z=0) に合わせる"""
    bpy.context.view_layer.update()
    zmin = min((obj.matrix_world @ Vector(c)).z for c in obj.bound_box)
    obj.location.z -= zmin


def fog_box(density, color, anisotropy, noise_amt=0.0, noise_scale=0.6, floor_boost=0.0):
    """部屋の内側いっぱいの霧の箱 (Principled Volume)。窓の外には出さない"""
    me = bpy.data.meshes.new(f"Room_Fog_{sc.name}")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(f"Room_Fog_{sc.name}", me)
    o.location = (0, 0, 1.5)
    o.scale = (8.96, 7.96, 2.98)
    MOOD.objects.link(o)
    m = bpy.data.materials.new(f"Room_Fog_Volume_{sc.name}")
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    N.remove(N.get("Principled BSDF"))
    out = N.get("Material Output")
    pv = N.new("ShaderNodeVolumePrincipled")
    pv.inputs["Color"].default_value = (*color, 1)
    pv.inputs["Anisotropy"].default_value = anisotropy
    L.new(pv.outputs[0], out.inputs["Volume"])
    # 密度 = 基本値 × (ノイズのムラ) × (床付近を濃く)
    geo = N.new("ShaderNodeNewGeometry")
    nz = N.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = noise_scale
    nz.inputs["Detail"].default_value = 3
    L.new(geo.outputs["Position"], nz.inputs["Vector"])
    rr = N.new("ShaderNodeMapRange")
    rr.inputs["From Min"].default_value = 0.35
    rr.inputs["From Max"].default_value = 0.65
    rr.inputs["To Min"].default_value = 1.0 - noise_amt
    rr.inputs["To Max"].default_value = 1.0 + noise_amt
    L.new(nz.outputs["Fac"], rr.inputs["Value"])
    sep = N.new("ShaderNodeSeparateXYZ")
    L.new(geo.outputs["Position"], sep.inputs[0])
    hz = N.new("ShaderNodeMapRange")
    hz.inputs["From Min"].default_value = 0.0
    hz.inputs["From Max"].default_value = 1.2
    hz.inputs["To Min"].default_value = 1.0 + floor_boost
    hz.inputs["To Max"].default_value = 1.0
    L.new(sep.outputs[2], hz.inputs["Value"])
    m1 = N.new("ShaderNodeMath"); m1.operation = 'MULTIPLY'
    L.new(rr.outputs["Result"], m1.inputs[0]); L.new(hz.outputs["Result"], m1.inputs[1])
    m2 = N.new("ShaderNodeMath"); m2.operation = 'MULTIPLY'; m2.inputs[1].default_value = density
    L.new(m1.outputs[0], m2.inputs[0])
    L.new(m2.outputs[0], pv.inputs["Density"])
    me.materials.append(m)
    o.visible_shadow = True
    return o


def world(color, strength):
    w = sc.world
    bg = w.node_tree.nodes.get("Background")
    for l in list(bg.inputs["Color"].links):
        w.node_tree.links.remove(l)
    bg.inputs["Color"].default_value = (*color, 1)
    bg.inputs["Strength"].default_value = strength


def photo_camera(name, loc, target, lens, fstop, focus, roll=0.0):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.dof.use_dof = fstop is not None
    if fstop:
        cd.dof.aperture_fstop = fstop
        cd.dof.focus_distance = focus
    cam = bpy.data.objects.new(name, cd)
    cam.location = loc
    q = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y')
    cam.rotation_euler = q.to_euler()
    cam.rotation_euler.rotate_axis('Z', math.radians(roll))
    LIGHT_COLL.objects.link(cam)
    return cam


def bloom(threshold, size, mix, tint=None):
    """コンポジタ: 明るい所をにじませる (Fog Glow)。失敗しても本体には影響しない"""
    try:
        ng = bpy.data.node_groups.new(f"Bloom_{sc.name}", 'CompositorNodeTree')
        sc.compositing_node_group = ng
        N, L = ng.nodes, ng.links
        ng.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
        rl = N.new("CompositorNodeRLayers")
        out = N.new("NodeGroupOutput")
        gl = N.new("CompositorNodeGlare")
        for k, v in (("glare_type", 'FOG_GLOW'), ("quality", 'HIGH')):
            if hasattr(gl, k):
                setattr(gl, k, v)
        ins = {s.name: s for s in gl.inputs}
        if "Type" in ins:
            ins["Type"].default_value = 'Fog Glow'
        if "Threshold" in ins:
            ins["Threshold"].default_value = threshold
        if "Size" in ins:
            ins["Size"].default_value = size
        if "Strength" in ins:
            ins["Strength"].default_value = mix
        if "Quality" in ins:
            ins["Quality"].default_value = 'High'
        L.new(rl.outputs["Image"], gl.inputs["Image"])
        last = gl.outputs["Image"] if "Image" in gl.outputs else gl.outputs[0]
        if tint:
            cb = N.new("CompositorNodeColorBalance")
            L.new(last, cb.inputs["Image"])
            last = cb.outputs["Image"]
            for k, v in tint.items():
                if k in cb.inputs:
                    cb.inputs[k].default_value = v
        L.new(last, out.inputs[0])
        print("bloom: ok")
    except Exception as e:  # noqa
        print("bloom: skipped", e)


# ============================================================ ホラー
def build_horror():
    # --- 色: くすんだ灰緑の壁、黄ばんだ天井、色褪せた机、暗い床
    grade("Wall_Plaster", tint=(0.62, 0.66, 0.58))
    grime("Wall_Plaster", dirt=(0.18, 0.15, 0.10), amount=0.85, scale=1.3)
    grade("Ceiling_Board", tint=(0.66, 0.64, 0.55))
    grime("Ceiling_Board", dirt=(0.25, 0.20, 0.12), amount=0.8, scale=0.9, streak=False)
    grade("Classroom_Floor", sat=0.45, val=0.55, tint=(0.85, 0.82, 0.78))
    grime("Classroom_Floor", dirt=(0.12, 0.10, 0.08), amount=0.7, scale=2.2, streak=False)
    for m in ("DeskTop_Laminate", "Chair_Plywood_Lacquer", "TeacherDesk_Wood", "DeskTop_EdgeResin", "Chair_Plywood_Edge"):
        grade(m, sat=0.4, val=0.6, tint=(0.9, 0.88, 0.8))
    for m in ("Steel_SilverPaint", "Steel_BoxPaint"):
        grade(m, val=0.55, tint=(0.75, 0.68, 0.6), rough=0.75)
    grade("Blackboard_Green", sat=0.5, val=0.55)
    grade("Baseboard", val=0.4)

    # --- 夜: 窓の外は真っ暗に近い紺色
    world((0.010, 0.013, 0.024), 1.0)
    sun = bpy.data.objects["Sun_Normal"]
    sun.data.color = (0.55, 0.66, 1.0)          # 冷たい月明かり
    sun.data.energy = 2.0
    sun.data.angle = math.radians(0.5)
    aim(sun, (0.30, 0.82, -0.48))

    # --- 1本だけ点いている蛍光灯 (青緑がかった病的な光) + 消えかけの1本
    sick = emissive("Tube_Sick", (0.72, 1.0, 0.86), 9.0)
    dying = emissive("Tube_Dying", (1.0, 0.72, 0.62), 1.2)
    f_on = bpy.data.objects["Ceiling_Fluorescent_02"]   # 前方 (黒板寄り) の中央付近
    set_slot(f_on, "Fluorescent_Tube", sick)
    add_light("Tube_Sick_Light", 'AREA', (f_on.location.x, f_on.location.y, 2.88), 55, (0.72, 1.0, 0.86),
              size=1.2, size_y=0.12)
    f_d = bpy.data.objects["Ceiling_Fluorescent_11"]
    set_slot(f_d, "Fluorescent_Tube", dying)
    add_light("Tube_Dying_Light", 'AREA', (f_d.location.x, f_d.location.y, 2.88), 3.5, (1.0, 0.7, 0.6),
              size=1.2, size_y=0.12)
    # 片側の吊りが外れて斜めにぶら下がった照明 (消灯)
    f_hang = bpy.data.objects["Ceiling_Fluorescent_06"]
    f_hang.rotation_euler.y = math.radians(-27)
    f_hang.location.x += 0.56
    f_hang.location.z -= 0.29
    # 吊りワイヤ
    wire_m = simple_mat("Hang_Wire", (0.02, 0.02, 0.02), 0.5)
    cu = bpy.data.curves.new("Hang_Wire", 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = 0.003
    sp = cu.splines.new('POLY')
    a = Vector((f_hang.location.x - 0.6, f_hang.location.y, 3.0))
    sp.points.add(1)
    sp.points[0].co = (*a, 1)
    bpy.context.view_layer.update()
    end = f_hang.matrix_world @ Vector((-0.6, 0, 0))
    sp.points[1].co = (end.x, end.y, end.z + 0.04, 1)
    wo = bpy.data.objects.new("Hang_Wire", cu)
    cu.materials.append(wire_m)
    MOOD.objects.link(wo)

    # --- 赤い火災報知ランプ (後ろの出入口の横)
    red = emissive("Alarm_Red", (1.0, 0.04, 0.02), 25.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.06, location=(2.45, 3.96, 2.25), segments=24, ring_count=12)
    lamp = bpy.context.active_object
    lamp.name = "Alarm_Lamp"
    lamp.scale.y = 0.55
    lamp.data.materials.append(red)
    for c in lamp.users_collection:
        c.objects.unlink(lamp)
    MOOD.objects.link(lamp)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.09, depth=0.03, location=(2.45, 3.985, 2.25), rotation=(math.pi / 2, 0, 0))
    base = bpy.context.active_object
    base.name = "Alarm_Base"
    base.data.materials.append(simple_mat("Alarm_Base", (0.35, 0.03, 0.02), 0.4))
    for c in base.users_collection:
        c.objects.unlink(base)
    MOOD.objects.link(base)
    add_light("Alarm_Red_Light", 'POINT', (2.45, 3.86, 2.25), 4, (1.0, 0.05, 0.03), size=0.05)

    # --- 机と椅子を乱す: ずれ・回転、倒れた椅子と机
    furn = [o for o in bpy.data.collections["Furniture"].objects]
    for o in furn:
        k = 0.10 if o.name.startswith("Desk") else 0.22
        o.location.x += rng.gauss(0, k * 0.6)
        o.location.y += rng.gauss(0, k * 0.6)
        o.rotation_euler.z += math.radians(rng.gauss(0, 6 if o.name.startswith("Desk") else 20))
    tip_chairs = ["Chair_6-2", "Chair_4-5", "Chair_3-3", "Chair_5-6", "Chair_2-1", "Chair_6-4"]
    for i, n in enumerate(tip_chairs):
        c = bpy.data.objects[n]
        c.rotation_euler = Euler((0, math.radians(90 if i % 2 == 0 else -90), c.rotation_euler.z + math.radians(rng.uniform(-40, 40))), 'ZYX')
        floor_rest(c)
    d = bpy.data.objects["Desk_5-4"]
    d.rotation_euler = Euler((math.radians(88), 0, d.rotation_euler.z + math.radians(15)), 'ZYX')
    floor_rest(d)
    # 1脚だけ、通路の真ん中で後ろ (カメラ側) を向いて置かれた椅子
    c = bpy.data.objects["Chair_3-4"]
    c.location = (-0.35, 0.95, 0)
    c.rotation_euler = (0, 0, math.radians(-90 + 4))

    # --- 床に散らばったプリント
    paper = simple_mat("Paper_Scattered", (0.62, 0.62, 0.56), 0.85)
    for k in range(26):
        me = bpy.data.meshes.new(f"Paper_{k}")
        bm = bmesh.new()
        w, h = 0.21, 0.297
        vs = [bm.verts.new((x, y, 0)) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
        bm.faces.new(vs)
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=3, use_grid_fill=True)
        for v in bm.verts:   # 少し波打つ / 角が浮く
            v.co.z = 0.004 + 0.012 * max(0, abs(v.co.x) / w + abs(v.co.y) / h - 0.6) * rng.random()
        bm.to_mesh(me)
        bm.free()
        me.materials.append(paper)
        p = bpy.data.objects.new(f"Paper_{k}", me)
        p.location = (rng.uniform(-3.8, 3.4), rng.uniform(-3.6, 3.4), 0.002 + k * 0.0004)
        p.rotation_euler.z = rng.uniform(0, math.tau)
        MOOD.objects.link(p)

    # --- 黒板の落書き (チョーク)。大きな字と、小さく何度も繰り返した字
    font_path = "/usr/share/fonts/truetype/ipafont-gothic/ipag.ttf"
    if not os.path.exists(font_path):
        font_path = None
    chalk = emissive("Chalk_Scrawl", (0.78, 0.80, 0.74), 0.05)
    chalk.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    chalk_red = simple_mat("Chalk_Scrawl_Red", (0.42, 0.035, 0.03), 1.0)

    def board_text(txt, y, z, size, rot, mat, name):
        cu = bpy.data.curves.new(name, 'FONT')
        cu.body = txt
        if font_path:
            cu.font = bpy.data.fonts.load(font_path, check_existing=True)
        cu.size = size
        cu.align_x = 'CENTER'
        cu.align_y = 'CENTER'
        cu.extrude = 0.0006
        t = bpy.data.objects.new(name, cu)
        t.location = (-4.385, y, z)
        t.rotation_euler = (math.radians(90), math.radians(rot), math.radians(90))
        cu.materials.append(mat)
        MOOD.objects.link(t)
        return t

    board_text("かえして", 0.25, 1.62, 0.36, -4, chalk_red, "Scrawl_Big")
    for i in range(5):
        board_text("みてるよ みてるよ みてるよ", -0.55 + rng.uniform(-0.08, 0.08), 1.30 - i * 0.085,
                   0.07, rng.uniform(-3, 3), chalk, f"Scrawl_{i}")

    # --- 霧 (薄く、床付近はやや濃い)
    fog_box(0.07, (0.80, 0.85, 0.82), 0.45, noise_amt=0.8, noise_scale=0.7, floor_boost=1.5)

    # --- カメラ: 少し低く、わずかに傾けて不安定に
    cam = photo_camera("Camera_Photo_Horror", (4.1, -3.2, 1.12), (-1.0, 0.35, 0.95), 26, 4.0, 3.0, roll=-3.5)
    sc.camera = cam
    cam2 = photo_camera("Camera_Photo_Horror_Board", (1.4, 1.9, 1.35), (-4.4, 0.1, 1.45), 30, 4.0, 5.3, roll=2.0)

    sc.view_settings.view_transform = 'Filmic'
    sc.view_settings.look = 'Filmic - High Contrast' if False else 'None'
    sc.view_settings.exposure = 0.2
    sc.view_settings.gamma = 1.0
    bloom(0.8, 8, 0.6, None)
    return [cam, cam2]


# ============================================================ 水色
def build_blue():
    # --- 色: 水色の壁、白っぽい天井、水色がかった白木の机、淡い床
    grade("Wall_Plaster", tint=(0.55, 0.86, 0.96))
    grade("Ceiling_Board", tint=(0.90, 0.97, 1.0))
    grade("Baseboard", tint=(0.55, 0.78, 0.90))
    grade("Classroom_Floor", sat=0.25, val=1.15, tint=(0.80, 0.92, 1.0))
    for m in ("DeskTop_Laminate", "Chair_Plywood_Lacquer", "TeacherDesk_Wood"):
        grade(m, sat=0.2, val=1.55, tint=(0.80, 0.95, 1.0))
    for m in ("DeskTop_EdgeResin", "Chair_Plywood_Edge"):
        grade(m, sat=0.2, tint=(0.55, 0.82, 0.95))
    for m in ("Steel_SilverPaint", "Steel_BoxPaint"):
        grade(m, val=1.5, tint=(0.85, 0.96, 1.0), rough=0.35)
    grade("Blackboard_Green", hue=0.56, sat=0.9, val=0.9, tint=(0.8, 1.0, 1.0))   # 青緑の黒板
    grade("TeacherDesk_Plinth", tint=(0.6, 0.85, 1.0))
    grade("Window_Frame", tint=(0.9, 0.97, 1.0))

    # --- 空は明るい水色、強い日差しを窓から斜めに
    world((0.30, 0.68, 1.0), 0.55)
    sun = bpy.data.objects["Sun_Normal"]
    sun.data.color = (0.92, 0.97, 1.0)
    sun.data.energy = 32.0
    sun.data.angle = math.radians(0.8)
    aim(sun, (0.30, 0.80, -0.52))

    # --- 光の筋が見えるための霧 (前方散乱を強めに)
    fog_box(0.14, (0.62, 0.88, 1.0), 0.55, noise_amt=0.45, noise_scale=0.5, floor_boost=0.0)

    # --- 漂うホコリ (小さな光る粒)。日の当たる帯の中に多め
    dust = emissive("Dust_Mote", (0.85, 0.96, 1.0), 0.06)
    me = bpy.data.meshes.new("Dust_Motes")
    bm = bmesh.new()
    n = 0
    while n < 900:
        p = Vector((rng.uniform(-4.2, 4.4), rng.uniform(-3.9, 3.6), rng.uniform(0.3, 2.8)))
        r = rng.choice([0.0012, 0.0016, 0.0022, 0.003, 0.004])
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r)
        bmesh.ops.translate(bm, verts=res["verts"], vec=p)
        n += 1
    bm.to_mesh(me)
    bm.free()
    me.materials.append(dust)
    dm = bpy.data.objects.new("Dust_Motes", me)
    MOOD.objects.link(dm)
    dm.visible_shadow = False

    # --- 空からのやわらかい水色の補助光 (影を真っ黒にしない)
    add_light("Sky_Fill", 'AREA', (0.0, -3.4, 2.2), 15, (0.62, 0.85, 1.0), size=8.0, size_y=1.6,
              rot=(math.radians(-70), 0, 0))

    cam = photo_camera("Camera_Photo_Blue", (-3.0, 3.5, 1.45), (1.8, -3.0, 1.05), 24, 4.0, 3.2)
    sc.camera = cam
    # 窓の方を向いて光の筋を正面から見るカメラ
    cam2 = photo_camera("Camera_Photo_Blue_Window", (2.6, 3.4, 1.45), (-1.2, -3.6, 1.2), 24, 5.6, 4.0)

    sc.view_settings.view_transform = 'Filmic'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0.25
    bloom(0.9, 8, 0.8, None)
    return [cam, cam2]


# ============================================================ 昼 / 黄昏 (元の2モードに霧と光の筋を足す)
def dust_motes(name, color, count, strength):
    dust = emissive(name, color, strength)
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    for _ in range(count):
        p = Vector((rng.uniform(-4.2, 4.4), rng.uniform(-3.9, 3.6), rng.uniform(0.3, 2.8)))
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rng.choice([0.0015, 0.002, 0.003, 0.004]))
        bmesh.ops.translate(bm, verts=res["verts"], vec=p)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(dust)
    o = bpy.data.objects.new(name, me)
    o.visible_shadow = False
    MOOD.objects.link(o)


def build_day_twilight():
    cams = {}
    # --- 昼: 白っぽい日差しが窓から斜めに。空気は少しだけ白く霞む
    use_scene("Normal")
    world((0.55, 0.75, 0.95), 0.55)
    sun = bpy.data.objects["Sun_Normal"]
    sun.data.energy = 18.0
    sun.data.color = (1.0, 0.96, 0.88)
    aim(sun, (0.28, 0.80, -0.53))
    fog_box(0.12, (0.97, 0.96, 0.93), 0.55, noise_amt=0.4, noise_scale=0.5)
    dust_motes("Dust_Day", (1.0, 0.97, 0.9), 700, 0.05)
    sc.view_settings.exposure = 0.55
    bloom(0.9, 8, 0.7, None)
    c2 = photo_camera("Camera_Photo_Normal_Window", (2.6, 3.4, 1.45), (-1.2, -3.6, 1.2), 24, 5.6, 4.0)
    c1 = photo_camera("Camera_Photo_Normal_Front", (-3.0, 3.5, 1.45), (1.8, -3.0, 1.05), 24, 4.0, 3.2)
    cams["Normal"] = [c1, c2]

    # --- 黄昏: 低い西日が部屋の奥まで長く差し込み、オレンジの光の筋
    use_scene("Twilight")
    world((0.70, 0.36, 0.30), 0.22)
    sun = bpy.data.objects["Sun_Twilight"]
    sun.data.energy = 16.0
    sun.data.color = (1.0, 0.50, 0.22)
    aim(sun, (0.30, 0.92, -0.25))
    fog_box(0.08, (1.0, 0.88, 0.78), 0.55, noise_amt=0.4, noise_scale=0.5)
    dust_motes("Dust_Twilight", (1.0, 0.75, 0.5), 700, 0.05)
    sc.view_settings.exposure = 0.5
    bloom(0.85, 8, 0.8, None)
    c2 = photo_camera("Camera_Photo_Twilight_Window", (2.6, 3.4, 1.45), (-1.2, -3.6, 1.2), 24, 5.6, 4.0)
    c1 = photo_camera("Camera_Photo_Twilight_Front", (-3.0, 3.5, 1.45), (1.8, -3.0, 1.05), 24, 4.0, 3.2)
    cams["Twilight"] = [c1, c2]
    return cams


if MODE == "daytwilight":
    CAMS = build_day_twilight()
    SCENES = [bpy.data.scenes["Normal"], bpy.data.scenes["Twilight"]]
    base = "classroom_atmos"
else:
    CAMS = {None: build_horror() if MODE == "horror" else build_blue()}
    SCENES = [sc]
    base = "classroom_horror" if MODE == "horror" else "classroom_blue"

for _sc in SCENES:
    _sc.render.engine = "CYCLES"
    _sc.render.compositor_device = "CPU"
    _sc.cycles.use_denoising = True
    _sc.cycles.sample_clamp_indirect = 4.0
    _sc.cycles.volume_bounces = 0
    _sc.cycles.volume_step_rate = 2.0
    _sc.render.resolution_x, _sc.render.resolution_y = 1920, 1080
    _sc.cycles.samples = 256

os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, base + ".blend"), compress=True)
print("saved", base)

if RENDER:
    w, h, smp = RENDER
    only = os.environ.get("CAMS")
    for _sc in SCENES:
        _sc.render.resolution_x, _sc.render.resolution_y = w, h
        _sc.cycles.samples = smp
        key = _sc.name if MODE == "daytwilight" else None
        for i, cam in enumerate(CAMS[key]):
            if only and str(i) not in only:
                continue
            _sc.camera = cam
            tag = (f"{_sc.name.lower()}_" if MODE == "daytwilight" else "")
            _sc.render.filepath = os.path.join(OUT, f"render_{tag}{i + 1}.png")
            bpy.ops.render.render(write_still=True, scene=_sc.name)
            print("rendered", _sc.render.filepath)
