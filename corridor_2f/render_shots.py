"""school_2f.blend の写真 (Cycles)。 python render_shots.py school_2f.blend out_dir [WxH] [spp] [Camera名,...]
カメラ名の後ろに @Twilight を付けると黄昏のシーンで, #60 を付けるとそのフレーム (エレベーターの戸が開いている所) で撮る。"""
import bpy, os, sys
a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
blend, out = a[0], a[1]
res = a[2] if len(a) > 2 else "1280x720"
spp = int(a[3]) if len(a) > 3 else 128
shots = a[4].split(",") if len(a) > 4 else ["Camera_Stair_Foot", "Camera_Stair_Landing", "Camera_Stair_Top", "Camera_Corridor_2F",
                                             "Camera_Elevator_Hall#60", "Camera_Elevator_Inside#60", "Camera_Stair_Landing@Twilight"]
bpy.ops.wm.open_mainfile(filepath=blend)
os.makedirs(out, exist_ok=True)
for s in shots:
    frame = 1
    if "#" in s:
        s, f = s.split("#"); frame = int(f)
    scn = "Normal"
    if "@" in s:
        s, scn = s.split("@")
    sc = bpy.data.scenes[scn]
    cam = bpy.data.objects[s]
    if cam.name not in sc.objects:
        sc.collection.objects.link(cam)
    sc.camera = cam
    sc.frame_set(frame)
    w, h = map(int, res.split("x"))
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = spp
    sc.cycles.use_denoising = True
    sc.render.filepath = os.path.join(out, f"render_{s.replace('Camera_', '').lower()}{'_' + scn.lower() if scn != 'Normal' else ''}.png")
    bpy.ops.render.render(write_still=True, scene=sc.name)
    print("saved", sc.render.filepath, flush=True)
