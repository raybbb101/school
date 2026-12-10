"""
教室の引き戸 (Japanese classroom sliding door) — Blender Python script
Blender 4.2 以降 / 5.x で動作。Scripting タブで開いて「Run Script」。

実寸 (よくある学校の木製片引き戸):
  戸     幅 1060 x 高さ 2150 x 厚み 36 mm (出入口 1000 x 2100 を両側 30 mm ずつ覆う)
         框 (かまち) 見付け 85 mm, 上框 85 mm, 中桟 110 mm (床から 980 mm), 下框 220 mm
         上半分はガラス (5 mm, 木の押縁で押さえ), 下半分は合板の鏡板 (12 mm, 両面に額縁)
         両面に彫り込みの引手 (ステンレス, 28 x 130 mm), 廊下側に鍵, 両面の下端にステンレスの蹴板
  レール 鴨居 (上の溝付きの木) 100 mm 高, 床に V レールのアルミ敷居

座標: Z が上。戸のローカル原点 = 戸の下端の中心, X = 幅, +Y = 廊下側。
  lead = -1 なら -X 側が「引手のある側 (開けるとき手をかける側)」で、開けると +X へ滑る。

素材はすべて numpy で描いた画像テクスチャ (desk_chair.py の関数を使う)。

単体で実行すると "Door_Showcase" シーン (戸 1 枚 + レール + 壁の切れ端 + 撮影用ライト) を作る。
別スクリプトからは  door_materials() / build_door() / build_track_mesh()  を使う (corridor.py)。
"""
import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import desk_chair as dc
import front_and_ceiling as fc

DOOR_W, DOOR_H, DOOR_T = 1.06, 2.15, 0.036
STILE, TOP_RAIL, MID0, MID1, BOT_RAIL = 0.085, 0.085, 0.98, 1.09, 0.22
DOOR_Z0 = 0.012                 # 戸の下端 (V レールの上に乗る)
HEADER_Z0, HEADER_Z1 = 2.13, 2.23
TRACK_D = 0.075                 # 鴨居・敷居の奥行き (壁の面から)
DOOR_Y = 0.034                  # 壁の面から戸の厚みの中心まで


# =====================================================================
#  マテリアル (同じ名前があれば作り直さずに使う = 教室の .blend を壊さない)
# =====================================================================
def _get(name, make):
    m = bpy.data.materials.get(name)
    return m if m is not None else make()

def glass_material(name="Door_Glass"):
    def make():
        m, nt, b = dc._principled(name)
        b.inputs["Base Color"].default_value = (0.86, 0.93, 0.95, 1)
        b.inputs["Roughness"].default_value = 0.03
        if "Transmission Weight" in b.inputs:
            b.inputs["Transmission Weight"].default_value = 1.0
        b.inputs["IOR"].default_value = 1.5
        b.inputs["Alpha"].default_value = 0.22
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            pass
        return m
    return _get(name, make)

def door_materials():
    M = {}
    def wood():
        a, r, n = dc.wood_maps("Door_Oak", 1024, (0.80, 0.65, 0.45), (0.60, 0.44, 0.27), 34, 901, wear=0.9, warp_amt=0.45)
        return dc.mat_textured("Door_Wood", a, r, n, normal_strength=0.3, coat=0.25, coat_rough=0.25)
    M['wood'] = _get("Door_Wood", wood)
    def ply():
        a, r, n = dc.wood_maps("Door_Ply", 1024, (0.84, 0.70, 0.50), (0.70, 0.54, 0.35), 52, 917, wear=0.5, warp_amt=1.1)
        return dc.mat_textured("Door_Panel_Plywood", a, r, n, normal_strength=0.25, coat=0.25, coat_rough=0.25)
    M['ply'] = _get("Door_Panel_Plywood", ply)
    def steel():
        pr, pn = dc.paint_maps("Door_Stainless", 512, 933)
        return dc.mat_textured("Door_Stainless", color=(0.78, 0.78, 0.77), rough=pr, nrm=pn, metallic=1.0, normal_strength=0.2)
    M['metal'] = _get("Door_Stainless", steel)
    M['recess'] = _get("Door_Pull_Recess", lambda: dc.mat_textured("Door_Pull_Recess", color=(0.10, 0.10, 0.10), rough_val=0.5, metallic=0.6))
    M['gasket'] = _get("Door_Gasket", lambda: dc.mat_textured("Door_Gasket", color=(0.03, 0.03, 0.03), rough_val=0.7))
    M['glass'] = glass_material()
    M['alu'] = _get("Track_Aluminium", lambda: dc.mat_textured("Track_Aluminium", color=(0.72, 0.73, 0.74), rough_val=0.35, metallic=1.0))
    M['header'] = M['wood']
    return M


# =====================================================================
#  戸 (ガラス以外の本体)
# =====================================================================
def _grain_v(c, ax):       # 縦の部材: 木目を Z 方向に流す
    return (c.z / 0.8, (c.y if ax == 0 else c.x) / 0.8 + 0.37)

def _grain_h(c, ax):       # 横の部材: 木目を X 方向に流す
    return ((c.y if ax == 0 else c.x) / 0.8 + 0.11, c.z / 0.8 + 0.53)

def _rot_face(side):
    """XY 平面の板を, 戸の面 (side=+1: +Y 面 / -1: -Y 面) に向ける行列 (板の厚み方向 -> ±Y)"""
    return Matrix.Rotation(math.radians(-90 if side > 0 else 90), 4, 'X')

def build_door_body(M, name, lead=-1):
    part = dc.Part(['wood', 'ply', 'metal', 'recess', 'gasket'])
    hw, ht = DOOR_W / 2, DOOR_T / 2
    H = DOOR_H
    ub = fc.uv_box
    # 框 (左右の縦框は通し, 上框・中桟・下框は間に入る)
    ub(part, -hw, -hw + STILE, -ht, ht, 0, H, 'wood', bevel=0.0025, uv_fn=_grain_v)
    ub(part, hw - STILE, hw, -ht, ht, 0, H, 'wood', bevel=0.0025, uv_fn=_grain_v)
    ub(part, -hw + STILE, hw - STILE, -ht, ht, H - TOP_RAIL, H, 'wood', bevel=0.0025, uv_fn=_grain_h)
    ub(part, -hw + STILE, hw - STILE, -ht, ht, MID0, MID1, 'wood', bevel=0.0025, uv_fn=_grain_h)
    ub(part, -hw + STILE, hw - STILE, -ht, ht, 0, BOT_RAIL, 'wood', bevel=0.0025, uv_fn=_grain_h)
    ix0, ix1 = -hw + STILE, hw - STILE
    # 鏡板 (合板 12 mm) + 両面の額縁 (15 x 8 mm)
    ub(part, ix0 - 0.006, ix1 + 0.006, -0.006, 0.006, BOT_RAIL - 0.006, MID0 + 0.006, 'ply', bevel=0.0008,
       uv_fn=lambda c, ax: (c.z / 0.9 + 0.2, c.x / 0.9))
    for s in (-1, 1):
        ya, yb = sorted((s * 0.006, s * 0.014))
        for (x0, x1, z0, z1, f) in ((ix0, ix1, BOT_RAIL, BOT_RAIL + 0.015, _grain_h), (ix0, ix1, MID0 - 0.015, MID0, _grain_h),
                                    (ix0, ix0 + 0.015, BOT_RAIL + 0.015, MID0 - 0.015, _grain_v), (ix1 - 0.015, ix1, BOT_RAIL + 0.015, MID0 - 0.015, _grain_v)):
            ub(part, x0, x1, ya, yb, z0, z1, 'wood', bevel=0.003, uv_fn=f)
    # ガラスの押縁 (両面, 12 x 11 mm) と 黒いゴムのパッキン
    gz0, gz1 = MID1, H - TOP_RAIL
    for s in (-1, 1):
        ya, yb = sorted((s * 0.0025, s * 0.0135))
        for (x0, x1, z0, z1, f) in ((ix0, ix1, gz0, gz0 + 0.012, _grain_h), (ix0, ix1, gz1 - 0.012, gz1, _grain_h),
                                    (ix0, ix0 + 0.012, gz0 + 0.012, gz1 - 0.012, _grain_v), (ix1 - 0.012, ix1, gz0 + 0.012, gz1 - 0.012, _grain_v)):
            ub(part, x0, x1, ya, yb, z0, z1, 'wood', bevel=0.002, uv_fn=f)
        ya, yb = sorted((s * 0.0025, s * 0.0045))
        g = 0.003
        for (x0, x1, z0, z1) in ((ix0 + 0.012, ix1 - 0.012, gz0 + 0.012, gz0 + 0.012 + g), (ix0 + 0.012, ix1 - 0.012, gz1 - 0.012 - g, gz1 - 0.012),
                                 (ix0 + 0.012, ix0 + 0.012 + g, gz0 + 0.012, gz1 - 0.012), (ix1 - 0.012 - g, ix1 - 0.012, gz0 + 0.012, gz1 - 0.012)):
            ub(part, x0, x1, ya, yb, z0, z1, 'gasket', bevel=0)
    # 蹴板 (ステンレス 1.2 mm) 両面
    for s in (-1, 1):
        ya, yb = sorted((s * ht, s * (ht + 0.0012)))
        ub(part, -hw + 0.004, hw - 0.004, ya, yb, 0.012, 0.175, 'metal', bevel=0.0004, uv_scale=0.3)
    # 彫り込み引手 (両面): ステンレスの縁 + 暗いくぼみ。手をかける側の縦框の中央
    xl = lead * (hw - STILE / 2)
    for s in (-1, 1):
        R = _rot_face(s)
        T = Matrix.Translation((xl, s * ht, 0.97))
        dc.slab(part, dc.rounded_rect(0.030, 0.135, 0.014, 6), 0.0016, 0.0005, 1, 'metal', 'metal', matrix=T @ R)
        T2 = Matrix.Translation((xl, s * (ht + 0.0017), 0.97))
        dc.slab(part, dc.rounded_rect(0.019, 0.118, 0.0092, 6), 0.0003, 0.0, 1, 'recess', 'recess', matrix=T2 @ R)
    # 鍵 (廊下側 = +Y): 丸いシリンダー + 座金 + 鍵穴
    zl = 0.84
    ub(part, xl - 0.013, xl + 0.013, ht, ht + 0.002, zl - 0.035, zl + 0.035, 'metal', bevel=0.0008)
    dc.pipe(part, [(xl, ht + 0.0015, zl), (xl, ht + 0.0075, zl)], 0.0095, 'metal', nseg=20, R=0.0)
    ub(part, xl - 0.0012, xl + 0.0012, ht + 0.0075, ht + 0.0080, zl - 0.0045, zl + 0.0045, 'recess', bevel=0)
    # 室内側 (-Y) はサムターン
    ub(part, xl - 0.013, xl + 0.013, -ht - 0.002, -ht, zl - 0.035, zl + 0.035, 'metal', bevel=0.0008)
    ub(part, xl - 0.004, xl + 0.004, -ht - 0.014, -ht - 0.002, zl - 0.014, zl + 0.014, 'metal', bevel=0.002)
    return dc.finish(part, name, M)

def build_door_glass(M, name):
    part = dc.Part(['glass'])
    hw = DOOR_W / 2
    fc.uv_box(part, -hw + STILE - 0.004, hw - STILE + 0.004, -0.0025, 0.0025, MID1 - 0.004, DOOR_H - TOP_RAIL + 0.004, 'glass', bevel=0)
    return dc.finish(part, name, M)

def build_door(M, coll, name, closed_loc, lead=-1, open_dx=1.02, frames=(1, 24), open_frame=None):
    """戸を1枚作る。親 = Empty (name), 子 = 本体 + ガラス。
    Empty に「開ける」アニメーション (frames) とカスタムプロパティ open_dx を付ける。
    open_frame を渡すと、そのフレームの状態 (開き具合) を初期表示にする"""
    root = bpy.data.objects.new(name, None)
    root.empty_display_type = 'ARROWS'
    root.empty_display_size = 0.2
    root.location = closed_loc
    coll.objects.link(root)
    body = bpy.data.objects.new(name + "_Body", build_door_body(M, name + "_Body", lead))
    glass = bpy.data.objects.new(name + "_Glass", build_door_glass(M, name + "_Glass"))
    for o in (body, glass):
        o.parent = root
        coll.objects.link(o)
    dx = -lead * open_dx        # 引手の反対側へ滑る
    root["open_dx"] = dx
    root["door"] = 1
    # 開けるアニメーション (Blender 用。ビューアは open_dx を使って自分で動かす)
    x0 = closed_loc[0]
    root.location.x = x0
    root.keyframe_insert("location", index=0, frame=frames[0])
    root.location.x = x0 + dx
    root.keyframe_insert("location", index=0, frame=frames[1])
    root.location.x = x0
    act = root.animation_data.action
    act.name = name + "_Open"
    try:
        for fcu in act.fcurves:
            for kp in fcu.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.easing = 'EASE_IN_OUT'
    except Exception:
        pass
    return root

def build_track_mesh(M, name, x0, x1, y_wall=0.0, dir_y=1):
    """鴨居 (上の溝付き木) と 敷居の V レール。x0..x1 = 戸が閉まった位置から開いた位置まで。
    y_wall = 壁の面, dir_y = 廊下側の向き"""
    part = dc.Part(['header', 'alu', 'recess'])
    ya, yb = sorted((y_wall, y_wall + dir_y * TRACK_D))
    fc.uv_box(part, x0, x1, ya, yb, HEADER_Z0, HEADER_Z1, 'header', bevel=0.003, uv_fn=_grain_h)
    # 鴨居の溝が下から少し見える (暗い帯)
    ym = y_wall + dir_y * DOOR_Y
    fc.uv_box(part, x0 + 0.005, x1 - 0.005, ym - 0.021, ym + 0.021, HEADER_Z0 - 0.0006, HEADER_Z0, 'recess', bevel=0)
    # 敷居: アルミの平板 + V レール
    ya, yb = sorted((y_wall + dir_y * 0.008, y_wall + dir_y * 0.062))
    fc.uv_box(part, x0, x1, ya, yb, 0.0, 0.004, 'alu', bevel=0.0015)
    fc.uv_box(part, x0, x1, ym - 0.004, ym + 0.004, 0.004, 0.011, 'alu', bevel=0.003)
    return dc.finish(part, name, M)


# =====================================================================
#  単体のショーケース
# =====================================================================
def build_showcase():
    scene = bpy.data.scenes.new("Door_Showcase")
    bpy.context.window.scene = scene if bpy.context.window else None
    coll = bpy.data.collections.new("Sliding_Door")
    scene.collection.children.link(coll)
    M = door_materials()
    # 壁の切れ端 (開口 1000 x 2100) と床
    wall = dc.mat_textured("Showcase_Wall", color=(0.90, 0.88, 0.84), rough_val=0.85)
    floor = dc.mat_textured("Showcase_Floor", color=(0.55, 0.55, 0.52), rough_val=0.5)
    M2 = dict(M, wall=wall, floor=floor)
    part = dc.Part(['wall', 'floor'])
    fc.uv_box(part, -2.2, -0.5, -0.15, 0.0, 0, 3.0, 'wall', bevel=0)
    fc.uv_box(part, 0.5, 2.6, -0.15, 0.0, 0, 3.0, 'wall', bevel=0)
    fc.uv_box(part, -0.5, 0.5, -0.15, 0.0, 2.1, 3.0, 'wall', bevel=0)
    fc.uv_box(part, -3, 3, -2, 3, -0.02, 0, 'floor', bevel=0)
    wo = bpy.data.objects.new("Showcase_Wall", dc.finish(part, "Showcase_Wall", M2)); coll.objects.link(wo)
    tr = bpy.data.objects.new("Door_Track", build_track_mesh(M, "Door_Track", -0.56, 1.62)); coll.objects.link(tr)
    d = build_door(M, coll, "Door", (0.0, DOOR_Y, DOOR_Z0), lead=-1)
    scene.frame_set(12)          # 半分開いた状態
    # 照明・カメラ
    w = bpy.data.worlds.new("Door_World"); scene.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.75, 0.80, 0.85, 1)
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    ld = bpy.data.lights.new("Key", 'AREA'); ld.energy = 400; ld.size = 2.0
    lo = bpy.data.objects.new("Key", ld); lo.location = (1.8, 2.5, 2.6); coll.objects.link(lo)
    lo.rotation_euler = (Vector((0, 0, 1.0)) - lo.location).to_track_quat('-Z', 'Y').to_euler()
    cd = bpy.data.cameras.new("Camera"); cd.lens = 35
    cam = bpy.data.objects.new("Camera", cd); coll.objects.link(cam)
    cam.location = (1.9, 2.9, 1.45)
    cam.rotation_euler = (Vector((0.15, 0.0, 1.05)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = cam
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 128
    scene.cycles.use_denoising = True
    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        pass
    return scene

if __name__ == "__main__":
    build_showcase()
    print("Sliding door built.")
