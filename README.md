# 朱氏五體字形產生器（明、黑、圓、楷、隸）

依據朱邦復先生著作《倉頡輸入法與中文字形產生器》（見 [`book/README.md`](book/README.md) 原始連結）之三層結構與參數化筆形理論實作的向量字形產生器與五套完整 TrueType 字體（`.ttf`）。

## 五體樣張預覽

![五體字形對照](specimens/final_five_fonts.png)

![全漢字高密度排版實測](specimens/final_poetry_passage.png)

## 產出字體（每套含 21,331 字形）

涵蓋全部 Unicode 基本漢字（`U+4E00–U+9FFF` 共 20,992 字，優先採用繁體標準字形）、注音符號、中文標點、全形符號與半形 ASCII：

| 字體檔案 | 中文名稱 | 英文名稱 | 書中 `CL` 旗號 (`b7 b6 b5 b4`) | 核心筆形特徵（依據書中第 10.2 / 10.6 節） |
|---|---|---|---|---|
| [`fonts/CBF-Ming.ttf`](fonts/CBF-Ming.ttf) | 朱氏明體 | CBF Ming | `0x03` (`0000`) | 橫細直粗、橫畫上刀口（鱗）與下刀口、直畫側刀口與圓口、撇透鋒、捺頓筆收鋒 |
| [`fonts/CBF-Hei.ttf`](fonts/CBF-Hei.ttf) | 朱氏黑體 | CBF Hei | `0x83` (`1000`) | 橫直等粗、方筆、平起平收、現代簡潔切口與鉤角 |
| [`fonts/CBF-Yuan.ttf`](fonts/CBF-Yuan.ttf) | 朱氏圓體 | CBF Yuan | `0x95` (`1001`) | 橫直等粗、圓筆、全端點圓起圓收、圓轉角 |
| [`fonts/CBF-Kai.ttf`](fonts/CBF-Kai.ttf) | 朱氏楷體 | CBF Kai | `0x61` (`0110`) | 四段筆形（起承轉合）、外鬆內緊、藏鋒起筆、橫畫斜向上（抗肩）與頓收、垂露/懸針、撇捺透鋒 |
| [`fonts/CBF-Li.ttf`](fonts/CBF-Li.ttf) | 朱氏隸體 | CBF Li | `0x72` (`0111`) | 扁方寬博、四段筆形、藏鋒平波、「每字最多一磔」無縫蠶頭雁尾、撇重濁圓收（收鋒）、圓潤隸鉤 |

## 專案架構

- `book/` — 原始《倉頡輸入法與中文字形產生器》下載連結（[`book/README.md`](book/README.md)）
- `data/gw_cache.json` — 由 GlyphWiki 萃取之階層構件與原子筆畫資料庫（39,519 個構件，僅 3.6 MB）
- `data/cangjie5.base.dict.yaml` — 第五代倉頡碼索引表
- `src/cbf_core.py` — 三層結構展開（字首/字身構件遞迴展開、旋轉/鏡像變換、六大筆形分類、隸書「每字最多一磔」挑選、外框變形與筆畫密度光學補償）
- `src/cbf_strokes.py` — 五體四段（起、承、轉、合）參數化筆形輪廓生成引擎
- `src/build_fonts.py` — 多核心 TrueType（`.ttf`）編譯器
- `src/cbf_cli.py` — 倉頡碼單字字形產生器（支援 `BX=4` 空心體、`BX=5` 斜體 `X + Y/8`、字粗調整與 128×128 點陣輸出）
- `src/render_specimens.py` — 五體對照樣張渲染腳本
- `specimens/` — 五體最終驗證樣張

## 指令範例

```bash
# 重新編譯全部五套完整字體（21,331 字形 × 5）
python3 src/build_fonts.py --workers 16

# 使用倉頡碼動態生成單字（支援空心、斜體、粗細）
python3 src/cbf_cli.py --cangjie ab --style ming --size 128 --out ming_ab.png
python3 src/cbf_cli.py --cangjie ab --style kai --size 128 --hollow --italic --out kai_ab.png
```
