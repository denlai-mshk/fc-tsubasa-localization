# Project Brief: FC《足球小將》(Captain Tsubasa, Japan) 港版繁體中文漢化

> **用途說明**：本文件專為 **GitHub Copilot Agent / Autopilot 模式** 編寫。請 Agent 在執行任何分析、寫腳本、改碼表或打包補丁前，嚴格遵守本文件的硬件假設、安全紅線、港版譯名規範與分階段驗收標準（Verification）。

---

## 1. 專案目標與硬件基準

* **目標遊戲**：`Captain Tsubasa (Japan).nes`（FC / NES 一代《足球小將／天使之翼》日版）
* **目標語言**：**繁體中文（香港版 / `zh-HK`）**，採用香港經典《足球小將》譯名。
* **字庫策略（重要）**：
  * **禁止**直接照搬或逆向 FC 2 代《Captain Tsubasa Vol. II (CN).nes》（外星科技 FS303 / Mapper 195）之殘缺字庫。
  * 採用 **動態字表（Dynamic Font Subsetting）**：由 Python 腳本自動掃描 `text/zh_hk/` 與 UI 字串，僅抽出實際出現過的唯一中文字，配合開源點陣字型轉成 FC 2bpp 格式。
  * **推薦點陣字型**：
    * **首選（簡易實作）**：`GNU Unifont`（16×16，每字固定佔 4 個 8×8 tile，免處理跨 tile bit-shift）。
    * **次選（高排版密度）**：`Ark Pixel Font 12px (zh-HK)`（方舟像素字體，原生支援港繁字形，需配合 6502 位元位移拼字）。
* **Mapper 策略**：
  * 階段一先以原版 ROM Header 體檢結果為準（若做輕量選單 PoC 可先不轉 Mapper）。
  * 全文本漢化階段統一擴容並遷移至標準 **MMC3（Mapper 4）+ CHR RAM**，避免使用盜版卡專用之冷門 Mapper（如 Mapper 195），確保主流模擬器（Mesen / FCEUX / Nestopia）兼容性。

---

## 2. 安全紅線（Hard Rules for Autopilot）

1. **原版 ROM 唯讀保護**：**絕對禁止**修改、覆蓋或刪除 `rom/original/Captain Tsubasa (Japan).nes`。所有輸出檔案必須寫入 `build/` 目錄。
2. **版權與 Git 衛生**：必須將 `rom/` 與 `build/*.nes` 加入 `.gitignore`。最終對外發布產物僅限 **`.ips` 或 `.bps` 補丁檔**（使用 Flips 或 Python 補丁腳本生成）。
3. **禁止幻覺地址**：凡涉及 PRG Bank 編號、Pointer Table 地址、VRAM 寫入中斷點、字典壓縮演算法等，**必須**由真實 ROM bytes、CDL 日誌或 Mesen Trace Log 驗證後，方可寫入 `docs/memory_map.md` 與回寫腳本。
4. **控制碼完整性**：翻譯與回寫時必須 100% 保留原文所有控制碼（如 `[END]`、`[LINE]`、`[WAIT]`、`{NAME}`、顏色／速度碼），數量與位置不得錯亂。
5. **步步驗收（Checkpoint）**：每完成一個 Phase 的腳本後，必須執行驗證並輸出報告，不得跳過測試直接批量覆蓋文本。

---

## 3. 建議專案目錄結構

```text
ct1-fc-zh-hk/
├── .github/
│   └── copilot-instructions.md   # 可直接複製本文件第 2、4、5 節內容
├── rom/
│   ├── original/                 # 唯讀備份（.gitignore）
│   │   └── Captain Tsubasa (Japan).nes
│   └── ref/                      # 可選參考（如 2 代漢化版，僅作排版參考，.gitignore）
├── build/                        # 輸出測試 ROM、CHR dump PNG、.ips/.bps 補丁
├── docs/
│   ├── memory_map.md             # 記錄已驗證的 Mapper、Bank、讀字副程式與指針表
│   └── glossary_hk.csv           # 港版《足球小將》鎖死術語表
├── text/
│   ├── raw/                      # 抽出之日文原文 (JSON / CSV)
│   └── zh_hk/                    # 翻譯後之港版繁體中文文本
├── fonts/                        # 開源點陣字型檔 (.bdf / .ttf / .otf) 與動態字表
├── asm/                          # 6502 繪字／換 Bank patch (ca65 / asm6)
└── scripts/
    ├── 01_inspect_nes.py         # Header 體檢、雜湊計算、PRG 空餘空間統計
    ├── 02_extract_text.py        # 按 TBL 與 Pointer Table 抽取日文文本
    ├── 03_build_font.py          # 掃描譯文生成唯一字表與 FC 2bpp 字模
    ├── 04_validate_text.py       # 檢查控制碼、行寬、行數、假名殘留與 Bank 容量
    └── 05_insert_and_patch.py    # 回寫文本／字模／指針表並輸出測試 ROM 與 .bps/.ips
```

---

## 4. 港版《足球小將》基礎術語鎖死表（Starter Glossary）

翻譯階段必須以 `docs/glossary_hk.csv` 為最高準則，**嚴禁混用內地或台灣譯名**。若遇到未收錄的球員、學校或必殺技名稱，請 Agent 先標記為 `TODO_VERIFY`，等待人類確認後再批量翻譯。

| 日文原名 | 香港版譯名（鎖死） | 類別 | 備註 |
| :--- | :--- | :--- | :--- |
| 大空翼 | 戴志偉 | 球員 | 主角 |
| 岬太郎 | 泰來 | 球員 | 黃金拍檔 |
| 日向小次郎 | 小志強 | 球員 | 東邦／明和王牌 |
| 若林源三 | 林源三 | 球員 | 守門員 |
| パス | 傳球 | 指令 | 比賽選單 |
| ドリブル | 盤球 | 指令 | 比賽選單 |
| シュート | 射門 | 指令 | 比賽選單 |
| タックル | 攔截 | 指令 | 比賽選單 |

---

## 5. Autopilot 分階段執行任務清單（Execution Plan）

請 Copilot Agent 按以下順序逐階段推進，每階段完成後回報狀態與驗證結果：

### Phase 1：環境初始化與 ROM 體檢
- [ ] 建立上述目錄結構與 `.gitignore`（排除 `rom/`、`build/*.nes`、`__pycache__/`）。
- [ ] 編寫並執行 `scripts/01_inspect_nes.py`，讀取 `rom/original/Captain Tsubasa (Japan).nes`：
  - 輸出 iNES Header（Hex）、Mapper 編號、Mirroring、Battery、PRG/CHR 大小與 SHA-1/MD5。
  - 掃描各 PRG Bank 尾段連續 `0xFF` / `0x00` 可用空間。
- [ ] 將實測結果寫入 `docs/memory_map.md` 的「Hardware Overview」章節。
- **Verification**：原版 ROM 雜湊值已記錄且檔案未被修改；清楚確認該 ROM 是 CHR ROM 還是 CHR RAM。

### Phase 2：逆向偵察與碼表（TBL）建立（人機協作）
- [ ] 準備 `docs/memory_map.md` 記錄模板，等待或配合 Mesen / FCEUX CDL 偵察結果填入：
  - 讀字副程式地址（PPU `$2007` 或 RAM 文字緩衝區寫入點）。
  - 對話框字元編碼規則（是否含字典壓縮／雙位元組控制碼）。
  - 比賽選單、球員名、劇情對白各自的 Pointer Table 起始與結束偏移量。
- [ ] 建立對應的 `docs/ct1_jp.tbl` 日文碼表。
- **Verification**：手動修改測試複本中的單一 byte 後，在 Mesen 內可見對應單字改變且不當機。

### Phase 3：文本抽取與術語表擴充
- [ ] 根據已驗證的 Pointer Table 與 TBL，編寫 `scripts/02_extract_text.py` 將原文抽取至 `text/raw/`（JSON 格式，包含 `id`、`bank`、`offset`、`max_bytes`、`max_lines`、`raw_jp`、`zh_hk` 欄位）。
- [ ] 從抽出文本中自動歸納高頻專有名詞（球員名、隊名、招式名），輸出候選清單至 `docs/glossary_hk.csv` 供人類確認港版譯名。
- **Verification**：JSON 可無損讀回，控制碼與換行符完整保留，無截斷或解碼報錯。

### Phase 4：動態中文字庫與 2bpp 轉換器
- [ ] 編寫 `scripts/03_build_font.py`（依賴 `Pillow`）：
  - 讀取 `text/zh_hk/` 中所有譯文與 UI 字串，抽出所有唯一中文字、標點、英數。
  - 載入 `fonts/` 內之開源點陣字型（16×16 Unifont 或 12×12 Ark Pixel `zh-HK`），渲染並轉為標準 NES **2bpp Tile** 二進位資料。
  - 同步生成中文回寫用碼表 `build/zh_hk.tbl` 與字數統計報告。
- **Verification**：同步輸出 `build/font_preview.png` 供肉眼檢查字形清晰度與有否缺字（豆腐塊）。

### Phase 5：翻譯驗長與 QA 自動化
- [ ] 編寫 `scripts/04_validate_text.py`，每次翻譯更新後執行並檢查：
  - 控制碼數量與種類是否與 `raw_jp` 完全一致。
  - 每行字數是否超過對話框寬度上限（例：16×16 每字佔 2 個 8px 格，須重算最大每行字數）。
  - 總位元組長度是否超出目標 Bank 預算。
  - 是否殘留未翻譯的平假名／片假名。
- **Verification**：驗證腳本回傳 `0 error` 才可進入回寫階段。

### Phase 6：回寫、6502 Patch 與打包補丁
- [ ] 編寫 `asm/` 相關 6502 副程式（動態寫入字模至 CHR RAM／切換 PRG Bank），並以 `ca65` 或 `asm6` 組譯。
- [ ] 編寫 `scripts/05_insert_and_patch.py`，寫入新文本、重算指針表、寫入字庫與 6502 patch，輸出 `build/Captain_Tsubasa_HK_test.nes`（同步更新 iNES Header，如 Mapper/PRG 頁數）。
- [ ] 生成最終分發用 `.bps` 或 `.ips` 補丁檔至 `build/ct1_zh_hk.bps`。
- **Verification**：在 Mesen 中完成開機、標題畫面、比賽指令選單、射門動畫切換、劇情對話換頁之回歸測試，確認無花屏、亂碼與卡死；將補丁套用至乾淨日版 ROM 可完整重現結果。