"""
教室の前面と天井の備品 — Blender Python script
  黒板 (チョーク受け・チョーク・黒板消し付き), 黒板の上の掛け時計, 教卓 (出席簿付き),
  天井カセット形エアコン 2台, 逆富士形の蛍光灯 12台

desk_chair.py の部品関数 (Part / slab / box_plate / pipe / lathe / finish) と numpy テクスチャを使う。
classroom_furniture.py から build_front_and_ceiling(collection, scenes) として呼ぶ。

座標 (教室と同じ): Z 上, 原点 = 床の中心, 前の壁 (黒板側) = 西 X = -4.5, 天井 Z = 3.0
実寸:
  黒板     3600 x 1200 mm, 下端 床から 850 mm, アルミ枠 35 mm, チョーク受け 奥行き 100 mm
  時計     φ300 mm, 中心 床から 2470 mm
  教卓     1100 x 600 mm, 高さ 900 mm
  エアコン 4方向天井カセット形 パネル 950 x 950 mm
  蛍光灯   逆富士形 FL40 x 2灯, 1250 mm
"""
import bpy
import bmesh
import math
import numpy as np
from mathutils import Vector, Matrix
import desk_chair as dc

ROOM_HX, ROOM_HY, ROOM_H = 4.5, 4.0, 3.0


# =====================================================================
#  テクスチャ
# =====================================================================
def blackboard_maps(name, W=2048, H=1024, seed=500):
    """黒板 (緑) — 消し跡のチョークの粉、下の方ほど粉が多い"""
    rng = np.random.default_rng(seed)
    base = np.array((0.165, 0.285, 0.235))
    v = np.linspace(0, 1, H)[:, None] * np.ones((1, W))            # 0 = 下端
    # 黒板消しで横に拭いた跡 (横長の帯) + 大きなムラ
    strokes = dc.fnoise(H, W, 10, 260, seed) * 0.6 + dc.fnoise(H, W, 40, 500, seed + 1) * 0.4
    blot = dc.fnoise(H, W, 120, 180, seed + 2)
    dust = np.clip(0.10 + 0.05 * strokes + 0.05 * blot + 0.10 * np.exp(-v * 7), 0, 0.32)
    # うっすら残った字の消し跡 (短い横線のかたまり)
    ghost = np.zeros((H, W))
    for _ in range(60):
        cx, cy = rng.uniform(0.08, 0.92) * W, rng.uniform(0.3, 0.9) * H
        for _k in range(rng.integers(4, 10)):
            x0 = int(cx + rng.normal(0, 40)); y0 = int(cy + rng.normal(0, 25))
            L = int(rng.uniform(15, 55)); ang = rng.normal(0, 0.9)
            t = np.linspace(0, 1, L * 2)
            xs = (x0 + np.cos(ang) * L * t).astype(int) % W
            ys = (y0 + np.sin(ang) * L * t).astype(int) % H
            np.maximum.at(ghost, (ys, xs), rng.uniform(0.3, 1.0))
    gk = np.fft.fft2(ghost) * np.exp(-2 * np.pi ** 2 * ((np.fft.fftfreq(H)[:, None] * 2.5) ** 2 + (np.fft.fftfreq(W)[None, :] * 4) ** 2))
    ghost = np.clip(np.real(np.fft.ifft2(gk)) * 2.5, 0, 1)
    dust = np.clip(dust + ghost * 0.10, 0, 0.4)
    chalk = np.array((0.80, 0.82, 0.78))
    alb = base * (1 - dust[..., None]) + chalk * dust[..., None]
    alb *= (1 + 0.03 * dc.fnoise(H, W, 2, 2, seed + 3))[..., None]
    rough = np.clip(0.82 + 0.06 * dust + 0.03 * dc.fnoise(H, W, 3, 3, seed + 4), 0.6, 0.95)
    nrm = dc.normal_from_height(dc.fnoise(H, W, 1.2, 1.2, seed + 5) * 0.4, 0.5)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))


def grille_maps(name, size=512, slats=78, seed=520):
    """エアコン吸込口のグリル (平行なスリット)"""
    H = W = size
    x = (np.arange(W)[None, :] / W * slats) % 1.0 * np.ones((H, 1))
    slot = ((x > 0.25) & (x < 0.55)).astype(float)
    alb = np.ones((H, W, 3)) * 0.90 * (1 - 0.45 * slot[..., None])
    alb *= (1 - 0.04 * np.clip(dc.fnoise(H, W, 60, 60, seed), 0, None))[..., None]     # うっすらホコリ
    hgt = -slot * 1.0
    nrm = dc.normal_from_height(hgt, 2.0)
    return dc.to_image(name + "_albedo", alb), dc.to_image(name + "_normal", nrm, True, fmt='PNG')


def make_front_materials(desk_mats):
    M = dict(desk_mats)
    ba, br, bn = blackboard_maps("Blackboard_Green")
    M['board'] = dc.mat_textured("Blackboard_Green", ba, br, bn, normal_strength=0.3)
    pr, pn = dc.paint_maps("Front_Paint", 512, 530)
    M['alu'] = dc.mat_textured("Aluminium_Anodized", color=(0.74, 0.75, 0.76), rough_val=0.38, nrm=pn,
                               normal_strength=0.15, metallic=0.85)
    M['chalk_w'] = dc.mat_textured("Chalk_White", color=(0.92, 0.91, 0.87), rough_val=0.95, specular=0.3)
    M['chalk_y'] = dc.mat_textured("Chalk_Yellow", color=(0.95, 0.85, 0.30), rough_val=0.95, specular=0.3)
    M['chalk_r'] = dc.mat_textured("Chalk_Red", color=(0.88, 0.30, 0.28), rough_val=0.95, specular=0.3)
    M['eraser'] = dc.mat_textured("Eraser_Body", color=(0.10, 0.16, 0.30), rough_val=0.6)
    M['felt'] = dc.mat_textured("Eraser_Felt", color=(0.55, 0.55, 0.53), rough_val=1.0, specular=0.2)
    M['clock_case'] = dc.mat_textured("Clock_Case", color=(0.90, 0.90, 0.88), rough_val=0.35)
    M['clock_face'] = dc.mat_textured("Clock_Face", color=(0.95, 0.95, 0.93), rough_val=0.6)
    M['ink'] = dc.mat_textured("Clock_Ink", color=(0.03, 0.03, 0.03), rough_val=0.5)
    M['hand_red'] = dc.mat_textured("Clock_Second", color=(0.75, 0.05, 0.04), rough_val=0.4)
    wa, wr, wn = dc.wood_maps("TeacherDesk_Wood", 1024, (0.66, 0.48, 0.31), (0.50, 0.34, 0.20), 30, 540,
                              wear=0.8, warp_amt=0.5)
    M['td_wood'] = dc.mat_textured("TeacherDesk_Wood", wa, wr, wn, normal_strength=0.3)
    M['td_dark'] = dc.mat_textured("TeacherDesk_Plinth", color=(0.12, 0.10, 0.09), rough_val=0.6)
    M['book'] = dc.mat_textured("Attendance_Book", color=(0.10, 0.17, 0.33), rough_val=0.7)
    M['paper'] = dc.mat_textured("Paper_Edge", color=(0.90, 0.89, 0.85), rough_val=0.9)
    ga, gn = grille_maps("AC_Grille")
    M['ac_white'] = dc.mat_textured("AC_Panel", color=(0.90, 0.90, 0.88), rough_val=0.45)
    M['ac_grille'] = dc.mat_textured("AC_Grille", alb=ga, nrm=gn, rough_val=0.55, normal_strength=0.6)
    M['ac_dark'] = dc.mat_textured("AC_Outlet", color=(0.10, 0.10, 0.10), rough_val=0.7)
    M['fixture'] = dc.mat_textured("Fixture_WhitePaint", color=(0.92, 0.92, 0.90), rough=pr, rough_val=0.4)
    M['tube'] = dc.mat_textured("Fluorescent_Tube", color=(0.94, 0.94, 0.92), rough_val=0.3)
    M['socket'] = dc.mat_textured("Tube_Socket", color=(0.85, 0.85, 0.82), rough_val=0.5)
    return M


# =====================================================================
#  形状ヘルパー
# =====================================================================
def uv_box(part, x0, x1, y0, y1, z0, z1, key, bevel=0.001, uv_scale=1.0, uv_fn=None, segs=2):
    """直方体 (面取り付き)。uv_fn(co, axis) -> (u, v) で UV を指定 (無ければ投影 / uv_scale m で1枚)"""
    bm, uv = part.new_tmp()
    vs = [bm.verts.new((x, y, z)) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    F = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    for f in F:
        bm.faces.new([vs[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(x1 - x0, y1 - y0, z1 - z0) * 0.45),
                        segments=segs, profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.normal_update()
    k = part.mi(key)
    for f in bm.faces:
        f.material_index = k
        ax = max(range(3), key=lambda i: abs(f.normal[i]))
        for l in f.loops:
            c = l.vert.co
            if uv_fn:
                l[uv].uv = uv_fn(c, ax)
            else:
                p = (c.y, c.z) if ax == 0 else ((c.x, c.z) if ax == 1 else (c.x, c.y))
                l[uv].uv = (p[0] / uv_scale, p[1] / uv_scale)
    part.merge(bm)


def text_into(part, body, size, key, matrix, font_body=None):
    """Blender 標準フォントの文字をメッシュにして足す (時計の数字)"""
    cu = bpy.data.curves.new("_txt", 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x, cu.align_y = 'CENTER', 'CENTER'
    cu.extrude = 0.0003
    if font_body:
        cu.font = font_body
    ob = bpy.data.objects.new("_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    bm.loops.layers.uv.new("UVMap")
    k = part.mi(key)
    for f in bm.faces:
        f.material_index = k
    bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    part.merge(bm)


# =====================================================================
#  黒板 (ローカル: X = 壁から部屋へ, Y = 壁沿い, Z = 床から)
# =====================================================================
BB_W, BB_H, BB_Z0 = 3.60, 1.20, 0.85
FR = 0.035          # アルミ枠の見付け
FR_D = 0.030        # 枠の出

def build_blackboard_mesh(M):
    part = dc.Part(['board', 'alu', 'chalk_w', 'chalk_y', 'chalk_r', 'eraser', 'felt'])
    hw, z0, z1 = BB_W / 2, BB_Z0, BB_Z0 + BB_H
    # 盤面 (枠の内側, 枠より 10mm 奥)
    def board_uv(c, ax):
        return ((c.y + hw) / BB_W, (c.z - z0) / BB_H)
    uv_box(part, 0.0, 0.020, -hw + 0.01, hw - 0.01, z0 + 0.01, z1 - 0.01, 'board', bevel=0.0, uv_fn=board_uv)
    # アルミ枠 (上・左右)
    uv_box(part, 0.0, FR_D, -hw, hw, z1 - FR, z1, 'alu', bevel=0.003)
    for s in (-1, 1):
        y0, y1 = (s * hw - FR, s * hw) if s > 0 else (-hw, -hw + FR)
        uv_box(part, 0.0, FR_D, y0, y1, z0, z1 - FR + 0.001, 'alu', bevel=0.003)
    # チョーク受け (下枠と一体のアルミ押出し): 底板 + 前の立ち上がり + 背板
    uv_box(part, 0.0, 0.020 + 0.004, -hw, hw, z0 - 0.002, z0 + 0.012, 'alu', bevel=0.002)
    uv_box(part, 0.0, 0.105, -hw, hw, z0 - 0.050, z0 - 0.044, 'alu', bevel=0.002)
    uv_box(part, 0.097, 0.105, -hw, hw, z0 - 0.050, z0 - 0.018, 'alu', bevel=0.002)
    uv_box(part, 0.0, 0.006, -hw, hw, z0 - 0.050, z0, 'alu', bevel=0.001)
    for s in (-1, 1):   # 端のキャップ
        uv_box(part, 0.0, 0.105, s * hw - (0.006 if s > 0 else 0), s * hw + (0 if s > 0 else 0.006),
               z0 - 0.052, z0 - 0.016, 'alu', bevel=0.002)
    # チョーク (φ11 x 70mm, 長さもばらばら)
    rng = np.random.default_rng(3)
    for key, y in (('chalk_w', 0.55), ('chalk_w', 0.62), ('chalk_w', 0.80), ('chalk_y', 0.70), ('chalk_r', 0.92),
                   ('chalk_w', -1.25), ('chalk_y', -1.17)):
        L = rng.uniform(0.035, 0.07)
        x = rng.uniform(0.04, 0.07)
        a = rng.normal(0, 0.15)
        d = Vector((math.sin(a), math.cos(a), 0)) * L / 2
        c = Vector((x, y, z0 - 0.044 + 0.0055))
        dc.pipe(part, [c - d, c + d], 0.0055, key, nseg=12)
    # 黒板消し 120 x 50 x 30mm (フェルト面を下に)
    ex, ey = 0.055, 0.30
    uv_box(part, ex - 0.025, ex + 0.025, ey - 0.06, ey + 0.06, z0 - 0.044, z0 - 0.034, 'felt', bevel=0.002)
    uv_box(part, ex - 0.024, ex + 0.024, ey - 0.059, ey + 0.059, z0 - 0.034, z0 - 0.014, 'eraser', bevel=0.004)
    return dc.finish(part, "Blackboard", M)


# =====================================================================
#  掛け時計 (ローカル: 文字盤が +Z を向く, 原点 = 壁面での中心)
# =====================================================================
CLOCK_R = 0.150

def build_clock_mesh(M):
    part = dc.Part(['clock_case', 'clock_face', 'ink'])
    R = CLOCK_R
    prof = [(0, 0.0), (R - 0.004, 0.0), (R, 0.004), (R + 0.004, 0.020), (R + 0.003, 0.036), (R - 0.002, 0.044),
            (R - 0.008, 0.045), (R - 0.012, 0.041), (R - 0.014, 0.034), (R - 0.016, 0.030), (0, 0.030)]
    dc.lathe(part, prof, 'clock_case', nseg=64)
    # 文字盤 (枠の内側, 少し手前)
    dc.lathe(part, [(0, 0.0312), (R - 0.0155, 0.0312), (R - 0.0155, 0.0300)], 'clock_face', nseg=64)
    zf = 0.0313
    # 目盛り
    for i in range(60):
        a = math.pi / 2 - i * 2 * math.pi / 60
        big = i % 5 == 0
        L, w = (0.014, 0.004) if big else (0.006, 0.0014)
        r0 = R - 0.022
        m = Matrix.Translation((math.cos(a) * (r0 - L / 2), math.sin(a) * (r0 - L / 2), zf)) @ Matrix.Rotation(a, 4, 'Z')
        bm, uv = part.new_tmp()
        vs = [bm.verts.new(m @ Vector((x, y, 0.0002))) for x, y in ((-L / 2, -w / 2), (L / 2, -w / 2), (L / 2, w / 2), (-L / 2, w / 2))]
        f = bm.faces.new(vs)
        f.material_index = part.mi('ink')
        part.merge(bm)
    # 数字
    for n in range(1, 13):
        a = math.pi / 2 - n * 2 * math.pi / 12
        r = R - 0.050
        text_into(part, str(n), 0.024, 'ink', Matrix.Translation((math.cos(a) * r, math.sin(a) * r, zf)))
    return dc.finish(part, "Wall_Clock", M)


def build_clock_hands_mesh(M, name, hh, mm, ss):
    """針 (時:分:秒)。ローカル Z = 文字盤からの高さ"""
    part = dc.Part(['ink', 'hand_red'])
    zf = 0.0313
    def hand(angle, length, tail, w0, w1, z, key, t=0.0012):
        bm, uv = part.new_tmp()
        pts = [(-tail, -w0 / 2), (length, -w1 / 2), (length + w1, 0), (length, w1 / 2), (-tail, w0 / 2)]
        top = [bm.verts.new((x, y, z + t)) for x, y in pts]
        bot = [bm.verts.new((x, y, z)) for x, y in pts]
        bm.faces.new(top); bm.faces.new(list(reversed(bot)))
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            bm.faces.new((bot[i], bot[j], top[j], top[i]))
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(angle, 3, 'Z'))
        for f in bm.faces:
            f.material_index = part.mi(key)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        part.merge(bm)
    a_h = math.pi / 2 - ((hh % 12) + mm / 60) * 2 * math.pi / 12
    a_m = math.pi / 2 - (mm + ss / 60) * 2 * math.pi / 60
    a_s = math.pi / 2 - ss * 2 * math.pi / 60
    hand(a_h, 0.072, 0.018, 0.010, 0.006, zf + 0.002, 'ink')
    hand(a_m, 0.112, 0.020, 0.007, 0.004, zf + 0.0045, 'ink')
    hand(a_s, 0.120, 0.032, 0.0022, 0.0012, zf + 0.007, 'hand_red', t=0.0008)
    dc.lathe(part, [(0, zf + 0.0095), (0.0045, zf + 0.0095), (0.0045, zf + 0.002), (0, zf + 0.002)], 'hand_red', nseg=16)
    return dc.finish(part, name, M)


# =====================================================================
#  教卓 (ローカル: +X = 生徒側の前板, 原点 = 床の中心)
# =====================================================================
TD_W, TD_D, TD_H = 1.10, 0.60, 0.90

def build_teacher_desk_mesh(M):
    part = dc.Part(['desk_top', 'desk_edge', 'td_wood', 'td_dark', 'book', 'paper'])
    hw, hd = TD_W / 2, TD_D / 2
    T = 0.025
    dc.slab(part, dc.rounded_rect(TD_W + 0.04, TD_D + 0.03, 0.015), T, 0.004, 3, 'desk_top', 'desk_edge',
            matrix=Matrix.Translation((0, 0, TD_H - T)) @ Matrix.Rotation(math.pi / 2, 4, 'Z'), top_uv=0.9)
    P = 0.020          # 板厚
    zb, zt = 0.07, TD_H - T
    wood = lambda c, ax: ((c.y if ax == 0 else c.x) / 0.9 + 0.13, c.z / 0.9) if ax != 2 else (c.x / 0.9, c.y / 0.9)
    # 側板
    for s in (-1, 1):
        y0, y1 = (hw - P, hw) if s > 0 else (-hw, -hw + P)
        uv_box(part, -hd, hd, y0, y1, 0.0, zt, 'td_wood', bevel=0.0015, uv_fn=wood)
    # 前板 (生徒側), 底板, 中棚, 幕板
    uv_box(part, hd - P, hd, -hw + P, hw - P, zb, zt, 'td_wood', bevel=0.0015, uv_fn=wood)
    uv_box(part, -hd + 0.02, hd - P, -hw + P, hw - P, zb, zb + P, 'td_wood', bevel=0.001, uv_fn=wood)
    uv_box(part, -hd + 0.03, hd - P, -hw + P, hw - P, 0.50, 0.50 + P, 'td_wood', bevel=0.001, uv_fn=wood)
    uv_box(part, -hd, -hd + P, -hw + P, hw - P, zt - 0.08, zt, 'td_wood', bevel=0.0015, uv_fn=wood)
    # 台輪 (下の黒い帯, 少し奥まる)
    uv_box(part, -hd + 0.02, hd - 0.02, -hw + 0.02, hw - 0.02, 0.0, zb, 'td_dark', bevel=0.002)
    # 出席簿 (天板の上, 少し斜め)
    m = Matrix.Translation((-0.08, 0.22, TD_H)) @ Matrix.Rotation(math.radians(-8), 4, 'Z')
    bm_part = dc.Part(['book', 'paper'])
    uv_box(bm_part, -0.112, 0.112, -0.157, 0.157, 0.0, 0.0025, 'book', bevel=0.001)
    uv_box(bm_part, -0.108, 0.110, -0.153, 0.153, 0.0025, 0.0145, 'paper', bevel=0.0005)
    uv_box(bm_part, -0.112, 0.112, -0.157, 0.157, 0.0145, 0.017, 'book', bevel=0.001)
    uv_box(bm_part, -0.112, -0.106, -0.157, 0.157, 0.0, 0.017, 'book', bevel=0.002)
    tmp = bm_part.bm
    bmesh.ops.transform(tmp, matrix=m, verts=tmp.verts)
    for f in tmp.faces:   # Part 間で material index をつけ替え
        f.material_index = part.mi(bm_part.slots[f.material_index])
    part.merge(tmp)
    return dc.finish(part, "Teacher_Desk", M)


# =====================================================================
#  天井カセット形エアコン (ローカル: 原点 = 天井面の中心, 下が -Z)
# =====================================================================
def build_aircon_mesh(M):
    part = dc.Part(['ac_white', 'ac_grille', 'ac_dark'])
    S, T = 0.95, 0.035
    dc.slab(part, dc.rounded_rect(S, S, 0.025), T, 0.008, 3, 'ac_white', 'ac_white',
            matrix=Matrix.Translation((0, 0, -T)), top_uv=1.0)
    # 吸込グリル (中央の四角, 4mm 出っぱり) + 枠
    G = 0.60
    gu = lambda c, ax: ((c.x + G / 2) / G, (c.y + G / 2) / G)
    uv_box(part, -G / 2, G / 2, -G / 2, G / 2, -T - 0.004, -T + 0.002, 'ac_grille', bevel=0.003, uv_fn=gu)
    # 吹出口 4方向 (黒いスリット) + ルーバー
    for k in range(4):
        R = Matrix.Rotation(k * math.pi / 2, 4, 'Z')
        sub = dc.Part(['ac_white', 'ac_grille', 'ac_dark'])
        uv_box(sub, 0.345, 0.415, -0.30, 0.30, -T - 0.003, -T + 0.002, 'ac_dark', bevel=0.002)
        # ルーバー (少し下向きに開いた羽根)
        tmp = dc.Part(['ac_white'])
        uv_box(tmp, -0.034, 0.034, -0.295, 0.295, -0.0015, 0.0015, 'ac_white', bevel=0.001)
        tb = tmp.bm
        bmesh.ops.transform(tb, matrix=Matrix.Translation((0.383, 0, -T - 0.010)) @ Matrix.Rotation(math.radians(-28), 4, 'Y'),
                            verts=tb.verts)
        sub.merge(tb)
        bmesh.ops.transform(sub.bm, matrix=R, verts=sub.bm.verts)
        part.merge(sub.bm)
    return dc.finish(part, "Ceiling_AirConditioner", M)


# =====================================================================
#  逆富士形 蛍光灯 (ローカル: 原点 = 天井面, 長さ方向 X)
# =====================================================================
def build_fixture_mesh(M):
    part = dc.Part(['fixture', 'tube', 'socket'])
    L, wt, wb, h = 1.25, 0.230, 0.090, 0.070
    bm, uv = part.new_tmp()
    prof = [(-wt / 2, 0.0), (wt / 2, 0.0), (wb / 2, -h), (-wb / 2, -h)]
    ends = []
    for x in (-L / 2, L / 2):
        ends.append([bm.verts.new((x, y, z)) for y, z in prof])
    A, B = ends
    bm.faces.new(A); bm.faces.new(list(reversed(B)))
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((A[i], A[j], B[j], B[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.004, segments=2, profile=0.5, affect='EDGES', clamp_overlap=True)
    for f in bm.faces:
        f.material_index = part.mi('fixture')
        for l in f.loops:
            l[uv].uv = (l.vert.co.x / 0.25, (l.vert.co.y + l.vert.co.z) / 0.25)
    part.merge(bm)
    # 蛍光管 FL40 (φ32.5) 2本: 斜めの側面の下
    for s in (-1, 1):
        y, z = s * 0.075, -0.067
        dc.pipe(part, [(-0.598, y, z), (0.598, y, z)], 0.01625, 'tube', nseg=16)
        for e in (-1, 1):
            xa, xb = sorted((e * 0.598, e * 0.612))
            uv_box(part, xa, xb, y - 0.016, y + 0.016, z - 0.018, -0.02, 'socket', bevel=0.002)
    return dc.finish(part, "Ceiling_Fluorescent", M)


# =====================================================================
#  配置
# =====================================================================
CLOCK_TIMES = {"Normal": (13, 25, 12), "Twilight": (17, 5, 40)}

def build_front_and_ceiling(coll, desk_mats, scenes=None):
    """coll (両シーン共有の Room 内) に備品を置く。時計の針はシーンごとの Lighting コレクションへ"""
    M = make_front_materials(desk_mats)
    objs = []
    def place(name, me, loc, rot=(0, 0, 0), target=None):
        o = bpy.data.objects.new(name, me)
        o.location = loc
        o.rotation_euler = rot
        (target or coll).objects.link(o)
        objs.append(o)
        return o
    wall_x = -ROOM_HX
    place("Blackboard", build_blackboard_mesh(M), (wall_x, 0.0, 0.0))
    # 文字盤 (ローカル +Z) を部屋 (+X) へ, 12時 (ローカル +Y) を上へ
    clock_rot = (math.radians(90), 0, math.radians(90))
    clock_loc = (wall_x, 0.0, 2.47)
    clk = place("Wall_Clock", build_clock_mesh(M), clock_loc, clock_rot)
    for sc_name, t in CLOCK_TIMES.items():
        hands = build_clock_hands_mesh(M, f"Clock_Hands_{sc_name}", *t)
        target = None
        if scenes and sc_name in scenes:
            sc = scenes[sc_name]
            target = sc.collection.children.get(f"Lighting_{sc_name}") or sc.collection
        place(f"Clock_Hands_{sc_name}", hands, clock_loc, clk.rotation_euler[:], target=target)
    place("Teacher_Desk", build_teacher_desk_mesh(M), (-3.55, 0.0, 0.0))
    ac = build_aircon_mesh(M)
    for i, x in enumerate((-1.25, 2.05)):
        place(f"Ceiling_AirConditioner_{i+1}", ac, (x, 0.0, ROOM_H))
    fx = build_fixture_mesh(M)
    k = 0
    for x in (-2.55, 0.25, 2.95):
        for y in (-2.7, -0.9, 0.9, 2.7):
            k += 1
            place(f"Ceiling_Fluorescent_{k:02d}", fx, (x, y, ROOM_H))
    return objs
