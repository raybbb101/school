# school — 学校の3Dモデル

Blender で作った「学校」シリーズの3Dモデルです。

## 🌐 教室ビューア
ブラウザで教室と廊下を360°見て回れます（階段を歩いて2階へ上れる、エレベーターのボタンで1階⇔2階、教室の引き戸はクリックで開け閉め、昼／黄昏／ホラー／水色の切り替え、入口横の照明スイッチ、ダブルタップで寄る、WASDで歩く、写真モード＆赤ペン など）。

👉 **https://raybbb101.github.io/school/**

![教室](thumb.jpg)

Chrome で開くと、アドレスバーの「インストール」アイコン（またはメニュー →「キャスト、保存、共有」→「ページをアプリとしてインストール」）からアプリとして入れられます。

## フォルダ
| フォルダ | 中身 |
|---|---|
| `index.html` ほか直下 | Webビューア（GitHub Pages で公開、Chromeでインストール可） |
| `classroom/` | 教室：Blender スクリプト、.blend、.glb、レンダリング画像 |
| `desk_chair/` | 机と椅子：Blender スクリプト、.blend、.glb、レンダリング画像 |
| `front_and_ceiling/` | 黒板・時計・教卓・エアコン・蛍光灯のスクリプト |
| `classroom_atmos/` | 昼／黄昏の教室に霧と光の筋を足した版（外の景色なし） |
| `classroom_horror/` | ホラーな夜の教室（汚れた壁、1本だけ点く蛍光灯、倒れた椅子、黒板の落書き） |
| `classroom_blue/` | 水色の教室（水色の壁と机、光の筋、漂うホコリ） |
| `light_switch/` | 照明スイッチ（全部スイッチ＋12台ぶんの個別スイッチ） |
| `sliding_door/` | 教室の木の引き戸（上がガラス、ステンレスの引手・鍵・蹴板、鴨居とVレール、開けるアニメーション） |
| `corridor/` | 教室の北側の廊下＋2枚の引き戸（手洗い場・消火栓・消火器・非常口の誘導灯・掲示板・教室札）。将来の部屋になる空きが4か所 |
| `stairs/` | 学校の折り返し階段（使い回せる部品。幅・段数・階数を変えて置ける）。単体の見本 `stairs.blend` |
| `corridor_2f/` | 2階の廊下と、教室＋1階の廊下＋階段＋2階＋エレベーターをまとめた `school_2f.blend`、ビューア用の .glb、写真 |
| `elevator/` | エレベーター（1階⇔2階。乗り場の呼びボタン・階数表示、かごの中の操作盤・鏡・手すり、戸と動きのアニメーション） |

## 作り方（Blender スクリプト）
`classroom/classroom_furniture.py` を実行すると、教室（`classroom.py`）、机と椅子（`../desk_chair/desk_chair.py`）、前と天井（`../front_and_ceiling/front_and_ceiling.py`）をまとめて組み立てます。

雰囲気違いの3つは `classroom_horror/classroom_mood.py` で作ります（`horror` / `blue` / `daytwilight`）。元の `classroom.blend` を開いて別ファイルに保存するので、元の教室は変わりません。スイッチは `light_switch/light_switch.py --add <教室の.blend>` で追加できます。

廊下は `corridor/corridor.py <classroom.blend> <出力フォルダ>` で作ります。元の教室を開いて廊下と扉を足し、`school_corridor.blend`（教室＋廊下）とビューア用の `corridor.glb` を書き出します。将来の部屋の空きは `FutureRoom_West` / `FutureRoom_East` / `FutureRoom_Stairs` / `FutureRoom_North`（コンクリートの土間と目印の Empty）です。

階段・2階・エレベーターは `corridor_2f/school_2f.py <school_corridor.blend> <出力フォルダ>` で組み立てます。階段は `stairs/stairs.py` の `build_stairwell(StairSpec(...), 置く場所)` で、ほかの場所にも何度でも置けます（`StairSpec(levels=3)` で3階建て）。エレベーターは `elevator/elevator.py`。写真は `corridor_2f/render_shots.py`。

> メモ：ビューアの「Claudeに送る」はClaudeの中で開いたときだけ直接送れます。GitHub版ではコピー用のコードが出ます。
