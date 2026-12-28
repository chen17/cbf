# 朱氏五體字形產生器（明、黑、圓、楷、隸）

> **🌐 瀏覽器實機模擬室（GitHub Pages）：** [`docs/index.html`](docs/index.html)（啟用 GitHub Pages `/docs` 後可於 [`https://chen17.github.io/cbf/`](https://chen17.github.io/cbf/) 直接執行；本機可用 `python3 -m http.server 8000 -d docs` 啟動）
>
> 參考 [Cangjie Dojo](https://pondahai.github.io/cangjie-dojo/) 介面風格打造，支援**雙模式零安裝運作**：
> 1. **開箱即用筆畫基因模式**：內建壓縮版 1992 SCG（18,617 字）與 2000 CGB 128×128（17,931 字）筆畫資料庫（[`docs/data/`](docs/data/)），搭配純前端五體筆形引擎（[`docs/js/cbf-renderer.js`](docs/js/cbf-renderer.js)）即時合成**明／黑／圓／楷／隸**五體、`BX=4` 空心、`BX=5` 斜體、逐畫動畫、24 鍵彩色倉頡鍵盤、**零系統中文字型文章排版**與**倉頡練習道場**，並可匯出 PNG／SVG。
> 2. **純前端 16-bit 8086/80186 DOS CPU 虛擬機實機模式**（[`docs/js/x86-cbf-vm.js`](docs/js/x86-cbf-vm.js)）：本倉庫嚴格不收錄原版執行檔；使用者可將自行從 [`book/README.md`](book/README.md) 原始連結下載的 **1992 `SCG.EXE`**（`scg.zip`）或 **2000 `CGB.EXE`**（`testfont2010.zip`）直接拖放進網頁，於瀏覽器本機 16 位元實模式 CPU 中即時執行原版 DOS 機器碼（~1–3 ms／字），觀看 `15×15 / 15×16 / 22×24 / 24×24`（SCG）與 `24–120px`（CGB）原版點陣逐畫光柵化、`NBUFDAT` 基因位元組與指令步數遙測。

依據朱邦復先生《倉頡輸入法與中文字形產生器》、1992 年原版小字庫 **`SCG.EXE`**、2000 年完整 128×128 向量引擎 **`CGB.EXE`**（`testfont2010.zip`）、**`fontdata2010-new.zip`** 與 180 頁手寫《五體字源手稿》（**`5type-pdf.zip`**）（見 [`book/README.md`](book/README.md) 原始連結）實作的字形產生器與歷史字體庫，收錄**五套完整五體 TrueType 字體（共 25 個 `.ttf` 檔，內部字型名稱彼此獨立，可同時安裝不衝突）**：

1. **純 `CGB.EXE` 128×128 向量版（`CBF-2010-*.ttf`，18,047 字形／套，零 1992 `SCG.EXE` 混用）**：透過自製 16 位元 80186 模擬器（[`src/cgb_emu.c`](src/cgb_emu.c)）直接執行朱邦復 `testfont2010.zip` 內建完整 `BG`（字身資料庫 49.3 KB）+ `EG/HG/IG` + `MOD1/MOD2/MODVEC` 的 2000 年原版 `CGB.EXE`，於 `ALLCON` 攔截全部 **11 類 128×128 語意向量筆畫**，結合 `ebookasm.zip`（LGPL `WIC.ASM` 31,726 字官方倉頡六代文傳內碼表）與 `CGB.EXE` 內建 13,053 筆編碼對照表，並以 `CGB.EXE` 自身 24×24 光柵化結果對照解密後之 `PTN241H.udf` 原版點陣逐字驗證（1px 容差 F1 平均 **0.9128**、中位數 **0.9327**），再依據《文傳字庫使用手冊》（`CgPDF.pdf` pp. 44–47 官方 128×128 樣張）校正筆寬與 `囗` 框留白、圓弧臥鉤（心／必／思／忘／感／愛）及斜橫（戈／我／斜），達成 **100.00% Big5（13,053／13,053 字，其中 13,028 字由 `CGB.EXE` 直接輸出、25 字以 `CGB.EXE` 自身原版部首向量組合）+ 4,878 個額外 Unicode 漢字 = 17,931 漢字**。
2. **手寫《五體字源手稿》Big5 全字集版（`CBF-5Type-Big5-{Jiagu,Jinwen,Xiaozhuan,Caoshu,Kaishu}.ttf`，每套 13,175 字形、100.00% Big5 13,053／13,053 字）**：經核對 `5type-pdf.pdf` 全稿五欄實為**甲骨文、金文、小篆、草書、手寫楷書**（非漢隸）。參考 [MaxCodeReview 字體補字技術](https://codereview.max-everyday.com/font-readme/) 與 GlyphWiki 位置變體精準邊界框（含 `@revision` 完整解析 1,797／1,797 引用，[`src/build_5type_big5_fonts.py`](src/build_5type_big5_fonts.py) + [`src/historical_strokes.py`](src/historical_strokes.py)），以三層風格對齊架構擴充至完整 Big5：(a) 保留原稿真跡並統一古文字承襲（甲骨文←金文←小篆）之墨寬至各體原生墨寬（甲骨 `29.5`／金文 `44.5`／小篆 `44.5`／草書 `31.5`／楷書 `42.5` UPM）；(b) 自原稿精準萃取獨立手寫偏旁與外框（`囗 ⻗ 广 厂 隹 罒 幺 由 亠 氵 亻 扌 忄 艹 辶 宀 彳 刂 灬 攵 阝 衤 礻 犭 糹 釒 ⺮...`，並以手寫 `口+止` 組合窄體 `⻊` 足字旁）搭配面積安全防護之筆寬正規化進行遞迴組字（**97.5%–98.0% Big5 字直接或部分採用朱邦復手寫真跡部件**）；(c) 剩餘 ~2.2% 缺漏構件由專屬**五體歷史筆刷引擎**（[`src/historical_strokes.py`](src/historical_strokes.py)）以刀刻尖鋒（甲骨）、鑄銅肥筆圓肩（金文）、玉筋婉轉均線（小篆）、游絲連筆草勢（草書）、直挺手寫楷筆（楷書）補足。
3. **手寫《五體字源手稿》純真跡版（`CBF-5Type-{Jiagu,Jinwen,Xiaozhuan,Caoshu,Kaishu}.ttf`，共 5,438 個手寫真跡漢字向量）**：自 `5type-pdf.zip` 全部 180 頁 300 DPI 手稿（5 欄 × 7 列格線）精準切割並人工核對全部 **1,231 個不重複漢字**，以自製 C 語言次像素 Marching Squares + Taubin 平滑 + 二次貝茲曲線向量化工具（[`src/trace_5type.c`](src/trace_5type.c) 與 [`src/build_5type_fonts.py`](src/build_5type_fonts.py)）編譯為 **甲骨文（741 字）、金文（1,005 字）、小篆（1,230 字）、草書（1,231 字）、手寫楷書（1,231 字）** 五套純真跡字體。
4. **原版 `SCG.EXE` 向量版（`CBF-SCG-*.ttf`，18,733 字形／套，保留原檔）**：透過自製 16 位元 8086 模擬器（[`src/scg_extract.c`](src/scg_extract.c)）直接執行朱邦復 1992 年 `SCG.EXE`，攔截 `MO24` 核心全部 18 個 `CALL CHANGA` 向量筆畫入口（24×24 網格），覆蓋 **18,617 個繁體漢字（100.00% Big5）** 與 94 個修正版 `ASCC` ASCII 字形。
5. **第一版 GlyphWiki 骨架版（`CBF-*.ttf`，21,331 字形／套，保留原檔）**：保留第一版以 GlyphWiki 階層構件骨架搭配原書「起、承、轉、合」筆形引擎編譯之完整 Unicode 基本漢字（`U+4E00–U+9FFF` 20,992 字）字體。

---

## 一、純 `CGB.EXE` 128×128 高精度向量版（`CBF-2010-*.ttf`）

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

## 二、手寫《五體字源手稿》歷史字體版（Big5 全字集版 `CBF-5Type-Big5-*.ttf` ＋ 純真跡版 `CBF-5Type-*.ttf`）

![五體歷史字體 Big5 全字集實測](specimens/5type_big5_showcase.png)

![五體歷史字體純真跡對照與字源演變](specimens/5type_five_scripts.png)

### Big5 全字集版（100.00% Big5，13,053／13,053 字＋全手寫種子共 13,175 字形／套）

| 字體檔案 | 中文名稱 | 英文名稱 | 純真跡＋純組字 | 含手寫部件總計 | 總字形數 |
|---|---|---|---:|---:|---:|
| [`fonts/CBF-5Type-Big5-Jiagu.ttf`](fonts/CBF-5Type-Big5-Jiagu.ttf) | 朱氏五體甲骨文全字集 | CBF 5Type Big5 Jiagu | 8,619 | 12,755 (97.7%) | 13,175 |
| [`fonts/CBF-5Type-Big5-Jinwen.ttf`](fonts/CBF-5Type-Big5-Jinwen.ttf) | 朱氏五體金文全字集 | CBF 5Type Big5 Jinwen | 8,619 | 12,755 (97.7%) | 13,175 |
| [`fonts/CBF-5Type-Big5-Xiaozhuan.ttf`](fonts/CBF-5Type-Big5-Xiaozhuan.ttf) | 朱氏五體小篆全字集 | CBF 5Type Big5 Xiaozhuan | 8,591 | 12,753 (97.7%) | 13,175 |
| [`fonts/CBF-5Type-Big5-Caoshu.ttf`](fonts/CBF-5Type-Big5-Caoshu.ttf) | 朱氏五體草書全字集 | CBF 5Type Big5 Caoshu | 8,271 | 12,710 (97.3%) | 13,175 |
| [`fonts/CBF-5Type-Big5-Kaishu.ttf`](fonts/CBF-5Type-Big5-Kaishu.ttf) | 朱氏五體楷書全字集 | CBF 5Type Big5 Kaishu | 8,863 | 12,787 (97.9%) | 13,175 |

### 純手寫真跡版（保留原檔，零組字推演）

| 字體檔案 | 中文名稱 | 英文名稱 | 漢字收錄數 | 總字形數（含 ASCII／標點） |
|---|---|---|---|---|
| [`fonts/CBF-5Type-Jiagu.ttf`](fonts/CBF-5Type-Jiagu.ttf) | 朱氏五體甲骨文 | CBF 5Type Jiagu | 741 | 857 |
| [`fonts/CBF-5Type-Jinwen.ttf`](fonts/CBF-5Type-Jinwen.ttf) | 朱氏五體金文 | CBF 5Type Jinwen | 1,005 | 1,121 |
| [`fonts/CBF-5Type-Xiaozhuan.ttf`](fonts/CBF-5Type-Xiaozhuan.ttf) | 朱氏五體小篆 | CBF 5Type Xiaozhuan | 1,230 | 1,346 |
| [`fonts/CBF-5Type-Caoshu.ttf`](fonts/CBF-5Type-Caoshu.ttf) | 朱氏五體草書 | CBF 5Type Caoshu | 1,231 | 1,347 |
| [`fonts/CBF-5Type-Kaishu.ttf`](fonts/CBF-5Type-Kaishu.ttf) | 朱氏五體手寫楷書 | CBF 5Type Kaishu | 1,231 | 1,347 |

---

## 三、`SCG.EXE` 原生向量版（`CBF-SCG-*.ttf`，保留原檔）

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

## 四、第一版 GlyphWiki 骨架版（`CBF-*.ttf`，保留原檔）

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

- `book/README.md` — 原書與各版字庫（`gif_cg.zip`、`scg.zip`、`testfont2010.zip`、`fontdata2010-new.zip`、`ebookasm.zip`、`cgpdf.zip`、`1610cpu.zip`、`ebkman`）之原始下載連結（不存放原書或原版檔案）
- `src/cgb_emu.c` — 獨立 16 位元 80186 模擬器，直接執行 `testfont2010.zip` 內完整 `CGB.EXE`（含 `BG` 字身資料庫、`MOD1/MOD2/MODVEC`），於 `ALLCON` 攔截 11 類 128×128 語意向量筆畫並支援 24×24 點陣驗證
- `src/extract_cgb_pure.py` — 結合 `CGB.EXE` + `WIC.ASM` + `PTN241H.udf` 逐字驗證與萃取腳本（輸出純 `CGB.EXE` 100% Big5 + 額外漢字共 17,931 字資料庫）
- `src/build_2010_fonts.py` — 128×128 11 類語意筆畫解碼器與多核心 TTF 編譯器（輸出 `CBF-2010-*.ttf`，18,047 字形／套）
- `data/cg2010_strokes.json` — 由 `CGB.EXE` 128×128 引擎純粹萃取之 17,931 漢字向量筆畫資料庫（5.8 MB，零 1992 `SCG.EXE` 混用）
- `src/trace_5type.c` — C 語言次像素 Marching Squares + Taubin 平滑向量化工具（由 `5type-pdf.zip` 180 頁手稿萃取 5,438 個甲骨文／金文／小篆／草書／手寫楷書輪廓）
- `src/build_5type_fonts.py` — 二次貝茲曲線 TrueType 編譯器（輸出純真跡版 `CBF-5Type-{Jiagu,Jinwen,Xiaozhuan,Caoshu,Kaishu}.ttf`）
- `src/historical_strokes.py` — 專屬五體歷史筆刷向量引擎（甲骨刀刻、金文鑄銅、小篆玉筋圓弧、草書游絲連筆、手寫楷書直筆出鉤）
- `src/build_5type_big5_fonts.py` — 三層混合 IDS 組字＋筆寬統一正規化＋專屬歷史筆刷補足編譯器（輸出 100% Big5 版 `CBF-5Type-Big5-*.ttf`）
- `data/5type_glyphs.json` — 由 `5type-pdf.pdf` 萃取並核對之 5,438 個五體歷史字形向量資料庫（7.3 MB）
- `src/cg2010_emu.c` / `src/link_omf.py` / `src/translate_scg_to_2010.py` — 先前探索 `fontdata2010-new.zip` OMF 連結之留存工具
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
# 重新編譯全部五套 Big5 全字集歷史字體（13,175 字形 × 5，100% Big5）
python3 src/build_5type_big5_fonts.py --workers 16

# 重新編譯全部五套純真跡手寫五體歷史字體（甲骨文、金文、小篆、草書、手寫楷書）
python3 src/build_5type_fonts.py

# 重新編譯全部五套純 CGB.EXE 128x128 字體（18,047 字形 × 5）
python3 src/build_2010_fonts.py --workers 16

# 重新編譯全部五套 SCG.EXE 字體（18,733 字形 × 5）
python3 src/build_fonts.py --workers 16

# 使用倉頡碼動態生成單字（支援空心、斜體、粗細）
python3 src/cbf_cli.py --cangjie ab --style ming --size 128 --out ming_ab.png
python3 src/cbf_cli.py --cangjie ab --style kai --size 128 --hollow --italic --out kai_ab.png
```
