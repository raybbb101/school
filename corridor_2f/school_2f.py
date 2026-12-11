"""
学校の 1 階 + 階段 + 2 階の廊下 (+ エレベーター) を組み立てる — Blender Python script

使い方:
  blender -b -P school_2f.py -- [school_corridor.blend] [out_dir]
  (bpy モジュールなら  python school_2f.py [school_corridor.blend] [out_dir])
  -> out_dir/school_2f.blend   (教室 + 1 階の廊下 + 階段室 + 2 階の廊下 + エレベーター。元の .blend は書き換えない)
     out_dir/stairs_school.glb (階段室だけ。ビューア用)
     out_dir/corridor_2f.glb   (2 階の廊下だけ。ビューア用)
     out_dir/elevator.glb      (エレベーターだけ。ビューア用, ../elevator/elevator.py がある時)
  ビューア用の .glb は、1 階の廊下 (corridor.glb) と同じ名前の材質の画像を 4x4 の小さい画像にして書き出す
  (ビューアが 1 階の材質を名前で使い回すので、同じ画像を二度ダウンロードしない)。

階段室の位置: 1 階の廊下の南側の空き FutureRoom_Stairs (X 14.05..18.40)。
  内のり X 14.20..18.25, 北の端 Y 4.00 (教室の北の壁の面と同じ), 南の壁の内側 Y -0.52。
"""
import bpy
import json
import math
import os
import struct
import sys
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling"),
           os.path.join(HERE, "..", "sliding_door"), os.path.join(HERE, "..", "corridor"),
           os.path.join(HERE, "..", "stairs"), os.path.join(HERE, "..", "elevator")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import stairs
import corridor_2f as c2

STAIR_ORIGIN = (14.20, 4.00, 0.0)


def glb_material_names(path):
    with open(path, "rb") as f:
        f.read(12)
        ln, _ = struct.unpack("<II", f.read(8))
        js = json.loads(f.read(ln))
    return {m.get("name") for m in js.get("materials", [])}


def export_light(objs, path, shared):
    """objs を .glb に。shared の材質の画像は 4x4 に差し替えて書き出す (書き出した後で元に戻す)"""
    tiny = {}
    def tiny_img(non_color):
        k = "_tiny_nc" if non_color else "_tiny"
        if k not in tiny:
            im = bpy.data.images.get(k) or bpy.data.images.new(k, 4, 4, alpha=False, is_data=non_color)
            if non_color:
                im.colorspace_settings.name = 'Non-Color'
            tiny[k] = im
        return tiny[k]
    swaps = []
    mats = {s.material for o in objs if o.type == 'MESH' for s in o.material_slots if s.material}
    for m in mats:
        if m.name in shared and m.node_tree:
            for nd in m.node_tree.nodes:
                if nd.type == 'TEX_IMAGE' and nd.image:
                    swaps.append((nd, nd.image))
                    nd.image = tiny_img(nd.image.colorspace_settings.name == 'Non-Color')
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        if o.name in bpy.context.view_layer.objects:
            o.select_set(True)
    try:
        bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', use_selection=True, export_apply=True,
                                  export_extras=True, export_animations=False, export_yup=True,
                                  export_image_format='JPEG', export_jpeg_quality=88)
    finally:
        for nd, im in swaps:
            nd.image = im
        for im in tiny.values():
            bpy.data.images.remove(im)


def add_cameras(coll):
    """写真用のカメラ (Blender の座標)"""
    cams = {
        "Camera_Stair_Foot": ((13.2, 6.4, 1.55), (16.0, 2.4, 1.35)),        # 1 階の廊下から階段の上り口
        "Camera_Stair_Landing": ((15.2, 0.3, 3.15), (17.4, 3.6, 2.6)),      # 踊り場の上から 2 階へ
        "Camera_Stair_Top": ((17.6, 5.8, 4.75), (15.3, 1.0, 2.0)),          # 2 階から見下ろす
        "Camera_Corridor_2F": ((-12.6, 5.5, 4.75), (0.0, 5.4, 4.45)),       # 2 階の廊下
        "Camera_Elevator_Hall": ((8.3, 5.0, 1.55), (9.3, 7.0, 1.45)),       # 1 階のエレベーター乗り場
        "Camera_Elevator_Inside": ((9.0, 8.35, 1.6), (9.4, 7.1, 1.15)),     # かごの中
    }
    out = []
    for name, (pos, tgt) in cams.items():
        cd = bpy.data.cameras.get(name) or bpy.data.cameras.new(name)
        cd.lens = 20
        o = bpy.data.objects.get(name) or bpy.data.objects.new(name, cd)
        if o.name not in coll.objects:
            coll.objects.link(o)
        o.location = pos
        o.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
        out.append(o)
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    src = argv[0] if len(argv) > 0 else os.path.join(HERE, "..", "corridor", "school_corridor.blend")
    out = argv[1] if len(argv) > 1 else HERE
    corridor_glb = os.path.join(os.path.dirname(os.path.abspath(src)), "corridor.glb")
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
    room = bpy.data.collections.get("Room")
    spec = stairs.StairSpec(levels=2)
    st = stairs.build_stairwell(spec, STAIR_ORIGIN, "Stair", room)
    f2 = c2.build_corridor_2f(room)
    el = None
    try:
        import elevator
        el = elevator.build_elevator(room)
    except ImportError:
        pass
    add_cameras(room)
    for sc in bpy.data.scenes:
        sc.frame_set(1)
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "school_2f.blend"), compress=True, copy=False)
    shared = glb_material_names(corridor_glb) if os.path.exists(corridor_glb) else set()
    export_light(list(st.all_objects), os.path.join(out, "stairs_school.glb"), shared)
    export_light(list(f2.all_objects), os.path.join(out, "corridor_2f.glb"), shared)
    if el is not None:
        export_light(list(el.all_objects), os.path.join(out, "elevator.glb"), shared)
    print("School 2F built ->", out)


if __name__ == "__main__":
    main()
