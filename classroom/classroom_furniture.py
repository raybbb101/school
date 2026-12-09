"""
教室に生徒用の机と椅子 (6列 x 6行 = 36組) を並べる — Blender Python script

使い方: このファイルを classroom.py と同じフォルダに置き、desk_chair.py は ../desk_chair/ (または同じフォルダ) に置いて Run Script。
  1) classroom.py で教室 (Normal / Twilight の2シーン) を作り
  2) desk_chair.py の机・椅子を 36 組並べる (メッシュは1つを共有 = リンク複製なので軽い)
  3) 床をフローリングのテクスチャに置き換え
  4) ../front_and_ceiling/front_and_ceiling.py で黒板・時計・教卓・エアコン・蛍光灯を追加
  5) 天井の面光源を撤去し、写真用カメラを追加

向き: 窓 (-Y 側) が生徒の左手になるように、生徒は -X (前の黒板側) を向く。
"""
import bpy
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair")):   # desk_chair.py は ../desk_chair/ か同じフォルダ
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ---- 1) 教室
exec(compile(open(os.path.join(HERE, "classroom.py"), encoding="utf-8").read(), "classroom.py", "exec"))

# ---- 2) 机と椅子
import importlib
import desk_chair as dc
importlib.reload(dc)
from mathutils import Vector

ROWS, COLS = 6, 6
ROW_X0, ROW_PITCH = -2.15, 1.05      # 1列目の机の中心 X と 前後の間隔
COL_Y0, COL_PITCH = -2.90, 1.16      # 窓側の列の中心 Y と 左右の間隔
SEED = 7

mats = dc.make_materials()
desk_me = dc.build_desk_mesh(mats)
chair_me = dc.build_chair_mesh(mats)

ROOM_COLL = bpy.data.collections["Room"]
furn = bpy.data.collections.new("Furniture")
ROOM_COLL.children.link(furn)       # Room は両シーンにリンク済みなので自動的に両方に出る

rng = random.Random(SEED)
for i in range(ROWS):
    for j in range(COLS):
        x = ROW_X0 + i * ROW_PITCH
        y = COL_Y0 + j * COL_PITCH
        rot = math.radians(90 + rng.gauss(0, 0.8))
        d = bpy.data.objects.new(f"Desk_{i+1}-{j+1}", desk_me)
        d.location = (x + rng.uniform(-0.015, 0.015), y + rng.uniform(-0.015, 0.015), 0)
        d.rotation_euler = (0, 0, rot)
        furn.objects.link(d)
        # 椅子: 机の後ろ (+X)。引き出し具合と向きを少しずつばらつかせる
        pull = rng.choice([0.20, 0.24, 0.28, 0.32, 0.38])
        crot = math.radians(90 + rng.gauss(0, 3.5))
        c = bpy.data.objects.new(f"Chair_{i+1}-{j+1}", chair_me)
        c.location = (x + pull + 0.02, y + rng.uniform(-0.04, 0.04), 0)
        c.rotation_euler = (0, 0, crot)
        furn.objects.link(c)

# ---- 3) 床をフローリングに (上面に UV を付けてテクスチャを貼る)
floor = bpy.data.objects["Floor"]
fme = floor.data
if not fme.uv_layers:
    fme.uv_layers.new(name="UVMap")
uvl = fme.uv_layers[0]
for poly in fme.polygons:
    for li in poly.loop_indices:
        co = fme.vertices[fme.loops[li].vertex_index].co + floor.location
        n = poly.normal
        if abs(n.z) > 0.5:
            uvl.data[li].uv = (co.x / 1.8, co.y / 1.8)
        else:
            uvl.data[li].uv = ((co.x + co.y) / 1.8, co.z / 1.8)
fme.materials.clear()
fme.materials.append(dc.wood_floor_material("Classroom_Floor", span=1.8))

# ---- 4) 黒板・時計・教卓・エアコン・蛍光灯 (front_and_ceiling.py)
for _p in (os.path.join(HERE, "..", "front_and_ceiling"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import front_and_ceiling as fc
importlib.reload(fc)
fixtures = bpy.data.collections.new("Fixtures")
ROOM_COLL.children.link(fixtures)
fc.build_front_and_ceiling(fixtures, mats, scenes={"Normal": bpy.data.scenes["Normal"], "Twilight": bpy.data.scenes["Twilight"]})

# ---- 5) 天井の大きな面光源は撤去 (蛍光灯は消灯)。光は窓からの日差しと空だけ
for o in [o for o in bpy.data.objects if o.name.startswith("Ceiling_Light_")]:
    bpy.data.objects.remove(o)
bpy.data.scenes["Normal"].view_settings.exposure = 0.9
bpy.data.scenes["Twilight"].view_settings.exposure = 0.4

# 写真用カメラ (両シーン): 最後列の窓側から前を見る目線の高さ
for sc in (bpy.data.scenes["Normal"], bpy.data.scenes["Twilight"]):
    cd = bpy.data.cameras.new(f"Camera_Photo_{sc.name}")
    cd.lens = 28
    cd.dof.use_dof = True
    cd.dof.aperture_fstop = 5.6
    cd.dof.focus_distance = 2.6
    cam = bpy.data.objects.new(cd.name, cd)
    cam.location = (4.05, -3.45, 1.25)
    tgt = Vector((-0.8, -0.2, 0.75))
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.collection.children[f"Lighting_{'Normal' if sc.name == 'Normal' else 'Twilight'}"].objects.link(cam)
    sc.camera = cam
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 256
    sc.cycles.use_denoising = True
    sc.cycles.sample_clamp_indirect = 4.0     # ホタル (白い点) 対策
    sc.cycles.blur_glossy = 1.0

print("Classroom furnished: %d desks + %d chairs" % (ROWS * COLS, ROWS * COLS))
