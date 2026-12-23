# FC《足球小將》（Captain Tsubasa, 1988）全遊戲繁體中文漢化專案

![《足球小將》漢化版標題畫面](./screenshots/title.jpg)

> **雙版本同步開源**：支援 **香港廣東話版（`de9港式漢化2026`）** 與 **台灣繁體中文版（`de9繁中漢化2026`）**。
> 基於原版 **MMC1（Mapper 1）NES 2.0 統一動態 12×12 字庫引擎**，完整覆蓋開機字幕、開場旁白、賽事表、戰前會議／中場對白、球員名單與正選陣容、比賽記分牌／側欄／提示／遇敵攻防選單、18 招必殺射球、378 條動態比賽旁述、180 條劇情與巴黎冒險對話，以及結局與製作人員名單。

> [!IMPORTANT]
> **版權聲明**：本專案**絕不包含亦不提供任何原版或已修補之 `.nes` ROM 檔案**。`patches/` 目錄內僅提供合法的 **`.bps` 差分補丁檔**，請自行準備合法備份之原版日文 ROM 套用補丁。

---

## 遊戲畫面預覽

| 劇情畫面 | 開球畫面 |
| :---: | :---: |
| ![劇情畫面](./screenshots/screenplay.JPG) | ![開球畫面](./screenshots/kickoff.JPG) |

| 大空翼畫面 | 戰前會議畫面 |
| :---: | :---: |
| ![大空翼畫面](./screenshots/tsubasa.JPG) | ![戰前會議畫面](./screenshots/warroom.JPG) |

---

## 一、玩家使用教學（套用 `.bps` 補丁）

### 1. 準備原版日文 ROM
請先確認你手上的原版 ROM 與下列規格完全一致（No-Intro 標準日版 iNES 檔）：

| 檔案名稱 | 大小 | SHA-256 |
| --- | --- | --- |
| `Captain Tsubasa (Japan).nes` | `262,160` bytes | `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563` |

### 2. 選擇漢化版本補丁（位於 [`patches/`](./patches/)）

| 版本 | 補丁檔案 | 標題右下角標記 | 譯名與語言風格 | 補丁 SHA-256 | 打補丁後預期 ROM SHA-256 |
| --- | --- | --- | --- | --- | --- |
| **香港版 (`zh_hk`)** | [`patches/captain_tsubasat1_hk_v1.0.bps`](./patches/captain_tsubasat1_hk_v1.0.bps) | `de9港式漢化2026` | 經典港譯人名（戴志偉、林源三、小志強、梁仔、泰來等）＋地道港式口語／白話 | `1ba36f4486ef63edf4ee504f92f047045a9e7670bc48b7fabc3c46decd5e72a9` | `d750b68e8b457ab64e4129300023f393891b06db235e2a79e6a7cfee2587b1b2` |
| **台灣版 (`zh_tw`)** | [`patches/captain_tsubasat1_tw_v1.0.bps`](./patches/captain_tsubasat1_tw_v1.0.bps) | `de9繁中漢化2026` | 經典台譯人名（大空翼、若林源三、日向小次郎、石崎了、岬太郎等）＋繁中書面語 | `37ba72b36c6dd73ed3509fb5a1018496fe5ae23889537c98553634d3d99f97e2` | `fd41e9f0e9dcb17cecfe3582fc52893cb8d0ee125a4947247de06b720c5cc5d1` |

### 3. 套用補丁方法（任選其一）
- **方法 A：瀏覽器線上工具（最簡單，免安裝）**
  1. 開啟 [RomPatcher.js](https://www.marcrobledo.com/RomPatcher.js/)（純前端本地運算，不會上傳 ROM）。
  2. `ROM file` 選擇你的 `Captain Tsubasa (Japan).nes`。
  3. `Patch file` 選擇 `patches/captain_tsubasat1_hk_v1.0.bps` 或 `patches/captain_tsubasat1_tw_v1.0.bps`。
  4. 按 **Apply patch** 下載產生的 `.nes` 檔即可遊玩。
- **方法 B：桌面工具 Floating IPS (Flips)**
  1. 下載 [Flips](https://github.com/Alcaro/Flips) → 選 **Apply Patch** → 依序選擇 `.bps` 補丁與原版 `.nes` ROM。
- **方法 C：使用本專案內建 Python 腳本**
  ```bash
  python -c "from pathlib import Path; import sys; sys.path.insert(0, 'scripts'); from bps import apply_patch; Path('Captain_Tsubasa_HK_full.nes').write_bytes(apply_patch(Path('Captain Tsubasa (Japan).nes').read_bytes(), Path('patches/captain_tsubasat1_hk_v1.0.bps').read_bytes()))"
  ```

### 4. 模擬器建議與遊玩注意事項
- **推薦模擬器**：**Mesen 2**（完整支援 NES 2.0 標頭與 MMC1 128 KiB CHR-RAM；亦相容 FCEUX、RetroArch Mesen 核心等現代 NES 2.0 模擬器）。
- **開機載入**：開機時會將 32 頁壓縮原圖解壓至 128 KiB CHR-RAM，黑畫面約 5.7 秒屬正常現象，完成後即進入原裝標題畫面。
- **接關密碼互通**：為確保輸入方便與相容性，**續關（`CONTINUE`）**與**早苗「紀錄」進度密碼**完整保留原版日文平假名，**與原版日文 ROM 及港／台版之間 100% 互通**。
- **更新補丁請勿沿用舊 Save State**：中文字庫引擎於開機時載入 WRAM（`$6000–$7FFF`），更換新版補丁後請務必執行 **Power Cycle（硬重開）**，再用遊戲內置日文密碼接關即可無縫延續進度。

---

## 二、專案特色與技術亮點

- **全遊戲 100% 繁中覆蓋（共 1,115 條文字）**：
  - 開機 Intro 7 行字幕、原裝日版標題畫面＋右下角 8×8 `1988` 同款陰影版本標記、開場旁白＋`旁述席`/`播報席` 招牌
  - 108 條人名／球隊／能力標籤（港版對齊 [`ct1_fc_glossary_hk.csv`](./ct1_fc_glossary_hk.csv)）＋動態未命名對手球衣編號（`對手 XX 號`）
  - 18 招必殺射球、比賽提示（`點做？` / `傳誰？`）、記分牌智能排版（9 支 2 字隊維持 12px、12 支 3 字隊自動以 10px 完整顯示全名、`馬來西亞` 於記分牌簡稱 `大馬` 而其餘畫面保留全稱）
  - Bank 7 全 378 條動態比賽旁述、Bank 5 全 180 條劇情／巴黎冒險對話、Bank 6 全 153 條賽事表／中場／對決與 44 條 indexed 劇情、Bank 1 隊伍名單與正選陣容、Bank 4 全 133 條結局劇情與 67 條製作人員名單
- **100% 原生像素字型（零雜牌補字）**：
  - 全遊戲統一使用開源 **Fusion Pixel Monospaced**（`12px` 正文、`10px` 記分牌 3 字隊名、`8px` 標題版本標記），依版本分別對應 `zh_hk`（912 字）與 `zh_tw`（930 字）標準字形，**0 後備補字**。
- **硬體級零閃動與零花字引擎（[`asm/full_hk_engine.asm`](./asm/full_hk_engine.asm)）**：
  - 維持原版 **MMC1（Mapper 1）NES 2.0**（256 KiB PRG + 128 KiB CHR-RAM + 8 KiB WRAM），原版 Banks 0–7 程式碼零搬址。
  - Bank 14/15 內建完全展開直讀式 12×12 字形合成器；比賽畫面採 **4-Zone 實體分池**＋6 大核心動作直讀側欄 `Pool A1S`（0 槽位消耗）＋6-entry 防守遇敵共用快取（杜絕遇敵閃爍迴繞花字）。
  - 搭配 NMI 3-tile/VBlank 原子上傳、`$83FD` MMC1 中斷即時補還原、`$812A` NMI 出口自動武裝與 `sl=127` 提前精準對齊，經 Mesen 2 連續 6,000 幀實戰與 2,000 幀戰前會議審計實測：**0 漏接分屏、0 延遲分屏、0 NMI 抑制、0 迴繞花字**。

完整底層架構與踩坑紀錄請參閱：
- [`docs/full_hk_architecture.md`](./docs/full_hk_architecture.md)
- [`docs/memory_map.md`](./docs/memory_map.md)
- [`current-progress.md`](./current-progress.md)

---

## 三、開發者指南（自行修改譯文與從源碼建置）

### 1. 環境需求與安裝
需要 **Python 3.11+**（建議使用虛擬環境）：

```bash
python -m venv build/.venv
# Windows PowerShell:
.\build\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source build/.venv/bin/activate

pip install -r requirements.txt
```

### 2. 準備開發用外部檔案（不隨本專案附帶）
1. 將自行備份的原版日文 ROM 放入專案根目錄，命名為：
   - `Captain Tsubasa (Japan).nes`
2. 從 [TakWolf/fusion-pixel-font Releases](https://github.com/TakWolf/fusion-pixel-font/releases) 下載以下三個開源 BDF 字型壓縮包（SIL OFL 1.1），直接放進 `build/` 目錄（毋須解壓）：
   - `build/fusion-pixel-font-12px-monospaced-bdf-v2026.11.10.zip`
   - `build/fusion-pixel-font-10px-monospaced-bdf-v2026.11.10.zip`
   - `build/fusion-pixel-font-8px-monospaced-bdf-v2026.11.10.zip`
   - *(可選後備字型：`build/unifont-17.0.03.hex.gz`，僅在新增超出 Fusion Pixel 字集的罕用字時需要)*

### 3. 修改譯文（CSV 一站式工作流）
所有 1,115 條遊戲文字皆可透過單一 UTF-8 CSV 批次編輯（詳細規範與控制碼說明見 [`text/AI_TRANSLATION_GUIDE.md`](./text/AI_TRANSLATION_GUIDE.md)）：

```bash
# 匯出目前全部譯文為 CSV
python scripts/translation_csv.py export text/my_edit.csv

# （使用 Excel / LibreOffice / 文字編輯器修改 zh_hk 或 zh_tw 欄位，請勿刪改 [CTRL:...] 控制碼）

# 驗證控制碼並匯入回 text/zh_hk* 與 text/zh_tw* JSON 檔
python scripts/translation_csv.py import text/my_edit.csv --lang both
```

### 4. 一鍵建置 ROM 與 `.bps` 補丁
```bash
# 同時建置香港版與台灣版（輸出於 build/）
python scripts/build_full_hk.py --lang both

# 或只建置單一版本：
python scripts/build_full_hk.py --lang zh_hk
python scripts/build_full_hk.py --lang zh_tw
```
建置腳本會自動完成：生成壓縮 12×12 字庫 → 組譯 6502 引擎 → 壓縮 32 頁原圖與預渲染記分牌／標題標記 → 寫入全遊戲譯文與全部 verified hooks → 產出 `.nes` 與 `.bps` 並進行逐 byte BPS roundtrip 及原版 ROM 未修改驗證。

### 5. 自動化測試與品質檢查
```bash
# 執行全部 24 項單元測試＋py65 6502 CPU 模擬回歸（約 18 秒）
python -m unittest tests/test_full_hk.py tests/test_localization_assets.py -v

# 檢查全遊戲譯文有無殘留假名、缺字與各 Bank 容量預算
python scripts/measure_full_budget.py
```
如需在 **Mesen 2** 進行自動化畫面不變量審計（檢查上下半格錯配、覆寫、記分牌對齊），可參考 [`scripts/audit_mesen.lua`](./scripts/audit_mesen.lua) 與 [`scripts/run_mesen.ps1`](./scripts/run_mesen.ps1)。

---

## 四、專案目錄結構（保留完整開發資源）

```text
tsubasa-localization/
├── README.md                         # 本說明文件
├── LICENSE                           # MIT 授權與第三方字型／版權聲明
├── .gitignore                        # 排除 ROM、build 暫存與本機工具
├── requirements.txt                  # Python 依賴（Pillow, py65）
├── ct1_fc_glossary_hk.csv            # 香港角色／球隊／必殺技譯名對照表
├── current-progress.md               # 開發進度、驗收紀錄與校驗碼總覽
├── fc_ghc_autopilot.md               # 專案工作規範與品質門檻
├── screenshots/                      # README 遊戲畫面截圖
│   ├── title.jpg                     #   標題畫面
│   ├── screenplay.JPG                #   劇情畫面
│   ├── kickoff.JPG                   #   開球畫面
│   ├── tsubasa.JPG                   #   大空翼畫面
│   └── warroom.JPG                   #   戰前會議畫面
├── patches/                          # 對外發布之合法差分補丁（無 ROM）
│   ├── captain_tsubasat1_hk_v1.0.bps               #   香港廣東話版補丁（de9港式漢化2026）
│   ├── captain_tsubasat1_tw_v1.0.bps               #   台灣繁體中文版補丁（de9繁中漢化2026）
│   └── SHA256SUMS.txt                #   補丁與 ROM 校驗碼清單
├── asm/                              # 6502 組合語言引擎源碼
│   ├── full_hk_engine.asm            #   統一 12×12 動態字庫與防閃動核心引擎
│   ├── full_hk_boot.asm              #   開機 LZSS 32 頁 CHR 解壓與 WRAM 載入器
│   └── ...                           #   早期原型與研究用組語檔案
├── scripts/                          # 建置、字庫、組譯、文本與驗證工具鏈
│   ├── build_full_hk.py              #   雙版本主建置腳本（--lang both）
│   ├── full_hk_font.py               #   12px/10px BDF 字庫打包與記分牌預渲染
│   ├── title_text.py                 #   標題畫面 8px 版本標記封包產生器
│   ├── intro_text.py / roster_font.py#   開機字幕與正選陣容標籤產生器
│   ├── asm6502.py / bps.py           #   輕量 6502 組譯器與 BPS 編解碼器
│   ├── translation_csv.py            #   全文本 CSV 匯出／校驗／匯入工具
│   ├── measure_full_budget.py        #   文本潔淨度與各 Bank 容量統計工具
│   ├── audit_mesen.lua / run_mesen.ps1 # Mesen 2 自動化畫面審計與追蹤腳本
│   └── ...                           #   提取、驗證與逆向研究腳本
├── text/                             # 完整日文原檔、港台譯文與翻譯指引
│   ├── raw/                          #   由原版 ROM 提取之全遊戲日文原文 JSON
│   ├── zh_hk/ & zh_hk_full/          #   香港版繁中譯文 JSON
│   ├── zh_tw/ & zh_tw_full/          #   台灣版繁中譯文 JSON
│   ├── 2revised_ct1_all_translations_hk_tw.csv # 最新版雙語合併 CSV
│   ├── AI_TRANSLATION_GUIDE.md       #   翻譯規範與控制碼操作手冊
│   └── ...                           #   歷次校對 CSV 備份
├── tests/                            # py65 6502 CPU 模擬與資產單元測試套件
│   ├── test_full_hk.py               #   全遊戲引擎與雙版本回歸測試（19 項）
│   ├── test_localization_assets.py   #   字庫與詞彙表回歸測試（5 項）
│   └── ...                           #   圖形壓縮、標題、劇情等基礎測試
└── docs/                             # 完整技術文件與逆向記憶體地圖
    ├── full_hk_architecture.md       #   動態字庫架構、記憶體配置與除錯心得
    ├── memory_map.md                 #   原版 ROM Bank／指標／控制碼逆向筆記
    └── ...                           #   早期里程碑說明文件
```

---

## 五、授權與致謝

- 本專案之 6502 程式碼、Python/Lua 工具鏈與漢化譯文採用 **MIT License** 開源（詳見 [`LICENSE`](./LICENSE)）。
- 像素字型感謝 [TakWolf/fusion-pixel-font](https://github.com/TakWolf/fusion-pixel-font)（**SIL OFL 1.1**）提供極高品質的香港與台灣標準點陣字形。
- 原作《キャプテン翼》（Captain Tsubasa, 1988）版權歸高橋陽一／集英社／TV Tokyo／土田製作／Tecmo 所有，請支持正版作品。
