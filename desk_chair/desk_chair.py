"""
学校の生徒用 机と椅子 (Japanese school student desk & chair) — Blender Python script
Blender 4.2 以降 / 5.x で動作。Scripting タブで開いて「Run Script」。

実寸 (JIS S 1021 の 5号サイズ相当, 新JIS天板):
  机   天板 650 x 450 mm, 高さ 700 mm, 天板厚 22 mm
       φ25.4 スチールパイプの脚 (左右とも逆U字), 足元の補強バー, 鋼板の物入れ,
       右側にフック, 脚先に樹脂キャップ
  椅子 座面 380 x 360 mm, 座面高 420 mm, 成形合板 12 mm,
       背もたれ 380 x 170 mm (ゆるく湾曲), φ19 スチールパイプ, 樹脂キャップ

素材はすべて numpy で描いた画像テクスチャ (木目・塗装の荒れ・合板の積層・小キズ)。
Cycles と glTF (ウェブ表示) の両方で同じ見た目になるよう、プロシージャルノードは使わない。

座標: Z が上, 原点 = 床の上で机 (椅子) の中心。生徒は -Y 側に座り +Y 方向を向く。

このファイルを単体で実行すると "Showcase" シーン (机と椅子1組 + 撮影用ライト) を作る。
別スクリプトからは  build_desk_mesh() / build_chair_mesh() / make_materials() を使う。
"""
import bpy
import bmesh
import math
import os
import numpy as np
from mathutils import Vector, Matrix

TEX_DIR = None   # None なら画像は .blend に埋め込むだけ。パスを入れるとそこに JPG/PNG も書き出す

# =====================================================================
#  テクスチャ (numpy)
# =====================================================================
def fnoise(h, w, sy, sx, seed):
    """タイル可能なガウスぼかしノイズ (sy, sx = ピクセル単位のぼかし幅)。平均0, 標準偏差1"""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((h, w))
    ky = np.fft.fftfreq(h)[:, None]
    kx = np.fft.fftfreq(w)[None, :]
    filt = np.exp(-2 * np.pi ** 2 * ((ky * sy) ** 2 + (kx * sx) ** 2))
    n = np.real(np.fft.ifft2(np.fft.fft2(white) * filt))
    n -= n.mean()
    return n / (n.std() + 1e-9)

def scratches(h, w, count, seed, lmin, lmax, horizontal_bias=0.0):
    """細いキズ (0..1 のマスク)"""
    rng = np.random.default_rng(seed)
    m = np.zeros((h, w))
    for _ in range(count):
        x0, y0 = rng.uniform(0, w), rng.uniform(0, h)
        ang = rng.uniform(-math.pi, math.pi) * (1 - horizontal_bias) + rng.normal(0, 0.25) * horizontal_bias
        L = rng.uniform(lmin, lmax)
        n = int(L) + 1
        t = np.linspace(0, 1, n)
        bend = rng.normal(0, 0.08)
        xs = (x0 + np.cos(ang) * L * t + np.sin(ang) * bend * L * t * t).astype(int) % w
        ys = (y0 + np.sin(ang) * L * t - np.cos(ang) * bend * L * t * t).astype(int) % h
        a = rng.uniform(0.25, 1.0) * np.sin(np.pi * t) ** 0.5
        np.maximum.at(m, (ys, xs), a)
    return m

def normal_from_height(hgt, strength):
    dx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1)) * 0.5 * strength
    dy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0)) * 0.5 * strength
    n = np.stack([-dx, -dy, np.ones_like(hgt)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5

def to_image(name, arr, non_color=False, fmt='JPEG'):
    """numpy (H,W,3) または (H,W) [0..1] -> Blender 画像 (行0 = 画像の下端)"""
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=2)
    h, w = arr.shape[:2]
    img = bpy.data.images.get(name)
    if img is not None:
        bpy.data.images.remove(img)
    img = bpy.data.images.new(name, w, h, alpha=False, is_data=non_color)
    if non_color:
        # 色空間は画素を書く「前」に設定する (後から変えると生成画像が作り直されて真っ黒になる)
        img.colorspace_settings.name = 'Non-Color'
    rgba = np.concatenate([np.clip(arr, 0, 1), np.ones((h, w, 1))], 2).astype(np.float32)
    img.pixels.foreach_set(rgba.ravel())
    if TEX_DIR:
        os.makedirs(TEX_DIR, exist_ok=True)
        ext = '.jpg' if fmt == 'JPEG' else '.png'
        img.filepath_raw = os.path.join(TEX_DIR, name + ext)
        img.file_format = fmt
        img.save()
    img.pack()
    return img

def wood_maps(name, size, light, dark, rings, seed, wear=1.0, flecks=False, warp_amt=0.9, raw=False):
    """木目 (u 方向に木目が流れる)。albedo, roughness, normal を返す"""
    H = W = size
    s = size / 2048
    base = fnoise(H, W, 90 * s, 700 * s, seed)
    warp = fnoise(H, W, 70 * s, 500 * s, seed + 1)
    y = np.arange(H)[:, None] / H
    irr = fnoise(H, W, 18 * s + 1, 700 * s, seed + 11)            # 年輪の間隔のばらつき
    r = y * rings + warp * warp_amt + base * 0.15 * warp_amt + irr * 0.9
    ring = 0.5 + 0.5 * np.sin(2 * np.pi * r)
    strength = np.clip(0.55 + 0.45 * fnoise(H, W, 40 * s + 1, 400 * s, seed + 12), 0.1, 1.2)
    late = ring ** 6 * strength                          # 晩材の濃い線 (濃さもばらつく)
    fine = 0.5 + 0.5 * np.sin(2 * np.pi * r * 6 + fnoise(H, W, 6 * s, 80 * s, seed + 2) * 1.5)
    pores = np.clip(fnoise(H, W, 0.7 * s + 0.4, 30 * s, seed + 3) - 1.2, 0, None)   # 導管 (細い筋)
    pores = np.clip(pores / 1.5, 0, 1)
    tone = fnoise(H, W, 200 * s, 900 * s, seed + 4)
    fib = fnoise(H, W, 0.9 * s + 0.4, 90 * s, seed + 13)          # 繊維の細かい筋
    k = np.clip(0.45 * late + 0.08 * fine + 0.10 * tone + 0.35 * pores + 0.06 * fib + 0.25, 0, 1)
    if flecks:   # ブナ特有の小さな斑 (放射組織)
        fl = np.clip(fnoise(H, W, 1.2 * s + 0.5, 9 * s + 1, seed + 5) - 2.3, 0, None)
        k = np.clip(k + 0.6 * np.clip(fl, 0, 1), 0, 1)
    light, dark = np.array(light), np.array(dark)
    alb = light * (1 - k[..., None]) + dark * k[..., None]
    alb *= (1 + 0.035 * fnoise(H, W, 300 * s, 300 * s, seed + 6))[..., None]     # 色ムラ
    sc = scratches(H, W, int(420 * wear), seed + 7, 15 * s, 260 * s, horizontal_bias=0.6)
    sc = np.clip(sc, 0, 1)
    alb = alb * (1 - 0.10 * sc[..., None]) + 0.10 * sc[..., None] * np.array((0.93, 0.88, 0.80))
    grime = np.clip(fnoise(H, W, 120 * s, 120 * s, seed + 8), 0, None) * 0.03 * wear  # 手垢
    alb *= (1 - grime)[..., None]
    rough = np.clip(0.36 + 0.10 * pores + 0.05 * tone + 0.12 * sc + 0.4 * grime, 0.2, 0.8)
    hgt = -pores * 1.0 - sc * 0.6 + 0.15 * fine
    nrm = normal_from_height(hgt, 1.6)
    if raw:
        return alb, rough, hgt
    return (to_image(name + "_albedo", alb),
            to_image(name + "_roughness", rough, True),
            to_image(name + "_normal", nrm, True, fmt='PNG'))

def paint_maps(name, size, seed):
    """塗装スチール用: ラフネス (荒れ・小キズ) と ノーマル (ゆず肌)"""
    H = W = size
    s = size / 1024
    n1 = fnoise(H, W, 6 * s, 6 * s, seed)
    n2 = fnoise(H, W, 60 * s, 60 * s, seed + 1)
    sc = scratches(H, W, 160, seed + 2, 6 * s, 90 * s)
    rough = np.clip(0.30 + 0.03 * n1 + 0.05 * n2 + 0.20 * sc, 0.15, 0.8)
    peel = fnoise(H, W, 2.2 * s, 2.2 * s, seed + 3)
    nrm = normal_from_height(peel * 0.35 - sc * 0.8, 1.0)
    return to_image(name + "_roughness", rough, True), to_image(name + "_normal", nrm, True, fmt='PNG')

def plywood_edge_map(name, size, seed):
    """合板の木口 (積層の縞)。v 方向 = 厚み方向。1枚で 0.05m を覆う"""
    H = W = size
    v = np.arange(H)[:, None] / H * 0.05            # m
    layer = 0.0016
    idx = np.floor(v / layer)
    f = (v / layer) - idx
    rng = np.random.default_rng(seed)
    tones = rng.uniform(0.9, 1.08, 200)
    t = tones[(idx.astype(int)) % 200]
    glue = np.exp(-((f - 0.0) / 0.08) ** 2) + np.exp(-((f - 1.0) / 0.08) ** 2)
    streak = fnoise(H, W, 0.8, 40, seed + 1) * 0.04
    cross = ((idx.astype(int)) % 2 == 1) * fnoise(H, W, 3, 3, seed + 2) * 0.05     # 交互に繊維方向が違う
    base = np.array((0.80, 0.66, 0.47))
    alb = base * (t + streak + cross)[..., None]
    alb = alb * (1 - 0.45 * glue[..., None]) + np.array((0.35, 0.25, 0.15)) * 0.45 * glue[..., None]
    alb = np.broadcast_to(alb, (H, W, 3)).copy()
    return to_image(name + "_albedo", alb)

# =====================================================================
#  マテリアル
# =====================================================================
def _principled(name):
    mat = bpy.data.materials.get(name)
    if mat:
        bpy.data.materials.remove(mat)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    return mat, nt, nt.nodes.get("Principled BSDF")

def _tex(nt, img, x, y):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.location = (x, y)
    return n

def mat_textured(name, alb=None, rough=None, nrm=None, color=None, metallic=0.0, rough_val=0.5,
                 normal_strength=1.0, coat=0.0, coat_rough=0.1, specular=0.5):
    mat, nt, b = _principled(name)
    L = nt.links
    if alb is not None:
        L.new(_tex(nt, alb, -600, 300).outputs["Color"], b.inputs["Base Color"])
    elif color is not None:
        b.inputs["Base Color"].default_value = (*color, 1)
    if rough is not None:
        L.new(_tex(nt, rough, -600, 0).outputs["Color"], b.inputs["Roughness"])
    else:
        b.inputs["Roughness"].default_value = rough_val
    if nrm is not None:
        t = _tex(nt, nrm, -600, -300)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.location = (-300, -300)
        nm.inputs["Strength"].default_value = normal_strength
        L.new(t.outputs["Color"], nm.inputs["Color"])
        L.new(nm.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Metallic"].default_value = metallic
    if coat > 0 and "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = coat_rough
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = specular
    return mat

def make_materials():
    """素材一式を作って辞書で返す (何度呼んでも作り直す)"""
    top_a, top_r, top_n = wood_maps("DeskTop_Wood", 2048, (0.80, 0.64, 0.45), (0.64, 0.47, 0.29), 46, 10, wear=1.0, warp_amt=0.35)
    seat_a, seat_r, seat_n = wood_maps("Chair_Beech", 1024, (0.86, 0.72, 0.53), (0.74, 0.58, 0.40), 44, 40, wear=0.6, flecks=True, warp_amt=0.3)
    pr, pn = paint_maps("Steel_Paint", 1024, 70)
    edge = plywood_edge_map("Plywood_Edge", 512, 90)
    M = {}
    M['desk_top'] = mat_textured("DeskTop_Laminate", top_a, top_r, top_n, normal_strength=0.35)
    M['desk_edge'] = mat_textured("DeskTop_EdgeResin", color=(0.42, 0.29, 0.18), rough_val=0.42,
                                  nrm=pn, normal_strength=0.25)
    M['steel'] = mat_textured("Steel_SilverPaint", color=(0.62, 0.63, 0.64), rough=pr, nrm=pn,
                              metallic=0.7, normal_strength=0.3)
    M['box'] = mat_textured("Steel_BoxPaint", color=(0.50, 0.51, 0.51), rough=pr, nrm=pn,
                            metallic=0.15, normal_strength=0.3)
    M['plastic'] = mat_textured("Glide_Plastic", color=(0.035, 0.035, 0.038), rough_val=0.55, specular=0.4)
    M['zinc'] = mat_textured("Hook_Zinc", color=(0.80, 0.80, 0.78), rough=pr, metallic=1.0)
    M['ply_face'] = mat_textured("Chair_Plywood_Lacquer", seat_a, seat_r, seat_n, normal_strength=0.3,
                                 coat=0.35, coat_rough=0.18)
    M['ply_edge'] = mat_textured("Chair_Plywood_Edge", alb=edge, rough_val=0.55, coat=0.2, coat_rough=0.3)
    return M

# =====================================================================
#  形状 (bmesh)
# =====================================================================
TOP_UV = 0.70        # 木目テクスチャ1枚が覆う長さ (m)
EDGE_UV = 0.05       # 合板木口テクスチャ1枚が覆う長さ (m)
PIPE_UV = 0.25

def rounded_rect(w, d, r, seg=8):
    pts = []
    cs = [(w / 2 - r, d / 2 - r, 0), (-w / 2 + r, d / 2 - r, 90), (-w / 2 + r, -d / 2 + r, 180), (w / 2 - r, -d / 2 + r, 270)]
    for cx, cy, a0 in cs:
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts

class Part:
    """部品をひとつの bmesh に貯めていく入れ物"""
    def __init__(self, slots):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.slots = slots          # ['desk_top', 'steel', ...] -> material index

    def mi(self, key):
        return self.slots.index(key)

    def merge(self, other_bm):
        """一時 bmesh を本体に足す"""
        me = bpy.data.meshes.new("_tmp")
        other_bm.to_mesh(me)
        self.bm.from_mesh(me)
        bpy.data.meshes.remove(me)
        other_bm.free()

    def new_tmp(self):
        bm = bmesh.new()
        uv = bm.loops.layers.uv.new("UVMap")
        return bm, uv

def slab(part, outline, t, bevel, segs, face_key, side_key, matrix=None, deform=None,
         cuts_x=None, cuts_y=None, top_uv=TOP_UV, side_uv=EDGE_UV, uv_offset=(0, 0)):
    """角丸の板。outline は XY の輪郭, 厚み t (z=0..t)。全周の稜線を bevel で面取り"""
    bm, uv = part.new_tmp()
    bot = [bm.verts.new((x, y, 0)) for x, y in outline]
    top = [bm.verts.new((x, y, t)) for x, y in outline]
    n = len(outline)
    bm.faces.new(top)
    bm.faces.new(list(reversed(bot)))
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bm.normal_update()
    edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(45)]
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, offset_type='OFFSET', segments=segs,
                        profile=0.5, affect='EDGES', clamp_overlap=True)
    for cuts, no in ((cuts_x, (1, 0, 0)), (cuts_y, (0, 1, 0))):
        for c in cuts or []:
            co = Vector((c, 0, 0)) if no[0] else Vector((0, c, 0))
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                                   plane_co=co, plane_no=no)
    bm.normal_update()
    fi, si = part.mi(face_key), part.mi(side_key)
    for f in bm.faces:
        nz = abs(f.normal.z)
        if nz > 0.6:
            f.material_index = fi
            for l in f.loops:
                l[uv].uv = (l.vert.co.x / top_uv + 0.5 + uv_offset[0], l.vert.co.y / top_uv + 0.5 + uv_offset[1])
        else:
            f.material_index = si
            horiz = abs(f.normal.x) > abs(f.normal.y)
            for l in f.loops:
                a = l.vert.co.y if horiz else l.vert.co.x
                l[uv].uv = (a / side_uv, l.vert.co.z / side_uv)
    if deform:
        for v in bm.verts:
            v.co = deform(v.co.copy())
    if matrix is not None:
        bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    part.merge(bm)

def box_plate(part, x0, x1, y0, y1, z0, z1, key, bevel=0.0006):
    """薄い鋼板など (直方体 + 面取り)"""
    w, d, t = x1 - x0, y1 - y0, z1 - z0
    outline = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    bm, uv = part.new_tmp()
    bot = [bm.verts.new((x, y, -t / 2)) for x, y in outline]
    top = [bm.verts.new((x, y, t / 2)) for x, y in outline]
    bm.faces.new(top); bm.faces.new(list(reversed(bot)))
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(w, d, t) * 0.45), segments=2,
                    profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.normal_update()
    k = part.mi(key)
    for f in bm.faces:
        f.material_index = k
        ax = max(range(3), key=lambda i: abs(f.normal[i]))
        for l in f.loops:
            c = l.vert.co
            p = [c.y, c.z] if ax == 0 else ([c.x, c.z] if ax == 1 else [c.x, c.y])
            l[uv].uv = (p[0] / PIPE_UV, p[1] / PIPE_UV)
    bmesh.ops.translate(bm, vec=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), verts=bm.verts)
    part.merge(bm)

def fillet_path(pts, R, steps=10):
    """折れ線の角を半径 R 相当の滑らかな曲げにする (パイプの曲げ加工)"""
    P = [Vector(p) for p in pts]
    out = [P[0]]
    for i in range(1, len(P) - 1):
        A, B, C = P[i - 1], P[i], P[i + 1]
        d1, d2 = (B - A).normalized(), (C - B).normalized()
        cosang = max(-1, min(1, d1.dot(d2)))
        theta = math.acos(cosang)
        if theta < 1e-3:
            out.append(B); continue
        tlen = min(R * math.tan(theta / 2), (B - A).length * 0.49, (C - B).length * 0.49)
        S, E = B - d1 * tlen, B + d2 * tlen
        for k in range(steps + 1):
            t = k / steps
            out.append(S * (1 - t) ** 2 + B * 2 * (1 - t) * t + E * t * t)
    out.append(P[-1])
    return out

def pipe(part, pts, r, key, nseg=20, R=0.04, cap0=True, cap1=True, steps=10):
    """パイプ (円断面のスイープ)"""
    path = fillet_path(pts, R, steps)
    # 細かすぎる点を間引き & 直線部分を分割
    dense = [path[0]]
    for p in path[1:]:
        if (p - dense[-1]).length > 1e-5:
            dense.append(p)
    bm, uv = part.new_tmp()
    # 平行移動フレーム
    tang = []
    for i in range(len(dense)):
        a = dense[max(i - 1, 0)]
        b = dense[min(i + 1, len(dense) - 1)]
        tang.append((b - a).normalized())
    up = Vector((0, 0, 1)) if abs(tang[0].z) < 0.9 else Vector((1, 0, 0))
    nrm = (up - tang[0] * up.dot(tang[0])).normalized()
    rings, s_acc = [], [0.0]
    for i, p in enumerate(dense):
        if i > 0:
            rot = tang[i - 1].rotation_difference(tang[i])
            nrm = (rot @ nrm)
            nrm = (nrm - tang[i] * nrm.dot(tang[i])).normalized()
            s_acc.append(s_acc[-1] + (p - dense[i - 1]).length)
        bi = tang[i].cross(nrm)
        ring = []
        for k in range(nseg):
            a = 2 * math.pi * k / nseg
            ring.append(bm.verts.new(p + (nrm * math.cos(a) + bi * math.sin(a)) * r))
        rings.append(ring)
    k_mat = part.mi(key)
    circ = 2 * math.pi * r
    for i in range(len(rings) - 1):
        for k in range(nseg):
            k2 = (k + 1) % nseg
            f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
            f.material_index = k_mat
            f.smooth = True
            uvs = [(k / nseg * circ / PIPE_UV, s_acc[i] / PIPE_UV), ((k + 1) / nseg * circ / PIPE_UV, s_acc[i] / PIPE_UV),
                   ((k + 1) / nseg * circ / PIPE_UV, s_acc[i + 1] / PIPE_UV), (k / nseg * circ / PIPE_UV, s_acc[i + 1] / PIPE_UV)]
            for l, u in zip(f.loops, uvs):
                l[uv].uv = u
    for cap, ring in ((cap0, rings[0]), (cap1, rings[-1])):
        if cap:
            f = bm.faces.new(ring if ring is rings[-1] else list(reversed(ring)))
            f.material_index = k_mat
    bm.normal_update()
    # 面の向きを外向きに
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    part.merge(bm)

def lathe(part, profile, key, center=(0, 0, 0), nseg=24, matrix=None):
    """(r, z) の輪郭を Z 軸まわりに回転 (樹脂キャップ・リベット)"""
    bm, uv = part.new_tmp()
    rings = []
    for (r, z) in profile:
        if r < 1e-7:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * k / nseg), r * math.sin(2 * math.pi * k / nseg), z)) for k in range(nseg)])
    k_mat = part.mi(key)
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        for k in range(nseg):
            k2 = (k + 1) % nseg
            if len(A) == 1:
                vs = (A[0], B[k], B[k2])
            elif len(B) == 1:
                vs = (A[k], B[0], A[k2])
                vs = (A[k], A[k2], B[0])
            else:
                vs = (A[k], A[k2], B[k2], B[k])
            f = bm.faces.new(vs)
            f.material_index = k_mat
            f.smooth = True
            for l in f.loops:
                l[uv].uv = (l.vert.co.x / PIPE_UV, l.vert.co.y / PIPE_UV)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if matrix is not None:
        bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    part.merge(bm)

def finish(part, name, mats):
    """bmesh -> Mesh。面積加重の法線 (平らな面は平らに, 面取りは滑らかに) を設定"""
    bm = part.bm
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    me = bpy.data.meshes.get(name)
    if me:
        bpy.data.meshes.remove(me)
    me = bpy.data.meshes.new(name)
    # ループごとの法線: 同じ頂点を共有し、角度 40° 以内の面の (面積 x 法線) の和
    lim = math.cos(math.radians(40))
    loop_normals = []
    bm.faces.index_update()
    for f in bm.faces:
        fn = f.normal
        for l in f.loops:
            acc = Vector((0, 0, 0))
            for g in l.vert.link_faces:
                if g.normal.dot(fn) >= lim:
                    acc += g.normal * max(g.calc_area(), 1e-9)
            loop_normals.append(acc.normalized() if acc.length > 0 else fn.copy())
    bm.to_mesh(me)
    part.bm.free()
    me.normals_split_custom_set(loop_normals)
    for key in part.slots:
        me.materials.append(mats[key])
    return me

# ---------------------------------------------------------------------
#  机
# ---------------------------------------------------------------------
DESK = dict(W=0.65, D=0.45, H=0.70, T=0.022)

def build_desk_mesh(mats, name="Desk"):
    W, D, H, T = DESK['W'], DESK['D'], DESK['H'], DESK['T']
    part = Part(['desk_top', 'desk_edge', 'steel', 'box', 'plastic', 'zinc'])
    # 天板 (木目メラミン + 樹脂エッジ, 角R 15mm, 稜線 R4)
    slab(part, rounded_rect(W, D, 0.015, 8), T, 0.004, 4, 'desk_top', 'desk_edge',
         matrix=Matrix.Translation((0, 0, H - T)))
    pr = 0.0127                          # φ25.4
    lx, ly = W / 2 - 0.030, D / 2 - 0.035
    ztop = H - T - pr                    # 天板の下に接するパイプ中心
    for sx in (-1, 1):
        x = sx * lx
        pipe(part, [(x, -ly, 0.012), (x, -ly, ztop), (x, ly, ztop), (x, ly, 0.012)], pr, 'steel', R=0.05)
        pipe(part, [(x, -ly + 0.005, 0.085), (x, ly - 0.005, 0.085)], 0.0095, 'steel', cap0=False, cap1=False)
        for y in (-ly, ly):     # 樹脂キャップ (グライド)
            lathe(part, [(0, 0.0), (0.0140, 0.0), (0.0158, 0.0012), (0.0162, 0.004), (0.0162, 0.0105),
                         (0.0150, 0.0125), (0.0131, 0.0135), (0.0131, 0.020), (0, 0.020)], 'plastic',
                  center=(x, y, 0))
    # 物入れ (鋼板 1.2mm, 前開き)
    bx = lx - pr + 0.0005
    by0, by1 = -ly + 0.020, ly - pr
    bz0, bz1 = H - T - 0.105, H - T
    st = 0.0012
    box_plate(part, -bx, bx, by0, by1, bz0, bz0 + st, 'box')                        # 底板
    box_plate(part, -bx, bx, by0, by0 + st, bz0, bz0 + 0.014, 'box')                # 前の立ち上がり
    box_plate(part, -bx, bx, by1 - st, by1, bz0, bz1, 'box')                        # 背板
    for sx in (-1, 1):
        box_plate(part, sx * bx - (st if sx > 0 else 0), sx * bx + (0 if sx > 0 else st), by0, by1, bz0, bz1, 'box')
    box_plate(part, -bx, bx, by0, by0 + 0.010, bz1 - 0.020, bz1, 'box')            # 前の補強 (幕板)
    # 補強のチャンネル (物入れ底の下)
    for y in (by0 + 0.06, by1 - 0.06):
        box_plate(part, -bx, bx, y - 0.012, y + 0.012, bz0 - 0.008, bz0, 'box', bevel=0.0015)
    # フック (右側, 線径 φ5.6 亜鉛メッキ)
    hy = -0.07
    hx0 = lx + pr - 0.002
    box_plate(part, hx0, hx0 + 0.003, hy - 0.012, hy + 0.012, ztop - 0.025, ztop + 0.010, 'zinc', bevel=0.001)
    pipe(part, [(hx0 + 0.002, hy, ztop - 0.005), (hx0 + 0.028, hy, ztop - 0.005), (hx0 + 0.028, hy, ztop - 0.065),
                (hx0 + 0.046, hy, ztop - 0.065), (hx0 + 0.049, hy, ztop - 0.043)], 0.0028, 'zinc', nseg=12, R=0.008)
    lathe(part, [(0, 0), (0.0035, 0), (0.0028, 0.002), (0, 0.0028)], 'zinc', nseg=12,
          center=(hx0 + 0.049 + 0.0006, hy, ztop - 0.043), matrix=Matrix.Rotation(math.radians(-8), 4, 'Y'))
    return finish(part, name, mats)

# ---------------------------------------------------------------------
#  椅子
# ---------------------------------------------------------------------
CHAIR = dict(SW=0.38, SD=0.36, SH=0.42, T=0.012)

def build_chair_mesh(mats, name="Chair"):
    SW, SD, SH, T = CHAIR['SW'], CHAIR['SD'], CHAIR['SH'], CHAIR['T']
    part = Part(['ply_face', 'ply_edge', 'steel', 'plastic', 'zinc'])
    pr = 0.0095                          # φ19
    fx = 0.175
    seat_rail_z = SH - T - pr - 0.0015
    # --- 座面 (成形合板): 前縁は丸く下がり、後ろは少し持ち上がる
    def seat_def(c):
        y, x = c.y, c.x
        dz = 0.0
        if y > 0.09:
            dz -= ((y - 0.09) / 0.09) ** 2 * 0.016
        if y < -0.11:
            dz += ((-0.11 - y) / 0.07) ** 2 * 0.010
        dz += (x / (SW / 2)) ** 2 * 0.004 - 0.004 * (1 - (y / (SD / 2)) ** 2)
        return Vector((c.x, c.y, c.z + dz))
    slab(part, rounded_rect(SW, SD, 0.045, 8), T, 0.0045, 3, 'ply_face', 'ply_edge',
         matrix=Matrix.Translation((0, 0.0, SH - T)), deform=seat_def,
         cuts_x=[i * 0.01 for i in range(-18, 19)], cuts_y=[i * 0.01 for i in range(-17, 18)])
    # --- 後ろ脚 + 背もたれの支柱 (1本の曲げパイプ)
    ry_foot, ry_seat, ry_top, z_top = -0.235, -0.185, -0.215, 0.79
    def post_y(z):
        return ry_seat + (ry_top - ry_seat) * (z - seat_rail_z) / (z_top - seat_rail_z)
    for sx in (-1, 1):
        x = sx * fx
        pipe(part, [(x, ry_foot, 0.010), (x, ry_seat, seat_rail_z), (x, ry_top, z_top)], pr, 'steel', R=0.10, cap1=True)
        pipe(part, [(x, 0.175, 0.010), (x, 0.165, seat_rail_z), (x, ry_seat + 0.004, seat_rail_z)], pr, 'steel', R=0.04, cap1=False)
        # 支柱の上の樹脂キャップ
        d = Vector((0, ry_top - ry_seat, z_top - seat_rail_z)).normalized()
        rot = Vector((0, 0, 1)).rotation_difference(d).to_matrix().to_4x4()
        lathe(part, [(0, -0.004), (0.0098, -0.004), (0.0100, 0.0), (0.0085, 0.006), (0.004, 0.0095), (0, 0.010)],
              'plastic', center=(x, ry_top, z_top), matrix=rot, nseg=20)
        # グライド
        for (y, tilt) in ((0.175, 0.026), (ry_foot, -0.13)):
            rot = Matrix.Rotation(tilt, 4, 'X')
            lathe(part, [(0, 0), (0.0105, 0), (0.0118, 0.0012), (0.0120, 0.004), (0.0120, 0.010), (0.0108, 0.012),
                         (0.0098, 0.0125), (0.0098, 0.018), (0, 0.018)], 'plastic', center=(x, y, 0), matrix=rot, nseg=20)
    # 座面の下の補強パイプ
    for y in (0.11, -0.13):
        pipe(part, [(-fx, y, seat_rail_z), (fx, y, seat_rail_z)], 0.008, 'steel', cap0=False, cap1=False, nseg=16)
    # --- 背もたれ (成形合板, 横方向に湾曲, 支柱の前にリベット止め)
    BW, BH, Rb = 0.38, 0.17, 0.80
    zc = 0.705
    tilt = math.atan2(-(ry_top - ry_seat), z_top - seat_rail_z)    # 後ろへの傾き
    py = post_y(zc) + pr                       # 支柱の前面
    yb = py - Rb * (1 - math.cos(fx / Rb))     # 中央の背面位置
    def back_def(c):
        x, h, tz = c.x, c.y, c.z
        rr = Rb - tz
        X = rr * math.sin(x / Rb)
        Y = yb + Rb - rr * math.cos(x / Rb)
        Z = zc + h
        # 支柱と同じだけ後ろに傾ける (中心 zc まわり)
        dy, dz = Y - yb, Z - zc
        Y2 = yb + dy * math.cos(tilt) - dz * math.sin(tilt)
        Z2 = zc + dy * math.sin(tilt) + dz * math.cos(tilt)
        return Vector((X, Y2, Z2))
    slab(part, rounded_rect(BW, BH, 0.035, 8), T, 0.0045, 3, 'ply_face', 'ply_edge',
         deform=back_def, cuts_x=[i * 0.01 for i in range(-18, 19)], cuts_y=[i * 0.02 for i in range(-4, 5)], uv_offset=(0.3, 0.1))
    # リベット (丸頭)
    for sx in (-1, 1):
        for dzr in (-0.045, 0.045):
            x = sx * fx
            c = back_def(Vector((x, dzr, T)))
            nrm = (back_def(Vector((x, dzr, T + 0.001))) - c).normalized()
            rot = Vector((0, 0, 1)).rotation_difference(nrm).to_matrix().to_4x4()
            lathe(part, [(0, -0.0005), (0.0050, -0.0005), (0.0048, 0.0010), (0.0035, 0.0024), (0, 0.0030)],
                  'zinc', center=c, matrix=rot, nseg=16)
    return finish(part, name, mats)

# =====================================================================
#  撮影用シーン (単体実行時)
# =====================================================================
def floor_planks_maps(name, size=2048, span=1.8, plank_w=0.075, seed=300):
    """フローリング (幅 75mm の板が span m 四方に並ぶ, 継ぎ目と板ごとの色差)"""
    alb, rough, hgt = wood_maps(name + "_src", size, (0.84, 0.70, 0.52), (0.74, 0.58, 0.40), 40, seed,
                                wear=1.0, warp_amt=0.35, raw=True)      # 明るいナラ/メープル系
    H = W = size
    rng = np.random.default_rng(seed + 9)
    px = plank_w / span * H
    out_a, out_r, out_h = np.empty_like(alb), np.empty_like(rough), np.empty_like(hgt)
    rows = np.arange(H)
    pid = (rows / px).astype(int)
    for p in range(pid.max() + 1):
        rsel = rows[pid == p]
        shift = rng.integers(0, W)
        tint = rng.uniform(0.93, 1.06) * np.array((1.0, rng.uniform(0.97, 1.02), rng.uniform(0.94, 1.04)))
        src = (rsel + rng.integers(0, H)) % H
        out_a[rsel] = np.roll(alb[src], shift, axis=1) * tint
        out_r[rsel] = np.roll(rough[src], shift, axis=1)
        out_h[rsel] = np.roll(hgt[src], shift, axis=1)
        # 板の継ぎ目 (長さ方向, 900mm 毎・ずらし)
        L = int(0.9 / span * W)
        off = rng.integers(0, L)
        for xj in range(off % L, W, L):
            out_a[rsel, max(xj - 1, 0):xj + 1] *= 0.80
            out_h[rsel, max(xj - 1, 0):xj + 1] -= 1.2
    f = (rows / px) % 1.0
    seam = (f < 0.012) | (f > 0.988)
    out_a[seam] *= 0.80
    out_h[seam] -= 1.2
    out_r = np.clip(out_r + 0.24, 0.5, 0.9)        # つや消しに近いウレタン塗装
    nrm = normal_from_height(out_h, 1.6)
    return (to_image(name + "_albedo", out_a), to_image(name + "_roughness", out_r, True),
            to_image(name + "_normal", nrm, True, fmt='PNG'))

def wood_floor_material(name="Floor_Planks", span=1.8):
    a, r, n = floor_planks_maps(name, span=span)
    mat = mat_textured(name, a, r, n, normal_strength=0.3)   # 反射をおさえた明るい床 (クリアコートなし)
    return mat

def build_showcase():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    scene = bpy.context.scene
    scene.name = "Showcase"
    mats = make_materials()
    desk_me = build_desk_mesh(mats)
    chair_me = build_chair_mesh(mats)
    coll = scene.collection
    desk = bpy.data.objects.new("Desk", desk_me); coll.objects.link(desk)
    chair = bpy.data.objects.new("Chair", chair_me); coll.objects.link(chair)
    chair.location = (0.02, -0.33, 0)
    chair.rotation_euler = (0, 0, math.radians(-6))
    # 2組目 (奥)
    desk2 = bpy.data.objects.new("Desk.002", desk_me); coll.objects.link(desk2)
    desk2.location = (0.0, 1.05, 0); desk2.rotation_euler = (0, 0, math.radians(1.2))
    chair2 = bpy.data.objects.new("Chair.002", chair_me); coll.objects.link(chair2)
    chair2.location = (-0.01, 1.05 - 0.20, 0); chair2.rotation_euler = (0, 0, math.radians(3))
    # 床と壁
    fm = bpy.data.meshes.new("Floor")
    fm.from_pydata([(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)], [], [(0, 1, 2, 3)])
    uvl = fm.uv_layers.new(name="UVMap")
    for i, li in enumerate(fm.loops):
        v = fm.vertices[li.vertex_index].co
        uvl.data[i].uv = (v.x / 1.8, v.y / 1.8)
    fm.materials.append(wood_floor_material())
    coll.objects.link(bpy.data.objects.new("Floor", fm))
    wm = bpy.data.meshes.new("Wall")
    wm.from_pydata([(-4, 2.2, 0), (4, 2.2, 0), (4, 2.2, 3), (-4, 2.2, 3)], [], [(0, 1, 2, 3)])
    wall = mat_textured("Showcase_Wall", color=(0.80, 0.78, 0.73), rough_val=0.9)
    wm.materials.append(wall)
    coll.objects.link(bpy.data.objects.new("Wall", wm))
    # 光: 左手の大きな窓 (面光源) + 天井の弱い蛍光灯 + 環境光
    ld = bpy.data.lights.new("Window_Light", 'AREA'); ld.shape = 'RECTANGLE'
    ld.size, ld.size_y, ld.energy, ld.color = 2.5, 1.6, 900, (1.0, 0.97, 0.93)
    lo = bpy.data.objects.new("Window_Light", ld); coll.objects.link(lo)
    lo.location = (-2.6, 0.2, 1.7); lo.rotation_euler = (0, math.radians(-70), 0)
    sd = bpy.data.lights.new("Sun", 'SUN'); sd.energy, sd.angle, sd.color = 2.5, math.radians(2), (1.0, 0.95, 0.88)
    so = bpy.data.objects.new("Sun", sd); coll.objects.link(so)
    so.rotation_euler = (math.radians(55), 0, math.radians(-120))
    cd = bpy.data.lights.new("Ceiling", 'AREA'); cd.size, cd.energy = 3.0, 120
    co = bpy.data.objects.new("Ceiling", cd); coll.objects.link(co); co.location = (0, 0, 3.0)
    world = bpy.data.worlds.new("Showcase_World"); scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.72, 0.78, 0.86, 1); bg.inputs["Strength"].default_value = 0.35
    cam_d = bpy.data.cameras.new("Camera"); cam_d.lens = 50
    cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 4.0
    cam = bpy.data.objects.new("Camera", cam_d); coll.objects.link(cam)
    cam.location = (1.45, -1.55, 1.18)
    target = Vector((0.0, 0.0, 0.48))
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam_d.dof.focus_object = desk
    scene.camera = cam
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 256
    scene.cycles.use_denoising = True
    try:
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Base Contrast'
    except Exception:
        pass
    return scene

if __name__ == "__main__":
    build_showcase()
    print("Desk & chair built.")
