"""
2 階の廊下 — Blender Python script (Blender 4.2 以降 / 5.x)

1 階の廊下 (../corridor/corridor.py) とほぼ同じものを、階高 3.20 m 上に作る。
1 階の部品を作る関数をそのまま使い、違うところだけ足したり直したりする:
  ・オブジェクト名・メッシュ名の頭に "F2_" (1 階のものを上書きしないように)
  ・床はスラブ無しの P タイルだけ (1 階の天井のスラブの上に乗る)
  ・南側 (1 階では教室の北の壁) は、2 階の教室はまだ無いので本物の壁を立てて、
    閉まった引き戸 (すりガラス, 開かない) と 教室札「2年1組」を付ける
  ・階段の所 (X 14.05..18.40) は階段室 (../stairs/stairs.py) が来るので空きの土間は無し

座標は 1 階と同じ (Z 上, 原点 = 教室の床の中心)。2 階の床 = Z 3.20。
ここの build_corridor_2f() は ./school_2f.py から呼ぶ。
"""
import bpy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling"),
           os.path.join(HERE, "..", "sliding_door"), os.path.join(HERE, "..", "corridor"), os.path.join(HERE, "..", "stairs")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import desk_chair as dc
import sliding_door as sd
import corridor as cr

FLOOR_H = 3.20
PFX = "F2_"


class _Builder2F(cr.Builder):
    def obj(self, name, me, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
        return super().obj(name if name.startswith(PFX) else PFX + name, me, loc, rot, parent)


def frosted_glass():
    m = bpy.data.materials.get("Door_Glass_Frosted")
    if m:
        return m
    m, nt, b = dc._principled("Door_Glass_Frosted")
    b.inputs["Base Color"].default_value = (0.90, 0.92, 0.92, 1)
    b.inputs["Roughness"].default_value = 0.45
    if "Transmission Weight" in b.inputs:
        b.inputs["Transmission Weight"].default_value = 0.6
    return m


def build_corridor_2f(parent_coll=None, z=FLOOR_H):
    coll = bpy.data.collections.new("Corridor_2F")
    (parent_coll or bpy.context.scene.collection).children.link(coll)
    import stairs
    with stairs.keep_images():
        M = cr.corridor_materials()
    B = _Builder2F(coll, M)
    orig = (dc.finish, dict(cr.FUTURE), cr.CLASS_PLATE)
    dc.finish = lambda part, name, mats: orig[0](part, name if name.startswith(PFX) else PFX + name, mats)
    cr.FUTURE.pop("FutureRoom_Stairs", None)
    cr.CLASS_PLATE = "2年1組"
    try:
        cr.build_structure(B)
        # 床: スラブ無し (1 階の天井のスラブの上に P タイル 4 mm)
        fl = bpy.data.objects[PFX + "Corridor_Floor"]
        p = dc.Part(['floor'])
        cr.ub(p, cr.CX0, cr.CX1, cr.CY0, cr.CY1, 0.0, 0.004, 'floor', bevel=0, uv_fn=cr.world_uv(1.2))
        old = fl.data
        fl.data = dc.finish(p, PFX + "Corridor_Floor_Tile", M)
        bpy.data.meshes.remove(old)
        # 南の壁 (2 階の教室の北の壁。廊下側の面には 1 階と同じ腰壁などが付く)
        p = dc.Part(['wall'])
        xa, xb = cr.GRID[1] + cr.COL_W / 2, cr.GRID[2] - cr.COL_W / 2
        cr.ub(p, xa, xb, cr.CY0 - 0.155, cr.CY0, 0.0, cr.H, 'wall', bevel=0, uv_fn=cr.world_uv(1.0))
        B.done("Corridor_S_Wall", p)
        cr.build_classroom_side(B)
        cr.build_ceiling_items(B)
        cr.build_sink(B)
        cr.build_hydrant(B)
        cr.build_extinguisher(B)
        cr.build_posters(B)
        # 引き戸 (閉めたまま, すりガラス)
        fg = frosted_glass()
        for k, (dx, lead) in enumerate(zip(cr.DOOR_X, cr.DOOR_LEAD)):
            name = PFX + ("Door_Front" if k == 0 else "Door_Back")
            d = sd.build_door(M, coll, name, (dx, cr.CY0 + sd.DOOR_Y, sd.DOOR_Z0), lead=lead, open_dx=cr.OPEN_DX)
            if "door" in d.keys():
                del d["door"]
            d["door_closed"] = 1
            for ch in d.children:
                if ch.name.endswith("_Glass"):
                    ch.data.materials.clear()
                    ch.data.materials.append(fg)
            B.objs.extend([d] + list(d.children))
    finally:
        dc.finish = orig[0]
        cr.FUTURE.clear(); cr.FUTURE.update(orig[1])
        cr.CLASS_PLATE = orig[2]
    for o in B.objs:
        if o.parent is None:
            o.location.z += z
    return coll
