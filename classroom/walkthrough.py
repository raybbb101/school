"""
教室ウォークスルー動画 — Blender Python script

3Dビューの「写真モード」で床に赤ペンで引いたルート (Claude に送られた JSON) を、
目の高さ 1.5m で歩く動画にする。

使い方 (コマンドライン):
  blender -b classroom.blend -P walkthrough.py -- route.json out_dir [--res 1280x720] [--samples 32] [--preview]
  python3 walkthrough.py route.json out_dir ...      (pip の bpy でも可。classroom.blend は同じフォルダから開く)

route.json: {"route": [[x, y], ...] (Blender 座標, m), "mode": "day" | "twilight"}
出力: out_dir/frames/####.png と out_dir/walk.mp4 (ffmpeg があれば)
"""
import bpy
import json
import math
import os
import shutil
import subprocess
import sys
from mathutils import Vector, Matrix

EYE = 1.50          # 目の高さ (m)
SPEED = 1.1         # 歩く速さ (m/s) — ゆっくりめの普通歩き
FPS = 24
HOLD = 0.6          # 最初と最後に立ち止まる秒数
LOOK_AHEAD = 0.9    # 進行方向を決めるための先読み (m)
BOB = 0.008         # 歩くときの上下の揺れ (m)


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    route_file, out = a[0], a[1]
    opt = {"res": "1280x720", "samples": "32", "preview": False}
    i = 2
    while i < len(a):
        if a[i] == "--preview":
            opt["preview"] = True; i += 1
        else:
            opt[a[i][2:]] = a[i + 1]; i += 2
    return route_file, out, opt


def chaikin(pts, n=3):
    """角を丸める (手描きの線をなめらかに)"""
    for _ in range(n):
        out = [pts[0]]
        for a, b in zip(pts[:-1], pts[1:]):
            out += [a * 0.75 + b * 0.25, a * 0.25 + b * 0.75]
        out.append(pts[-1])
        pts = out
    return pts


def resample(pts, step):
    out, acc, i = [pts[0]], 0.0, 1
    cum = [0.0]
    for a, b in zip(pts[:-1], pts[1:]):
        cum.append(cum[-1] + (b - a).length)
    L = cum[-1]
    def at(s):
        nonlocal i
        while i < len(cum) - 1 and cum[i] < s:
            i += 1
        a, b = pts[i - 1], pts[i]
        seg = cum[i] - cum[i - 1]
        k = 0 if seg == 0 else (s - cum[i - 1]) / seg
        return a.lerp(b, max(0, min(1, k)))
    return at, L


def main():
    route_file, out, opt = args()
    rec = json.load(open(route_file, encoding="utf-8"))
    if not bpy.data.objects.get("Floor"):
        here = os.path.dirname(os.path.abspath(__file__))
        bpy.ops.wm.open_mainfile(filepath=os.path.join(here, "classroom.blend"))
    sc = bpy.data.scenes["Twilight" if rec.get("mode") == "twilight" else "Normal"]
    if bpy.context.window:
        bpy.context.window.scene = sc

    raw = [Vector((x, y, 0)) for x, y in rec["route"]]
    pts = chaikin(raw, 3)
    at, L = resample(pts, 0.02)

    # 速度: 最初と最後はゆっくり (加速・減速 0.8 秒)
    acc_t = 0.8
    T_move = L / SPEED + acc_t
    n_hold = int(HOLD * FPS)
    n_move = max(2, int(T_move * FPS))
    def s_of(t):          # t: 0..T_move -> 距離
        v = SPEED
        if T_move <= 2 * acc_t:
            return L * (0.5 - 0.5 * math.cos(math.pi * t / T_move))
        if t < acc_t:
            return v * t * t / (2 * acc_t)
        if t > T_move - acc_t:
            r = T_move - t
            return L - v * r * r / (2 * acc_t)
        return v * (t - acc_t / 2)

    cd = bpy.data.cameras.new("Camera_Walk")
    cd.lens = 24
    cd.clip_start = 0.05
    cam = bpy.data.objects.new("Camera_Walk", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    frames = []
    for f in range(n_hold):
        frames.append(0.0)
    for f in range(n_move):
        frames.append(min(L, s_of(f / FPS)))
    for f in range(n_hold):
        frames.append(L)

    look = None
    for fi, s in enumerate(frames):
        p = at(s)
        a, b = at(max(0, s - LOOK_AHEAD * 0.3)), at(min(L, s + LOOK_AHEAD))
        d = (b - a)
        d = d.normalized() if d.length > 1e-4 else (look or Vector((-1, 0, 0)))
        look = d if look is None else look.lerp(d, 0.12).normalized()
        walking = 0 < s < L
        bob = BOB * math.sin(2 * math.pi * 1.8 * fi / FPS) if walking else 0.0
        loc = Vector((p.x, p.y, EYE + bob))
        tgt = loc + Vector((look.x, look.y, -0.10))
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat('-Z', 'Y').to_euler()
        cam.keyframe_insert("location", frame=fi + 1)
        cam.keyframe_insert("rotation_euler", frame=fi + 1)

    sc.frame_start, sc.frame_end = 1, len(frames)
    sc.render.fps = FPS
    w, h = (int(v) for v in opt["res"].split("x"))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = int(opt["samples"])
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.sample_clamp_indirect = 4.0
    sc.render.use_persistent_data = True      # フレーム間でデータを使い回して速く
    fdir = os.path.join(out, "frames")
    os.makedirs(fdir, exist_ok=True)
    sc.render.image_settings.file_format = 'PNG'
    sc.render.filepath = os.path.join(fdir, "####")
    if opt["preview"]:
        sc.frame_step = 12
    print(f"route {L:.2f} m, {len(frames)} frames ({len(frames)/FPS:.1f} s)", flush=True)
    bpy.ops.render.render(animation=True, scene=sc.name)

    if not opt["preview"] and shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", os.path.join(fdir, "%04d.png"),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart",
                        os.path.join(out, "walk.mp4")], check=True)
        print("VIDEO", os.path.join(out, "walk.mp4"))


main()
