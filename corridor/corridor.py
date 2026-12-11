"""
学校の廊下 + 教室の引き戸 — Blender Python script
Blender 4.2 以降 / 5.x で動作。

教室 (../classroom/classroom.blend) の北側 (+Y) に沿って走る片廊下を作り、
教室の2つの出入口に引き戸 (../sliding_door/sliding_door.py) を付ける。
廊下にはところどころ「空き」があり、そこは将来の部屋になる (床にコンクリートの土間だけ置いてある)。

使い方 (コマンドライン):
  blender -b -P corridor.py -- [classroom.blend] [out_dir]
  (bpy モジュールなら  python corridor.py [classroom.blend] [out_dir])
  -> out_dir/school_corridor.blend (教室 + 廊下 + 扉。元の classroom.blend は書き換えない)
     out_dir/corridor.glb          (廊下 + 扉だけ。ビューア用)
Blender の画面で Run Script した場合は、今開いている .blend に廊下と扉を足すだけ。

座標 (教室と同じ): Z 上, 原点 = 教室の床の中心。教室の北の壁 = Y 4.00..4.155, 出入口の中心 X = -3.2 (前) / +3.2 (後ろ)
廊下:
  幅 2.70 m (Y 4.155..6.855), 天井高 3.00 m, 北の外壁 180 mm (窓は腰高 900, 上端 2450)
  長さ X -14.05 .. 18.40。柱割り (X) = -13.80 / -4.575 / 4.575 / 13.80 (柱 500 x 300 mm 出, 梁せい 450 mm)
  空き (将来の部屋):
    FutureRoom_West   南側 X -14.05..-4.825   (教室の西隣)
    FutureRoom_East   南側 X  4.825..13.55    (教室の東隣)
    FutureRoom_Stairs 南側 X 14.05..18.40     (階段・昇降口など)
    FutureRoom_North  北側 X  7.20..11.20     (トイレ・手洗いなど)
    東の端 X=18.40 は開いたまま (廊下の続き)
  備品: Pタイルの床, 岩綿吸音板の天井, 梁, 蛍光灯 (消灯), 火災感知器, 腰壁と巾木,
        掲示板 (掲示物つき), 教室札「1年1組」, 手洗い場 (ステンレス流し・蛇口4つ・レモン石けん),
        屋内消火栓, 消火器, 避難口誘導灯, 「ろうかは しずかに」の貼り紙
"""
import bpy
import bmesh
import math
import os
import sys
import numpy as np
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling"),
           os.path.join(HERE, "..", "sliding_door")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import desk_chair as dc
import front_and_ceiling as fc
import sliding_door as sd

# ---- 寸法
CY0, CW = 4.155, 2.70
CY1 = CY0 + CW                 # 6.855 北の壁の内側の面
NWT = 0.18
CY2 = CY1 + NWT                # 7.035 北の壁の外側
CX0, CX1 = -14.05, 18.40
WEST_T = 0.18
H = 3.00
SLAB = 0.20
GRID = [-13.80, -4.575, 4.575, 13.80]
COL_W, COL_P = 0.50, 0.30
BEAM_W, BEAM_D = 0.40, 0.45
SILL, HEAD = 0.90, 2.45
DOOR_X = [-3.2, 3.2]
DOOR_LEAD = [-1, 1]            # 前の戸は +X へ, 後ろの戸は -X へ開く (どちらも教室の真ん中側へ)
OPEN_DX = 1.02
NORTH_GAP = (7.20, 11.20)
SOLID_N = [(-8.30, -6.70)]     # 北の壁で窓を入れない所 (消火栓)
SINK_X = (-1.80, 1.80)
CLASS_PLATE = "1年1組"         # 教室札 (2 階の廊下は corridor_2f.py が "2年1組" に変える)
FUTURE = {                     # 名前: (x0, x1, y0, y1)
    "FutureRoom_West": (-14.05, -4.825, -4.15, CY0),
    "FutureRoom_East": (4.825, 13.55, -4.15, CY0),
    "FutureRoom_Stairs": (14.05, 18.40, -4.15, CY0),
    "FutureRoom_North": (NORTH_GAP[0], NORTH_GAP[1], CY1, 11.0),
}

ub = fc.uv_box


# =====================================================================
#  テクスチャ (numpy)
# =====================================================================
def ptile_maps(name, size=2048, tiles=4, seed=1200):
    """Pタイル (ビニル床タイル 300 角) 4x4 枚 = 1.2 m 角。チップの斑, 目地, ワックスのムラ, 靴の擦れ跡"""
    H = W = size
    rng = np.random.default_rng(seed)
    t = size // tiles
    yy, xx = np.mgrid[0:H, 0:W]
    ti, tj = yy // t, xx // t
    base = np.array((0.74, 0.72, 0.64))
    tile_tone = rng.normal(0, 0.035, (tiles, tiles))[ti, tj]
    chips = dc.fnoise(H, W, 2.0, 2.0, seed + 1)
    chips2 = dc.fnoise(H, W, 6.0, 6.0, seed + 2)
    dark = np.clip(chips - 1.6, 0, 1) * 0.5 + np.clip(chips2 - 1.9, 0, 1) * 0.35
    light = np.clip(-chips - 1.8, 0, 1) * 0.35
    alb = base[None, None, :] * (1 + tile_tone)[..., None]
    alb = alb * (1 - dark[..., None] * np.array((0.55, 0.55, 0.6))) + light[..., None] * 0.15
    # 目地 (細い暗い線)
    fy, fx = (yy % t), (xx % t)
    gd = np.minimum(np.minimum(fy, t - 1 - fy), np.minimum(fx, t - 1 - fx)).astype(float)
    seam = np.exp(-(gd / 1.8) ** 2)
    alb *= (1 - 0.5 * seam)[..., None]
    # 擦れ跡・靴跡 (黒い短い弧)
    sc = dc.scratches(H, W, 380, seed + 3, 8, 90, horizontal_bias=0.7)
    alb *= (1 - 0.25 * np.clip(sc, 0, 1))[..., None]
    wax = dc.fnoise(H, W, 120, 260, seed + 4)
    alb *= (1 + 0.025 * wax)[..., None]
    rough = np.clip(0.28 + 0.06 * wax + 0.18 * seam + 0.15 * np.clip(sc, 0, 1) + 0.05 * dc.fnoise(H, W, 30, 30, seed + 5), 0.12, 0.8)
    hgt = -seam * 1.0 - sc * 0.2
    nrm = dc.normal_from_height(hgt, 1.2)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))

def ceiling_board_maps(name, size=1024, seed=1300):
    """岩綿吸音板 (トラバーチン模様: 細かい虫食い穴) 600 x 300 枚, 1.2 m 角を 1 枚に"""
    H = W = size
    yy, xx = np.mgrid[0:H, 0:W]
    holes = dc.fnoise(H, W, 1.3, 2.2, seed)
    worms = np.clip(holes - 1.7, 0, 1) + 0.6 * np.clip(dc.fnoise(H, W, 0.8, 4.0, seed + 1) - 2.0, 0, 1)
    tone = dc.fnoise(H, W, 80, 80, seed + 2)
    base = np.array((0.93, 0.925, 0.90))
    alb = base[None, None] * (1 + 0.015 * tone)[..., None] * (1 - 0.35 * np.clip(worms, 0, 1))[..., None]
    # 板の継ぎ目 (600 方向に 2 枚, 300 方向に 4 枚)
    ty, tx = H // 4, W // 2
    gy = np.minimum(yy % ty, ty - 1 - yy % ty)
    gx = np.minimum(xx % tx, tx - 1 - xx % tx)
    seam = np.exp(-(np.minimum(gy, gx) / 1.2) ** 2)
    alb *= (1 - 0.25 * seam)[..., None]
    rough = np.clip(0.9 - 0.02 * tone, 0.7, 1.0)
    nrm = dc.normal_from_height(-np.clip(worms, 0, 1) * 1.2 - seam * 1.0, 1.0)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))

def cork_maps(name, size=512, seed=1400):
    H = W = size
    g = dc.fnoise(H, W, 1.0, 1.0, seed)
    g2 = dc.fnoise(H, W, 3.0, 3.0, seed + 1)
    k = np.clip(0.5 + 0.25 * g + 0.2 * g2, 0, 1)
    alb = np.array((0.70, 0.52, 0.33))[None, None] * (1 - k[..., None] * 0.45)
    pins = dc.scratches(H, W, 150, seed + 2, 1, 3)     # 画びょうの穴
    alb *= (1 - 0.5 * np.clip(pins, 0, 1))[..., None]
    nrm = dc.normal_from_height(g * 0.6 + g2 * 0.4 - pins, 0.8)
    return dc.to_image(name + "_albedo", alb), dc.to_image(name + "_normal", nrm, True, fmt='PNG')

def concrete_maps(name, size=1024, seed=1500):
    H = W = size
    n1 = dc.fnoise(H, W, 40, 40, seed)
    n2 = dc.fnoise(H, W, 3, 3, seed + 1)
    n3 = dc.fnoise(H, W, 150, 150, seed + 2)
    pits = np.clip(dc.fnoise(H, W, 1.0, 1.0, seed + 3) - 2.2, 0, 1)
    alb = np.array((0.58, 0.57, 0.54))[None, None] * (1 + 0.06 * n1 + 0.03 * n2 + 0.05 * n3)[..., None] * (1 - 0.4 * pits)[..., None]
    rough = np.clip(0.85 + 0.05 * n2, 0.6, 1)
    nrm = dc.normal_from_height(n2 * 0.3 - pits, 0.8)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))

def wall_tile_maps(name, size=512, n=8, seed=1600):
    """白い 50 角モザイクタイル (流しの後ろ) 8x8 = 0.4 m"""
    H = W = size
    t = size // n
    yy, xx = np.mgrid[0:H, 0:W]
    gy = np.minimum(yy % t, t - 1 - yy % t); gx = np.minimum(xx % t, t - 1 - xx % t)
    seam = np.exp(-(np.minimum(gy, gx) / 1.8) ** 2)
    rng = np.random.default_rng(seed)
    tone = rng.normal(0, 0.02, (n, n))[yy // t, xx // t]
    alb = np.array((0.90, 0.92, 0.91))[None, None] * (1 + tone)[..., None]
    alb = alb * (1 - seam[..., None]) + seam[..., None] * np.array((0.62, 0.62, 0.58))
    rough = np.clip(0.15 + 0.6 * seam, 0, 1)
    nrm = dc.normal_from_height(-seam * 1.5, 1.0)
    return (dc.to_image(name + "_albedo", alb), dc.to_image(name + "_roughness", rough, True),
            dc.to_image(name + "_normal", nrm, True, fmt='PNG'))

def plaster_maps(name, size=1024, seed=1700):
    H = W = size
    n1 = dc.fnoise(H, W, 2.0, 2.0, seed)
    n2 = dc.fnoise(H, W, 60, 60, seed + 1)
    rough = np.clip(0.85 + 0.04 * n1, 0.6, 1)
    nrm = dc.normal_from_height(n1 * 0.25 + n2 * 0.05, 0.8)
    return dc.to_image(name + "_roughness", rough, True), dc.to_image(name + "_normal", nrm, True, fmt='PNG')


# =====================================================================
#  マテリアル (教室にある物は名前で使い回す)
# =====================================================================
def _get(name, make):
    m = bpy.data.materials.get(name)
    return m if m is not None else make()

def corridor_materials():
    M = sd.door_materials()
    a, r, n = ptile_maps("Corridor_PTile")
    M['floor'] = _get("Corridor_Floor", lambda: dc.mat_textured("Corridor_Floor", a, r, n, normal_strength=0.4, coat=0.3, coat_rough=0.15))
    a, r, n = ceiling_board_maps("Corridor_CeilBoard")
    M['ceil'] = _get("Corridor_Ceiling", lambda: dc.mat_textured("Corridor_Ceiling", a, r, n, normal_strength=0.5))
    pr, pn = plaster_maps("Corridor_Plaster")
    M['wall'] = _get("Corridor_Wall", lambda: dc.mat_textured("Corridor_Wall", color=(0.90, 0.88, 0.83), rough=pr, nrm=pn, normal_strength=0.3))
    M['beam'] = _get("Corridor_Beam", lambda: dc.mat_textured("Corridor_Beam", color=(0.93, 0.92, 0.89), rough=pr, nrm=pn, normal_strength=0.3))
    wa, wr, wn = dc.wood_maps("Corridor_Wainscot_Wood", 1024, (0.78, 0.63, 0.44), (0.60, 0.45, 0.28), 30, 1250, wear=1.2, warp_amt=0.6)
    M['wains'] = _get("Corridor_Wainscot", lambda: dc.mat_textured("Corridor_Wainscot", wa, wr, wn, normal_strength=0.3, coat=0.2))
    M['skirt'] = _get("Corridor_Baseboard", lambda: dc.mat_textured("Corridor_Baseboard", color=(0.12, 0.12, 0.11), rough_val=0.5))
    a, r, n = concrete_maps("Future_Concrete")
    M['concrete'] = _get("FutureRoom_Concrete", lambda: dc.mat_textured("FutureRoom_Concrete", a, r, n, normal_strength=0.5))
    M['frame'] = _get("Window_Frame", lambda: dc.mat_textured("Window_Frame", color=(0.75, 0.77, 0.80), rough_val=0.3, metallic=0.8))
    M['wglass'] = sd.glass_material("Corridor_Window_Glass")
    ca, cn = cork_maps("Corridor_Cork")
    M['cork'] = _get("Bulletin_Cork", lambda: dc.mat_textured("Bulletin_Cork", alb=ca, nrm=cn, rough_val=0.9, normal_strength=0.6))
    M['alu'] = M['alu']
    M['paper_w'] = _get("Poster_Paper_White", lambda: dc.mat_textured("Poster_Paper_White", color=(0.92, 0.92, 0.89), rough_val=0.8))
    M['paper_y'] = _get("Poster_Paper_Yellow", lambda: dc.mat_textured("Poster_Paper_Yellow", color=(0.95, 0.86, 0.45), rough_val=0.8))
    M['paper_p'] = _get("Poster_Paper_Pink", lambda: dc.mat_textured("Poster_Paper_Pink", color=(0.95, 0.70, 0.74), rough_val=0.8))
    M['paper_b'] = _get("Poster_Paper_Blue", lambda: dc.mat_textured("Poster_Paper_Blue", color=(0.62, 0.78, 0.92), rough_val=0.8))
    M['paper_g'] = _get("Poster_Paper_Green", lambda: dc.mat_textured("Poster_Paper_Green", color=(0.66, 0.85, 0.62), rough_val=0.8))
    M['ink'] = _get("Sign_Ink", lambda: dc.mat_textured("Sign_Ink", color=(0.03, 0.03, 0.035), rough_val=0.6))
    M['ink_red'] = _get("Sign_Ink_Red", lambda: dc.mat_textured("Sign_Ink_Red", color=(0.75, 0.06, 0.05), rough_val=0.6))
    M['pin'] = _get("Pin_Plastic", lambda: dc.mat_textured("Pin_Plastic", color=(0.85, 0.12, 0.10), rough_val=0.3))
    M['acrylic'] = _get("Sign_Acrylic_White", lambda: dc.mat_textured("Sign_Acrylic_White", color=(0.94, 0.94, 0.92), rough_val=0.15))
    M['stain'] = _get("Sink_Stainless", lambda: dc.mat_textured("Sink_Stainless", color=(0.80, 0.80, 0.79), rough=pr, metallic=1.0))
    M['chrome'] = _get("Faucet_Chrome", lambda: dc.mat_textured("Faucet_Chrome", color=(0.90, 0.90, 0.90), rough_val=0.08, metallic=1.0))
    ta, tr, tn = wall_tile_maps("Sink_Mosaic")
    M['tile'] = _get("Sink_Tile", lambda: dc.mat_textured("Sink_Tile", ta, tr, tn, normal_strength=0.6))
    M['soap'] = _get("Lemon_Soap", lambda: dc.mat_textured("Lemon_Soap", color=(0.95, 0.80, 0.15), rough_val=0.35))
    M['net'] = _get("Soap_Net", lambda: dc.mat_textured("Soap_Net", color=(0.90, 0.50, 0.08), rough_val=0.6))
    M['red'] = _get("Hydrant_Red", lambda: dc.mat_textured("Hydrant_Red", color=(0.62, 0.03, 0.02), rough=pr, nrm=pn, rough_val=0.35, normal_strength=0.2))
    def lamp():
        m, nt, b = dc._principled("Hydrant_Lamp")
        b.inputs["Base Color"].default_value = (0.9, 0.05, 0.03, 1)
        b.inputs["Roughness"].default_value = 0.2
        b.inputs["Emission Color"].default_value = (1.0, 0.05, 0.02, 1)
        b.inputs["Emission Strength"].default_value = 2.0
        return m
    M['lamp'] = _get("Hydrant_Lamp", lamp)
    def exit_green():
        m, nt, b = dc._principled("Exit_Sign_Green")
        b.inputs["Base Color"].default_value = (0.02, 0.45, 0.18, 1)
        b.inputs["Roughness"].default_value = 0.3
        b.inputs["Emission Color"].default_value = (0.05, 0.85, 0.30, 1)
        b.inputs["Emission Strength"].default_value = 1.5
        return m
    M['exit'] = _get("Exit_Sign_Green", exit_green)
    def exit_white():
        m, nt, b = dc._principled("Exit_Sign_White")
        b.inputs["Base Color"].default_value = (0.95, 0.97, 0.95, 1)
        b.inputs["Roughness"].default_value = 0.3
        b.inputs["Emission Color"].default_value = (0.95, 1.0, 0.95, 1)
        b.inputs["Emission Strength"].default_value = 1.5
        return m
    M['exit_w'] = _get("Exit_Sign_White", exit_white)
    M['steel_w'] = _get("Fixture_WhitePaint", lambda: dc.mat_textured("Fixture_WhitePaint", color=(0.92, 0.92, 0.90), rough=pr, rough_val=0.4))
    M['tube'] = _get("Fluorescent_Tube", lambda: dc.mat_textured("Fluorescent_Tube", color=(0.94, 0.94, 0.92), rough_val=0.3))
    M['socket'] = _get("Tube_Socket", lambda: dc.mat_textured("Tube_Socket", color=(0.85, 0.85, 0.82), rough_val=0.5))
    M['fixture'] = M['steel_w']
    M['black'] = _get("Hose_Black", lambda: dc.mat_textured("Hose_Black", color=(0.03, 0.03, 0.03), rough_val=0.55))
    return M


# =====================================================================
#  ヘルパー
# =====================================================================
FONT_PATHS = ("/usr/share/fonts/truetype/ipafont-gothic/ipag.ttf", "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
              "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf", "C:/Windows/Fonts/msgothic.ttc",
              "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc")
_FONT = []
def jp_font():
    if not _FONT:
        f = None
        for p in FONT_PATHS:
            if os.path.exists(p):
                f = bpy.data.fonts.load(p, check_existing=True)
                break
        _FONT.append(f)
    return _FONT[0]

def text(part, body, size, key, matrix):
    """文字をメッシュにして足す (平らな文字, 曲線の分割は少なめ = ウェブで軽い)"""
    cu = bpy.data.curves.new("_txt", 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x, cu.align_y = 'CENTER', 'CENTER'
    cu.resolution_u = 3
    cu.fill_mode = 'FRONT' if hasattr(cu, "fill_mode") else cu.fill_mode
    f = jp_font()
    if f:
        cu.font = f
    ob = bpy.data.objects.new("_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=size * 0.004)
    bm.loops.layers.uv.new("UVMap")
    k = part.mi(key)
    for fa in bm.faces:
        fa.material_index = k
    bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    part.merge(bm)

def face_matrix(loc, normal_axis):
    """文字 (XY 平面, +Z が手前) を壁の面に向ける。normal_axis: '+Y' '-Y' '+X' '-X'"""
    rots = {'-Y': Matrix.Rotation(math.radians(90), 4, 'X'),
            '+Y': Matrix.Rotation(math.radians(180), 4, 'Z') @ Matrix.Rotation(math.radians(90), 4, 'X'),
            '+X': Matrix.Rotation(math.radians(90), 4, 'Z') @ Matrix.Rotation(math.radians(90), 4, 'X'),
            '-X': Matrix.Rotation(math.radians(-90), 4, 'Z') @ Matrix.Rotation(math.radians(90), 4, 'X')}
    return Matrix.Translation(loc) @ rots[normal_axis]

def world_uv(scale, off=(0, 0)):
    """壁・床など: 面の向きごとの平面投影 (ワールド座標 m / scale)"""
    def f(c, ax):
        if ax == 0:
            return (c.y / scale + off[0], c.z / scale + off[1])
        if ax == 1:
            return (c.x / scale + off[0], c.z / scale + off[1])
        return (c.x / scale + off[0], c.y / scale + off[1])
    return f


class Builder:
    def __init__(self, coll, M):
        self.coll, self.M = coll, M
        self.objs = []
    def obj(self, name, me, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
        o = bpy.data.objects.new(name, me)
        o.location, o.rotation_euler = loc, rot
        self.coll.objects.link(o)
        if parent is not None:
            o.parent = parent
        self.objs.append(o)
        return o
    def part(self, slots):
        return dc.Part(slots)
    def done(self, name, part, **kw):
        return self.obj(name, dc.finish(part, name, self.M), **kw)


# =====================================================================
#  構造: 床・天井・壁・柱・梁・窓
# =====================================================================
def window_band(p, glass, x0, x1, z0=SILL, z1=HEAD, y_in=CY1, y_out=CY2, unit=1.80):
    """北の壁の連窓 (引き違いのアルミサッシ)。p = 枠, glass = ガラスの Part"""
    n = max(1, round((x1 - x0) / unit))
    w = (x1 - x0) / n
    F, D = 0.04, 0.07                      # 枠の見付け・見込み
    yc = (y_in + y_out) / 2
    for i in range(n):
        a, b = x0 + i * w, x0 + (i + 1) * w
        # 外枠 (縦は隣と共有)
        ub(p, a, a + F / 2 if i else a + F, yc - D / 2, yc + D / 2, z0, z1, 'frame', bevel=0.002, segs=1)
        ub(p, b - (F / 2 if i < n - 1 else F), b, yc - D / 2, yc + D / 2, z0, z1, 'frame', bevel=0.002, segs=1)
        ub(p, a, b, yc - D / 2, yc + D / 2, z0, z0 + F, 'frame', bevel=0.002, segs=1)
        ub(p, a, b, yc - D / 2, yc + D / 2, z1 - F, z1, 'frame', bevel=0.002, segs=1)
        # 障子 2枚 (内と外のレールに1枚ずつ, 真ん中で重なる)
        sw = (b - a - 2 * F) / 2 + 0.03
        for k, (sx0, sy) in enumerate(((a + F, yc - 0.016), (b - F - sw, yc + 0.016))):
            sx1 = sx0 + sw
            S = 0.035
            ub(p, sx0, sx0 + S, sy - 0.013, sy + 0.013, z0 + F, z1 - F, 'frame', bevel=0.002, segs=1)
            ub(p, sx1 - S, sx1, sy - 0.013, sy + 0.013, z0 + F, z1 - F, 'frame', bevel=0.002, segs=1)
            ub(p, sx0 + S, sx1 - S, sy - 0.013, sy + 0.013, z0 + F, z0 + F + S + 0.01, 'frame', bevel=0.002, segs=1)
            ub(p, sx0 + S, sx1 - S, sy - 0.013, sy + 0.013, z1 - F - S, z1 - F, 'frame', bevel=0.002, segs=1)
            # クレセント錠 (重なりの所)
            if k == 0:
                ub(p, sx1 - 0.03, sx1 - 0.005, sy - 0.03, sy - 0.013, (z0 + z1) / 2 - 0.03, (z0 + z1) / 2 + 0.03, 'frame', bevel=0.003, segs=1)
            ub(glass, sx0 + S, sx1 - S, sy - 0.003, sy + 0.003, z0 + F + S + 0.01, z1 - F - S, 'wglass', bevel=0)
    # 窓台 (内側の額縁) と 外の水切り
    ub(p, x0 - 0.02, x1 + 0.02, y_in - 0.03, yc - D / 2, z0 - 0.02, z0, 'wains', bevel=0.003, uv_fn=world_uv(0.8))

def north_segments():
    """北の壁を区切る: [(x0, x1, kind)] kind = 'win' / 'solid' / 'gap' / 'col'"""
    cols = [(g - COL_W / 2, g + COL_W / 2) for g in GRID]
    cuts = sorted(set([CX0, CX1] + [v for c in cols for v in c] + list(NORTH_GAP) + [v for s in SOLID_N for v in s]))
    segs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        m = (a + b) / 2
        if any(c0 <= m <= c1 for c0, c1 in cols):
            kind = 'col'
        elif NORTH_GAP[0] <= m <= NORTH_GAP[1]:
            kind = 'gap'
        elif any(s0 <= m <= s1 for s0, s1 in SOLID_N):
            kind = 'solid'
        else:
            kind = 'win'
        segs.append((a, b, kind))
    return segs

def build_structure(B):
    M = B.M
    # ---- 床 (Pタイル) とスラブ
    p = B.part(['floor', 'concrete'])
    ub(p, CX0, CX1, CY0, CY1, -0.012, 0.0, 'floor', bevel=0, uv_fn=world_uv(1.2))
    ub(p, CX0 - WEST_T, CX1, CY0 - 0.155, CY2, -SLAB, -0.012, 'concrete', bevel=0, uv_fn=world_uv(2.0))
    B.done("Corridor_Floor", p)
    # ---- 将来の部屋の土間 (コンクリート)
    for name, (x0, x1, y0, y1) in FUTURE.items():
        p = B.part(['concrete'])
        ub(p, x0, x1, y0, y1, -SLAB, -0.015, 'concrete', bevel=0.004, uv_fn=world_uv(2.0, (0.3, 0.7)))
        o = B.done(name, p)
        o["future_room"] = 1
        o["size_m"] = "%.2f x %.2f" % (x1 - x0, y1 - y0)
    # ---- 天井 (吸音板) + スラブ + 梁
    p = B.part(['ceil', 'concrete'])
    ub(p, CX0, CX1, CY0, CY1, H, H + 0.012, 'ceil', bevel=0, uv_fn=world_uv(1.2, (0.25, 0.1)))
    ub(p, CX0 - WEST_T, CX1, CY0 - 0.155, CY2, H + 0.012, H + SLAB, 'concrete', bevel=0, uv_fn=world_uv(2.0))
    B.done("Ceiling_Corridor", p)
    p = B.part(['beam'])
    for g in GRID:
        ub(p, max(CX0, g - BEAM_W / 2), g + BEAM_W / 2, CY0, CY1, H - BEAM_D, H, 'beam', bevel=0.006, uv_fn=world_uv(1.0))
    B.done("Ceiling_Corridor_Beams", p)
    # ---- 柱 (南の柱: 教室・空きの境目 / 北の柱: 北の壁)
    p = B.part(['beam'])
    for g in GRID:
        ub(p, max(CX0, g - COL_W / 2), g + COL_W / 2, CY0 - 0.30 if abs(g) > 5 else CY0, CY0 + COL_P, 0, H, 'beam', bevel=0.006, uv_fn=world_uv(1.0))
    B.done("Corridor_Columns_South", p)
    # ---- 北の壁 (腰壁・連窓・垂れ壁) + 北の柱
    p = B.part(['wall', 'beam', 'frame', 'wains', 'skirt'])
    glass = B.part(['wglass'])
    for a, b, kind in north_segments():
        if kind == 'gap':
            continue
        if kind == 'col':
            ub(p, a, b, CY1 - COL_P, CY2, 0, H, 'beam', bevel=0.006, uv_fn=world_uv(1.0))
            continue
        if kind == 'solid':
            ub(p, a, b, CY1, CY2, 0, H, 'wall', bevel=0, uv_fn=world_uv(1.0))
        else:
            ub(p, a, b, CY1, CY2, 0, SILL - 0.02, 'wall', bevel=0, uv_fn=world_uv(1.0))
            ub(p, a, b, CY1, CY2, HEAD, H, 'wall', bevel=0, uv_fn=world_uv(1.0))
            window_band(p, glass, a, b)
        # 巾木
        ub(p, a, b, CY1 - 0.012, CY1, 0, 0.08, 'skirt', bevel=0.002)
    # 空き (北) の両わきの壁の小口は柱型で見切る
    for x in NORTH_GAP:
        ub(p, x - 0.10, x + 0.10, CY1 - 0.05, CY2 + 0.02, 0, H, 'beam', bevel=0.004, uv_fn=world_uv(1.0))
    B.done("Corridor_N_Wall", p)
    B.done("Corridor_N_Window_Glass", glass)
    # ---- 西の端の壁 (窓1つ)
    p = B.part(['wall', 'frame', 'wains', 'skirt'])
    glass = B.part(['wglass'])
    x0, x1 = CX0 - WEST_T, CX0
    wy0, wy1 = CY0 + 0.55, CY1 - 0.55
    ub(p, x0, x1, CY0 - 0.155, wy0, 0, H, 'wall', bevel=0, uv_fn=world_uv(1.0))
    ub(p, x0, x1, wy1, CY2, 0, H, 'wall', bevel=0, uv_fn=world_uv(1.0))
    ub(p, x0, x1, wy0, wy1, 0, SILL - 0.02, 'wall', bevel=0, uv_fn=world_uv(1.0))
    ub(p, x0, x1, wy0, wy1, HEAD, H, 'wall', bevel=0, uv_fn=world_uv(1.0))
    # 窓 (window_band を 90° 回す代わりに、ここだけ直接)
    F, D = 0.04, 0.07
    xc = (x0 + x1) / 2
    for (ya, yb, za, zb) in ((wy0, wy0 + F, SILL, HEAD), (wy1 - F, wy1, SILL, HEAD), (wy0, wy1, SILL, SILL + F), (wy0, wy1, HEAD - F, HEAD),
                             ((wy0 + wy1) / 2 - 0.02, (wy0 + wy1) / 2 + 0.02, SILL, HEAD)):
        ub(p, xc - D / 2, xc + D / 2, ya, yb, za, zb, 'frame', bevel=0.002, segs=1)
    ub(glass, xc - 0.003, xc + 0.003, wy0 + F, wy1 - F, SILL + F, HEAD - F, 'wglass', bevel=0)
    ub(p, x1, x1 + 0.03, wy0 - 0.02, wy1 + 0.02, SILL - 0.02, SILL, 'wains', bevel=0.003, uv_fn=world_uv(0.8))
    ub(p, x1, x1 + 0.012, CY0, CY1, 0, 0.08, 'skirt', bevel=0.002)
    B.done("Corridor_W_Wall", p)
    B.done("Corridor_W_Window_Glass", glass)

def build_classroom_side(B):
    """教室の北の壁 (廊下側の面) の仕上げ: 腰壁・巾木・掲示板・教室札・鴨居/敷居"""
    M = B.M
    y = CY0
    p = B.part(['wains', 'skirt'])
    xa, xb = GRID[1] + COL_W / 2, GRID[2] - COL_W / 2           # -4.325 .. 4.325
    segs = [(xa, DOOR_X[0] - 0.56), (DOOR_X[0] + 0.56, DOOR_X[1] - 0.56), (DOOR_X[1] + 0.56, xb)]
    for a, b in segs:
        ub(p, a, b, y, y + 0.010, 0.08, 0.90, 'wains', bevel=0.001, uv_fn=world_uv(0.9))
        ub(p, a, b, y, y + 0.022, 0.90, 0.93, 'wains', bevel=0.004, uv_fn=world_uv(0.9))     # 見切り
        ub(p, a, b, y, y + 0.014, 0.0, 0.08, 'skirt', bevel=0.002)
    B.done("Corridor_S_Wainscot", p)
    # 鴨居 + 敷居 (戸の数だけ)
    for k, (dx, lead) in enumerate(zip(DOOR_X, DOOR_LEAD)):
        half = sd.DOOR_W / 2
        travel = -lead * OPEN_DX
        x0, x1 = sorted((dx - half - 0.02, dx + travel + (half + 0.02) * (1 if travel > 0 else -1)))
        B.obj(f"Corridor_S_DoorTrack_{k+1}", sd.build_track_mesh(M, f"Corridor_S_DoorTrack_{k+1}", x0, x1, y_wall=y, dir_y=1))
    # 掲示板 (コルク + アルミ枠) と 掲示物
    p = B.part(['cork', 'alu', 'paper_w', 'paper_y', 'paper_p', 'paper_b', 'paper_g', 'pin', 'ink'])
    bx0, bx1, bz0, bz1 = -1.45, 1.45, 1.05, 2.00
    ub(p, bx0, bx1, y, y + 0.012, bz0, bz1, 'cork', bevel=0, uv_fn=world_uv(0.6))
    for (a, b, c, d) in ((bx0 - 0.02, bx1 + 0.02, bz0 - 0.02, bz0), (bx0 - 0.02, bx1 + 0.02, bz1, bz1 + 0.02),
                         (bx0 - 0.02, bx0, bz0, bz1), (bx1, bx1 + 0.02, bz0, bz1)):
        ub(p, a, b, y, y + 0.022, c, d, 'alu', bevel=0.003)
    rng = np.random.default_rng(31)
    sheets = [(-1.25, 1.62, 0.297, 0.42, 'paper_w', "時間割"), (-0.85, 1.70, 0.21, 0.297, 'paper_y', None),
              (-0.50, 1.45, 0.42, 0.297, 'paper_b', "給食だより"), (0.05, 1.72, 0.297, 0.42, 'paper_w', "学級目標"),
              (0.48, 1.40, 0.21, 0.297, 'paper_p', None), (0.80, 1.70, 0.297, 0.21, 'paper_g', "そうじ当番"),
              (1.20, 1.38, 0.21, 0.297, 'paper_w', None), (-1.15, 1.22, 0.21, 0.15, 'paper_p', None)]
    for (cx, cz, w, h, key, title) in sheets:
        ang = rng.normal(0, 1.2)
        Mx = Matrix.Translation((cx, y + 0.0135, cz)) @ Matrix.Rotation(math.radians(ang), 4, 'Y')
        bm, uvl = p.new_tmp()
        vs = [bm.verts.new(Mx @ Vector((sx * w / 2, 0, sz * h / 2))) for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        f = bm.faces.new(vs)
        f.material_index = p.mi(key)
        for l, uv in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            l[uvl].uv = uv
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        if f.normal.y < 0:
            f.normal_flip()
        p.merge(bm)
        # 画びょう
        for sx in (-1, 1):
            pv = Mx @ Vector((sx * (w / 2 - 0.02), 0, h / 2 - 0.02))
            dc.pipe(p, [(pv.x, y + 0.013, pv.z), (pv.x, y + 0.019, pv.z)], 0.0055, 'pin', nseg=10, R=0.0)
        if title:
            # 文字は紙の上 (+Y を向く): 文字の +Z を +Y へ
            loc = Mx @ Vector((0, 0.0006, h / 2 - 0.05))
            text(p, title, 0.030 if len(title) <= 4 else 0.024, 'ink', face_matrix(loc, '+Y'))
            # 本文の代わりの細い線
            for li in range(6):
                lz = h / 2 - 0.10 - li * 0.035
                if lz < -h / 2 + 0.03:
                    break
                lw = w * (0.75 if li % 3 else 0.6)
                a = Mx @ Vector((-w / 2 + 0.025, 0.0006, lz)); b2 = Mx @ Vector((-w / 2 + 0.025 + lw, 0.0006, lz))
                ub(p, a.x, b2.x, y + 0.0138, y + 0.0142, a.z - 0.003, a.z + 0.003, 'ink', bevel=0)
    B.done("Corridor_S_BulletinBoard", p)
    # 教室札「1年1組」(壁から廊下へ突き出した両面の札, 前の戸の脇)
    p = B.part(['acrylic', 'alu', 'ink'])
    px = DOOR_X[0] - 0.85
    ub(p, px - 0.006, px + 0.006, y, y + 0.42, 2.33, 2.49, 'acrylic', bevel=0.003, uv_scale=0.5)
    ub(p, px - 0.012, px + 0.012, y, y + 0.03, 2.30, 2.52, 'alu', bevel=0.003)
    ub(p, px - 0.008, px + 0.008, y + 0.42, y + 0.43, 2.33, 2.49, 'alu', bevel=0.002)
    for side in ('+X', '-X'):
        sx = 1 if side == '+X' else -1
        text(p, CLASS_PLATE, 0.085, 'ink', face_matrix((px + sx * 0.0065, y + 0.225, 2.41), side))
    B.done("Corridor_S_ClassPlate", p)

def build_doors(B):
    M = B.M
    doors = []
    for k, (dx, lead) in enumerate(zip(DOOR_X, DOOR_LEAD)):
        name = "Door_Front" if k == 0 else "Door_Back"
        d = sd.build_door(M, B.coll, name, (dx, CY0 + sd.DOOR_Y, sd.DOOR_Z0), lead=lead, open_dx=OPEN_DX)
        B.objs.extend([d] + list(d.children))
        doors.append(d)
    return doors


# =====================================================================
#  備品
# =====================================================================
def build_ceiling_items(B):
    M = B.M
    me = bpy.data.meshes.get("Ceiling_Fluorescent")
    if me is None:
        me = fc.build_fixture_mesh(M)
    xs = []
    for a, b in ((GRID[0] + 0.25, GRID[1] - 0.25), (GRID[1] + 0.25, GRID[2] - 0.25), (GRID[2] + 0.25, GRID[3] - 0.25)):
        c = (a + b) / 2
        xs += [c - 2.9, c, c + 2.9]
    xs.append((GRID[3] + CX1) / 2 + 0.2)
    yc = (CY0 + CY1) / 2
    for i, x in enumerate(xs):
        B.obj(f"Ceiling_Corridor_Light_{i+1:02d}", me, (x, yc, H))
    # 火災感知器 (白い円盤)
    p = B.part(['steel_w'])
    for x in (-9.2, 0.0 + 1.45, 9.2, 16.2):
        dc.lathe(p, [(0.0, 0.0), (0.05, 0.0), (0.05, -0.012), (0.042, -0.03), (0.0, -0.033)], 'steel_w', center=(x, yc + 0.4, H), nseg=24)
    B.done("Ceiling_Corridor_Detectors", p)
    # 避難口誘導灯 (天井吊り, 両面): 緑の地に白い「非常口」と矢印 → 東 (階段の方)
    p = B.part(['steel_w', 'exit', 'exit_w', 'ink'])
    ex, ez = 2.0, 2.42
    w, h, t = 0.40, 0.16, 0.05
    for sx in (-1, 1):
        dc.pipe(p, [(ex + sx * 0.13, yc, H), (ex + sx * 0.13, yc, ez + h / 2 + 0.01)], 0.005, 'steel_w', nseg=8, R=0.0)
    ub(p, ex - w / 2 - 0.01, ex + w / 2 + 0.01, yc - t / 2, yc + t / 2, ez - h / 2 - 0.01, ez + h / 2 + 0.01, 'steel_w', bevel=0.004)
    for side, sy in (('+Y', 1), ('-Y', -1)):
        ub(p, ex - w / 2, ex + w / 2, yc + sy * t / 2, yc + sy * (t / 2 + 0.001), ez - h / 2, ez + h / 2, 'exit', bevel=0)
        Mf = face_matrix((ex, yc + sy * (t / 2 + 0.0016), ez + 0.012), side)
        text(p, "非常口", 0.068, 'exit_w', Mf @ Matrix.Translation((0.05 * sy, 0, 0)))
        text(p, "EXIT", 0.032, 'exit_w', Mf @ Matrix.Translation((0.05 * sy, -0.055, 0)))
        text(p, "→" if sy < 0 else "←", 0.11, 'exit_w', Mf @ Matrix.Translation((-0.135 * sy, -0.015, 0)))
    B.done("Ceiling_Corridor_ExitSign", p)

def build_sink(B):
    """手洗い場: 白いモザイクタイルの台 + ステンレスの流し + 蛇口4つ + レモン石けん"""
    M = B.M
    p = B.part(['tile', 'stain', 'chrome', 'soap', 'net'])
    x0, x1 = SINK_X
    y1 = CY1
    d = 0.55
    y0 = y1 - d
    top = 0.76
    # タイルの台 (前面と両端) と 壁のタイル
    ub(p, x0, x1, y0 + 0.02, y1, 0, top - 0.16, 'tile', bevel=0.003, uv_fn=world_uv(0.4))
    ub(p, x0 - 0.02, x1 + 0.02, y1 - 0.012, y1, top - 0.16, SILL - 0.02, 'tile', bevel=0.002, uv_fn=world_uv(0.4))
    # ステンレスの流し (縁・底・前後・両端)
    T = 0.0015 * 4
    bz = top - 0.16
    ub(p, x0, x1, y0, y1, bz, bz + T, 'stain', bevel=0.004, uv_scale=0.5)
    ub(p, x0, x1, y0, y0 + 0.03, bz, top, 'stain', bevel=0.006, uv_scale=0.5)
    ub(p, x0, x1, y1 - 0.10, y1 - 0.012, bz, top + 0.02, 'stain', bevel=0.006, uv_scale=0.5)
    for xa, xb in ((x0, x0 + 0.03), (x1 - 0.03, x1)):
        ub(p, xa, xb, y0, y1, bz, top, 'stain', bevel=0.006, uv_scale=0.5)
    # 排水口
    for xd in (-1.0, 1.0):
        dc.lathe(p, [(0.0, 0.0), (0.035, 0.0), (0.035, 0.002), (0.0, 0.002)], 'chrome', center=(xd, y0 + d / 2 - 0.03, bz + T), nseg=20)
    # 蛇口 (壁の台から立ち上がって手前へ曲がる自在水栓) + 丸いハンドル
    for i, x in enumerate((-1.35, -0.45, 0.45, 1.35)):
        yb = y1 - 0.055
        dc.pipe(p, [(x, yb, top + 0.02), (x, yb, top + 0.16), (x, yb - 0.16, top + 0.16), (x, yb - 0.17, top + 0.12)], 0.009, 'chrome', nseg=14, R=0.03)
        dc.lathe(p, [(0.0, 0.0), (0.016, 0.0), (0.016, 0.03), (0.0, 0.03)], 'chrome', center=(x, yb, top + 0.02), nseg=16)
        ub(p, x - 0.03, x + 0.03, yb - 0.006, yb + 0.006, top + 0.205, top + 0.215, 'chrome', bevel=0.003)
        dc.pipe(p, [(x, yb, top + 0.16), (x, yb, top + 0.205)], 0.005, 'chrome', nseg=10, R=0.0)
        if i in (0, 2):
            # レモン石けん (ネットに入れて蛇口に吊るす)
            sx, sy, sz = x, yb - 0.09, top + 0.09
            dc.pipe(p, [(x, yb - 0.09, top + 0.155), (sx, sy, sz + 0.03)], 0.0015, 'net', nseg=6, R=0.0)
            bm, uvl = p.new_tmp()
            bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=1.0)
            bmesh.ops.scale(bm, vec=(0.032, 0.022, 0.030), verts=bm.verts)
            bmesh.ops.translate(bm, vec=(sx, sy, sz), verts=bm.verts)
            for f in bm.faces:
                f.material_index = p.mi('soap'); f.smooth = True
            p.merge(bm)
    B.done("Corridor_N_Sink", p)

def build_hydrant(B):
    """屋内消火栓 (北の壁の消火栓用の壁): 赤い箱 + 表示灯 + ベル + 発信機"""
    p = B.part(['red', 'lamp', 'stain', 'exit_w', 'ink', 'black'])
    xc = sum(SOLID_N[0]) / 2
    y = CY1
    w, z0, z1, d = 0.75, 0.45, 1.55, 0.17
    ub(p, xc - w / 2, xc + w / 2, y - d, y, z0, z1, 'red', bevel=0.008, uv_scale=0.5)
    # 扉の合わせ目と 取っ手
    ub(p, xc - 0.001, xc + 0.001, y - d - 0.0006, y - d + 0.002, z0 + 0.02, z1 - 0.02, 'black', bevel=0)
    ub(p, xc + 0.04, xc + 0.10, y - d - 0.015, y - d, (z0 + z1) / 2 - 0.012, (z0 + z1) / 2 + 0.012, 'stain', bevel=0.005)
    # 「消火栓」の文字 (白)
    text(p, "消火栓", 0.13, 'exit_w', face_matrix((xc, y - d - 0.0012, z1 - 0.20), '-Y'))
    # 上の表示灯・ベル・発信機
    dc.lathe(p, [(0.0, 0.0), (0.05, 0.0), (0.05, 0.015), (0.042, 0.045), (0.0, 0.055)], 'lamp',
             center=(xc, y, 1.95), nseg=24, matrix=Matrix.Rotation(math.radians(90), 4, 'X'))
    dc.lathe(p, [(0.0, 0.0), (0.075, 0.0), (0.075, 0.02), (0.065, 0.05), (0.0, 0.055)], 'red',
             center=(xc - 0.22, y, 1.80), nseg=24, matrix=Matrix.Rotation(math.radians(90), 4, 'X'))
    ub(p, xc + 0.16, xc + 0.28, y - 0.04, y, 1.70, 1.86, 'red', bevel=0.006)
    dc.lathe(p, [(0.0, 0.0), (0.03, 0.0), (0.03, 0.006), (0.0, 0.008)], 'exit_w',
             center=(xc + 0.22, y - 0.04, 1.78), nseg=16, matrix=Matrix.Rotation(math.radians(90), 4, 'X'))
    B.done("Corridor_N_Hydrant", p)

def build_extinguisher(B):
    """消火器 (南の柱の東の面の前の床に置く)"""
    p = B.part(['red', 'black', 'stain', 'exit_w'])
    x, y = GRID[2] + COL_W / 2 + 0.16, CY0 + 0.14
    prof = [(0.0, 0.03), (0.075, 0.03), (0.08, 0.06), (0.08, 0.46), (0.07, 0.50), (0.035, 0.53), (0.0, 0.535)]
    dc.lathe(p, prof, 'red', center=(x, y, 0), nseg=28)
    dc.lathe(p, [(0.0, 0.0), (0.12, 0.0), (0.12, 0.03), (0.0, 0.03)], 'black', center=(x, y, 0), nseg=24)   # 置き台
    ub(p, x - 0.02, x + 0.02, y - 0.02, y + 0.02, 0.53, 0.60, 'stain', bevel=0.006)
    ub(p, x - 0.07, x + 0.03, y - 0.012, y + 0.012, 0.595, 0.61, 'black', bevel=0.004)
    dc.pipe(p, [(x + 0.02, y, 0.57), (x + 0.07, y + 0.02, 0.55), (x + 0.085, y + 0.03, 0.40), (x + 0.08, y + 0.03, 0.25)], 0.008, 'black', nseg=10, R=0.03)
    # ラベル (白い帯)
    dc.lathe(p, [(0.0805, 0.20), (0.0805, 0.36)], 'exit_w', center=(x, y, 0), nseg=28)
    B.done("Corridor_Extinguisher", p)

def build_posters(B):
    """北の柱に「ろうかは しずかに」の貼り紙"""
    p = B.part(['paper_y', 'ink', 'ink_red', 'pin'])
    g = GRID[2]
    y = CY1 - COL_P - 0.0008
    ub(p, g - 0.15, g + 0.15, y - 0.0005, y, 1.25, 1.67, 'paper_y', bevel=0)
    text(p, "ろうかは", 0.055, 'ink', face_matrix((g, y - 0.0012, 1.56), '-Y'))
    text(p, "しずかに", 0.055, 'ink_red', face_matrix((g, y - 0.0012, 1.47), '-Y'))
    text(p, "右がわを歩こう", 0.032, 'ink', face_matrix((g, y - 0.0012, 1.36), '-Y'))
    for sx in (-1, 1):
        dc.pipe(p, [(g + sx * 0.13, y, 1.65), (g + sx * 0.13, y - 0.006, 1.65)], 0.0055, 'pin', nseg=10, R=0.0)
    B.done("Corridor_N_Poster", p)


# =====================================================================
#  まとめ
# =====================================================================
def build_corridor(parent_coll=None):
    """Corridor コレクション (と中の Doors) を作って返す"""
    coll = bpy.data.collections.new("Corridor")
    (parent_coll or bpy.context.scene.collection).children.link(coll)
    M = corridor_materials()
    B = Builder(coll, M)
    build_structure(B)
    build_classroom_side(B)
    build_ceiling_items(B)
    build_sink(B)
    build_hydrant(B)
    build_extinguisher(B)
    build_posters(B)
    doors = build_doors(B)
    # 将来の部屋の目印 (空の Empty に大きさを書いておく)
    for name, (x0, x1, y0, y1) in FUTURE.items():
        e = bpy.data.objects.new(name + "_Marker", None)
        e.empty_display_type = 'CUBE'
        e.location = ((x0 + x1) / 2, (y0 + y1) / 2, 1.5)
        e.scale = ((x1 - x0) / 2, (y1 - y0) / 2, 1.5)
        e["future_room"] = 1
        coll.objects.link(e)
    return coll, doors


def export_glb(coll, path):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in coll.all_objects:
        if o.name in bpy.context.view_layer.objects and not o.name.endswith("_Marker"):
            o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', use_selection=True, export_apply=True,
                              export_extras=True, export_animations=False, export_yup=True,
                              export_image_format='JPEG', export_jpeg_quality=88)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    src = argv[0] if len(argv) > 0 else os.path.join(HERE, "..", "classroom", "classroom.blend")
    out = argv[1] if len(argv) > 1 else HERE
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
    room = bpy.data.collections.get("Room")
    coll, doors = build_corridor(room)
    for sc in bpy.data.scenes:
        sc.frame_set(1)
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "school_corridor.blend"), compress=True, copy=False)
    export_glb(coll, os.path.join(out, "corridor.glb"))
    print("Corridor built ->", out)


if __name__ == "__main__":
    if bpy.app.background or "--" in sys.argv or not bpy.data.filepath:
        main()
    else:
        build_corridor(bpy.data.collections.get("Room"))
