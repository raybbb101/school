"""
学校の階段 (折り返し階段 + 階段室) — Blender Python script
Blender 4.2 以降 / 5.x で動作。何度でも使い回せるように「階段室を1つ作る関数」になっている。

    import stairs
    spec = stairs.StairSpec(levels=2)               # 1階 -> 2階 (3階建てなら levels=3)
    coll = stairs.build_stairwell(spec, origin=(14.20, 4.0, 0.0), name="Stair")

形 (よくある鉄筋コンクリートの学校の階段):
  ・階段室の内のり 幅 4.05 m。廊下側 (+Y) から入って、西半分 (フライト A) を南へ上り、
    踊り場 (奥行き 2.0 m) で折り返して、東半分 (フライト B) を北へ上ると上の階の廊下に出る。
  ・階高 3.20 m = けあげ 160 mm x 20 段 (1 フライト 10 段), 踏面 280 mm (小学校の基準: けあげ 16 cm 以下, 踏面 26 cm 以上)
  ・2 つのフライトの間は手すり壁 (厚み 120 mm, 上端は上のフライトの段鼻から 1.1 m) + ステンレスの笠木
  ・ビニル床シートの踏面とけこみ, アルミのノンスリップ (黒いゴム入り), ササラ幅木,
    外壁側は大人用 850 mm + 子ども用 650 mm の二段手すり, 踊り場の窓, 階数表示, 「右がわを歩こう」の貼り紙
  ・最上階は吹き抜けのまわりに高さ 1.1 m の手すり壁, 天井に蛍光灯

ローカル座標 (Z 上): 原点 = 階段室の内側の北西の角, 1 階の床の高さ。
  X 0..W (W = 内のり幅, 西 -> 東), Y 0 -> -L (北 = 廊下側 -> 南), Z 上。
  壁はこの外側に厚み wall で付く (西 X<0, 東 X>W, 南 Y<-L)。北 (Y=0) は廊下に向かって開いている。

使い方 (コマンドライン, 単体の見本):
  blender -b -P stairs.py -- [out_dir]       (bpy モジュールなら  python stairs.py [out_dir])
  -> out_dir/stairs.blend + stairs.glb (階段室だけ, 1階 -> 2階)
学校に組み込むのは ../corridor_2f/school_2f.py。
"""
import bpy
import bmesh
import math
import os
import sys
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling"),
           os.path.join(HERE, "..", "sliding_door"), os.path.join(HERE, "..", "corridor")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import numpy as np
import desk_chair as dc
import front_and_ceiling as fc
import corridor as cr

ub = fc.uv_box
wuv = cr.world_uv


class StairSpec:
    def __init__(self, width=4.05, wall=0.15, floor_h=3.20, ceil_h=3.00, slab=0.20, risers=20, tread=0.28,
                 landing=2.0, center=0.12, levels=2, rail_h=(0.85, 0.65), guard_h=1.10):
        self.W, self.wall, self.fh, self.ch, self.slab = width, wall, floor_h, ceil_h, slab
        self.N = risers                    # 1 階分の段数 (けあげの数)
        self.n = risers // 2               # 1 フライトの段数
        self.r = floor_h / risers          # けあげ
        self.T = tread                     # 踏面
        self.run = (self.n - 1) * tread    # 1 フライトの水平の長さ
        self.land = landing
        self.L = self.run + landing        # 階段室の奥行き (内のり)
        self.c = center
        self.wf = (width - center) / 2     # 1 フライトの幅
        self.levels = levels
        self.rail_h, self.guard_h = rail_h, guard_h
        self.top = (levels - 1) * floor_h + ceil_h + slab    # 壁のてっぺん
        self.soff = 0.18 / math.cos(math.atan2(self.r, self.T))   # スラブ 180 mm の鉛直方向の厚み

    # 段鼻の線 (level = 下の階の番号 0, 1, ...)
    def noseA(self, Y, level=0):
        return level * self.fh + self.r + (-Y) * self.r / self.T
    def noseB(self, Y, level=0):
        return level * self.fh + (self.n + 1) * self.r + (Y + self.run) * self.r / self.T
    # 中央の手すり壁の上端 (上のフライトの段鼻 + guard_h)
    def center_top(self, Y, level=0):
        return self.noseB(Y, level) + self.guard_h

    # ビューアや歩行用: (x, y) の床の高さの候補 (ローカル座標)
    def floor_heights(self, x, y):
        out = []
        for lv in range(self.levels - 1):
            z0 = lv * self.fh
            if -self.L <= y <= -self.run and 0 <= x <= self.W:
                out.append(z0 + self.n * self.r)
            if -self.run <= y <= 0:
                t = (-y) / self.run
                if 0 <= x <= self.wf:
                    out.append(z0 + t * self.n * self.r)
                if self.wf + self.c <= x <= self.W:
                    out.append(z0 + self.n * self.r + (1 - t) * self.n * self.r)
        return out


# =====================================================================
#  テクスチャと材質
# =====================================================================
def vinyl_maps(name, size=1024, seed=2100):
    """階段用ビニル床シート: 灰緑の地に細かいチップ, 歩くところが少し擦れて艶が落ちる"""
    H = W = size
    c1 = dc.fnoise(H, W, 1.5, 1.5, seed)
    c2 = dc.fnoise(H, W, 4.0, 4.0, seed + 1)
    tone = dc.fnoise(H, W, 90, 90, seed + 2)
    base = np.array((0.36, 0.43, 0.40))
    alb = base[None, None] * (1 + 0.04 * tone)[..., None]
    dark = np.clip(c1 - 1.5, 0, 1) * 0.5
    light = np.clip(-c2 - 1.7, 0, 1) * 0.5
    alb = alb * (1 - dark[..., None] * 0.5) + light[..., None] * np.array((0.25, 0.27, 0.25))
    sc = dc.scratches(H, W, 260, seed + 3, 6, 60, horizontal_bias=0.5)
    alb *= (1 - 0.18 * np.clip(sc, 0, 1))[..., None]
    rough = np.clip(0.42 + 0.08 * tone + 0.15 * np.clip(sc, 0, 1) + 0.04 * c2, 0.2, 0.85)
    nrm = dc.normal_from_height(c1 * 0.15 - sc * 0.2, 0.6)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))

SHARED = {   # 廊下と同じ材質 (名前で使い回す)
    'wall': "Corridor_Wall", 'beam': "Corridor_Beam", 'ceil': "Corridor_Ceiling", 'skirt': "Corridor_Baseboard",
    'concrete': "FutureRoom_Concrete", 'frame': "Window_Frame", 'wglass': "Corridor_Window_Glass",
    'floor': "Corridor_Floor", 'paper_y': "Poster_Paper_Yellow", 'paper_w': "Poster_Paper_White", 'ink': "Sign_Ink",
    'ink_red': "Sign_Ink_Red", 'pin': "Pin_Plastic", 'acrylic': "Sign_Acrylic_White", 'steel_w': "Fixture_WhitePaint",
    'tube': "Fluorescent_Tube", 'socket': "Tube_Socket", 'wains': "Corridor_Wainscot",
}

class keep_images:
    """with keep_images(): ... の中では、同じ名前の画像が既にあれば作り直さずにそれを使う。
    (dc.to_image は同じ名前の画像を消して作り直すので、使用中の材質の画像が消えてしまうのを防ぐ)"""
    def __enter__(self):
        self.orig = dc.to_image
        dc.to_image = lambda name, arr, *a, **k: bpy.data.images.get(name) or self.orig(name, arr, *a, **k)
    def __exit__(self, *exc):
        dc.to_image = self.orig

def stair_materials():
    M = {}
    if any(bpy.data.materials.get(n) is None for n in SHARED.values()):
        with keep_images():
            CM = cr.corridor_materials()
        for k, n in SHARED.items():
            M[k] = bpy.data.materials.get(n) or CM[k]
    else:
        for k, n in SHARED.items():
            M[k] = bpy.data.materials[n]
    M['fixture'] = M['steel_w']
    g = cr._get
    def vinyl():
        a, r, n = vinyl_maps("Stair_Vinyl")
        return dc.mat_textured("Stair_Vinyl", a, r, n, normal_strength=0.35, coat=0.15, coat_rough=0.2)
    M['vinyl'] = g("Stair_Vinyl", vinyl)
    def nosing():
        pr, pn = dc.paint_maps("Stair_Nosing", 256, 2110)
        return dc.mat_textured("Stair_Nosing_Alu", color=(0.72, 0.73, 0.74), rough=pr, metallic=0.9, nrm=pn, normal_strength=0.3)
    M['nosing'] = g("Stair_Nosing_Alu", nosing)
    M['rubber'] = g("Stair_Nosing_Rubber", lambda: dc.mat_textured("Stair_Nosing_Rubber", color=(0.035, 0.035, 0.035), rough_val=0.75))
    M['rail'] = g("Handrail_Stainless", lambda: dc.mat_textured("Handrail_Stainless", color=(0.82, 0.82, 0.81), rough_val=0.22, metallic=1.0))
    M['bracket'] = g("Handrail_Bracket", lambda: dc.mat_textured("Handrail_Bracket", color=(0.60, 0.60, 0.60), rough_val=0.35, metallic=1.0))
    M['soffit'] = M['beam']
    M['sign_green'] = g("Floor_Sign_Green", lambda: dc.mat_textured("Floor_Sign_Green", color=(0.05, 0.32, 0.20), rough_val=0.35))
    M['sign_white'] = M['acrylic']
    return M


# =====================================================================
#  形のヘルパー
# =====================================================================
def prism_x(p, x0, x1, pts, keys, cap_key, uv=None):
    """YZ 平面の多角形 pts [(y, z)] を X 方向 x0..x1 に押し出す。keys[i] = 辺 i (pts[i] -> pts[i+1]) の側面の材質"""
    bm, uvl = p.new_tmp()
    n = len(pts)
    A = [bm.verts.new((x0, y, z)) for y, z in pts]
    B = [bm.verts.new((x1, y, z)) for y, z in pts]
    capA = bm.faces.new(A)
    capB = bm.faces.new(list(reversed(B)))
    for f in (capA, capB):
        f.material_index = p.mi(cap_key)
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((A[i], A[j], B[j], B[i]))
        f.material_index = p.mi(keys[i % len(keys)] if isinstance(keys, list) else keys)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    fn = uv or wuv(1.0)
    for f in bm.faces:
        ax = max(range(3), key=lambda i: abs(f.normal[i]))
        for l in f.loops:
            l[uvl].uv = fn(l.vert.co, ax)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    p.merge(bm)

def wall_with_holes(p, axis, u0, u1, t0, t1, z0, z1, holes, key, uv=None):
    """平らな壁 (axis='x' なら X 方向に u0..u1, 厚みは Y の t0..t1)。holes = [(u0, u1, z0, z1)] の穴を開ける"""
    us = sorted(set([u0, u1] + [v for h in holes for v in h[:2]]))
    zs = sorted(set([z0, z1] + [v for h in holes for v in h[2:]]))
    for za, zb in zip(zs[:-1], zs[1:]):
        run = None
        for ua, ubb in zip(us[:-1], us[1:]):
            um, zm = (ua + ubb) / 2, (za + zb) / 2
            inside = any(h[0] <= um <= h[1] and h[2] <= zm <= h[3] for h in holes)
            if not inside:
                run = (run[0], ubb) if run else (ua, ubb)
            if inside or ubb == us[-1]:
                if run:
                    if axis == 'x':
                        ub(p, run[0], run[1], t0, t1, za, zb, key, bevel=0, uv_fn=uv or wuv(1.0))
                    else:
                        ub(p, t0, t1, run[0], run[1], za, zb, key, bevel=0, uv_fn=uv or wuv(1.0))
                run = None

def window_x(p, glass, x0, x1, z0, z1, y_in, y_out):
    """X 方向に並ぶ引き違い窓 (アルミ)。y_in = 室内側の壁の面"""
    F, D = 0.04, 0.07
    yc = (y_in + y_out) / 2
    s = 1 if y_out > y_in else -1
    xm = (x0 + x1) / 2
    for (a, b, c, d) in ((x0, x0 + F, z0, z1), (x1 - F, x1, z0, z1), (x0, x1, z0, z0 + F), (x0, x1, z1 - F, z1)):
        ub(p, a, b, yc - D / 2, yc + D / 2, c, d, 'frame', bevel=0.002, segs=1)
    # 障子 2 枚
    sw = (x1 - x0 - 2 * F) / 2 + 0.03
    for k, sx0 in enumerate((x0 + F, x1 - F - sw)):
        sy = yc + (-0.016 if k == 0 else 0.016)
        sx1 = sx0 + sw
        S = 0.035
        for (a, b, c, d) in ((sx0, sx0 + S, z0 + F, z1 - F), (sx1 - S, sx1, z0 + F, z1 - F),
                             (sx0 + S, sx1 - S, z0 + F, z0 + F + S + 0.01), (sx0 + S, sx1 - S, z1 - F - S, z1 - F)):
            ub(p, a, b, sy - 0.013, sy + 0.013, c, d, 'frame', bevel=0.002, segs=1)
        if k == 0:
            ub(p, sx1 - 0.03, sx1 - 0.005, sy - 0.03, sy - 0.013, (z0 + z1) / 2 - 0.03, (z0 + z1) / 2 + 0.03, 'frame', bevel=0.003, segs=1)
        ub(glass, sx0 + S, sx1 - S, sy - 0.003, sy + 0.003, z0 + F + S + 0.01, z1 - F - S, 'wglass', bevel=0)
    # 窓台
    ya, yb = sorted((y_in - s * 0.03, yc - s * D / 2))
    ub(p, x0 - 0.02, x1 + 0.02, ya, yb, z0 - 0.02, z0, 'wains', bevel=0.003, uv_fn=wuv(0.8))

def rail(p, pts, key='rail', r=0.017, brackets=None):
    dc.pipe(p, pts, r, key, nseg=14, R=0.10)
    for (bw, br) in brackets or []:
        # bw = 壁の上の点, br = 手すりの中心 (bw から水平に出て, 上に曲がる)
        q = (br[0], br[1], br[2] - 0.065)
        dc.pipe(p, [(bw[0], bw[1], q[2]), q, (br[0], br[1], br[2] - r * 0.6)], 0.007, 'bracket', nseg=8, R=0.02)
        if abs(br[0] - bw[0]) > abs(br[1] - bw[1]):      # 壁は X を向いている
            sx = 1 if br[0] > bw[0] else -1
            xa, xb = sorted((bw[0], bw[0] + sx * 0.006))
            ub(p, xa, xb, bw[1] - 0.035, bw[1] + 0.035, q[2] - 0.035, q[2] + 0.035, 'bracket', bevel=0.002, segs=1)
        else:
            sy = 1 if br[1] > bw[1] else -1
            ya, yb = sorted((bw[1], bw[1] + sy * 0.006))
            ub(p, bw[0] - 0.035, bw[0] + 0.035, ya, yb, q[2] - 0.035, q[2] + 0.035, 'bracket', bevel=0.002, segs=1)

def along(pts, step=0.9, margin=0.12):
    """折れ線の上に step ごとの点 (ブラケットの位置)"""
    out, acc = [], 0.0
    segs = [(Vector(a), Vector(b)) for a, b in zip(pts[:-1], pts[1:])]
    total = sum((b - a).length for a, b in segs)
    n = max(2, int((total - 2 * margin) / step) + 1)
    targets = [margin + i * (total - 2 * margin) / (n - 1) for i in range(n)]
    for t in targets:
        s = 0.0
        for a, b in segs:
            L = (b - a).length
            if s + L >= t - 1e-9:
                out.append(a + (b - a) * ((t - s) / max(L, 1e-9)))
                break
            s += L
    return out


# =====================================================================
#  階段室
# =====================================================================
class _B:
    def __init__(self, coll, M, prefix, origin):
        self.coll, self.M, self.prefix, self.origin = coll, M, prefix, Vector(origin)
        self.objs = []
    def part(self, slots):
        return dc.Part(slots)
    def done(self, name, part):
        nm = self.prefix + name
        o = bpy.data.objects.new(nm, dc.finish(part, nm, self.M))
        o.location = self.origin
        self.coll.objects.link(o)
        self.objs.append(o)
        return o
    def inst(self, name, me, loc, rot=(0, 0, 0)):
        o = bpy.data.objects.new(self.prefix + name, me)
        o.location = self.origin + Vector(loc)
        o.rotation_euler = rot
        self.coll.objects.link(o)
        self.objs.append(o)
        return o


def flights(B, S, lv):
    """1 つの階の A・踊り場・B (lv = 0 なら地面の上なので中は詰まっている)"""
    z0 = lv * S.fh
    r, T, n, run, L = S.r, S.T, S.n, S.run, S.L
    grounded = lv == 0
    p = B.part(['vinyl', 'soffit', 'concrete', 'wall'])
    # ---- フライト A (西, 南へ上る) + 踊り場の西側
    top = []
    for k in range(1, n):
        top += [(-(k - 1) * T, z0 + k * r), (-k * T, z0 + k * r)]
    top += [(-run, z0 + n * r), (-L, z0 + n * r)]
    if grounded:
        pts = [(0.0, z0)] + top + [(-L, z0)]
        keys = ['vinyl'] * (len(pts) - 2) + ['concrete', 'concrete']
    else:
        sA = lambda Y: S.noseA(Y, lv) - r - S.soff
        pts = [(0.0, z0 - S.slab)] + top + [(-L, z0 + n * r - S.slab), (-run, z0 + n * r - S.slab), (-run + 0.0001, sA(-run))]
        keys = ['vinyl'] + ['vinyl'] * (len(top) - 1) + ['soffit'] * 4
    prism_x(p, 0.0, S.wf, pts, keys, 'wall')
    # ---- 中央の手すり壁 + 踊り場の真ん中
    xc0, xc1 = S.wf, S.wf + S.c
    ct = lambda Y: S.center_top(Y, lv)
    if grounded:
        pts = [(0.0, z0), (0.0, ct(0.0)), (-run, ct(-run)), (-run, z0 + n * r), (-L, z0 + n * r), (-L, z0)]
    else:
        pts = [(0.0, z0 - S.slab), (0.0, ct(0.0)), (-run, ct(-run)), (-run, z0 + n * r), (-L, z0 + n * r),
               (-L, z0 + n * r - S.slab), (-run, z0 + n * r - S.slab)]
    prism_x(p, xc0, xc1, pts, ['wall', 'wall', 'wall', 'vinyl', 'concrete', 'wall', 'wall'], 'wall')
    # ---- フライト B (東, 北へ上る) + 踊り場の東側
    pts = [(-L, z0 + n * r), (-run, z0 + n * r)]
    for j in range(1, n):
        pts += [(-run + (j - 1) * T, z0 + (n + j) * r), (-run + j * T, z0 + (n + j) * r)]
    sB = lambda Y: S.noseB(Y, lv) - r - S.soff
    nt = len(pts)
    if grounded:
        pts += [(0.0, sB(0.0)), (-run, sB(-run)), (-run, z0), (-L, z0)]
        keys = ['vinyl'] * (nt - 1) + ['soffit', 'soffit', 'wall', 'concrete', 'concrete']
    else:
        pts += [(0.0, sB(0.0)), (-run, sB(-run)), (-run, z0 + n * r - S.slab), (-L, z0 + n * r - S.slab)]
        keys = ['vinyl'] * (nt - 1) + ['soffit', 'soffit', 'soffit', 'soffit', 'wall']
    prism_x(p, xc1, S.W, pts, keys, 'wall')
    B.done(f"Flights_{lv+1}F", p)

    # ---- ノンスリップ (アルミ + 黒いゴム 2 本)
    p = B.part(['nosing', 'rubber'])
    def nose(xa, xb, Ye, ze, d):
        ya, yb = sorted((Ye - d * 0.002, Ye + d * 0.045))
        ub(p, xa + 0.01, xb - 0.01, ya, yb, ze, ze + 0.003, 'nosing', bevel=0.0012, segs=1)
        ub(p, xa + 0.01, xb - 0.01, Ye - d * 0.002, Ye + d * 0.0005, ze - 0.035, ze + 0.003, 'nosing', bevel=0.001, segs=1)
        for off in (0.012, 0.028):
            y0, y1 = sorted((Ye + d * (off - 0.004), Ye + d * (off + 0.004)))
            ub(p, xa + 0.03, xb - 0.03, y0, y1, ze + 0.003, ze + 0.0045, 'rubber', bevel=0.0008, segs=1)
    for k in range(1, n):
        nose(0.0, S.wf, -(k - 1) * T, z0 + k * r, -1)
    nose(0.0, S.wf, -run, z0 + n * r, -1)
    for j in range(1, n):
        nose(S.wf + S.c, S.W, -run + (j - 1) * T, z0 + (n + j) * r, 1)
    nose(S.wf + S.c, S.W, 0.0, z0 + 2 * n * r + 0.004, 1)
    B.done(f"Nosing_{lv+1}F", p)

    # ---- ササラ幅木 (壁に沿って段の形に合わせた帯)
    p = B.part(['skirt'])
    hA = lambda Y: S.noseA(Y, lv)
    hB = lambda Y: S.noseB(Y, lv)
    pa = [(0.0, hA(0.0) + 0.10), (-run, z0 + n * r + 0.10), (-L, z0 + n * r + 0.10), (-L, z0 + n * r - 0.02),
          (-run, hA(-run) - r - 0.02), (0.0, z0 - 0.02 + (0 if grounded else 0))]
    prism_x(p, 0.0, 0.012, pa, 'skirt', 'skirt')                    # 西の壁
    prism_x(p, S.wf - 0.012, S.wf, [q for q in pa if q[0] >= -run - 1e-6] if False else
            [(0.0, hA(0.0) + 0.10), (-run, z0 + n * r + 0.10), (-run, hA(-run) - r - 0.02), (0.0, z0 - 0.02)], 'skirt', 'skirt')
    pb = [(0.0, hB(0.0) + 0.10), (-run, hB(-run) + 0.10), (-run - 0.25, z0 + n * r + 0.10), (-L, z0 + n * r + 0.10),
          (-L, z0 + n * r - 0.02), (-run, z0 + n * r - 0.02), (0.0, hB(0.0) - r - 0.03)]
    prism_x(p, S.W - 0.012, S.W, pb, 'skirt', 'skirt')               # 東の壁
    prism_x(p, S.wf + S.c, S.wf + S.c + 0.012,
            [(0.0, hB(0.0) + 0.10), (-run, hB(-run) + 0.10), (-run, z0 + n * r - 0.02), (0.0, hB(0.0) - r - 0.03)], 'skirt', 'skirt')
    ub(p, 0.0, S.W, -L, -L + 0.012, z0 + n * r - 0.02, z0 + n * r + 0.10, 'skirt', bevel=0.002)   # 踊り場の南の壁
    if grounded:   # 1 階の B の下 (床の上の普通の幅木)
        ub(p, S.W - 0.012, S.W, -run, 0.0, z0, z0 + 0.08, 'skirt', bevel=0.002)
        ub(p, S.wf + S.c, S.wf + S.c + 0.012, -run, 0.0, z0, z0 + 0.08, 'skirt', bevel=0.002)
        ub(p, S.wf + S.c, S.W, -run - 0.0, -run + 0.012, z0, z0 + 0.08, 'skirt', bevel=0.002)
    B.done(f"Skirting_{lv+1}F", p)

    # ---- 手すり
    p = B.part(['rail', 'bracket'])
    xo = 0.065
    for h in S.rail_h:
        pts = [(xo, -0.06, hA(-0.06) + h), (xo, -run, z0 + n * r + h), (xo, -L + xo, z0 + n * r + h),
               (S.W - xo, -L + xo, z0 + n * r + h), (S.W - xo, -run - 0.30, z0 + n * r + h),
               (S.W - xo, -run + 0.10, hB(-run + 0.10) + h), (S.W - xo, -0.06, hB(-0.06) + h)]
        br = []
        for q in along(pts, 1.0, 0.15):
            if q.x < 0.1:
                br.append(((0.0, q.y, q.z), tuple(q)))
            elif q.x > S.W - 0.1:
                br.append(((S.W, q.y, q.z), tuple(q)))
            else:
                br.append(((q.x, -L, q.z), tuple(q)))
        rail(p, pts, brackets=br)
    # 中央の壁の両側 (大人用だけ)
    h = S.rail_h[0]
    xa = S.wf - 0.055
    pts = [(xa, -0.06, hA(-0.06) + h), (xa, -run + 0.06, hA(-run + 0.06) + h)]
    rail(p, pts, brackets=[((S.wf, q.y, q.z), tuple(q)) for q in along(pts, 1.0, 0.2)])
    xb = S.wf + S.c + 0.055
    pts = [(xb, -run + 0.10, hB(-run + 0.10) + h), (xb, -0.06, hB(-0.06) + h)]
    rail(p, pts, brackets=[((S.wf + S.c, q.y, q.z), tuple(q)) for q in along(pts, 1.0, 0.2)])
    # 中央の壁の笠木 (ステンレスの丸い笠木)
    xm = S.wf + S.c / 2
    zc = lambda Y: S.center_top(Y, lv) + 0.028
    dc.pipe(p, [(xm, -run + 0.03, zc(-run + 0.03)), (xm, 0.0, zc(0.0))], 0.032, 'rail', nseg=18, R=0.0)
    B.done(f"Handrails_{lv+1}F", p)


def walls(B, S):
    """西・東・南の壁 (全部の階を通して), 踊り場の窓"""
    M = B.M
    L, W, t = S.L, S.W, S.wall
    p = B.part(['wall', 'frame', 'wains'])
    glass = B.part(['wglass'])
    wins = []
    for lv in range(S.levels - 1):
        zl = lv * S.fh + S.n * S.r
        wins.append((W / 2 - 1.30, W / 2 + 1.30, zl + 0.85, zl + 2.35))
    wall_with_holes(p, 'x', -t, W + t, -L - t, -L, 0.0, S.top, wins, 'wall')
    for (a, b, c, d) in wins:
        window_x(p, glass, a, b, c, d, -L, -L - t)
    B.done("S_Wall", p)
    B.done("S_Window_Glass", glass)
    p = B.part(['wall'])
    ub(p, -t, 0.0, -L - t, 0.0, 0.0, S.top, 'wall', bevel=0, uv_fn=wuv(1.0))
    B.done("W_Wall", p)
    p = B.part(['wall'])
    ub(p, W, W + t, -L - t, 0.0, 0.0, S.top, 'wall', bevel=0, uv_fn=wuv(1.0))
    B.done("E_Wall", p)


def floors_and_top(B, S):
    """1 階の床 (B の下と入口), 各階の到着の床, 最上階の手すり壁と天井と照明"""
    W, L = S.W, S.L
    p = B.part(['floor', 'vinyl'])
    ub(p, S.wf + S.c, W, -S.run, 0.0, -0.012, 0.0, 'floor', bevel=0, uv_fn=wuv(1.2))
    ub(p, 0.0, W, 0.0, 0.155, -0.012, 0.0, 'floor', bevel=0, uv_fn=wuv(1.2))
    for lv in range(1, S.levels):
        z = lv * S.fh
        ub(p, S.wf + S.c, W, 0.0, 0.155, z, z + 0.004, 'vinyl', bevel=0, uv_fn=wuv(1.0))
    B.done("Floor", p)
    # 最上階: 吹き抜けの手すり壁 (A の上) と 天井
    zt = (S.levels - 1) * S.fh
    p = B.part(['wall', 'rail', 'skirt'])
    ub(p, 0.0, S.wf + S.c, 0.0, 0.155, zt, zt + S.guard_h, 'wall', bevel=0.004, uv_fn=wuv(1.0))
    ub(p, 0.0, S.wf + S.c, 0.155, 0.167, zt, zt + 0.08, 'skirt', bevel=0.002)
    dc.pipe(p, [(0.0, 0.0775, zt + S.guard_h + 0.028), (S.wf + S.c / 2, 0.0775, zt + S.guard_h + 0.028)], 0.032, 'rail', nseg=18, R=0.0)
    # 中間の階 (3 階建て以上) は A の上に次のフライトがあるので手すり壁は最上階だけ
    B.done("Guard", p)
    p = B.part(['ceil', 'concrete'])
    zc = zt + S.ch
    ub(p, 0.0, W, -L, 0.0, zc, zc + 0.012, 'ceil', bevel=0, uv_fn=wuv(1.2, (0.25, 0.1)))
    ub(p, -S.wall, W + S.wall, -L - S.wall, 0.0, zc + 0.012, zc + S.slab, 'concrete', bevel=0, uv_fn=wuv(2.0))
    B.done("Ceiling", p)
    me = bpy.data.meshes.get("Ceiling_Fluorescent") or fc.build_fixture_mesh(B.M)
    for i, y in enumerate((-S.run * 0.45, -S.run - S.land * 0.5)):
        B.inst(f"Ceiling_Light_{i+1:02d}", me, (W / 2, y, zc), (0, 0, math.radians(90)))


def signs(B, S):
    """階数表示と貼り紙"""
    p = B.part(['sign_green', 'sign_white', 'paper_y', 'ink', 'ink_red', 'pin', 'acrylic'])
    for lv in range(S.levels - 1):
        z0 = lv * S.fh
        zl = z0 + S.n * S.r
        # 踊り場の西の壁: 「↑2F  ↓1F」
        y = -S.run - S.land / 2
        ub(p, 0.0, 0.012, y - 0.22, y + 0.22, zl + 1.65, zl + 2.05, 'sign_green', bevel=0.004)
        Mf = cr.face_matrix((0.0125, y, zl + 1.85), '+X')
        cr.text(p, f"↑{lv+2}F", 0.13, 'sign_white', Mf @ Matrix.Translation((0, 0.07, 0)))
        cr.text(p, f"↓{lv+1}F", 0.10, 'sign_white', Mf @ Matrix.Translation((0, -0.09, 0)))
        # 貼り紙「かいだんは 右がわを 歩こう」(フライト A の西の壁, 少し上)
        yp = -S.run * 0.55
        zp = S.noseA(yp, lv) + 1.45
        ub(p, 0.0, 0.002, yp - 0.21, yp + 0.21, zp - 0.15, zp + 0.15, 'paper_y', bevel=0)
        Mf = cr.face_matrix((0.0026, yp, zp), '+X')
        cr.text(p, "かいだんは", 0.050, 'ink', Mf @ Matrix.Translation((0, 0.075, 0)))
        cr.text(p, "右がわを歩こう", 0.050, 'ink_red', Mf @ Matrix.Translation((0, 0.0, 0)))
        cr.text(p, "はしらない・おさない", 0.030, 'ink', Mf @ Matrix.Translation((0, -0.085, 0)))
        for sy in (-1, 1):
            dc.pipe(p, [(0.002, yp + sy * 0.19, zp + 0.13), (0.008, yp + sy * 0.19, zp + 0.13)], 0.0055, 'pin', nseg=10, R=0.0)
    # 各階の入口の階数表示 (東の壁, 廊下から見える所)
    for lv in range(S.levels):
        z = lv * S.fh + 2.30
        ub(p, S.W - 0.012, S.W, -0.70, -0.30, z, z + 0.30, 'sign_green', bevel=0.004)
        cr.text(p, f"{lv+1}F", 0.20, 'sign_white', cr.face_matrix((S.W - 0.0125, -0.50, z + 0.15), '-X'))
    B.done("Signs", p)


def build_stairwell(spec=None, origin=(0.0, 0.0, 0.0), name="Stair", parent_coll=None, M=None):
    """階段室を 1 つ作る。返り値 = コレクション。オブジェクト名は name + '_' + 部品名"""
    S = spec or StairSpec()
    coll = bpy.data.collections.new(name)
    (parent_coll or bpy.context.scene.collection).children.link(coll)
    M = M or stair_materials()
    B = _B(coll, M, name + "_", origin)
    for lv in range(S.levels - 1):
        flights(B, S, lv)
    walls(B, S)
    floors_and_top(B, S)
    signs(B, S)
    coll["stair_spec"] = str(dict(W=S.W, L=S.L, run=S.run, fh=S.fh, levels=S.levels, wf=S.wf, c=S.c, n=S.n, r=S.r, T=S.T))
    return coll


# =====================================================================
#  単体の見本
# =====================================================================
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    out = argv[0] if argv else HERE
    bpy.ops.wm.read_factory_settings(use_empty=True)
    S = StairSpec()
    coll = build_stairwell(S, (0, 0, 0), "Stair")
    # 廊下の切れ端 (床だけ) と 2 階の床
    M = stair_materials()
    p = dc.Part(['floor', 'concrete'])
    ub(p, -S.wall, S.W + S.wall, 0.0, 2.7, -0.012, 0.0, 'floor', bevel=0, uv_fn=wuv(1.2))
    ub(p, -S.wall, S.W + S.wall, 0.0, 2.7, S.fh - 0.2, S.fh, 'concrete', bevel=0, uv_fn=wuv(2.0))
    o = bpy.data.objects.new("Showcase_Floors", dc.finish(p, "Showcase_Floors", M))
    coll.objects.link(o)
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "stairs.blend"), compress=True)
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob.name in coll.all_objects)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, "stairs.glb"), export_format='GLB', use_selection=True,
                              export_apply=True, export_extras=True, export_yup=True,
                              export_image_format='JPEG', export_jpeg_quality=88)
    print("Stairs built ->", out)


if __name__ == "__main__":
    if bpy.app.background or "--" in sys.argv or not bpy.data.filepath:
        main()
    else:
        build_stairwell(StairSpec(), (0, 0, 0))
