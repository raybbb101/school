# school — 学校の3Dモデル

Blender で作った「学校」シリーズの3Dモデルです。

## 🌐 教室ビューア
ブラウザで教室の中を360°見て回れます（昼／黄昏の切り替え、ダブルタップで寄る、WASDで歩く、写真モード＆赤ペン など）。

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

## 作り方（Blender スクリプト）
`classroom/classroom_furniture.py` を実行すると、教室（`classroom.py`）、机と椅子（`../desk_chair/desk_chair.py`）、前と天井（`../front_and_ceiling/front_and_ceiling.py`）をまとめて組み立てます。

> メモ：ビューアの「Claudeに送る」はClaudeの中で開いたときだけ直接送れます。GitHub版ではコピー用のコードが出ます。
