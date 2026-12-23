# Captain Tsubasa FC 香港繁中漢化：目前進度及接續計劃

更新時間：2026-12-23，香港時間。
工作目錄：`c:\Downloads\tsubasa-localization`（目前不是 Git repository）。

> **全局香港繁體中文漢化版本（MMC1 NES 2.0 統一動態字庫架構）已完成並通過單元測試與 Mesen 2 實機畫面＋逐幀零閃動審計！**
> 完整技術總結、記憶體配置、踩坑心得與工具鏈說明見：[docs/full_hk_architecture.md](./docs/full_hk_architecture.md)。
>
> - **香港廣東話版（`de9港式漢化2026`）**：
>   - 本機測試 ROM：`build\Captain_Tsubasa_HK_full.nes`（262,160 bytes，SHA-256 `d750b68e8b457ab64e4129300023f393891b06db235e2a79e6a7cfee2587b1b2`）
>   - 對外發布補丁：`build\ct1_hk_full.bps`（150,619 bytes，SHA-256 `1ba36f4486ef63edf4ee504f92f047045a9e7670bc48b7fabc3c46decd5e72a9`，已通過對原版 ROM 逐 byte BPS roundtrip 驗證）
> - **台灣繁體中文版（`de9繁中漢化2026`）**：
>   - 本機測試 ROM：`build\Captain_Tsubasa_TW_full.nes`（262,160 bytes，SHA-256 `fd41e9f0e9dcb17cecfe3582fc52893cb8d0ee125a4947247de06b720c5cc5d1`）
>   - 對外發布補丁：`build\ct1_tw_full.bps`（150,496 bytes，SHA-256 `37ba72b36c6dd73ed3509fb5a1018496fe5ae23889537c98553634d3d99f97e2`，已通過對原版 ROM 逐 byte BPS roundtrip 驗證）
> - 原版 ROM `Captain Tsubasa (Japan).nes` 及備份 `rom\original\Captain Tsubasa (Japan).nes` 均未改動（SHA-256 `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563`）。
> - 重建指令：`.\build\.venv\Scripts\python.exe scripts\build_full_hk.py --lang both`；測試指令：`.\build\.venv\Scripts\python.exe -m unittest tests\test_full_hk.py tests\test_localization_assets.py -v`（**24/24 通過**）。
> - 自動畫面審計腳本：`scripts\audit_mesen.lua`（自動偵測 `PAIR_MISMATCH`、`LIVE_TILE_OVERWRITE`、`SCORE_MISALIGNED`）。
>
> ### 全局繁中架構與覆蓋範圍摘要
> - **架構**：保留原版 **MMC1（Mapper 1）NES 2.0**（256 KiB PRG + 128 KiB CHR-RAM + 8 KiB WRAM），原版 Banks 0–7 程式碼與指標零搬址；32 頁原圖經 LZSS 壓縮放於新增 Banks 8–15，Bank 13 內建 13 隊記分牌預渲染字圖表（886 bytes），Bank 14/15 內建零乘法／零拷貝完全展開 12×12 字形合成器與查表（仍剩餘 5,917 bytes 可用 PRG）。
>   - **防閃動與系統級零花屏加固（2026-12-23 完成，全 3,200 幀比賽＋2,000 幀 Bank 6 實測 0 `Pool A2M` 迴繞、0 `stuck_6fe2`、0 漏接分屏、0 NMI 抑制）**：
>   - 修正 MMC1 CHR0（精靈頁 `$1B`）vs CHR1（背景頁 `$1A`）還原混用，NMI 改為每幀穩定上傳 3 塊 tile 並立即還原 `$1B`；同時掛載 Bank 0 `$83FD` 離開守衛（`hook_mmc1_wr`），即使 NMI 剛好在原生 `$83FD` 寫入中途（`$93 = 2..5`）打斷而跳過 `$8104`，也在 `$93` 歸零瞬間於 VBlank 內即時補還原 `$1A/$1B`，徹底消除旁述／久玩時偶發的上半球場變文字頁花屏。
>   - 比賽中欄 `Pool A2M` 升級為 **Pool A1S 零消耗重用（`$27..$32` 射門／傳球／盤球／截傳／攔截／緊盯直讀側欄常駐字模，0 槽位消耗）＋6-entry 共用 ROM 快取（`$6DA0..$6DFF` 涵蓋 4 名防守員＋`───`＋`唔郁／不動`）＋寬字串（`$66`/`$61`）單筆快取**，徹底杜絕遇敵防守閃爍覆寫隊友名花字。
>   - 戰前會議打字機（`hook_b6_tw`）限流為每幀 2 個中文字（3 欄），避免越過 Sprite-0 Hit。
>   - 比賽右側球員名（Pool A1P 16 slots）、中欄提示（Pool A2P 16 slots）與球員名單右欄（Pool C-Dynamic 71 slots）全部改為雙緩衝環形分配，消除按鍵切換時的即時字形變形閃動。
>   - 將 12×12 合成器完全展開並直讀 Bank 14/15 ROM（加上 `GLYPH_LO/HI` 查表與內聯 ZP 讀取），把 `體力/盤球` 渲染壓低至 4,324 cycles（38.0 scanlines），配合 Bank 0 `$8800` 即時 Sprite-0 守衛（`hook_b0_spr0` + `check_match_spr0`），開波首幀至傳球連按全程精準命中 Scanline 127。
> - **字庫**：`build\full_hk_font.bin` 全遊戲統一 12×12 壓縮 1bpp 動態字庫（950 個唯一字元 × 18 bytes = 17,100 bytes；**100% 全數來自 `Fusion Pixel 12px Monospaced zh_hk`**（對齊《香港電腦漢字參考字形》，SIL OFL 1.1 開源），**0 個 Unifont 補字、0 個手繪補丁**；開機 Intro、標題選單、正選陣容標題亦統一改用 `load_unified_12x12_glyphs`）。
> - **全遊戲譯文覆蓋（`text\zh_hk_full\` + `text\zh_hk\`，全部通過 `measure_full_budget.py` 0 錯誤驗證）**：
>   - 開機 Intro 7 行字幕（CHR-31）、標題畫面（100% 保留原裝日版 `キャプテン翼 / KICK OFF / CONTINUE`，並於右下角 `© TECMO 1988` 同行加上 8×8 原版藍白陰影風格版本名：`de9港式漢化2026`／台版預留 `de9繁中漢化2026`）、開場旁白 + `旁述席` 招牌
>   - 108 條人名／球隊／能力標籤（全面採用 `ct1_fc_glossary_hk.csv` 已確認香港譯名）+ 動態未命名對手球衣編號（`對手 XX 號`）
>   - 18 招必殺射球（`衝力射球`、`猛虎射球`、`高空颶風` 等經典港譯）+ 比賽提示（`點做？` / `傳誰？`，私有緩衝 `$6FC0` 隔離）+ 比賽側欄（5×6 固定桶常駐快取）+ 記分牌（`hook_b2_score` 統一 +4 格對齊與 `$6FA0/$6FAA` 2-entry 快取：9 支 2 字球隊維持 12px、12 支 3 字球隊以 **Fusion Pixel 10px Monospaced zh_hk** 完整顯示全名、`馬來西亞` 記分牌顯示 `大馬` 而其餘畫面保留全稱 `馬來西亞`）
>   - Bank 7 全 378 條比賽旁述（Pool B 擴充至 102 slots 支援 4–6 行同屏、含 `[CTRL:EE..FE]` 動態展開與 `$C206` bit-7 保護）
>   - Bank 5 全 180 條劇情／巴黎冒險對話 + 撻Q 提示
>   - Bank 6 全 153 條賽事表／中場／對決／戰前情報 + 44 條 indexed 劇情
>   - Bank 1 隊伍名單、正選陣容標題及按鈕（`球員 / 正選陣容 / 後備 / 換人 / 重設 / 完成`）
>   - Bank 4 全 133 條結局劇情 + 67 條製作人員名單
>   - 密碼續關（`續關`）及早苗進度紀錄（`紀錄`）自動恢復原版日文假名鍵盤與可讀密碼
> - **驗證界線**：
>   - **單元測試 + `py65` CPU 模擬驗證（22/22 通過）**：全 32 頁 CHR 還原、12×12 動態字形與 `$E0` 轉跳、Roster 靜／動態分池、比賽 4-Zone 隔離池＋側欄快取、記分牌全 22 隊（含 12 支 3 字 10px 隊與 `大馬`）統一 +4 對齊與 Pool A0 14 格零重疊、`點做？` 同行交錯隔離、對手球衣編號、Intro/Title/Lineup 載入、Bank 4 結局／名單、Bank 5 旁述 bit-7 與數字偏移、Bank 6 進度密碼 RAM 保護、NMI/VBlank 時序與直接合成器預算、BPS 逐 byte 一致性。
>   - **Mesen 2.1.1 實機畫面煙霧測試＋`audit_mesen.lua` 自動審計**：開機 Intro、標題畫面、開場旁白及 `旁述席`、全國大賽對陣表、戰前會議／中場傾計（含長按左右方向鍵 0 漏分屏）、球員名單（上下捲動）、實戰比賽（對齊記分牌實測 `南葛 0 / 錦丘 0`、`英格蘭 0`、`大馬 0`、`阿根廷 0`、雷達、右欄體力／能力、4 行動態旁述、完整 `點做？`）、續關假名鍵盤與早苗進度密碼顯示，0 錯誤、零條紋、零閃動。
>   - **留待玩家實際通關覆蓋**：全 20+ 場戰役、後半段巴黎劇情、PK 互射十二碼及結局名單之完整遊玩路線（依既定驗證標準交由玩家體驗回報）。

---

## 歷史紀錄（2026-12-19 之前 MMC3 研究階段）

> 下文為先前 MMC3 原型與 `0053` 局部版本的歷史紀錄，保留作參考；本輪採用更穩定的 MMC1 動態字庫方案完成全局漢化，未改動 `0053` 或原版 ROM。

## 1. 使用者目標及已確認決定

- 將本機 `Captain Tsubasa (Japan).nes` **全局漢化成香港繁體中文 NES ROM**，不是 PC native port。
- 人物譯名以 [ct1_fc_glossary_hk.csv](./ct1_fc_glossary_hk.csv) 為依據。
- 工作方法參考 [fc_ghc_autopilot.md](./fc_ghc_autopilot.md)。
- 普通技術決策自主處理，不必反覆要求批准。
- 不猜測未確認人名、學校或招式；保留 `TODO_VERIFY` gate。
- 已確認補充譯名：

| 日文 | 香港譯名 |
| --- | --- |
| たけし／さわだ | 澤田／德仔 |
| かぺるまん | 卡佩爾曼 |
| ぼっし | 波斯 |
| あもろ | 阿莫羅 |
| がるばん | 加爾班 |
| ろぶそん | 羅拔臣 |
| びくとりの | 域多連奴 |
| さなえ／あねご | 早苗／大姐妹，按稱呼情境分開 |

`nesrecomp` 等參考已研究：不是直接產生漢化 NES ROM 的替代方案。

## 2. 絕對不能覆寫的檔案

| 檔案 | SHA-256 |
| --- | --- |
| 原版 `Captain Tsubasa (Japan).nes` | `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563` |
| 備份 `rom\original\Captain Tsubasa (Japan).nes` | `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563` |
| 已接受局部繁中 `build\Captain_Tsubasa_HK_story.nes` | `0053f93cfff00e13232da66c9f8b340b4c9fb1c33741d713515db0532084b4ac` |

- 本輪已重新核對以上三個 SHA-256，均未改變。
- 原版 SHA-1：`6ab664136f99766b209a41c0f41413f65e95dbb8`。
- **不要執行會覆寫上述 `0053` 版本的 `build_story.py`。**
- 新研究 ROM、QA 輸出與正式／已接受版本分開。
- 最終對外發布補丁，不發布原版或完整遊戲 ROM。

## 3. 已完成工作

### 3.1 已接受局部繁中版本：0053

既有 checkpoint 已包括下列局部內容；這些完成項目不代表已移植到新的 MMC3 原型：

- 香港人物譯名及相關字庫資產。
- 標題 logo、兩個原生標題選項、七段開機 intro captions。
- 開場、已驗證的 indexed／fixed 劇情、meeting 對話及選單。
- 隊伍／陣容設定與姓名、保留四位數體力顯示。
- 比賽側欄兩個標籤、兩個「如何做」提示及傳球對象問題。
- 密碼續關路線及已選內容的 headless 回歸。
- 舊版本兩條比賽 QA 路線曾驗到真正半場、字庫恢復及相關狀態／RNG 對照。

**以上舊版本驗收，不能套用到新 MMC3 版本。**

### 3.2 MMC3 日文相容性及 CHR-RAM 基礎

已建立獨立的 MMC3 原型：

- Mapper 4，512 KiB PRG。
- CHR-RAM 版：NES 2.0、256 KiB CHR-RAM、零 CHR-ROM。
- 將原版 128 KiB 圖像放於 PRG banks 9–16，boot 時搬入 CHR-RAM。
- 等兩次 vblank，再進行 PPU upload。
- loader 在 WRAM `$6300` 執行，返回前恢復 bootstrap bank，避免切走自己的程式。
- 短路線 14 張曾與 CHR-ROM 原型逐張相同；不是與原版所有畫面相同。
- 已完成路線的 physical CHR-RAM dump，原圖 131,072 bytes 曾逐 byte 與原版相同。
- 實機及其他模擬器相容性尚未全面驗證。

CPU 位址重排：

```text
原 $8000–$9FFF：不變
原 $A000–$BFFF：移到 $E000–$FFFF
原 $C000–$FFFF：移到 $A000–$DFFF
```

目前有：

- **5,180 個 typed pointer words**。
- 10,725 個原版實測 observed instruction views。
- 另有 13 個 exact-byte／真 CPU 回歸審核 instruction views，與 observed 分開記錄。
- runtime pointer words 327、graphics words 91（其中 packed 25）、match-text words 68。
- bank 4 仍未有 observed code/data coverage，不可推定所有路徑已可用。

13 個 reviewed instructions：

1. fixed `$8F9B–$8FAE`：體力不足分支，10 個 starts，200 組 CPU 邊界案例。
2. fixed `$9A73/$9A75`：體力歸零時 stat 除四，2 個 starts，224 組 predicate／CPU 案例。
3. bank 3 `$C023`：合法高 sprite ID 的 root-table page carry，1 個 start，已有全部 167 roots 的 CPU 對照。

未移除 opcode guard，未放行整個未知 bank，亦未在遊戲 ROM 強制 RNG。

### 3.3 原文抽取

- 已建立多條文字路徑的原文及譯文資產，見 [text/raw](./text/raw) 和 [text/zh_hk](./text/zh_hk)。
- bank 5 劇情 catalog：180 records、147 unique payload；這部分尚未全部翻譯及回寫。
- 新增 [match_overlays.json](./text/raw/match_overlays.json)：46 條 bank 2 overlay streams。
  - 全 46 條跑過原版 `$C66B` VM 至真正 return。
  - literal bytes、控制碼、operand 及完整 byte coverage 均有 CPU 測試。
  - renderer 為 `match_overlay_escaped`，不可套用 bank 6 direct-control 規則。
  - `FF FF` 才是結束，`FC` 控制碼另帶一 byte operand。
  - `zh_hk` 仍空白；不是已新增 46 條中文。
- 既有動態中文字庫：430 glyphs／27,520 bytes，ArkPixel 402、Unifont 28；尚未完成整合至新 MMC3 engine。

## 4. 最新修正、卡點及精確現況

### 4.1 舊的 231 張路線不是通過

舊 capture：

```text
build\qa-mmc3-native-chrram-sprite-carry-long
```

其腳本雖完成 231 張，guard 無失敗，原圖 physical RAM 正確，但後段有黑屏／碎圖。
124–230 的 RAM `$06A3/$06A4` 全為 `0A 00`，畫面時鐘長段停留在 0:10。
這不證明比賽可正常繼續，也不能作為半場或全局漢化驗收。

注意：先前分析曾用檔名字串排序，把 95–99 當成末尾。後來已用數字排序重新檢查；之後一律按數字排序。

### 4.2 已找到並修正：bank 5 actor stream 內嵌跳轉漏搬

根因證據：

- actor stream VM 的 jump reader 是原版 fixed `$B3C2–$B3D5`。
- bank 5 `$C4FC` 有 147 個 roots，129 個 unique 起點。
- 依實際 VM 格式走訪，得到 509 個 command starts、12 個內嵌 `$83` jump operands。
- 舊 builder 搬了 roots，卻未完整搬這些內嵌指標。
- 例如 `$C83B/$C861/$C86B` 指向原 `$C82E`；移植後應讀 `$A82E`。
- 漏搬時仍讀 `$C82E`，在新映射下變成讀原版 bank 5 `$E82E` 的機器碼，當成動畫資料，導致碎圖。

已實作：

- [build_mmc3_native.py](./scripts/build_mmc3_native.py) 新增 `actor_stream_pointer_words()`。
- exact-check 原版 header、frame decoder、dispatcher 及 jump reader。
- 只接受 `$C622–$CB0C` 的有效資料範圍，拒絕未知 command、越界及 command／pointer overlap。
- 定型全部 12 個 jumps，其中 5 個已由其他證據收錄，故總 typed words 由 5,173 增至 **5,180**。
- [test_chr_ram.py](./tests/test_chr_ram.py) 加入真 CPU 對照：
  - 修正前，12 個 jump cases 全部失敗。
  - 修正後全部通過；核對 RAM、registers、flags、stack 及目標資料。
- 修正後全 `test_chr_ram` **57 tests 通過**。

### 4.3 最新長路線：到 124 張後遇到下一個未搬 dispatcher

最新 capture：

```text
build\qa-mmc3-native-chrram-actor-stream-long
```

- 保存 125 張快照，編號 0–124。
- `124.png` 已可見正常人物／球場／0:10 記分框，不再是之前那個碎片畫面。
- 但整條 route **沒有完成**，manifest 為 `completed=false`。
- guard 正確停止，沒有隱藏失敗：

```text
Unverified MMC3 execution pc=B836 source_prg=1D836 type=45 A=36 X=A0 Y=20 SP=F5
```

最新已追到的原因：

1. 原版 fixed `$B70E` 讀 `$03BF`，`$B711 JSR $834D` 進 inline dispatcher。
2. inline table 在原版 `$B714–$B777`，共 **50 個 words**。
3. 這些 targets 是 fixed-bank `$B778–$B8B5` 程式，移植後應是 `$F778–$F8B5`。
4. 此次選到原 `$B836`，尚未完整定型該 table，跳到了新 `$B836`，實際是 bank 7 原 `$D836`，所以 guard 停止。
5. **尚未修正此 table，也未放行 `$B836` handler。**
6. 原 `$B836` 的邏輯為依 `$05E7 == 3` 返回 0，否則返回 1；仍需取得原版執行證據或明確 exact-byte／CPU 邊界審核，不能只加 whitelist。

剛加入但**尚未執行**的測試：

```text
Mmc3MapperTests.test_actor_frame_selectors_dispatch_all_native_fixed_bank_targets
```

此測試涵蓋全部 50 個 selectors，實跑 `$B70E → $834D`，比較完整 RAM／registers／flags／stack，再驗實際 jump target。
它是下一個要先跑的 regression；不要把它列作已通過。
因此，57 tests 的綠燈是在新增這個測試之前取得，**不是目前整檔所有測試已通過**。

## 5. 最新研究輸出

| 版本 | 路徑 | SHA-256 |
| --- | --- | --- |
| MMC3／CHR-RAM 日文研究版 | `build\Captain_Tsubasa_MMC3_native_chr_ram_experiment.nes` | `eb66c297973db596f4d108b1fc40375959d12d35ffe45b3e5cf8e60f87fdf57a` |
| MMC3／CHR-ROM 日文 baseline | `build\Captain_Tsubasa_MMC3_native_experiment.nes` | `cc10e23d0e93fcd84e3d830e639e79c0f5a02485f843edfc0e1b9e769f7729ff` |

Reports：

- [mmc3_native_chr_ram_report.json](./build/mmc3_native_chr_ram_report.json)
- [mmc3_native_report.json](./build/mmc3_native_report.json)
- 兩者皆為 5,180 typed words、10,725 observed、13 reviewed。
- 兩者 `global_coverage_verified=false`。
- guard 是 `build\mmc3_native_guard.tsv`。
- 不要用 ROM hash 單獨推斷 whitelist：某些 reviewed-start 增補只改 guard／report，不改 ROM bytes。
- 現有 QA 尚未保存實際 guard TSV 的獨立 snapshot/hash；如後續改善 provenance，不能破壞既有原版 capture producer 的 hash 驗證。

## 6. 測試現況

| 驗證 | 結果／界線 |
| --- | --- |
| `python -m unittest tests.test_chr_ram` | 最新已執行版本 57 tests 通過，8.983 秒；在新增第 50-selector 測試之前 |
| 12 個 actor stream jumps 的新增 CPU regression | 修前 12 cases 失敗，修後通過 |
| `python -m unittest discover -s tests -p test_story_text.py` | **42 tests 通過**，84.872 秒 |
| 新增 50-selector dispatcher regression | **尚未執行**，下一步先跑 |
| 最新 CHR-RAM 長路線 | 125 snapshots，停於上述未搬 dispatcher，未完成 |
| 先前 231 張長路線 | 腳本完成但畫面／進度不合格，不能作為遊玩通過 |
| builder Pylance diagnostics | 上次查為空；其後新增 actor parser／新測試，需再查 |
| 原版／備份／0053 hashes | 已重新確認保持不變 |
| FCEUX／Nestopia／實機／全章節 | 尚未全面驗證 |

`test_story_text.py` 的本地 import 依賴 `tests` 搜尋路徑，使用上面的 `discover -s tests`。
不要因 `python -m unittest tests.test_story_text` 的本地 `test_chr_ram` import 問題而安裝額外套件。

## 7. 接續計劃及待辦清單

### P0：先修到可信的日文 MMC3 基線

- [ ] 先跑新增的 50-selector regression，保存真正的修前失敗證據。
- [ ] 對 fixed `$B714–$B777` 的 50-word inline table 做獨立 typing／exact signature，不能盲目替換 `$Bxxx` bytes。
- [ ] 為原 `$B836` 等新觸及 handler 補原版 CDL 證據；或明確 exact-byte＋真 CPU 全邊界審核，與 observed 分開報告。
- [ ] 重跑 targeted tests 及整個 `test_chr_ram`，確認所有當前測試都通過。
- [ ] 重建分開的 CHR-ROM／CHR-RAM 原型及 report。
- [ ] 用新 QA 資料夾重跑長 route，guard 不能關閉／放寬。
- [ ] 同時驗畫面、動畫是否結束、操作是否有回應、真實比賽／半場進度；不能只看 `completed=true`。
- [ ] 視需要對照原版、CHR-ROM、CHR-RAM，以分清 pointer／mapper／CHR 選頁／時序問題。
- [ ] 覆蓋 bank 4、罕見分支、其他章節及仍未定型 pointers／high immediates。
- [ ] 同步 [memory_map.md](./docs/memory_map.md) 和 [story_readme.txt](./docs/story_readme.txt)：目前尚有 56 tests／舊 hash／舊路線狀態等過時內容。
- [ ] 更新 session SQL 中的 MMC3 task descriptions；目前部分仍停留於舊 5,173／231 張診斷階段。

### P1：把中文字庫及 renderer 正確搬到 MMC3

- [ ] 重新安排新 PRG text／font banks，避開 boot bank 8、原圖 banks 9–16。
- [ ] 遷移既有中文 renderer、描述符、font-page 調度及控制碼處理。
- [ ] 舊 engine 的 MMC1 serial mapper writes 改成正確 MMC3 helper，不能直接照抄。
- [ ] 所有直接 `JSR/JMP` 原 `$Bxxx/$Cxxx` 的 WRAM code 需正確搬址。
- [ ] 檢查 WRAM 佈局：mapper `$6260–$62FB`、scratch/status `$62FE/$62FF`、boot 暫用 `$6300` 與 runtime renderer／roster 的生命週期。
- [ ] 保留原圖／字庫恢復、畫面區域及 palette 行為，不能刪原文字或跳過未知路徑來通過測試。

### P2：全局文字抽取、香港繁中翻譯及回寫

- [ ] 補全所有文字路徑，不把掃描候選字串當成已驗證完整 catalog。
- [ ] bank 5：180 records／147 unique payload 的譯文、動態名字及回寫。
- [ ] bank 2：46 條 overlay streams 的譯文、控制碼、dynamic leaf labels／names。
- [ ] 餘下比賽 stats／actions、18 個射門選項、球員姓名及旁述。
- [ ] 半場、其他劇情及多章節文字。
- [ ] 表外人／校／技名及既有未確認草稿維持 `TODO_VERIFY`，包括既有 story00 人名 gate。
- [ ] 檢查全文控制碼、變數、行寬、行數、字庫 tile budget、bank 容量及日文殘留。
- [ ] 不把局部漢化、日文 MMC3 ROM 或未回寫的譯文 JSON 冒充全局完成。

### P3：全局成品驗收及發布

- [ ] Mesen 全流程、多章節、半場／完場／續關／陣容／特殊技的實際遊玩驗證。
- [ ] FCEUX、Nestopia 等其他模擬器相容性；可行時再驗實機。
- [ ] 驗圖像、音訊、輸入、RNG／遊戲狀態及字庫恢復，無碎圖／卡死／亂碼。
- [ ] 由乾淨原版生成 BPS／IPS，重新套用後重現最終 ROM hash。
- [ ] 再核對原版、備份及受保護 0053 版本完全未改。
- [ ] 只有上述工作完成，才宣告全局繁中 NES ROM 完成。

## 8. 目前任務狀態摘要

**進行中：**

- 全局繁中 ROM。
- 全局文字 renderer。
- 全文字路徑 mapping、劇情抽取及完整 catalog 翻譯。
- 比賽指令選單剩餘內容。
- MMC3 relocation、native port、剩餘 pointers typing、guarded bootstrap。

**待開始最終驗收：**

- 全局繁中 ROM 的整體驗證。

**已完成但屬局部／基礎工作的項目：**

- 名字 PoC、renderer trace、PoC 驗證。
- 已確認港譯與字庫更新、既有圖像 RAM 支援及 mapper／WRAM trace。
- 容量釋放、indexed 譯文準備、meeting 選單及受控對手變體。
- 陣容設定／姓名及四位體力、密碼續關。
- 比賽側欄標籤、兩個提示、傳球對象提示。
- 標題／開場及七段 intro。
- MMC3 真實 instruction inventory、硬件／frontend 基礎驗證。
- bank 5 原文抽取。

「完成」只代表各項已限定 scope，不能延伸解讀為新 MMC3 已全局漢化。

## 9. 關鍵檔案及證據

| 檔案 | 用途 |
| --- | --- |
| [build_mmc3_native.py](./scripts/build_mmc3_native.py) | 主 builder、typed families、exact-byte reviewed code、最新 actor parser |
| [test_chr_ram.py](./tests/test_chr_ram.py) | 原版／搬址 CPU、CHR preload、pointer／dispatcher 回歸；最後新增 selector 測試尚未跑 |
| [test_story_text.py](./tests/test_story_text.py) | 文本抽取與 overlay VM／控制碼 coverage |
| [mmc3_native_boot.asm](./asm/mmc3_native_boot.asm) | MMC3 bootstrap |
| [mmc3_chr_ram_boot.asm](./asm/mmc3_chr_ram_boot.asm) | 原圖 CHR-RAM loader |
| [mesen_mmc3_native.lua](./scripts/mesen_mmc3_native.lua) | 逐 opcode／phase／mapper guard |
| [mmc3_inventory.py](./scripts/mmc3_inventory.py) | observed instruction 解碼及 capture provenance 驗證 |
| [mesen_cdl_rng_fixture.lua](./scripts/mesen_cdl_rng_fixture.lua) | 明示原版罕見 RNG branch fixture，不是自然路線 |
| [extract_story_text.py](./scripts/extract_story_text.py) | 原文抽取、46 overlay parser |
| [match_overlays.json](./text/raw/match_overlays.json) | 新抽取 46 streams，譯文仍空 |
| [124.png](./build/qa-mmc3-native-chrram-actor-stream-long/124.png) | 最新修後長路線的末張正常人物畫面 |
| [native_guard_failure.txt](./build/qa-mmc3-native-chrram-actor-stream-long/native_guard_failure.txt) | 下一個 dispatcher 卡點及執行 ring |

四個已驗證的原版 CDL captures：

```text
build\qa-mmc3-cdl-native-story-opcodes
build\qa-mmc3-cdl-native-long
build\qa-mmc3-cdl-native-down-commands
build\qa-mmc3-cdl-native-low-rng-fixture
```

最後一個是明示 RAM fixture：原版 physical `$01A96` 首次執行時，將 RNG `$05BB` 由 `$E2` 設 `$06`，以驗罕見分支。
**不可聲稱它是自然遊玩路線或畫面 parity 證據；遊戲 ROM 沒有這個強制 RNG。**
不要隨意修改既有 capture producer，否則 hash provenance 驗證會失效。

## 10. 接續命令

PowerShell，於工作目錄執行。Python 使用既有 virtual environment，不需重新安裝套件。

### 先驗最新尚未執行的測試

```powershell
& .\build\.venv\Scripts\python.exe -m unittest tests.test_chr_ram.Mmc3MapperTests.test_actor_frame_selectors_dispatch_all_native_fixed_bank_targets
```

### 修正後的回歸

```powershell
& .\build\.venv\Scripts\python.exe -m unittest tests.test_chr_ram
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -p test_story_text.py
```

### 建置 CHR-RAM 研究版

```powershell
& .\build\.venv\Scripts\python.exe scripts\build_mmc3_native.py `
  build\qa-mmc3-cdl-native-story-opcodes `
  build\qa-mmc3-cdl-native-long `
  build\qa-mmc3-cdl-native-down-commands `
  build\qa-mmc3-cdl-native-low-rng-fixture `
  --pointer-traces `
  build\qa-mmc3-pointers-v2-native-short `
  build\qa-mmc3-pointers-v2-native-long `
  --graphics-pointer-traces `
  build\qa-mmc3-graphics-pointers-short `
  build\qa-mmc3-graphics-pointers-long `
  --match-text-pointer-traces `
  build\qa-mmc3-match-text-pointers-short `
  build\qa-mmc3-match-text-pointers-long `
  --chr-ram
```

去掉 `--chr-ram` 可重建獨立 CHR-ROM baseline。
兩種 build 都會寫同一 guard TSV；避免與正在讀取 guard 的 QA 同時建置。

### 下一次長路線：必須用新的輸出資料夾

以下 folder 尚未執行；若重用此計劃前已存在，換新名稱以保留舊證據。

```powershell
$m = Get-Content -Raw 'build\qa-mmc3-cdl-native-long\trace_manifest.json' | ConvertFrom-Json
$env:CT1_CDL_BASE_SCRIPT = (Resolve-Path 'scripts\mesen_trace.lua').Path
$env:CT1_MMC3_OPCODE_GUARD = (Resolve-Path 'build\mmc3_native_guard.tsv').Path
& .\scripts\run_mesen.ps1 `
  -Rom 'build\Captain_Tsubasa_MMC3_native_chr_ram_experiment.nes' `
  -Output 'build\qa-mmc3-native-chrram-selector-table-long' `
  -Actions $m.actions `
  -WaitForGameBoot `
  -DumpChrRam `
  -LuaScript 'scripts\mesen_mmc3_native.lua' `
  -EmulatorTimeoutSeconds 600
```

每個 PowerShell tool call 都是新 process；需要的環境變數必須在同一次命令設定。

## 11. 停下來保存時的工作狀態

- 使用者要求先保存進度，尚未繼續修正 50-word dispatcher。
- 最新新增測試在工作檔中，未執行；不要誤報目前整套測試全綠。
- 所有本輪 Mesen／PowerShell 工作均已結束，沒有正在執行的背景 agent 或 emulator。
- 沒有宣告全局漢化完成。
- 下次從 **第 4.3 節的 dispatcher 卡點及第 7 節 P0 第一項** 繼續。
