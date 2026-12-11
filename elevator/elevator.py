"""
学校のエレベーター (1 階 <-> 2 階) — Blender Python script (Blender 4.2 以降 / 5.x)

廊下の北側の空き FutureRoom_North (X 7.20..11.20) に、11 人乗りくらいの小さなエレベーターを作る。
  昇降路 (シャフト) 内のり X 8.20..10.20 (2.0 m), Y 7.035..8.935 (1.9 m), ピット 1.2 m, 屋根 Z 7.6
  かご 内のり 1.40 x 1.35 x 高さ 2.30 m, 出入口 800 x 2100 の 2 枚戸 (真ん中から左右に開く)
  乗り場 (各階): ステンレスの三方枠, 乗り場の戸 2 枚, 上に階数表示 (オレンジの数字と矢印), 右に呼びボタン
  かごの中: ステンレスのヘアライン仕上げの壁, 奥に鏡, 3 方に手すり, 天井の照明パネル,
           操作盤 (1, 2, 開, 閉, 非常ボタン), 戸の上の階数表示

オブジェクト (ビューアがこの名前とカスタムプロパティで動かす):
  Elevator_Car              かご全体の親 (Empty)。location.z = 0 (1 階) / 3.20 (2 階)
  Elevator_CarDoor_L / _R   かごの戸 (親 = Elevator_Car)。カスタムプロパティ open_dx (開いた時の X の移動量)
  Elevator_HallDoor_1F_L .. 乗り場の戸。同じく open_dx
  Elevator_Btn_*            ボタン。カスタムプロパティ elev_btn = "call1" "call2" "car1" "car2" "open" "close" "alarm"
  Elevator_Ind_<1F|2F|Car>_<1|2|Up|Down>   表示器の数字と矢印 (今いる階だけ見せる)
  Elevator_Ind_Car_B01..B18 かごの表示器の地下の階 (ビューアのホラーモードの演出用。実際の地下は無い)
Blender の中では、Elevator_Car と戸にキーフレーム (1 階で戸が開く -> 閉まる -> 2 階へ -> 開く) が付いている。

ここの build_elevator() は ../corridor_2f/school_2f.py から呼ぶ。単体では:
  blender -b -P elevator.py -- [out_dir]   -> elevator_showcase.blend
"""
import bpy
import math
import os
import sys
import numpy as np
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else bpy.path.abspath("//")
for _p in (HERE, os.path.join(HERE, "..", "desk_chair"), os.path.join(HERE, "..", "front_and_ceiling"),
           os.path.join(HERE, "..", "sliding_door"), os.path.join(HERE, "..", "corridor"), os.path.join(HERE, "..", "stairs")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import desk_chair as dc
import front_and_ceiling as fc
import corridor as cr
import stairs

ub = fc.uv_box
wuv = cr.world_uv

FLOORS = [0.0, 3.20]
EX = 9.20                          # 出入口の中心 X
Y0 = cr.CY2                        # 7.035 廊下の北の壁の外側の面 = 昇降路の手前
SX0, SX1 = 8.20, 10.20             # 昇降路の内のり X
SY1 = Y0 + 1.90                    # 昇降路の奥 (内側)
SW = 0.20                          # 昇降路の壁
PIT, TOPZ = -1.20, 7.60
DW, DH = 0.80, 2.10                # 出入口
FRONT_X = (cr.NORTH_GAP[0] + 0.10, cr.NORTH_GAP[1] - 0.10)   # 乗り場の壁 (空きの両わきの見切りの間)
CAR_W, CAR_D, CAR_H = 1.40, 1.35, 2.30
CY_IN = 0.12                       # かごの中の手前の面 (かごのローカル Y)


def hairline_maps(name, size=512, seed=3100):
    H = W = size
    streak = dc.fnoise(H, W, 0.6, 160, seed)
    fine = dc.fnoise(H, W, 0.4, 40, seed + 1)
    rough = np.clip(0.24 + 0.025 * streak + 0.015 * fine, 0.1, 0.5)
    nrm = dc.normal_from_height(streak * 0.06 + fine * 0.03, 0.5)
    return dc.to_image(name + "_roughness", rough, True), dc.to_image(name + "_normal", nrm, True, fmt='PNG')

def elevator_materials():
    M = dict(stairs.stair_materials())
    g = cr._get
    def stain():
        r, n = hairline_maps("Elevator_Hairline")
        return dc.mat_textured("Elevator_Stainless", color=(0.80, 0.80, 0.79), rough=r, nrm=n, metallic=1.0, normal_strength=0.15)
    M['stain'] = g("Elevator_Stainless", stain)
    M['stain_d'] = g("Elevator_Stainless_Dark", lambda: dc.mat_textured("Elevator_Stainless_Dark", color=(0.42, 0.42, 0.42), rough_val=0.3, metallic=1.0))
    M['mirror'] = g("Elevator_Mirror", lambda: dc.mat_textured("Elevator_Mirror", color=(0.95, 0.95, 0.95), rough_val=0.02, metallic=1.0))
    M['efloor'] = g("Elevator_Floor", lambda: dc.mat_textured("Elevator_Floor", color=(0.20, 0.21, 0.22), rough_val=0.55))
    M['shaft'] = g("Elevator_Shaft_Concrete", lambda: dc.mat_textured("Elevator_Shaft_Concrete", color=(0.30, 0.30, 0.29), rough_val=0.9))
    M['black'] = g("Elevator_Black_Glass", lambda: dc.mat_textured("Elevator_Black_Glass", color=(0.01, 0.01, 0.012), rough_val=0.08))
    M['btn'] = g("Elevator_Button", lambda: dc.mat_textured("Elevator_Button", color=(0.86, 0.86, 0.84), rough_val=0.3))
    M['btn_y'] = g("Elevator_Button_Alarm", lambda: dc.mat_textured("Elevator_Button_Alarm", color=(0.95, 0.75, 0.05), rough_val=0.3))
    def led():
        m, nt, b = dc._principled("Elevator_LED")
        b.inputs["Base Color"].default_value = (1.0, 0.45, 0.05, 1)
        b.inputs["Emission Color"].default_value = (1.0, 0.42, 0.04, 1)
        b.inputs["Emission Strength"].default_value = 6.0
        return m
    M['led'] = g("Elevator_LED", led)
    def panel():
        m, nt, b = dc._principled("Elevator_Light_Panel")
        b.inputs["Base Color"].default_value = (0.95, 0.95, 0.93, 1)
        b.inputs["Roughness"].default_value = 0.6
        b.inputs["Emission Color"].default_value = (1.0, 0.97, 0.92, 1)
        b.inputs["Emission Strength"].default_value = 3.0
        return m
    M['lightp'] = g("Elevator_Light_Panel", panel)
    return M


class _B:
    def __init__(self, coll, M):
        self.coll, self.M, self.objs = coll, M, []
    def done(self, name, part, loc=(0, 0, 0), parent=None, **props):
        o = bpy.data.objects.new(name, dc.finish(part, name, self.M))
        o.location = loc
        self.coll.objects.link(o)
        if parent is not None:
            o.parent = parent
        for k, v in props.items():
            o[k] = v
        self.objs.append(o)
        return o
    def empty(self, name, loc, parent=None):
        o = bpy.data.objects.new(name, None)
        o.empty_display_type = 'ARROWS'
        o.empty_display_size = 0.3
        o.location = loc
        self.coll.objects.link(o)
        if parent is not None:
            o.parent = parent
        self.objs.append(o)
        return o


def text_obj(B, name, body, size, key, matrix, loc=(0, 0, 0), parent=None, **props):
    p = dc.Part([key])
    cr.text(p, body, size, key, matrix)
    return B.done(name, p, loc, parent, **props)

def button(B, name, center, normal_axis, label, kind, key='btn', r=0.024, parent=None, label_size=0.026):
    """丸いボタン (ステンレスの輪 + 白い押しボタン + 文字)。center はボタンの付く面の上"""
    p = dc.Part(['stain', key, 'ink'])
    rot = {'-Y': Matrix.Rotation(math.radians(90), 4, 'X'), '+Y': Matrix.Rotation(math.radians(-90), 4, 'X')}[normal_axis]
    dc.lathe(p, [(0.0, 0.0), (r + 0.008, 0.0), (r + 0.008, 0.004), (r + 0.004, 0.006), (0.0, 0.006)], 'stain', center=(0, 0, 0), nseg=28, matrix=rot)
    dc.lathe(p, [(0.0, 0.0), (r, 0.0), (r, 0.008), (r * 0.9, 0.011), (0.0, 0.012)], key, center=(0, 0, 0), nseg=28, matrix=rot)
    s = -1 if normal_axis == '-Y' else 1
    cr.text(p, label, label_size, 'ink', cr.face_matrix((0, s * 0.0125, 0), normal_axis))
    return B.done(name, p, center, parent, elev_btn=kind)


def build_shaft_and_halls(B):
    M = B.M
    # ---- 昇降路の壁 (外は廊下と同じ白い壁, 中はコンクリート)
    p = dc.Part(['wall', 'shaft'])
    ub(p, SX0 - SW, SX0, Y0, SY1 + SW, PIT, TOPZ, 'wall', bevel=0, uv_fn=wuv(1.0))
    ub(p, SX1, SX1 + SW, Y0, SY1 + SW, PIT, TOPZ, 'wall', bevel=0, uv_fn=wuv(1.0))
    ub(p, SX0, SX1, SY1, SY1 + SW, PIT, TOPZ, 'wall', bevel=0, uv_fn=wuv(1.0))
    ub(p, SX0 - SW, SX1 + SW, Y0, SY1 + SW, TOPZ, TOPZ + 0.2, 'wall', bevel=0, uv_fn=wuv(1.0))
    ub(p, SX0, SX1, Y0, SY1, PIT - 0.2, PIT, 'shaft', bevel=0, uv_fn=wuv(1.0))
    # 中の面を暗いコンクリートに見せる薄い板
    for (a, b, c, d) in ((SX0, SX0 + 0.005, Y0, SY1), (SX1 - 0.005, SX1, Y0, SY1), (SX0, SX1, SY1 - 0.005, SY1)):
        ub(p, a, b, c, d, PIT, TOPZ, 'shaft', bevel=0, uv_fn=wuv(1.0))
    # 手前の壁: ピット・階と階の間・てっぺん
    zs = [PIT] + [v for f in FLOORS for v in (f, f + cr.H)] + [TOPZ]
    for za, zb in zip(zs[0::2], zs[1::2]):
        if zb > za:
            ub(p, SX0 - SW, SX1 + SW, cr.CY1, Y0, za, zb, 'wall', bevel=0, uv_fn=wuv(1.0))
    B.done("Elevator_Shaft", p)
    # ---- 乗り場 (各階)
    for fi, f in enumerate(FLOORS):
        F = f"{fi+1}F"
        p = dc.Part(['wall', 'stain', 'wains', 'skirt', 'alu' if 'alu' in M else 'stain', 'black', 'ink', 'acrylic'])
        hole = (EX - DW / 2, EX + DW / 2, f, f + DH)
        stairs.wall_with_holes(p, 'x', FRONT_X[0], FRONT_X[1], cr.CY1, Y0, f, f + cr.H, [hole], 'wall')
        # 巾木
        for a, b in ((FRONT_X[0], EX - DW / 2 - 0.08), (EX + DW / 2 + 0.08, FRONT_X[1])):
            ub(p, a, b, cr.CY1 - 0.012, cr.CY1, f, f + 0.08, 'skirt', bevel=0.002)
        # 三方枠 (ステンレス) と 戸の中の見込み
        y = cr.CY1
        ub(p, EX - DW / 2 - 0.08, EX - DW / 2, y - 0.02, Y0, f, f + DH + 0.08, 'stain', bevel=0.003, uv_scale=0.4)
        ub(p, EX + DW / 2, EX + DW / 2 + 0.08, y - 0.02, Y0, f, f + DH + 0.08, 'stain', bevel=0.003, uv_scale=0.4)
        ub(p, EX - DW / 2, EX + DW / 2, y - 0.02, Y0, f + DH, f + DH + 0.08, 'stain', bevel=0.003, uv_scale=0.4)
        # 敷居 (アルミ, 溝 2 本)
        ub(p, EX - DW / 2 - 0.05, EX + DW / 2 + 0.05, y - 0.03, Y0 + 0.07, f - 0.01, f + 0.002, 'stain', bevel=0.002)
        ub(p, EX - DW / 2, EX + DW / 2, Y0 + 0.010, Y0 + 0.016, f + 0.002, f + 0.0026, 'black', bevel=0)
        # 階数表示の箱 (黒いガラス) とエレベーターの札
        ub(p, EX - 0.22, EX + 0.22, y - 0.035, y, f + 2.28, f + 2.46, 'stain', bevel=0.004)
        ub(p, EX - 0.20, EX + 0.20, y - 0.037, y - 0.035, f + 2.30, f + 2.44, 'black', bevel=0)
        # 呼びボタンの板
        bx = EX + DW / 2 + 0.25
        ub(p, bx - 0.06, bx + 0.06, y - 0.010, y, f + 0.95, f + 1.25, 'stain', bevel=0.003, uv_scale=0.3)
        # 札「エレベーター」
        ub(p, EX - DW / 2 - 0.75, EX - DW / 2 - 0.25, y - 0.008, y, f + 1.95, f + 2.10, 'acrylic', bevel=0.003)
        cr.text(p, "エレベーター", 0.055, 'ink', cr.face_matrix((EX - DW / 2 - 0.50, y - 0.0085, f + 2.025), '-Y'))
        B.done(f"Elevator_Hall_{F}", p)
        # 呼びボタン (1 階は上, 2 階は下)
        button(B, f"Elevator_Btn_Call_{F}", (bx, y - 0.010, f + 1.10), '-Y', "▲" if fi == 0 else "▼", f"call{fi+1}", label_size=0.022)
        # 表示 (数字と矢印)
        for d in ("1", "2"):
            text_obj(B, f"Elevator_Ind_{F}_{d}", d, 0.11, 'led', cr.face_matrix((EX + 0.06, y - 0.038, f + 2.37), '-Y'))
        text_obj(B, f"Elevator_Ind_{F}_Up", "▲", 0.07, 'led', cr.face_matrix((EX - 0.09, y - 0.038, f + 2.37), '-Y'))
        text_obj(B, f"Elevator_Ind_{F}_Down", "▼", 0.07, 'led', cr.face_matrix((EX - 0.09, y - 0.038, f + 2.37), '-Y'))
        # 乗り場の戸 (2 枚)
        for side, sgn in (("L", -1), ("R", 1)):
            p = dc.Part(['stain', 'black'])
            w = DW / 2 + 0.01
            ub(p, -w / 2, w / 2, -0.015, 0.015, 0.0, DH - 0.005, 'stain', bevel=0.002, uv_scale=0.4)
            o = B.done(f"Elevator_HallDoor_{F}_{side}", p, (EX + sgn * (w / 2 - 0.005), Y0 + 0.025, f + 0.002),
                       open_dx=sgn * (DW / 2 + 0.005), elev_door=f"hall{fi+1}")


def build_car(B):
    M = B.M
    car = B.empty("Elevator_Car", (EX, Y0, FLOORS[0]))
    car["elev_car"] = 1
    hw, y0, y1, H = CAR_W / 2, CY_IN, CY_IN + CAR_D, CAR_H
    t = 0.03
    p = dc.Part(['stain', 'stain_d', 'mirror', 'efloor', 'lightp', 'rail', 'bracket', 'shaft', 'black'])
    # 床 (台) と 敷居
    ub(p, -hw - t, hw + t, y0 - t, y1 + t, -0.15, -0.004, 'shaft', bevel=0.004)
    ub(p, -hw, hw, y0, y1, -0.004, 0.0, 'efloor', bevel=0, uv_scale=0.5)
    ub(p, -DW / 2 - 0.02, DW / 2 + 0.02, 0.045, y0, -0.012, 0.0, 'stain', bevel=0.002)
    # 壁 (横・奥・手前の袖・戸の上)
    ub(p, -hw - t, -hw, y0 - t, y1 + t, 0.0, H, 'stain', bevel=0.002, uv_fn=wuv(0.5))
    ub(p, hw, hw + t, y0 - t, y1 + t, 0.0, H, 'stain', bevel=0.002, uv_fn=wuv(0.5))
    ub(p, -hw, hw, y1, y1 + t, 0.0, H, 'stain', bevel=0.002, uv_fn=wuv(0.5))
    for a, b in ((-hw, -DW / 2), (DW / 2, hw)):
        ub(p, a, b, y0 - t, y0, 0.0, H, 'stain', bevel=0.002, uv_fn=wuv(0.5))
    ub(p, -DW / 2, DW / 2, y0 - t, y0, DH, H, 'stain', bevel=0.002, uv_fn=wuv(0.5))
    # 幅木 (濃いステンレス) と 奥の鏡
    for (a, b, c, d) in ((-hw, -hw + 0.004, y0, y1), (hw - 0.004, hw, y0, y1), (-hw, hw, y1 - 0.004, y1)):
        ub(p, a, b, c, d, 0.0, 0.10, 'stain_d', bevel=0.001)
    ub(p, -0.50, 0.50, y1 - 0.006, y1, 0.95, 2.05, 'mirror', bevel=0.002)
    # 天井と照明パネル
    ub(p, -hw - t, hw + t, y0 - t, y1 + t, H, H + 0.04, 'stain_d', bevel=0.003)
    ub(p, -hw + 0.12, hw - 0.12, y0 + 0.12, y1 - 0.12, H - 0.012, H, 'lightp', bevel=0.003)
    # 手すり (横 2 方と奥)
    rz = 0.85
    pts = [(-hw + 0.05, y0 + 0.25, rz), (-hw + 0.05, y1 - 0.05, rz), (hw - 0.05, y1 - 0.05, rz), (hw - 0.05, y0 + 0.25, rz)]
    br = [((-hw, y0 + 0.35, rz), (-hw + 0.05, y0 + 0.35, rz)), ((-hw, y1 - 0.30, rz), (-hw + 0.05, y1 - 0.30, rz)),
          ((hw, y0 + 0.35, rz), (hw - 0.05, y0 + 0.35, rz)), ((hw, y1 - 0.30, rz), (hw - 0.05, y1 - 0.30, rz)),
          ((0.0, y1, rz), (0.0, y1 - 0.05, rz))]
    stairs.rail(p, pts, brackets=br, r=0.016)
    # かごの外側 (上の枠と吊り)
    ub(p, -hw - 0.08, hw + 0.08, y0 - t, y1 + t, H + 0.04, H + 0.20, 'shaft', bevel=0.006)
    B.done("Elevator_Car_Body", p, (0, 0, 0), car)
    # 操作盤 (右の袖の内側, かごの中から見て右手前)
    p = dc.Part(['stain_d', 'black', 'ink', 'led'])
    px = (DW / 2 + hw) / 2
    ub(p, px - 0.11, px + 0.11, y0, y0 + 0.008, 0.80, 1.55, 'stain_d', bevel=0.003)
    B.done("Elevator_Car_Panel", p, (0, 0, 0), car)
    yb = y0 + 0.008
    for kind, lbl, dx, z in (("car2", "2", 0.0, 1.38), ("car1", "1", 0.0, 1.26), ("open", "◀▶", -0.05, 1.10),
                             ("close", "▶◀", 0.05, 1.10), ("alarm", "ベル", 0.0, 0.92)):
        button(B, f"Elevator_Btn_Car_{kind.capitalize()}", (px + dx, yb, z), '+Y', lbl, kind,
               key='btn_y' if kind == "alarm" else 'btn', parent=car, label_size=0.022 if len(lbl) == 1 else 0.014)
    # 操作盤の上の小さな文字 (開・閉)
    p = dc.Part(['ink'])
    for dx, s in ((-0.05, "開"), (0.05, "閉")):
        cr.text(p, s, 0.018, 'ink', cr.face_matrix((px + dx, yb + 0.0005, 1.05), '+Y'))
    B.done("Elevator_Car_PanelText", p, (0, 0, 0), car)
    # かごの中の表示 (戸の上)
    p = dc.Part(['black'])
    ub(p, -0.12, 0.12, y0, y0 + 0.006, 2.16, 2.26, 'black', bevel=0.002)
    B.done("Elevator_Car_IndBox", p, (0, 0, 0), car)
    for d in ("1", "2"):
        text_obj(B, f"Elevator_Ind_Car_{d}", d, 0.07, 'led', cr.face_matrix((0.04, y0 + 0.0065, 2.21), '+Y'), parent=car)
    # ホラー用: 地下の階 (B1..B18) の表示 (普段は隠れている)
    for k in range(1, 19):
        text_obj(B, f"Elevator_Ind_Car_B{k:02d}", f"B{k}", 0.06, 'led', cr.face_matrix((0.04, y0 + 0.0065, 2.21), '+Y'), parent=car)
    text_obj(B, "Elevator_Ind_Car_Up", "▲", 0.045, 'led', cr.face_matrix((-0.05, y0 + 0.0065, 2.21), '+Y'), parent=car)
    text_obj(B, "Elevator_Ind_Car_Down", "▼", 0.045, 'led', cr.face_matrix((-0.05, y0 + 0.0065, 2.21), '+Y'), parent=car)
    # かごの戸 (2 枚)
    for side, sgn in (("L", -1), ("R", 1)):
        p = dc.Part(['stain'])
        w = DW / 2 + 0.01
        ub(p, -w / 2, w / 2, -0.015, 0.015, 0.0, DH - 0.005, 'stain', bevel=0.002, uv_scale=0.4)
        B.done(f"Elevator_CarDoor_{side}", p, (sgn * (w / 2 - 0.005), 0.065, 0.002), car,
               open_dx=sgn * (DW / 2 + 0.005), elev_door="car")
    return car


def set_indicators(floor_index, coll):
    """表示器: 今いる階の数字だけ見せる (Blender の最初の状態)"""
    for o in coll.all_objects:
        if o.name.startswith("Elevator_Ind_"):
            d = o.name.rsplit("_", 1)[1]
            show = d == str(floor_index + 1)
            o.hide_render = not show       # (hide_viewport にすると glTF に書き出されないので, 画面では全部見える)


def animate(car, coll):
    """Blender 用: 1 階で戸が開く -> 閉まる -> 2 階へ (4 秒) -> 2 階で戸が開く (24 fps)"""
    doors = {o.name: o for o in coll.all_objects if "elev_door" in o.keys()}
    def key_door(o, frame, opened):
        x0 = o.get("x0", o.location.x)
        o["x0"] = x0
        o.location.x = x0 + (o["open_dx"] if opened else 0.0)
        o.keyframe_insert("location", index=0, frame=frame)
    for name, o in doors.items():
        kind = o["elev_door"]
        seq = {"car": ((1, False), (24, True), (96, True), (120, False), (240, False), (264, True)),
               "hall1": ((1, False), (24, True), (96, True), (120, False)),
               "hall2": ((1, False), (240, False), (264, True))}[kind]
        for fr, op in seq:
            key_door(o, fr, op)
        o.location.x = o["x0"]
    car.location.z = FLOORS[0]
    car.keyframe_insert("location", index=2, frame=132)
    car.location.z = FLOORS[1]
    car.keyframe_insert("location", index=2, frame=228)
    car.location.z = FLOORS[0]


def build_elevator(parent_coll=None, with_animation=True):
    coll = bpy.data.collections.new("Elevator")
    (parent_coll or bpy.context.scene.collection).children.link(coll)
    M = elevator_materials()
    B = _B(coll, M)
    build_shaft_and_halls(B)
    car = build_car(B)
    if with_animation:
        animate(car, coll)
    set_indicators(0, coll)
    return coll


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    out = argv[0] if argv else HERE
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_elevator()
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "elevator_showcase.blend"), compress=True)


if __name__ == "__main__":
    if bpy.app.background or "--" in sys.argv or not bpy.data.filepath:
        main()
    else:
        build_elevator(bpy.data.collections.get("Room"))
