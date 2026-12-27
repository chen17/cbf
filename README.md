# 朱氏五體字形產生器（明、黑、圓、楷、隸）

依據朱邦復先生《倉頡輸入法與中文字形產生器》、1992 年原版小字庫 **`SCG.EXE`** 與 **`fontdata2010-new.zip`**（見 [`book/README.md`](book/README.md) 原始連結）實作的參數化向量字形產生器，收錄**三套完整五體 TrueType 字體（共 15 個 `.ttf` 檔，內部字型名稱彼此獨立，可同時安裝不衝突）**：

1. **`fontdata2010` 128×128 向量版（`CBF-2010-*.ttf`，18,733 字形／套）**：以 JWasm 組譯朱邦復 `fontdata2010-new.zip` 的 16 位元 80186 核心（`MODINIT + MOD2 + MODVEC + MODXY`），透過自製 OMF 連結器（[`src/link_omf.py`](src/link_omf.py)）與 80186 模擬器（[`src/cg2010_emu.c`](src/cg2010_emu.c)）於 `ALLCON` 攔截 **11 類 128×128 語意向量筆畫**，並對照《文傳字庫使用手冊》（`CgPDF.pdf` 128×128 官方樣張）、`ebookasm.zip`（`WIC.ASM` 31,726 字文傳內碼表）與 `PTN241H.udf` 24×24 原版點陣完成校正：修正 `CKSI0F` 吃掉 `0x0F` 點指令（修復 4,664 字）、導入原生 `TS0C02` 心形與圓弧臥鉤、優化 `囗` 全包圍字框留白（國、圓、圖、團、園、圍）與局部平行筆畫防重疊（龍、龜、鬱），覆蓋 **18,617 個繁體漢字（100.00% Big5 13,051 字）** 與 94 個原版 ASCII 字形。
2. **原版 `SCG.EXE` 向量版（`CBF-SCG-*.ttf`，18,733 字形／套）**：透過自製 16 位元 8086 模擬器（[`src/scg_extract.c`](src/scg_extract.c)）直接執行朱邦復 1992 年 `SCG.EXE`，攔截 `MO24` 核心全部 18 個 `CALL CHANGA` 向量筆畫入口（24×24 網格），覆蓋 **18,617 個繁體漢字（100.00% Big5）** 與 94 個修正版 `ASCC` ASCII 字形。
3. **第一版 GlyphWiki 骨架版（`CBF-*.ttf`，21,331 字形／套）**：保留第一版以 GlyphWiki 階層構件骨架搭配原書「起、承、轉、合」筆形引擎編譯之完整 Unicode 基本漢字（`U+4E00–U+9FFF` 20,992 字）字體。

---

## 一、`fontdata2010` 128×128 高精度向量版（`CBF-2010-*.ttf`）

![fontdata2010 五體字形對照](specimens/c2010_five_fonts.png)

![fontdata2010 詩文排版與高密度字實測](specimens/c2010_poetry_passage.png)

| 字體檔案 | 中文名稱 | 英文名稱 | 書中 `CL` 旗號 (`b7 b6 b5 b4`) | 核心筆形特徵（依據書中第 10.2 / 10.6 節與 2010 11 類語意筆畫） |
|---|---|---|---|---|
| [`fonts/CBF-2010-Ming.ttf`](fonts/CBF-2010-Ming.ttf) | 朱氏2010明體 | CBF 2010 Ming | `0x03` (`0000`) | 128×128 骨架、橫細直粗、上刀口（鱗）與下刀口、側刀口與圓口、頓角、撇透鋒、捺頓筆收鋒 |
| [`fonts/CBF-2010-Hei.ttf`](fonts/CBF-2010-Hei.ttf) | 朱氏2010黑體 | CBF 2010 Hei | `0x83` (`1000`) | 128×128 骨架、橫直等粗、方筆、平起平收、現代簡潔切口與鉤角 |
| [`fonts/CBF-2010-Yuan.ttf`](fonts/CBF-2010-Yuan.ttf) | 朱氏2010圓體 | CBF 2010 Yuan | `0x95` (`1001`) | 128×128 骨架、橫直等粗、圓筆、全端點圓起圓收、柔和圓轉角 |
| [`fonts/CBF-2010-Kai.ttf`](fonts/CBF-2010-Kai.ttf) | 朱氏2010楷體 | CBF 2010 Kai | `0x61` (`0110`) | 128×128 骨架、四段筆形（起承轉合）、外鬆內緊、藏鋒起筆、橫畫抗肩斜上、垂露/懸針 |
| [`fonts/CBF-2010-Li.ttf`](fonts/CBF-2010-Li.ttf) | 朱氏2010隸體 | CBF 2010 Li | `0x72` (`0111`) | 128×128 骨架、扁方寬博、四段筆形、藏鋒平波、「每字最多一磔」蠶頭雁尾、撇圓收鋒 |

---

## 二、`SCG.EXE` 原生向量版（`CBF-SCG-*.ttf`，保留原檔）

![SCG.EXE 五體字形對照](specimens/scg_five_fonts.png)

![SCG.EXE 原版字庫高密度與易混字實測](specimens/scg_poetry_passage.png)

| 字體檔案 | 中文名稱 | 英文名稱 | 字形數 |
|---|---|---|---|
| [`fonts/CBF-SCG-Ming.ttf`](fonts/CBF-SCG-Ming.ttf) | 朱氏小字庫明體 | CBF SCG Ming | 18,733 |
| [`fonts/CBF-SCG-Hei.ttf`](fonts/CBF-SCG-Hei.ttf) | 朱氏小字庫黑體 | CBF SCG Hei | 18,733 |
| [`fonts/CBF-SCG-Yuan.ttf`](fonts/CBF-SCG-Yuan.ttf) | 朱氏小字庫圓體 | CBF SCG Yuan | 18,733 |
| [`fonts/CBF-SCG-Kai.ttf`](fonts/CBF-SCG-Kai.ttf) | 朱氏小字庫楷體 | CBF SCG Kai | 18,733 |
| [`fonts/CBF-SCG-Li.ttf`](fonts/CBF-SCG-Li.ttf) | 朱氏小字庫隸體 | CBF SCG Li | 18,733 |

---

## 三、第一版 GlyphWiki 骨架版（`CBF-*.ttf`，保留原檔）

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

- `book/README.md` — 原書《倉頡輸入法與中文字形產生器》、《scg.zip》與《fontdata2010-new.zip》之原始下載連結（不存放原書或原版檔案）
- `src/cg2010_emu.c` — 獨立 16 位元 80186 模擬器，執行連結後之 `fontdata2010`（`MODINIT+MOD2+MODVEC+MODXY`）並於 `ALLCON` 攔截 11 類 128×128 語意向量筆畫
- `src/link_omf.py` — 16 位元 OMF 目標檔連結器（將 JWasm 組譯之 `fontdata2010` 模組連結為可執行二進位映像）
- `src/translate_scg_to_2010.py` — `SCG.EXE` 81 類組字指令（含 `CENTAM/CENTAL` 半框與 `STR0EK` 對稱迴圈）至 `fontdata2010` `MOD2` 指令集之無損轉換與 18,617 字 IoU 驗證工具
- `src/build_2010_fonts.py` — `fontdata2010` 11 類語意筆畫解碼器與多核心 TTF 編譯器（輸出 `CBF-2010-*.ttf`）
- `data/cg2010_strokes.json` — 由 `fontdata2010` 128×128 引擎萃取之 18,617 漢字向量筆畫與 94 個原版 ASCII 資料庫（6.2 MB）
- `src/scg_extract.c` — 獨立 16 位元 8086 模擬器，執行 `SCG.EXE` 並攔截 `MO24` 的 18 個 `CALL CHANGA` 向量筆畫入口
- `data/scg_strokes.json` — 由 `SCG.EXE` 萃取之 18,617 漢字向量筆畫與 94 個原版 ASCII 點陣資料庫（7.0 MB）
- `data/gw_cache.json` — 第一版 GlyphWiki 階層構件資料庫（3.6 MB）
- `src/cbf_core.py` — `SCG.EXE` 18 類 `CHANGA` 筆畫解碼器、隸書「每字最多一磔」挑選、外框變形與密度補償
- `src/cbf_strokes.py` — 五體四段（起、承、轉、合）參數化筆形輪廓生成引擎
- `src/cbf_ascii_punct.py` — 原版 `ASCC` ASCII 輪廓平滑化與全形中文標點生成
- `src/build_fonts.py` — `SCG.EXE` 版多核心 TTF 編譯器（輸出 `CBF-SCG-*.ttf`）
- `src/cbf_cli.py` — 倉頡碼單字字形產生器（支援 `BX=4` 空心體、`BX=5` 斜體 `X + Y/8` 與 128×128 點陣輸出）
- `src/render_specimens.py` — 五體對照樣張渲染腳本
- `specimens/` — 三版五體對照與排版實測樣張

## 指令範例

```bash
# 重新編譯全部五套 fontdata2010 128x128 字體（18,733 字形 × 5）
python3 src/build_2010_fonts.py --workers 16

# 重新編譯全部五套 SCG.EXE 字體（18,733 字形 × 5）
python3 src/build_fonts.py --workers 16

# 使用倉頡碼動態生成單字（支援空心、斜體、粗細）
python3 src/cbf_cli.py --cangjie ab --style ming --size 128 --out ming_ab.png
python3 src/cbf_cli.py --cangjie ab --style kai --size 128 --hollow --italic --out kai_ab.png
```
