"""
教室の照明スイッチ (Light switch panel) — Blender Python script

前の出入口と黒板の間の壁 (北側の壁 +Y、内側の面 y=4.0) に付ける、白い樹脂のスイッチプレート。
  上段: 横長の「全」スイッチ (全部の蛍光灯をまとめて オン/オフ)
  下段: 小さなスイッチ 3段 x 4列 = 12個 (蛍光灯 1台ずつ)
        段 = 前 / 中 / 後 (黒板から), 列 = 左から 窓側 → 廊下側
  各スイッチに小さな表示灯 (ホタルランプ: 消灯中にオレンジに光る)

オブジェクト名 (ビューアがこの名前で動かす):
  Switch_Plate, Switch_All, Switch_01 … Switch_12 (Ceiling_Fluorescent_01 … 12 に対応),
  Switch_LED_All, Switch_LED_01 … 12
スイッチは X 軸まわりの回転で オン(上を押し込む) / オフ(下を押し込む)。

使い方:
  python3 light_switch.py <出力フォルダ>               … スイッチ単体の .blend / .glb とプレビュー
  python3 light_switch.py --add <教室の.blend> ...      … 既存の教室ファイルにスイッチと天井照明 (消灯) を追加して上書き保存
"""
import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector

# 取り付け位置 (教室の座標, m)。北の壁の内側の面 y=4.0、前の出入口 (x=-3.7〜-2.7) と西の壁 (x=-4.5) の間
MOUNT = Vector((-4.10, 4.0, 1.30))
TILT_ON = math.radians(7)
FIXTURES = 12
ROWS, COLS = 3, 4


def mat(name, color, rough=0.45, emit=None, strength=0.0, metallic=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metallic
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    return m


def rounded_box(name, w, h, d, r, m, segs=4):
    """角を丸めた箱 (幅 w = X, 高さ h = Z, 厚み d = -Y 方向に出っぱる)。原点は背面の中心"""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= w
        v.co.z *= h
        v.co.y = -(v.co.y + 0.5) * d          # 0 … -d
    bev = [e for e in bm.edges if not (abs(e.verts[0].co.y) < 1e-6 and abs(e.verts[1].co.y) < 1e-6)]
    bmesh.ops.bevel(bm, geom=bev, offset=min(r, d * 0.45), segments=segs, profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(m)
    return bpy.data.objects.new(name, me)


def label(name, text, size, m):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = text
    for fp in ("/usr/share/fonts/truetype/ipafont-gothic/ipag.ttf", "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"):
        if os.path.exists(fp):
            cu.font = bpy.data.fonts.load(fp, check_existing=True)
            break
    cu.size = size
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.extrude = 0.0002
    cu.materials.append(m)
    o = bpy.data.objects.new(name, cu)
    o.rotation_euler = (math.radians(90), 0, 0)    # 文字の正面を -Y (部屋の内側) に向ける
    return o


def build_switch(coll, mount=MOUNT, states=None):
    """スイッチ一式を coll に作る。states: {番号(1-12) or 'All': True/False}"""
    states = states or {}
    m_plate = mat("Switch_Plate_Ivory", (0.86, 0.85, 0.80), 0.35)
    m_frame = mat("Switch_Frame_Ivory", (0.80, 0.79, 0.74), 0.4)
    m_rock = mat("Switch_Rocker_White", (0.92, 0.92, 0.89), 0.3)
    m_ink = mat("Switch_Label_Ink", (0.08, 0.08, 0.08), 0.6)
    m_screw = mat("Switch_Screw", (0.6, 0.6, 0.58), 0.35, metallic=1.0)
    m_led = mat("Switch_LED", (1.0, 0.45, 0.1), 0.3, emit=(1.0, 0.4, 0.08), strength=3.0)

    root = bpy.data.objects.new("Light_Switch", None)
    root.empty_display_size = 0.1
    root.location = mount
    coll.objects.link(root)

    def add(o, loc, parent=root):
        o.location = loc
        o.parent = parent
        coll.objects.link(o)
        return o

    PW, PH = 0.30, 0.36
    add(rounded_box("Switch_Plate", PW, PH, 0.009, 0.006, m_plate), (0, 0, 0))
    for sx, sz in ((0, PH / 2 - 0.018), (0, -PH / 2 + 0.018)):
        s = add(rounded_box("Switch_Screw", 0.008, 0.008, 0.002, 0.0035, m_screw, segs=3), (sx, -0.009, sz))

    def rocker(name, w, h, z_top, x, on):
        # 枠 (少し凹んだ受け) とロッカー本体。回転の中心は枠の中心
        fr = add(rounded_box(name + "_Frame", w + 0.010, h + 0.010, 0.004, 0.002, m_frame), (x, -0.009, z_top))
        piv = add(bpy.data.objects.new(name, None), (x, -0.013, z_top))
        piv.empty_display_size = 0.02
        body = rounded_box(name + "_Rocker", w, h, 0.007, 0.0025, m_rock, segs=3)
        body.location = (0, 0.003, 0)
        body.parent = piv
        coll.objects.link(body)
        # 押し込む側の目印の線
        ln = rounded_box(name + "_Mark", w * 0.5, 0.0015, 0.0008, 0.0004, m_ink, segs=1)
        ln.location = (0, -0.004, h * 0.3)
        ln.parent = piv
        coll.objects.link(ln)
        piv.rotation_euler.x = TILT_ON if on else -TILT_ON
        led = rounded_box("Switch_LED" + name[len("Switch"):], 0.004, 0.004, 0.0015, 0.0015, m_led, segs=2)
        led.location = (0, -0.0045, -h * 0.32)
        led.parent = piv
        coll.objects.link(led)
        return piv

    # 上段: 全スイッチ
    z_all = PH / 2 - 0.065
    rocker("Switch_All", 0.20, 0.050, z_all, 0, states.get("All", False))
    t = add(label("Switch_Label_All", "全", 0.018, m_ink), (-0.125, -0.0095, z_all))
    # 下段: 12個
    rw, rh = 0.040, 0.052
    xs = [(-1.5 + c) * 0.058 for c in range(COLS)]
    zs = [z_all - 0.075 - r * 0.072 for r in range(ROWS)]
    n = 0
    for r, row_name in enumerate(("前", "中", "後")):
        add(label(f"Switch_Label_Row{r + 1}", row_name, 0.014, m_ink), (-0.128, -0.0095, zs[r]))
        for c in range(COLS):
            n += 1
            rocker(f"Switch_{n:02d}", rw, rh, zs[r], xs[c], states.get(n, False))
    add(label("Switch_Label_Win", "窓", 0.011, m_ink), (xs[0], -0.0095, zs[-1] - 0.044))
    add(label("Switch_Label_Hall", "廊下", 0.011, m_ink), (xs[-1], -0.0095, zs[-1] - 0.044))
    add(label("Switch_Label_Title", "照明", 0.013, m_ink), (0.118, -0.0095, z_all))
    # 文字はメッシュに変換 (glTF / ビューア用)
    for o in [o for o in coll.objects if o.type == 'FONT']:
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        mo = bpy.data.objects.new(o.name + "_mesh", me)
        mo.parent, mo.location, mo.rotation_euler = o.parent, o.location, o.rotation_euler
        coll.objects.link(mo)
        bpy.data.objects.remove(o)
        mo.name = mo.name.replace("_mesh", "")
    return root


def ceiling_lights(coll, on=()):
    """蛍光灯 12台ぶんの面光源 (Cycles 用)。on に入っていない番号は消灯 (レンダーに出さない)"""
    for i in range(1, FIXTURES + 1):
        f = bpy.data.objects.get(f"Ceiling_Fluorescent_{i:02d}")
        if not f:
            continue
        name = f"Tube_Light_{i:02d}"
        if bpy.data.objects.get(name):
            continue
        ld = bpy.data.lights.new(name, 'AREA')
        ld.shape = 'RECTANGLE'
        ld.size, ld.size_y = 1.2, 0.12
        ld.energy = 60
        ld.color = (1.0, 0.97, 0.92)
        o = bpy.data.objects.new(name, ld)
        o.location = (f.location.x, f.location.y, 2.88)
        o.hide_render = o.hide_viewport = i not in on
        coll.objects.link(o)


def add_to_blend(path):
    bpy.ops.wm.open_mainfile(filepath=path)
    if bpy.data.objects.get("Light_Switch"):
        print("already has switch:", path)
        return
    room = bpy.data.collections.get("Room")
    sw = bpy.data.collections.new("Light_Switch")
    room.children.link(sw)
    horror = "Horror" in bpy.data.scenes
    build_switch(sw, states={2: True} if horror else {})
    lc = bpy.data.collections.new("Ceiling_Lights")
    room.children.link(lc)
    ceiling_lights(lc, on=() if not horror else ())   # ホラー版の点いている1本は別に作ってある
    bpy.ops.wm.save_mainfile(compress=True)
    print("added switch:", path)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if args and args[0] == "--add":
        for p in args[1:]:
            add_to_blend(os.path.abspath(p))
        sys.exit(0)
    out = os.path.abspath(args[0] if args else ".")
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    coll = bpy.data.collections.new("Light_Switch")
    sc.collection.children.link(coll)
    build_switch(coll, mount=Vector((0, 0, 0)), states={"All": False, 2: True})
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "light_switch.blend"), compress=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, "light_switch.glb"), export_format='GLB',
                              export_apply=True, export_yup=True)
    # プレビュー: 壁の前に置いて正面やや斜めから
    wall = bpy.data.meshes.new("Wall")
    wall.from_pydata([(-0.6, 0.0, -0.5), (0.6, 0.0, -0.5), (0.6, 0.0, 0.5), (-0.6, 0.0, 0.5)], [], [(0, 1, 2, 3)])
    wall.materials.append(mat("Wall", (0.88, 0.86, 0.81), 0.9))
    wo = bpy.data.objects.new("Wall", wall)
    sc.collection.objects.link(wo)
    cd = bpy.data.cameras.new("Cam")
    cd.lens = 50
    cam = bpy.data.objects.new("Cam", cd)
    cam.location = (0.22, -0.85, 0.10)
    cam.rotation_euler = (Vector((0, 0, 0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.objects.link(cam)
    sc.camera = cam
    ld = bpy.data.lights.new("Key", 'AREA')
    ld.size = 0.8
    ld.energy = 25
    lo = bpy.data.objects.new("Key", ld)
    lo.location = (-0.5, -0.8, 0.7)
    lo.rotation_euler = (Vector((0, 0, 0)) - lo.location).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.objects.link(lo)
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.5, 0.5, 0.5, 1)
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.4
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1200, 900
    sc.render.compositor_device = 'CPU'
    sc.render.filepath = os.path.join(out, "render_switch.png")
    bpy.ops.render.render(write_still=True)
    print("done", out)
