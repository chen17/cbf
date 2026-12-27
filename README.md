# 朱氏五體字形產生器（明、黑、圓、楷、隸）

依據朱邦復先生《倉頡輸入法與中文字形產生器》與 1992 年原版小字庫 **`SCG.EXE`**（見 [`book/README.md`](book/README.md) 原始連結）實作的參數化向量字形產生器，收錄**兩套完整五體 TrueType 字體（共 10 個 `.ttf` 檔，可同時安裝不衝突）**：

1. **原版 `SCG.EXE` 向量版（`CBF-SCG-*.ttf`，18,733 字形／套）**：透過自製 16 位元 8086 模擬器（[`src/scg_extract.c`](src/scg_extract.c)）直接執行朱邦復 `SCG.EXE`，攔截 `MO24` 核心全部 18 個 `CALL CHANGA` 向量筆畫入口，萃取出 **18,617 個原版繁體漢字（100.00% Big5 13,051 字覆蓋）** 與 **94 個原版 `ASCC` ASCII 字形**（並修正 `NASCD.ASM` 中小寫 `m`/`n` 的 `0x1E → 0x28` 行偏移歷史錯誤）。
2. **第一版 GlyphWiki 骨架版（`CBF-*.ttf`，21,331 字形／套）**：保留第一版以 GlyphWiki 階層構件骨架搭配原書「起、承、轉、合」筆形引擎編譯之完整 Unicode 基本漢字（`U+4E00–U+9FFF` 20,992 字）字體。

---

## 一、`SCG.EXE` 原生向量版（`CBF-SCG-*.ttf`）

![SCG.EXE 五體字形對照](specimens/scg_five_fonts.png)

![SCG.EXE 原版字庫高密度與易混字實測](specimens/scg_poetry_passage.png)

| 字體檔案 | 中文名稱 | 英文名稱 | 書中 `CL` 旗號 (`b7 b6 b5 b4`) | 核心筆形特徵（依據書中第 10.2 / 10.6 節） |
|---|---|---|---|---|
| [`fonts/CBF-SCG-Ming.ttf`](fonts/CBF-SCG-Ming.ttf) | 朱氏小字庫明體 | CBF SCG Ming | `0x03` (`0000`) | 橫細直粗、橫畫上刀口（鱗）與下刀口、直畫側刀口與圓口、頓角、撇透鋒、捺頓筆收鋒 |
| [`fonts/CBF-SCG-Hei.ttf`](fonts/CBF-SCG-Hei.ttf) | 朱氏小字庫黑體 | CBF SCG Hei | `0x83` (`1000`) | 橫直等粗、方筆、平起平收、現代簡潔切口與鉤角 |
| [`fonts/CBF-SCG-Yuan.ttf`](fonts/CBF-SCG-Yuan.ttf) | 朱氏小字庫圓體 | CBF SCG Yuan | `0x95` (`1001`) | 橫直等粗、圓筆、全端點圓起圓收、柔和圓轉角 |
| [`fonts/CBF-SCG-Kai.ttf`](fonts/CBF-SCG-Kai.ttf) | 朱氏小字庫楷體 | CBF SCG Kai | `0x61` (`0110`) | 四段筆形（起承轉合）、外鬆內緊、藏鋒起筆、橫畫斜向上（抗肩）與頓收、垂露/懸針、撇捺透鋒 |
| [`fonts/CBF-SCG-Li.ttf`](fonts/CBF-SCG-Li.ttf) | 朱氏小字庫隸體 | CBF SCG Li | `0x72` (`0111`) | 扁方寬博、四段筆形、藏鋒平波、「每字最多一磔」無縫蠶頭雁尾、撇重濁圓收（收鋒）、圓潤隸鉤 |

---

## 二、第一版 GlyphWiki 骨架版（`CBF-*.ttf`，保留原檔）

![第一版五體字形對照](specimens/final_five_fonts.png)

| 字體檔案 | 中文名稱 | 英文名稱 | 字形數 |
|---|---|---|---|
| [`fonts/CBF-Ming.ttf`](fonts/CBF-Ming.ttf) | 朱氏明體 | CBF Ming | 21,331 |
| [`fonts/CBF-Hei.ttf`](fonts/CBF-Hei.ttf) | 朱氏黑體 | CBF Hei | 21,331 |
| [`fonts/CBF-Yuan.ttf`](fonts/CBF-Yuan.ttf) | 朱氏圓體 | CBF Yuan | 21,331 |
| [`fonts/CBF-Kai.ttf`](fonts/CBF-Kai.ttf) | 朱氏楷體 | CBF Kai | 21,331 |
| [`fonts/CBF-Li.ttf`](fonts/CBF-Li.ttf) | 朱氏隸體 | CBF Li | 21,331 |

---

## 專案架構

- `book/README.md` — 原書《倉頡輸入法與中文字形產生器》、《scg.zip》與《fontdata2010-new.zip》之原始下載連結
- `src/scg_extract.c` — 獨立 16 位元 8086 模擬器，載入 `SCG.EXE`、執行 `CHIPTN`/`ASCPTN` 並攔截 `MO24` 的 18 個 `CALL CHANGA` 向量筆畫入口
- `data/scg_strokes.json` — 由 `SCG.EXE` 萃取之 18,617 漢字向量筆畫與 94 個原版 ASCII 點陣資料庫（7.0 MB）
- `data/gw_cache.json` — 第一版 GlyphWiki 階層構件資料庫（3.6 MB）
- `src/cbf_core.py` — `SCG.EXE` 18 類 `CHANGA` 筆畫解碼器（含自動盒角偵測、隸書「每字最多一磔」挑選、外框變形與密度補償）
- `src/cbf_strokes.py` — 五體四段（起、承、轉、合）參數化筆形輪廓生成引擎
- `src/cbf_ascii_punct.py` — `SCG.EXE` 原版 `ASCC` ASCII 輪廓追蹤平滑化（Chaikin smoothing）與全形中文標點生成
- `src/build_fonts.py` — 多核心 TrueType（`.ttf`）編譯器（輸出 `CBF-SCG-*.ttf`）
- `src/cbf_cli.py` — 倉頡碼單字字形產生器（支援 `BX=4` 空心體、`BX=5` 斜體 `X + Y/8` 與 128×128 點陣輸出）
- `src/render_specimens.py` — 五體對照樣張渲染腳本
- `specimens/` — 兩版五體對照與排版實測樣張

## 指令範例

```bash
# 重新編譯全部五套 SCG.EXE 完整字體（18,733 字形 × 5）
python3 src/build_fonts.py --workers 16

# 從 SCG.EXE 重新萃取單字向量（需自行從 book/README.md 下載 scg.zip）
gcc -O2 -o scg_extract src/scg_extract.c
./scg_extract path/to/SCG.EXE ab wgf wrbc dppa dfle

# 使用倉頡碼動態生成單字（支援空心、斜體、粗細）
python3 src/cbf_cli.py --cangjie ab --style ming --size 128 --out ming_ab.png
python3 src/cbf_cli.py --cangjie ab --style kai --size 128 --hollow --italic --out kai_ab.png
```
