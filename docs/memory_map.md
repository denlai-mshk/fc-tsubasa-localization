# FC《足球小將》港化：實測記錄

## Hardware Overview

本機日版一代檔案共 **262,160 bytes**，header 為 `4E 45 53 1A 08 10 10 00 00 00 00 00 00 00 00 00`。

| 項目 | 實測 |
|---|---|
| 格式／Mapper | iNES 1.0／Mapper 1（MMC1） |
| PRG ROM | 128 KiB；8 個 16 KiB bank，起點由檔案偏移 `0x10` 開始 |
| CHR ROM | 128 KiB；檔案偏移 `0x20010` 至 `0x4000F`，並非 CHR RAM |
| Mirroring／Battery／Trainer | Header 標記 horizontal，MMC1 運行時由暫存器控制；無 battery、無 trainer |
| SHA-1（連 header） | `6ab664136f99766b209a41c0f41413f65e95dbb8` |
| MD5（連 header） | `30ea0fe1e723ea34c93b0e201da377b8` |

8 個 PRG bank 末尾均無連續 `00`／`FF` padding 候選。呢個檢查唔代表 bank 內部無空位；就算見到 padding，亦要用交叉引用同執行記錄確認先可以重用。[NESdev iNES](https://www.nesdev.org/wiki/INES) 說明 header 同 Mapper mirroring；同一個 SHA-1 亦見於 [Captain Tsubasa - PLUS](https://romhackplaza.org/index.php/romhacks/captain-tsubasa-plus-nintendo-entertainment-system-romhack) 嘅原版相容性資料。PLUS 只用作研究參考，未用作港化底版。

原 ROM 仍然保留喺原位，另外已建立 SHA-1 相同、唯讀嘅 `rom\original` 備份。最初嘅 JSNES 3.1.0 測試只係原版 smoke test；以下姓名測試改用官方 Mesen 2.1.1，原版／測試版行相同按鍵同幀數。

## 離線文字盤點

以原版 MMC1 ROM 重新執行既有抽取器（只在記憶體中讀取），逐筆對照 `text/raw` 內現有目錄。以下各目錄均與重新抽取結果一致。地址是原版地址；範圍是各記錄起點的最小／最大值，**不是可連續覆寫區間**。

| 路徑 | PRG bank | 文字 CPU 起點 | ROM 檔案偏移 | 記錄 | 有港譯記錄 |
| --- | ---: | --- | --- | ---: | ---: |
| [開機字幕](../text/raw/intro_captions.json) | 1 | `$D06B–$D0E3` | `0x507B–0x50F3` | 7 | 7 |
| [Bank 5 劇情](../text/raw/bank5_dialogue.json) | 5 | `$F34E–$FE5C` | `0x1735E–0x17E6C` | 180 | 未有整組 ID 對照 |
| [開場對話](../text/raw/opening_dialogue.json) | 5 | `$FD32–$FD96` | `0x17D42–0x17DA6` | 5 | 5 |
| [Indexed 劇情](../text/raw/indexed_messages.json) | 6 | `$E7AE–$EDDE` | `0x1A7BE–0x1ADEE` | 44 | 44，其中 1 筆有術語審核項 |
| [會議對白](../text/raw/meeting_dialogue.json)／[選單](../text/raw/meeting_menu.json) | 6 | `$EF08`／`$EEEE–$EF11` | `0x1AF18`／`0x1AEFE–0x1AF21` | 1／4 | 1／4 |
| [比賽 overlay](../text/raw/match_overlays.json) | 2 | `$F905–$FA32` | `0xB915–0xBA42` | 46 | 未有整組 ID 對照 |
| [比賽提示](../text/raw/match_prompts.json) | 2 | `$F914–$F97A` | `0xB924–0xB98A` | 3 | 3 個 descriptor，共 2 條譯文 |
| [射門選項](../text/raw/match_shots.json) | 2 | `$F406–$F4A2` | `0xB416–0xB4B2` | 18 | 0 |
| [姓名／UI 字串](../text/raw/name_catalog.json) | 0 | 見下文指標表 | `0x3D75–0x3FBC` | 108 | 36 |

- 目錄不可直接加總當成獨立字串數。比賽提示是 overlay 的子集；開場亦使用 bank 5 的文字區。譯文存在不等於已審核或已回寫。`reference_candidates.json` 的候選不計入已定位的畫面。
- Bank 5 仍有 3 筆未完全解碼：`dialogue_0D_00`、`dialogue_3E_01` 見 `$7F`；`dialogue_3C_02` 見 `$4B`。先驗原版 reader／字模語義，唔當作普通字或者靜默刪除。Bank 2 的 `FF FF` 終結及 `FC` operand 另按 overlay 格式處理。
- 待補齊：其餘比賽指令／數值標籤／動態名字／旁述、半場及其他章節場景、圖像內文字、結局／製作名單。未定位與已定位待翻譯要分開記錄；標題主畫面是唯一豁免，開機字幕不是。
- 用現有字庫工具的 `glyph_set` 重算：現有港譯及已確認術語要求 **430 個不同字形**（其中 417 個 CJK 統一表意文字），按目前 16×16 格式為 **1,720 tiles／27,520 bytes**。此為全域儲存量，不是任何一幕同時顯示的 tile 需求，也不是全遊戲字庫預算。待離線譯文補齊，再按 renderer／畫面估算峰值。

## 球員名與字庫

- 直接讀取 [原港譯表](../ct1_fc_glossary_hk.csv)，保留全名、短名、假名別寫同核對備註。用戶於 2026-12-18 確認餘下候選譯名後，50 條稱呼記錄全部為 `confirmed`：43 條球員稱呼（42 位球員）及 7 條職員／配角稱呼。呢個狀態代表譯名確認，唔代表已確認該球員喺 ROM 出場。`たちばな` 同時指向兩位球員，唔可以按別寫自動改名。
- `さわだ→澤田`（正式稱呼）、`たけし→德仔`（暱稱）分開匹配；`さなえ→早苗`、`あねご→大姐妹` 亦分成獨立記錄，唔將兩種情境當成同一譯名。其他已定案包括羅拔臣、域多連奴、卡佩爾曼、波斯、阿莫羅及加爾班。
- 字庫收錄已確認球員及職員稱呼、[四個比賽 UI 詞](../text/zh_hk/match_menu.txt)、JSON 內的 `zh_hk` 譯文、[旁述席標示](../text/zh_hk/opening_caption.txt)及[東邦隊稱呼](../text/zh_hk/story_team.txt)。目前包括 44 條賽前草稿、固定會議對白、四個賽前選項、六個正選標題／操作選項及東一／比良戶／富良野／英格蘭隊名，共 430 字、27,520 bytes。JSON 的 ID、日文原文、審核備註及已驗證控制 token 都不會當作字形；缺少 `zh_hk` 字串或使用未驗證／殘缺控制 token 會明確報錯。`player_names.json` 仍只輸出球員稱呼。優先用 Ark Pixel 香港版，缺字使用 GNU Unifont，目前 28 個後備字形未有香港字形保證。**入字庫不等於已寫入遊戲**，草稿的表外人名仍受審核閘限制。無讀取二代 ROM 或字庫。
- [字庫清單](../build/font_manifest.json) 嘅 `byte_offset` 係字庫內部偏移，唔係 ROM 偏移或遊戲碼表。每字係 16×16、64 bytes，四個 NES 2bpp tile 依序為左上、右上、左下、右下。1,720 個 tile 共 27,520 bytes，超過單一 4 KiB PPU pattern table，不能當成一組單位元組 tile ID 直接回寫。參考 [NESdev PPU pattern tables](https://www.nesdev.org/wiki/PPU_pattern_tables)。

## 重建

Windows PowerShell，在專案根目錄執行。保留原 ROM 喺現有位置，輸出只寫到 `build`。

```powershell
py -3 scripts\01_inspect_nes.py 'Captain Tsubasa (Japan).nes'
New-Item -ItemType Directory -Force build
py -3 -m venv build\.venv
& .\build\.venv\Scripts\python.exe -m pip install -r requirements.txt
curl.exe -fL 'https://github.com/TakWolf/ark-pixel-font/releases/download/2026.11.10/ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip' -o build\ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip
curl.exe -fL 'https://unifoundry.com/pub/unifont/unifont-17.0.03/font-builds/unifont-17.0.03.hex.gz' -o build\unifont-17.0.03.hex.gz
& .\build\.venv\Scripts\python.exe scripts\03_build_font.py build\ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip build\unifont-17.0.03.hex.gz
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests
```

輸出為 `player_names.json`、`zh_hk.chr`、`font_manifest.json` 同 `font_preview.png`。字形來源：[Ark Pixel 2026.11.10](https://github.com/TakWolf/ark-pixel-font/releases/tag/2026.11.10)，SIL OFL 1.1（ZIP 內 `OFL.txt`）；[GNU Unifont 17.0.03](https://unifoundry.com/pub/unifont/unifont-17.0.03/)，可按 [SIL OFL 1.1](https://unifoundry.com/OFL-1.1.txt) 使用。若分發衍生字庫，須附上原字型版權聲明同授權文字。

## 已追蹤嘅姓名資料與渲染

以下檔案偏移全部包含 16-byte iNES header。名單流程使用 MMC1 PRG mode 2：bank 0 固定喺 CPU `$8000–$BFFF`，bank 1 切換到 `$C000–$FFFF`。

| 用途 | CPU 位址 | 檔案偏移／說明 |
|---|---|---|
| 姓名指標表 | `$BC8B` | `0x3C9B`，109 個 little-endian 指標 |
| 首個 ROM 姓名，ID `01` | `$BD65` | `0x3D75`，`03 11 63 0A` = 長度 3、つばさ |
| 最後一個記錄，ID `6C` | `$BFAC` | `0x3FBC`，長度 4 |
| 選取姓名 | `$AD9A` | ID 入 `$69`；指標入 `$65/$66`；長度入 `$68`；索引 `$67=1` |
| 原版字形解碼 | `$ADB2–$ADEB` | 入口跳板 `$8029`；回傳 A=下行 tile、Y=上行濁音 tile |
| bank-1 名單渲染 | `$C9B9` | 下行 queue `$033D,X`、上行 queue `$0349,X`；之後 X++、索引++、長度-- |
| 測試 hook 呼叫 | `$C9C0` | `0x49D0`，`JSR $8029` 改為 `JSR $BFDA` |
| 固定 bank hook | `$BFDA` | `0x3FEA`，32 bytes reset-stub padding |
| bank-1 helper 與 tile 表 | `$FFDA` | `0x7FEA`，10-byte helper + 12-byte tile 表；interrupt vectors 不變 |

`$AD9A` 會先將 ID 乘二讀指標，再讀取長度；ID `00` 指向 RAM `$05F0`，唔當成 ROM 字串抽取。低位假名一般係編碼加 `$26`；bit 7 選片假名時再加 `$52`；濁音／半濁音、`4A/4B` 特例同高位符號要按原解碼器處理，唔可以全部當線性碼表。[解碼與抽取器](../scripts/ct1_names.py) 已用 py65 執行原版 `$ADB2`，逐個核對全部 256 個輸入嘅 A/Y。

[抽取命令](../scripts/02_extract_text.py) 只覆蓋呢個已驗證嘅姓名／隊名／UI 共用目錄，**唔係全劇情抽取**：

```powershell
& .\build\.venv\Scripts\python.exe scripts\02_extract_text.py 'Captain Tsubasa (Japan).nes'
```

輸出 [name_catalog.json](../text/raw/name_catalog.json) 有 108 條記錄：36 `confirmed`、72 `unmapped`，已匹配項目無待定譯名。呢個數量唔代表 108 位球員。每條保留原始 bytes、指標、原長度及譯名核對狀態；經原版字模核對後，`37` 已解為問號，108 條均無 `[BYTE:xx]`，但唔代表已完成翻譯。已確認短名例如 `みさき→泰來`，雙胞胎分開 `まさお→立花政`／`かずお→立花和`。譯名及字庫更新唔代表呢啲字已全部寫入遊戲；本節原始 PoC 仍只改戴志偉。

## 遊戲內「戴志偉」測試補丁

[組譯碼](../asm/name_poc.asm) 只喺 bank-1 名單渲染遇到 ID `01` 時，將三個原版字碼輸出成六個 tile 欄；其他 ID 仍跳回原版 `$ADB2`。原姓名資料無改，所以劇情及比賽中嘅「つばさ」仍然係日文。

三個 12px 香港字形橫向合成 36px，保留 48×16px queue 空間。遊戲兩個姓名 palette 都用 NES color **2**，所以實際 ROM 圖塊用低 bitplane=0、高 bitplane=字形；唔係直接套用字庫資產嘅 color 1。左右兩欄分別保持原版白色／金色。

測試版暫用 CHR bank 0 嘅 `0E/0F、71/72、74–77、D6/D7` 十個 tile。原版喺完整記錄流程中無讀過呢十塊，抽取目錄亦無引用。**仍未證明全遊戲都唔用**，唔應當成最終字庫配置。早期配置曾覆寫小地圖圖塊；回歸確實捉到第 13 張破圖，換位後先通過。依家嘅驗證器亦會拒絕原版流程讀過嘅字庫位置。

重建（先完成上述字庫步驟）：

```powershell
& .\build\.venv\Scripts\python.exe scripts\build_name_poc.py 'Captain Tsubasa (Japan).nes' --experimental
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

輸出本機測試 ROM、`ct1_name_poc.bps` 同 [建置報告](../build/name_poc_report.json)。目前 149 bytes 改動，BPS 為 342 bytes，mapper／ROM 大小／原版來源 hash 均不變。呢個係姓名渲染 PoC，**唔係已完成繁中 ROM**。

### 模擬器回歸

將 [官方 Mesen 2](https://github.com/SourMesen/Mesen2/releases) Windows x64 **2.1.1** 解壓到 `build\tools\mesen`。使用測試專用 portable 設定，該目錄嘅 `settings.json` 初始為 `{}`，避免首次啟動精靈；唔需要更改全域設定。[啟動器](../scripts/run_mesen.ps1) 有 120 秒上限，模擬器本身限時 90 秒，會明確設定 port 1 為 NES controller，因為修改後 ROM 唔再命中 Mesen 原版資料庫，自動控制器設定可能唔同。Lua I/O 權限只喺呢個本機 process 開啟，無開網絡權限。

```powershell
$actions = 'Start:180,Start:180,Start:300,Start:180,A:300,Start:180,Start:180,Down:20,Down:20,A:300,A:300,Wait:300,A:300,A:300,A:300,Wait:300,B:180,Up:20,Right:20,A:300,A:300,Wait:600,A:300,Wait:600,A:300,Wait:600'
.\scripts\run_mesen.ps1 -Output build\qa-original-font-probe -Actions $actions
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_name_poc.nes -Output build\qa-name-poc-v2 -Actions $actions
```

先 boot 250 幀，每次按住 8 幀，再放開等待指定幀數。`06.png` 係球員名單；`13.png` 已進比賽，之後有球場及指令畫面。輸出包含 PNG、RAM／PPU／CPU state、實體 CHR 讀取記錄，以及綁定 ROM／模擬器／Lua hash 嘅 `trace_manifest.json`。

獨立 BPS 核對使用 [Floating IPS v198](https://github.com/Sir-Walrus/Flips/releases/tag/v198)，唔只係同一份自寫 BPS 程式自測：

```powershell
& .\build\tools\flips\flips.exe --apply build\ct1_name_poc.bps 'Captain Tsubasa (Japan).nes' build\flips-verified-name-poc-v2.nes
& .\build\.venv\Scripts\python.exe scripts\verify_name_poc.py build\qa-original-font-probe build\qa-name-poc-v2 --independent-rom build\flips-verified-name-poc-v2.nes
```

[驗證報告](../build/qa-name-poc-v2/verification_report.json) 確認獨立套用輸出逐 byte 相同；27 張指定截圖中，只有 `06.png` 改變，差異範圍 `(8,51)–(235,64)`，全部位於兩個姓名框。**呢個係抽樣截圖比較，唔係逐幀或全遊戲安全證明**。12 個測試亦全部通過，覆蓋其他 107 個目錄 ID、X=0/3、姓名完整像素／顏色／queue 邊界、已確認稱呼嘅獨立匹配、待定名唔入字庫、錯誤 BPS／來源，以及驗證器拒絕小地圖撞位、額外畫面變動同錯 ROM 記錄。

## 用戶提供嘅重編譯工具參考

- [NESRecomp](https://github.com/mstan/nesrecomp) 嘅 [README](https://github.com/mstan/nesrecomp/blob/master/README.md) 同 [入門文件](https://github.com/mstan/nesrecomp/blob/master/docs/GETTING_STARTED.md) 說明輸出係 6502 轉 C 原始碼／原生程式所需 static library，唔係回寫 `.nes` 或製作 `.bps` 嘅工具。文件有 MMC1／MMC3 支援及遊戲專屬設定，但唔代表已支援本專案呢個一代日版或已完成 mapper 遷移。可作後續分析工具候選；本次無安裝、執行或納入其程式碼。
- 其 [LICENSE](https://github.com/mstan/nesrecomp/blob/master/LICENSE) 為 PolyForm Noncommercial 1.0.0，另有 [PERMISSIONS](https://github.com/mstan/nesrecomp/blob/master/PERMISSIONS.md) 容許符合條件嘅免費發布及自願捐款／廣告支持；唔係 MIT 授權，亦無授予原遊戲權利。日後如納入相關程式碼，須另核對適用授權及 notices。
- [fdsrecomp](https://github.com/mstan/fdsrecomp) 嘅文件定位係 FDS 磁碟影像／BIOS 轉原生程式，唔係本專案嘅 MMC1 卡帶轉換器。[SKyletoft/nes-emu](https://github.com/SKyletoft/nes-emu) README 則明確寫目前只支援 NROM，不能直接當作呢隻 MMC1 ROM 嘅實作。
- 維持原定目標：NES／FC 可用嘅繁中 ROM 及補丁，唔改成 PC／3DS 移植。其他平台嘅重編譯清單暫無引入本專案。

## 實驗球員名單港化（目前進度）

`build\Captain_Tsubasa_HK_roster.nes` 係球員名單實驗，唔係完整繁中 ROM。佢會將原版改成 256 KiB PRG、128 KiB CHR RAM：原始 32 個 CHR 頁由新增 PRG bank 內嘅 LZSS 資料在開機載入（早期版本使用 RLE）。載入後仍可由頁面專用解碼器還原所有原圖；球員名單只會喺名單畫面臨時覆寫字型頁，離開後重裝全部原始 CHR。

- 南葛名單已港化並核對南葛 8 個已確認短名：戴志偉、來生、瀧一、井澤、梁仔、高杉、森崎、小田。
- 全日本名單已港化並核對全部 21 個名單位：戴志偉、來生、瀧一、井澤、梁仔、高杉、森崎、早田、立花政、立花和、次藤、佐野、松山、小志強、澤田、健威、反町、泰來、三杉、林源三、新田。
- 名單游標改用右側／左側欄位 margin 的獨立標記，避免原版流動底線遮住完整高度中文字形。
- 實際名單姓名欄只可寫 **40px／五個 columns**；第六個 column 已係四位體力的首位。`make_profile` 以 40px 合成及驗長，`$6600` writer 只寫十個上下 tile，另保留既有 X 加六的回傳行為。早期 48px PoC helper `word_tiles` 保留原用途，唔當成名單的欄寬。
- 南葛及全日本兩套完整記錄已通過 Mesen `06.png` 起始名單及逐個選取點；全日本逐個快照已核對所有 21 個位置。
- 兩條最終記錄嘅 CHR RAM 輸出都逐 byte 等於原版 CHR ROM；原始 131,072 bytes 已全部還原。
- 原先目標 SHA-256 為 `8ec663230bd3897aa5cbe87aa46939bef71c6653627fc3efba614e4d1daaf817`；預留開場程式的 boot-copy 空間後，重新建置的名單實驗版為 `2a719824025c21f29c2790ed2d0eda5e3820585cf407fd3994cfa667d4c3db94`。兩者均唔係全局漢化版。
- 包裝仍需視為實驗性：無全劇情／選單翻譯、無比賽中 Unicode 字典、無全遊戲字庫調度、無 FDS/NESreal-cart／其他模擬器相容性證明。

## 已追蹤開場對白（部分）

Mesen 原版路線的 `02.png`（frame 626）係標題畫面；之後 frame 633–645 逐行繪出開場對白，`03.png`（frame 934）可見完整畫面。此路徑使用 PRG bank 5，並非通用 `$D699` 字串讀取器：

| 用途 | CPU 位址 | ROM 檔案偏移／實測 |
|---|---|---|
| 五行 PPU 位址／字串指標表 | `$FD1C` | `0x17D2C`；每項 4 bytes：little-endian PPU address，little-endian text pointer |
| 行 1–5 PPU 位址 | — | `$2222, $2263, $22A3, $22E3, $2323` |
| 行 1–5 長度前綴字串 | `$FD32, $FD4B, $FD65, $FD7D, $FD96` | `0x17D42, 0x17D5B, 0x17D75, 0x17D8D, 0x17DA6`；長度分別為 `24, 25, 23, 24, 7` bytes |
| 字形轉換及 PPU queue 建立 | `$E530–$E5A8` | 執行記錄顯示 caller `$D60C`；每個字元呼叫固定 bank 跳板 `$8029`，再寫入 `$033A` 起的 queue |
| 最終 PPU data writer | `$817A–$8184` | `$033A,Y` 寫入 `$2007`；實際畫面 tile 順序與上述五行逐項吻合 |

`scripts\extract_story_text.py` 及 `text\raw\opening_dialogue.json` 抽出這個已驗證畫面的五行，保留原始 bytes、bank、ROM offset、PPU 地址。經基礎字模核對，`B4` 已解為小字「ァ」，五行無未解碼碼位；仍唔係全遊戲所有局部字表的驗證。港譯存於 `text\zh_hk\opening_dialogue.json`；角色稱呼「おがいが」以羅馬字 `Ogaiga` 保留讀音，唔冒認為已確認港譯。執行方式：

```powershell
& .\build\.venv\Scripts\python.exe scripts\extract_story_text.py 'Captain Tsubasa (Japan).nes'
```

### Bank-6 indexed messages

同一抽取器另輸出 `text\raw\indexed_messages.json`。CPU `$E000–$E0AF`（檔案偏移 `0x1A010`）係 44 個 4-byte records：little-endian bank-6 text pointer 加兩個保留 metadata bytes；每個目標串以 `$FF` 結束。Mesen 路線在 bank 6、PC `$D6A6` 實際讀到 table index 0–2，並於 frame 1896 讀取 index 16（`$E040`→`$EB03`）；之後同一文字 reader 讀取 `$EB03` 的原始訊息，證實此表係執行中使用，而唔係只按可讀 bytes 猜測的候選區。

呢 44 條只係共用 indexed-message table，唔代表全遊戲文字已齊。擷取器保留控制碼及 operands；例如 `[CTRL:F9:3D]` 及 `[CTRL:FA:01]`，原始 bytes／終止碼亦保留。基礎字模補全後，44 條均無未識別字碼；繁中草稿另存 [indexed_messages.json](../text/zh_hk/indexed_messages.json)，其中 **42 條已回寫**：`01/04/05/26` 分別只接受東一／比良戶／富良野／英格蘭對手。其餘 2 條明確跳過：`00` 有兩個未確認人名，`03` 的學校港譯未確認，仍無可插入的動態對手名稱 `FB` 情境。控制碼的已驗證部分：

- `$F9` 的 handler `$D6A7` 呼叫 `$D699` 多讀一個 byte，再由 `$DB14` 將其加到文字 PPU cursor `$DE/$DF`。呢個 operand 唔係可見標點。
- `$FA` 的 handler `$D5C2` 多讀一個 name ID，經 `$D5CB/$D5DB` 及 `$8056` 把姓名複製到 `$06C8`；原文字串及讀取索引保存於 `$DB–$DD`。Operand 唔係日文字元。
- `$FB` handler `$D5B9` 用 `$06DC+$3A` 選姓名；`$FC` handler `$D603` 增加 `$069C`，`$FD` handler `$D609` 清零 `$069C`，兩者唔係換行。
- Python 測試實際執行原版 6502 handler，確認 `$F9` 的 cursor 位移及 `$FA:01` 的姓名展開。未驗證的 control opcode 會拒絕解碼，唔默認成無 operand。

開場以外的敘事、比賽旁白、所有選單和遊戲內名字仍需另按實際讀取路徑追蹤及驗收。

### 開場、賽前及名單合併實驗版

[建置器](../scripts/build_story.py) 輸出 `build\Captain_Tsubasa_HK_story.nes` 及 `build\ct1_hk_story.bps`；**覆蓋開場五行、旁述席標示、42 條 indexed 賽前對白（含四個限定隊伍情境）、固定會議對白、賽前四個選項、原有名單及正選設定姓名／六個文字欄位，唔係全局繁中版**。Mapper 仍是 MMC1 加 128 KiB CHR RAM，唔係最終 MMC3 遷移。

- Bank-5 `$D61F` 的原 `JSR $D6EE` 改經 WRAM `$6B00`：保留原初始化，再載入場景字表及字庫。離場 `$D6E5` 經 `$6B80` 清畫面並還原原始 CHR page 0。
- `$E579` 經 `$6BC0`，只有 `$A6/$A7=$FD1C` 才輸出中文字表的上下 tile；其他 bank-5 文本仍用原解碼器。
- 五行均配置 208px（26 tile columns），上下字表放 `$6800/$6900`，長度前綴資料放 `$6E00`。字形重排只改 172 個非插圖 tile，保留 booth、JBS 及 reporter 原圖。呢個安全集合只對已測開場有效。
- 原 booth caption 的 nametable 下行在 `$20CD`，ROM `0x16FB5` 有實際 tile 序列 `43 28 34 28 33 2C`。`$E5B2` 的 queue submission hook `$6D00` 只在開場第一行追加 `$20AD/$20CD` 兩個 6-column records，顯示「旁述席」，無覆寫原圖塊資料來源。
- Boot loader 複製 WRAM `$6B00–$6DFF` 及 `$7000–$75FF`；PRG bank 8 的 CHR 資料由 `$D200` 起配置。`$6106` 公開 stream uploader，現用 LZSS，仍以 `$00/$01` 為來源及 `$04` 為實體 CHR 頁。
- [驗證器](../scripts/verify_story.py) 逐像素核對六個開場欄位，保留插圖 tile，並只排除 reporter 眨眼相位造成的小區域差異。會議／賽前的已觀察畫面另有嚴格檢查，唔排除姓名標題、選單或人物區；中文欄位以外差異必須為 0。完整 131,072 bytes CHR 在離場後相等。其他抽樣畫面仍有動畫／比賽亂數相位及名單差異，報告明列，唔宣稱全遊戲畫面相等。
- 最新合併版 SHA-256：`e7861f362635dee50b9eb8514c056fb64d57990b788b8d74766718f7162cafc7`；BPS 為 134,315 bytes。Flips 獨立套用後逐 byte 相同。全日本 fixture 及正式密碼續關各核對 21 個選取位置的 462 個姓名欄位；後者另核對 441 個四位體力欄位。正選設定另驗八張畫面的 168 個姓名及 48 個標題／操作欄位。新比賽側欄另驗 186 張快照的 127 個中文欄位及 477 個原生數字 tiles。各自已聲明的文字／游標許可區以外像素變更為 0；比賽使用下文的 bitmap-only 顯示控制 ROM，唔宣稱與日版保持相同亂數路線。

```powershell
& .\build\.venv\Scripts\python.exe scripts\03_build_font.py build\ark-pixel-font-12px-monospaced-bdf-v2026.11.10.zip build\unifont-17.0.03.hex.gz
& .\build\.venv\Scripts\python.exe scripts\build_story.py 'Captain Tsubasa (Japan).nes'
$actions = 'Start:180,Start:180,Start:300,Start:180,A:300,Start:180,Start:180,Down:20,Down:20,A:300,A:300,Wait:300,A:300'
.\scripts\run_mesen.ps1 -Output build\qa-story-original -Actions $actions -WaitForGameBoot
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-story-caption -Actions $actions -DumpChrRam -WaitForGameBoot
& .\build\tools\flips\flips.exe --apply build\ct1_hk_story.bps 'Captain Tsubasa (Japan).nes' build\flips-verified-story.nes
& .\build\.venv\Scripts\python.exe scripts\verify_story.py build\qa-story-original build\qa-story-caption --independent-rom build\flips-verified-story.nes
```

### 已接入的兩條賽前文字渲染路徑

[編譯器](../scripts/indexed_story.py)及 [6502 helper](../asm/indexed_story.asm) 把 42 個 indexed IDs 合併成 40 個來源 profile，另有 1 個固定會議 profile。每行先按 112px 上限合成完整字形，再切出上下 tile 及 `FA/FB` 姓名子串；12px 字形跨 tile 的半格唔會額外補白。`F9` 的原 operand 仍在串內並被讀取，實際位移按 `64 - 本行已輸出欄數` 保持原版下一行起點；姓名子串先執行原版 `$D6AD/$D5DE`，保留主串、`$65–$69` 查表暫存值及 `$06C8` 日文姓名緩衝區，再替換顯示指標。測試曾證實漏掉 `$D5DE` 會令查表暫存值全為 0；現有 FA／FB 回歸直接與原版緩衝區及回傳暫存器比較。

| 已核對 hook | 原 bytes | 測試版 |
|---|---|---|
| 固定 bank `$8020` 清畫面 | `4C 8F 83` | `$7400` 清畫面後還原字庫 |
| 固定 bank `$83C9` PRG 專用 mapper 呼叫 | `20 FD 83` | `$7530` 在真正離場時還原字庫，保留 `$83C7` 入口及 CHR raster 時序 |
| Bank 6 `$D690` 字串初始化 | `A2 00 86 D5` | `$7000` 按原指標找 profile |
| `$D699` reader | `A4 D5 E6 D5` | `$73C0`，讀回原版串時先還原字庫 |
| `$D568` 逐字 writer 解碼 | `20 29 80` | `$7300` 上下中文字表 |
| `$D6A7`、`$D5DB` | `20 99 D6 4C 14 DB`、`20 AD D6` | `$7340` 行首對齊、`$7380` 姓名子串 |
| `$DA53` 即時 queue writer 解碼 | `20 29 80` | `$7300`；由原 writer 分兩次輸出上／下行 |

固定會議串原指標 `$EF08`，ROM 偏移 `0x1AF18`，bytes `25 0B 3A 1F 2D 14 06 08 FF`。原版 `$DA53` trace 及 nametable `$2084/$20A4` 均核對為「よし みんなきけ」；[譯文](../text/zh_hk/meeting_dialogue.json)為「好，大家聽住！」。呢條 queued 路徑唔會推進 `$DE/$DF`，同 `$D568` typewriter 不同，不能共用終端 cursor 推算式。

- 41 個 profiles 全部通過實際 6502 字形、動態姓名、行首、暫存器／ZP 及離場還原測試；固定會議另實際執行原版 `$DA0B` 兩次 queue pass，核對兩行完整字模。
- 自然 Mesen 路線逐像素驗證 `05/07/08/09` 的固定會議對白，及 `10` 的兩行 indexed 訊息；英格蘭 fixture 另驗 `26` 的三行，三個學校 fixture 各驗四行。中文欄位以外像素變更均為 **0**。其他 35 個 indexed profiles 尚無完整場景截圖認證，報告逐項列出，唔將 CPU 測試當成全場景驗收。
- 會議人物區有 raster CHR 切換，frame end 的 PPU pattern mapping 未必指向字庫頁；Lua 因此在 `-DumpChrRam` 時另存每張 `.font-chr` 實體 page-0 dump，配合真正 PNG 驗證。唔用錯誤的 frame-end mapping 放寬字模檢查。
- Indexed packet 仍保護 163 個原版 tile，包括原日文選單及 27 個日文球員姓名標題；姓名標題**尚未漢化**。只有獨立選單 context 啟用時，另容許其 26 個高位 tile，逐一核對實際中文字模及像素，唔將整個右上角略過。像素測試曾捉到誤覆寫標題及「ほ」的 97 個畫外差異；修正後降至 0，原有畫外破壞檢查仍保留。
- 共用 bitmap pool 為 1,387 個 8-byte 高 bitplane，合共 11,096 bytes；每個 indexed profile 最多使用 88 個字模 tile，獨立選單另用 26 個 tile。加入正選文字 overlay 後，現有 PRG 餘額 **5,698 bytes**，並非完整全遊戲文本的容量證明。

| WRAM | 實際用途 |
|---|---|
| `$6709–$67D7`、`$67F0–$67F2` | 41 個 5-byte descriptors 及 2-byte 終止碼，共用字模 pool bank／address；descriptor 配額上限仍為 `$E7` bytes |
| `$67F3–$67F5` | 共用選單字庫 references 的 bank／address |
| `$6800/$6900`、`$6A00`、`$6E00` | 上下 tile 表、姓名 descriptors、主串及姓名子串 |
| `$6F02/$6F03/$6F04` | active、本行已輸出欄數、姓名 descriptor offset |
| `$6F07/$6F0F` | 選單字庫 active、當前選單 codec（`0` 表示原／indexed reader） |
| `$6F0D/$6F0E`、`$6F30–$6F3A` | 原 source pointer、保存 `$00–$0A` |
| `$7000–$759F`、`$75A0–$75F3` | 常駐 helper、四條選單 stream／上下字表／原指標 |
| `$7600–$77FF` | 稀疏字模 upload references，載入後可覆用 |
| `$7800–$7FFF` | LZSS ring；唔可重用作常駐程式／文本 |

每個 5-byte descriptor 為 packed source word、packet bank、packet address lo/hi。Source word 低 11 bits 為 `原指標 - $E780`，高 5 bits 為 `name ID - $3A`（`31` 表示不限）；`0000` word 為終止碼。全部來源實測介乎 `$E7AE–$EF08`，所以**不能用 `$E800` 為 base**。Runtime 先以 `CLC/ADC #$80` 還原低 byte，保留 carry，對 masked 高 3 bits 執行 `ADC #$E7`，正確處理跨頁；隊伍 index 直接與 `$06DC` 比較。建置器拒絕超出 11-bit 範圍或與終止碼衝突的來源，保留 `$E7` bytes 容量閘，最多 45 個 profiles，目前 41 個共 207 bytes，無搬移共用 WRAM。

四個限定 profile 為 `01/$E86D/$3E→東一`、`04/$E8DA/$41→比良戶`、`05/$E90B/$42→富良野`、`26/$ECBC/$47→英格蘭`。三個學校沿用 [用戶 CSV](../ct1_fc_glossary_hk.csv) 的 `team_or_role`：早田的「東一」、次藤／佐野的「比良戶」、松山／小田的「富良野」，並逐項核對原 catalog 的日文。三段字模分別為 75／84／86 tiles（上限 93），最闊行分別 96／100／112px。`01` 的「後衛早田號稱／『王牌殺手』呀。」及 `05` 的「嘅控球能力最強呀。」重新措辭以符合實測行寬，全部控制碼及 operands 不變。CPU 回歸對每個限定 profile 都驗證正確隊伍／其他隊伍／再次正確隊伍切換，非對應隊伍還原日文字庫及原指標，唔會誤套隊名。

英格蘭 fixture 在原版及改版同樣把 `$EB03` 簡介換成 `$ECBC` 並暫設 `$06DC=$0D`。只在 `$83FD` 選擇與邏輯 bank `$1C` 一致的離場 PRG bank 時還原；暫時的音樂 bank 切換不能當離場。兩邊快照 `10` 都為對手 `$0D`／bank 6，`11` 都還原對手 `$02`／bank 7；verifier 同時核對 live opponent，會拒絕過早還原。重跑路線在上述自然路線兩個 Mesen 命令加 `-EnglandBriefing`，分別輸出 `build\qa-story-england-original`、`build\qa-story-england`，再以 `verify_story.py` 比較。

學校使用同一明確標記的 fixture 機制：`-BriefingMessage 1 -BriefingOpponentNameId 62` 為東一，`4/65` 為比良戶，`5/66` 為富良野。Pointer 從真實 `$E000` table 讀取；原版與改版的 manifest 必須同時包含相同 message／opponent，缺一參數或與 `-EnglandBriefing` 混用會報錯。呢啲係有注入的 renderer 回歸，唔冒稱自然打到相應章節。三組 folders 為 `qa-story-azumaichi`、`qa-story-hirado`、`qa-story-furano`，原版各加 `-original`；各自 `10` 都有四行完整中文，verifier 逐像素及實體字模核對，錯誤 live team 或 fixture metadata 會拒絕。

```powershell
.\scripts\run_mesen.ps1 -Output build\qa-story-azumaichi-original -Actions $actions -WaitForGameBoot -BriefingMessage 1 -BriefingOpponentNameId 62
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-story-azumaichi -Actions $actions -WaitForGameBoot -DumpChrRam -BriefingMessage 1 -BriefingOpponentNameId 62
& .\build\.venv\Scripts\python.exe scripts\verify_story.py build\qa-story-azumaichi-original build\qa-story-azumaichi --independent-rom build\flips-verified-story.nes
```

### 賽前選單：已驗證三項及四項佈局

[原文擷取](../text/raw/meeting_menu.json)保留四條原字串 bytes、bank-6 指標及實際 queue writer `$DA2C` 讀取路徑；[港譯](../text/zh_hk/meeting_menu.json)採用 48px 內的「情報／紀錄／正選／開賽」。佈局及操作仍由原遊戲決定，冇新增或刪除選項；「正選」之後的設定畫面未漢化。

| 原指標 | 原文 | 中文 | 文字上行 PPU |
|---|---|---|---|
| `$EEEE` | じょうほう | 情報 | `$2076` |
| `$EEF4` | スコアメモ | 紀錄 | `$20B6` |
| `$EF11` | スタメン | 正選 | 四項佈局 `$20F6` |
| `$EEFA` | しあいかいし | 開賽 | 三項 `$20F6`；四項 `$2136` |

上行／下行相距 `$20`；日文可見基線唔係上行原點。實際 nametable 測試曾捉到把基線誤當上行、整體差一個 tile row 的錯誤，現同時對原版三／四項截圖及真正 `$DA0B` queue records 驗證。

- 選單共用 26 個 tile，隔離在 `$D5–$EE`，唔佔用 indexed 的 93 個安全 slots。所有 `$F0` 以下原字碼解碼均不會返回呢個區域；但該區有原圖形，故只在選單 context 使用，離場必須還原，唔當成全遊戲空白區。
- `$7170` 選串、`$7270` 載入共用字庫，沿用 sparse-reference uploader；`$7300` 按當前 codec 選選單／indexed／原版字表。每個選項仍執行原版兩次 queue pass，欄寬固定六格，較短標籤補空白。
- 未漢化對白 fallback 會還原日文正文及姓名字模，但保留獨立中文選單；返回已漢化對白、再次選單及真正離場亦有 CPU 回歸。最終完整 131,072 bytes CHR 及各 context flags 均還原。
- 真正離場只掛 `$83C9` 的 PRG 專用呼叫：mapper 非 busy、寄存器組為 PRG、目標 bank 與 `$1C` 一致，且離開 bank 6 才還原。唔可改掛共用 `$83FD`：實際測試曾令第 128 行出現非文字差異。亦唔可用四 bytes 覆蓋 `$83C5`：原版在 ROM `0x00120/0x00128` 會呼叫 `$83C7`，破壞此入口會令遊戲流程失效。三個入口 `$83C5/$83C7/$83C9` 共 1,536 組參數／busy 測試與原版 A/X/Y/P/SP 及 mapper 結果相符。
- 自然 Mesen 路線核對 15 個選單欄位，全日本路線核對 23 個（含真正四項畫面），英格蘭路線亦通過。中文欄位以外的像素差異為 **0**，包括邊框、人物、日文姓名標題及 raster 分界，冇放寬驗收區域。

全日本只係名單 fixture，唔冒認完整國家隊賽程。離場時有四個選項，必須按三次 Down 選「しあいかいし」；按兩次會進「スタメン」，此 fixture 的原版畫面亦會出現破圖，唔可當成目標 ROM 回歸。可重跑路線：

```powershell
$actions = 'Start:180,Start:180,Start:300,Start:180,A:300,Start:180' + (',Down:20' * 20) + ',Start:180,Down:20,Down:20,Down:20,A:300,A:300'
.\scripts\run_mesen.ps1 -Output build\qa-story-all-japan-original -Actions $actions -AllJapanSquad -WaitForGameBoot
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-story-all-japan -Actions $actions -AllJapanSquad -DumpChrRam -WaitForGameBoot
& .\build\.venv\Scripts\python.exe scripts\verify_roster.py build\qa-story-all-japan-original build\qa-story-all-japan --baseline-rom 'Captain Tsubasa (Japan).nes' --profile 1 --story --independent-rom build\flips-verified-story.nes
```

### 全文本容量準備：圖形 LZSS

全 32 個原始 CHR 頁的壓縮大小由 RLE 的 **107,223 bytes** 減至 **89,865 bytes**，釋放 **17,358 bytes**。加入既有兩套名單及開場 packet 後，合併建置尚有 **30,111 bytes** PRG 尾段空間；其中 bank 15 有完整的 16,320-byte 可用段，其最後 64 bytes 仍保留原重置／向量區。每個 bank 實際餘額記在建置報告的 `prg_capacity`，並非承諾已足夠全局漢化。

- [壓縮器](../scripts/build_chr_ram.py) 每頁獨立：每個旗標 byte 的低至高 bit 控制最多 8 個 literal／reference；reference 為 11-bit 距離減一及 5-bit 長度減三，長度 34 起加一個延伸 byte，上限 255。距離最多 2,048 bytes，允許重疊複製。Python 解碼器會拒絕截斷、引用未輸出資料、超過 4 KiB 頁面或 6502 長度計數器的封包。
- [6502 loader](../asm/chr_ram_boot.asm) 入口 `$6100/$6103/$6106` 不變；解碼新增 `$6120` 段。`$7800–$7FFF` 固定保留為 2 KiB 環形歷史緩衝，**不可放日後常駐程式／文本**。原名單與開場呼叫端已一併保存／還原 `$00–$0A`，各使用 `$6F10–$6F1A` 及 `$6F20–$6F2A`。
- 真實 6502 測試核對開機全部 131,072 bytes CHR、距離 2,048 的 ring wrap、255-byte 長複製、距離 1 的重疊複製，亦重跑兩套名單、開場、獨立 BPS 及原版 hash。
- 開機較慢：實測 10,159,957 CPU cycles，Mesen 首次抵達原遊戲 `$809B` 為 frame 341，約 5.7 秒。唔將提早按 Start 被載入過程吞掉誤報為遊戲故障；亦唔以改過的按鍵路線掩蓋。
- 新增**可選** `-WaitForGameBoot`：原版與改版都監測同一實體 PRG offset `$009B`，首次進入後再等 250 frames 才開始相同按鍵路線；預設不變。原版觀測 frame 0／首次輸入 250，改版 341／591，各寫 `game-boot.txt`，manifest 及 verifier 會檢查此條件一致。開場驗證仍核對實際 PNG，唔只係記憶體或略過差異。

全日本同樣可重現，毋須另寫臨時驗證程式：

```powershell
$actions = 'Start:180,Start:180,Start:300,Start:180,A:300,Start:180' + (',Down:20' * 20) + ',Start:180,Down:20,Down:20,Down:20,A:300,A:300'
.\scripts\run_mesen.ps1 -Output build\qa-story-all-japan-original -Actions $actions -AllJapanSquad -WaitForGameBoot
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-story-all-japan -Actions $actions -AllJapanSquad -DumpChrRam -WaitForGameBoot
& .\build\.venv\Scripts\python.exe scripts\verify_roster.py build\qa-story-all-japan-original build\qa-story-all-japan --baseline-rom 'Captain Tsubasa (Japan).nes' --profile 1 --independent-rom build\flips-verified-story.nes --story
```

### 正式續關、四位體力及有效陣容設定基線

標題的方向鍵唔係選 CONTINUE 的方法。Bank 1 的 `$C213` 在 title state 7 用 Select 切換 `$7A`，Start 推進主狀態；`Start:180,Start:60,Select:30,Start:300` 先啟用選單，再揀 CONTINUE。原版及改版的空白密碼畫面已逐像素比較一致；曾從圖片顯示懷疑的缺格未能以新錄 PNG 重現，無為此改 ROM。

使用[公開攻略的西德最強紀錄](https://gcgx.games/captain-tsubasa/score_memo)，只取 32 字續關碼：

```text
ぬとろぞつ　うにふぱぎ　ぜたぶほつめ
らむてもさ　よけからぬ　きおくぼたた
```

原版實際 nametable 的鍵盤經字模反查確認為 13 columns、五行；全碼由 225 個正常手掣動作輸入，最後選 `E`，交由原遊戲解碼驗收，**無直接注入賽程 RAM**。通過後實測 `$064F=$0F`、`$0650=$07`、`$06DC=$15`、`$06DE=$02`。呢個係有效續關測試，唔冒稱由第一場自然通關。

- 正式 level-32 名單原版顯示體力 `1000`，揭發舊名單 hook 固定寫六格，把數字首位蓋成空白，變成 `000`。原版數字 formatter `$C9B1` 以 `digit+$64` 寫入 queue `$033D,X`；姓名首位在 X=0，第一個數字已在 `$0342`，另一行相應為 `$034E`。修改後只寫五格，完整保留四位數字，唔截短任何港譯名。
- 6502 回歸先對舊 ROM 重現上述失敗，再驗證 squad `$06DE=0/1/2` 的全部四個數字不變。字距測試另拒絕大於 40px 的姓名，唔靜默截字。
- `qa-roster-resumed-original`／`qa-roster-resumed` 用相同 259 個動作，核對 21 個選取位置、462 個姓名欄位及 **441 個四位體力欄位**。新 verifier 把姓名許可區收窄至 40px，並直接核對原版四個數字 tile；畫外像素變更為 0，131,072 bytes CHR 完整還原。Profile 由兩邊 live `$06DE` 核對，唔再錯把合法續關排除於「非 AllJapan fixture」。
- 插入前的有效陣容設定基線為 `qa-lineup-valid-original`／`qa-lineup-valid-current`，改版當時為 `0110…`：正常續關後 `A:300,A:300,Down:20,Down:20,A:300`，先完成賽前初次介紹再選正選。快照 `230` 的原版及改版 PNG 完全相同，bank 1、隊伍 `$15`、squad `$02`；完整 CHR 相同。呢組係插入前觀測，唔係最新中文設定畫面的驗收紀錄。
- 設定姓名實際經 bank-1 `$CD46→$CD99→$CE02/$CE06→$8029/$ADB2`，寫入 queue `$0340/$034B`，唔係名單預覽的 `$C9B9`。標題「プレイヤー／スターティングメンバー／ベンチ」另用原始預排 tile queue：trace 實際讀取 `$CFC6`／`$D024`（檔案 `0x4FD6`／`0x5034`）。後續必須分開處理兩條路徑，唔可因名單已中文而當成設定姓名亦已接入。

已有完整動作 manifest 可重跑高體力路線：

```powershell
$actions = (Get-Content -Raw build\qa-roster-resumed-original\trace_manifest.json | ConvertFrom-Json).actions
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-roster-resumed -Actions $actions -WaitForGameBoot -DumpChrRam
& .\build\.venv\Scripts\python.exe scripts\verify_roster.py build\qa-roster-resumed-original build\qa-roster-resumed --baseline-rom 'Captain Tsubasa (Japan).nes' --profile 1 --story --independent-rom build\flips-verified-story.nes
```

### 正選設定姓名接入

- Bank-1 `$CAD2` 仍呼叫原 `$CC94`；其 `$CCA0` 經 `$6410`，在原 `$CCC0` 排入靜態畫面之前以 `$6F00=2` 載入現有名單 profile 及文字 overlay。返回資料預覽後亦會重新執行。狀態名單仍用 `$6F00=1`，兩者唔共用 queue writer。
- `$CE02` 經 `$6680`，沿用原 `$8056` 的 name-ID／lookup 副作用，以五格上下 tile 寫入 `$0340/$034B`。角色前綴、後備標記及原 queue metadata 保留；未有譯名的 ID 仍走原 `$CE06` 解碼器。退出 `$CC51` 復用 `$6310` 的原 stack-unwind 及全字庫還原。
- 基礎名單字庫額外保護 12 個原生 tile：`01 2A 31 49 4D 61 79 8A 99 9B AA AB`。兩種名單與正選共用 136 個安全字型 slots，全日本用 133 個；**無另複製整份 font packet**。正選專用 overlay 另利用已取代日文標題及當場不顯示的統計字模位置，唔與已佔用姓名、原生游標、球場／角色高位 tile 或未譯姓名相撞。
- `qa-lineup-flow-original`／`qa-lineup-flow` 使用正常續關及 243 個手掣動作，八張正選快照 `230/233–239` 共驗 **168 個姓名欄位**。真正測到資料預覽開啟／返回、換人、第二操作項重設正選、退出設定；兩邊 `$0600–$0615` 的選取／換人狀態相同。第二操作項實際呼叫 `$806E→$8592` 重設球員及後備資料，唔係假定有另一個陣式視窗。
- 六個文字欄位由 [lineup_labels.json](../text/zh_hk/lineup_labels.json) 編譯為「球員／正選陣容／後備／換人／重設／完成」，以 16px 高字形置中於原下行及上一行；原生 `FW/MF/DF/GK` 位置縮寫保留。使用 46／47 個安全 overlay slots，資料只有 927 bytes，唔複製主字庫。混用 12px／16px advance 時使用 1px 空白 spacer 精確置中。
- Overlay descriptor 放 `$75F4–$75F6`（PRG-8 `$D1F4`）；`$6440` 共用上傳器及 `$6480` overlay loader 沿用原暫存器／ZP 保存。原 `$CFC6` 的 94-byte prefab 改為 143-byte 合併 queue，放 `$6F40–$6FCE`，少於已確認的 192-byte 預留區；`$CCC6` 指向新 queue。原 `$D024` 另有 `$2091/$2094` 濁點寫入，必須連同首行一併按目標 PPU 位址重寫，否則會蓋壞中文字；像素測試已先捉到並修正。
- [驗證器](../scripts/verify_roster.py) 的 `--lineup` 先用原版實際 nametable 認出每個姓名，再核對港譯字模及全部 PNG pixels；另驗八張畫面的 48 個標題／操作欄位。只容許姓名、六個文字欄位及原生游標動畫相位差異，游標同時可見時的位置亦必須相同；球場、角色及框線全部保持。離場後 131,072 bytes CHR 完整還原。回歸另故意改壞框線像素、移動原生游標及注入未知字庫 context，確認驗證器逐一拒絕。
- 字庫空間或來源位元組不符會明確拒絕建置。6502 回歸另驗正選轉入資料預覽時，原 `$64–$6D` 數字 tiles 已還原，唔會被 overlay 留低的字形取代。呢個仍然只係已驗證場景，唔係全局漢化／實機相容性認證。

```powershell
$actions = (Get-Content -Raw build\qa-lineup-flow-original\trace_manifest.json | ConvertFrom-Json).actions
.\scripts\run_mesen.ps1 -Rom build\Captain_Tsubasa_HK_story.nes -Output build\qa-lineup-flow -Actions $actions -WaitForGameBoot -DumpChrRam
& .\build\.venv\Scripts\python.exe scripts\verify_roster.py build\qa-lineup-flow-original build\qa-lineup-flow --baseline-rom 'Captain Tsubasa (Japan).nes' --profile 1 --story --lineup --independent-rom build\flips-verified-story.nes
```

任何 ROM 或 Lua 變更後，要重錄所有相應改版 QA；只可重用來源 ROM／Lua／模擬器／手掣動作及 fixture metadata 完全吻合的原版基線。再執行 `python -m unittest discover -s tests -v`，舊 hash 快照會刻意拒絕。上述版本共 **56 tests 通過**，包括三個學校的 PNG、四位體力、正選兩種 profile 的角色／原文 fallback、換人／重設／預覽返回、六個混合字寬文字欄位、比賽原文字模及 cache ownership、bitmap-only 控制 ROM 的同 cycles 執行、overlay 撞位／來源改動及畫外破圖拒絕測試。

### 賽前對白草稿與控制 token 驗收

原版實體 CHR page 0 配合已核對的 `$ADB2` 回傳 tile，補出逗號／句號／問號、`0–9`、基礎拉丁字母及 `ァ/ォ`，所以姓名／UI 108 條及 indexed-message 44 條目前均可完整解碼；其他場景局部碼表仍未因此獲得驗證。

[共享 token parser](../scripts/text_controls.py) 僅接受已驗證的 `F9/FA/FB/FC/FD` 及正確 operand 長度。字庫收集只讀可見文字，控制指令、參數、JSON keys 或日文備註不會變成字形。新增 [驗收腳本](../scripts/04_validate_text.py) 檢查 ID 齊全／重複、空字串、假名殘留、缺字、控制碼順序／數量／operand 完全一致，以及共用同一原文 bytes 的譯文一致；開場另檢查已驗證的 208px 行寬。

```powershell
& .\build\.venv\Scripts\python.exe scripts\04_validate_text.py
```

目前預期**明確返回 exit 1**：`story_message_00: 2 unconfirmed glossary terms`。草稿中的 `いしだ→石田`、`たけい→武井` 只係候選，未列入用戶確認的港譯表；不會靜默當作確認，整條 `00` 不插入。其餘控制碼完整性檢查通過，曾漏掉的 `story_message_03` 一個 `F9:36` 已由此測試捉到並補回。報告寫 `build\text_validation_report.json`：本命令只驗收開場／固定會議行寬及文字完整性，不做 runtime 插入認證；已插入的 42 條行寬及 `FA/FB` 排版另由 builder 和上述 CPU／PNG 測試驗證，`03` 仍有未確認隊名情境閘。唔將完整測試集通過等同全局文本已齊。

### 公開參考位置候選（未當成已驗證執行路徑）

研究 [Bcan ROM-free 語言包](https://github.com/BillyJr0127/bcan-language-downloads) 時找到一代的原文 span 位置。只用地址／長度提示，未搬用其譯文、字型、runtime bindings 或程式碼；包內無授權說明，亦未將參考 ZIP 納入發佈。

參考版本 `faa4bf16b73c2edf` 的 ZIP SHA-256 是 `d6c2ab7321254cee07656cb2e520826394fee75e5a6346e3f60dc4609507deb5`。其 ROM SHA-256 `36ad23826026b8f5fd21914b3dce8df5574a6c37b4f0bb74f1899af93b63d37b` 與本機原版不同，但只把本機 header 替換成包內記錄的 `4e45531a081010080000000000000001`，即可重現相同 hash；實際 PRG／CHR 內容吻合。原版檔案無改。

`--reference-pack build\references\captain-tsubasa-language-reference.zip` 可選匯入該 hash-pinned 包。擷取器逐項核對本機原始 bytes，產生 [reference_candidates.json](../text/raw/reference_candidates.json) 的 1,367 個候選 span；bank 0/1/2/4/5/6/7 分別為 110/19/21/202/155/453/407。記錄一律標示 `source_bytes_verified_runtime_unverified`，只作後續追蹤入口；唔代表所有位置都已確認為可顯示文字，亦唔證明所有控制碼／局部字表已解完。原文由本機 ROM 自行解碼，譯文欄保持空白，未匯入外部翻譯。

### 比賽中球員姓名（已驗證一條讀取路徑）

Mesen 原版路線進入首場比賽後，畫面 `13.png` 顯示球員狀態欄。Bank 2 routine `$C928` 的 `LDA ($65),Y` 使用 `$65/$66` 指標及 `$67` 索引，下一條 `$C92A` 呼叫 `$C65A`，再經 `$8029` 到固定 bank 的 `$ADB2` 字形解碼器。`mesen_trace.lua` 記錄 `$C928` 的實際來源讀取及 `$ADB2` 的外層 caller；18 個同幀組合的來源 bytes 與送入 decoder 的 bytes 完全一致。

例子：runtime 指標 `$BD70`（bank 0 檔案偏移 `0x3D80`）的索引 1–3 為 `01 54 2B`；解碼結果「いざわ」與 [name_catalog.json](../text/raw/name_catalog.json) 的確認記錄相同，glossary 短名為「井澤」。此證明比賽畫面的動態姓名 renderer 會讀取既有球員名稱資料，唔只係名單畫面已 hook 的 `$C9B9` 路徑。呢項驗證只涵蓋目前路線遇到的姓名 callsite，唔代表所有球員、比賽文字或 menu labels 已抽取。

### 比賽側欄「盤球／傳球」（e786 里程碑驗收記錄）

本節數字對應 `e7861f36…` 側欄版本；目前另加入下一節的兩個比賽提示，字庫及驗收數字以新節為準。

- 只接入 [match_labels.json](../text/zh_hk/match_labels.json) 的 `name_51/name_52`，唔係整個指令選單。Bank 2 `$C8B6` 經原 `$8056` 選好 `$65/$66` 來源、`$67` 索引及 `$68` 長度後，`$C8B9` 的 `JMP $C926` 改經 `$FC40`。兩條原記錄均為八格；中文佔前 32px，後半留空，原數值 writer 照常寫入。
- [側欄 helper](../asm/match_labels.asm) 先執行完整原 `$C926`，保留其所有解碼及來源指標副作用，再保存 A/X/Y/P，以中文 tile 覆寫剛排入的八格，最後恢復暫存器及 flags。只重播最後空白字元會漏掉原日文解碼留下的 V flag，已由實際 6502 對照測試捉到；唔手動猜測 flags。上下行、兩個 queue 起點、冷／熱字庫及未譯 ID 均與原版比對。
- Bank-2 `$FC40–$FFBF` 原為零填區，builder 逐 byte 檢查，原生讀取／執行 observer 亦覆蓋此區。helper 位於 `$FC40/$FD00`，32-byte 詞表在 `$FE00`，14-tile／239-byte packet 在 `$FE20`；無再消耗新增 PRG 的 5,698-byte 餘額。
- 字庫旗標用 `$6F0C`，唔佔用既有 indexed renderer 的 `$6F08`。真正原生 `$838F` 全畫面清除入口經 `$6328`：先執行原 `$82FF`，需要時經 `$6340` 還原字庫，再續行 `$8392`。唔按離開 bank 2 就還原，因為一次比賽會跨多個 bank。共用圖形載入器另只在實體 page 0 被取代時清除 match cache，載入 page 1 等其他頁唔會誤清；有獨立 CPU 回歸。
- 初期少量候選探針不足：較長路線實際讀到 `0A/0F/22/75/D6/D7`，因此已棄用。第二組候選雖然首場無讀取，卻包含原生 `ひゅうが`／`あずまいっちゅう` 共用的小字 `ゅ`（tile `$56`）；真正載入中文字庫後的 fallback CPU 測試實際重現破字。因此再加硬性條件：不得覆寫 `$ADB2` 對任何 `00–FF` 輸入可能回傳的原文字模。現在 15 個候選為 `0B 0E 1F 23 71 72 74 76 77 F0 F1 F4 F7 F8 F9`，使用前 14 個，全部符合此條件，亦在完整首場／半場原生路線零讀取。呢個仍唔等於已證明全遊戲其他圖形用途安全。
- [追蹤器](../scripts/mesen_trace.lua) 的 `-TraceMatch` 使用 Mesen `getAccessCounters(memoryType, counterType.readCount)` 統計整個實體 font page 0 的 256 個 tiles；另保留 digit-0 `$64` 的逐次讀取 callback 作獨立校準。原生路線兩種方法同得 **937,392 reads**，並記錄到 `$838F` 真正轉場（frame 20562）。零讀取／不相符校準會拒絕驗收。這避免每個字模 fetch 都進 Lua，亦唔再只觀察預先揀出的 slots。
- 原生手掣路線必須為防守球員選動作、A 確認後，再 A 執行；`$A0A8/$A17C` 的 flags／索引及實際快照均證實這兩步，B 會撤銷確認。單純重複 A 或每次 A 後按 B 都會停在選單，唔算完成比賽驗證。現已自然走到上半場 `0:00`，再進入下半場 `30:00`，無直接改賽程／時計 RAM。
- Mesen `takeScreenshot()` 回傳上一張已解碼畫面；原先同一 callback 即讀 PPU 會在快照 `62` 把已清除但截圖仍可見的文字當作消失。`-TraceMatch` 現在前一幀另外保存 `.rendered.ppu/.rendered.font-chr/.rendered.wram`，原 `.ram/.wram` 仍保留當前邏輯狀態，唔混淆兩種時序。
- [比賽驗證器](../scripts/verify_match.py) 同時檢查實體字模及 PNG，側欄原生 raster 比 nametable 座標高 2px；以對照圖的原生字模 pixels 證實哪些上下行仍可見，唔因為 popup 就放過整個側欄。四行實際狀態欄都可定位，包含守門員第三項的「傳球」。數字檢查限定真正側欄數值格（rows 20/22/24/26、columns 24–27），唔把不可見 nametable 的舊文字當 HUD。
- 原 RNG `$82AD` 會更新 `$05BA/$05BB`，並讀取 `$0300,X`；文字 queue 本身屬其輸入。舊里程碑與新中文 ROM 的真實手掣路線在快照 `130` 出現不同球場事件，`131` 起連控制 phase 都不同，唔可以把之後的插圖當成同一事件硬比，亦唔應重設 RNG／時計去令測試假通過。Builder 因此另產生本機專用 `Captain_Tsubasa_HK_match_control.nes`：只把 14 個 packet 字模換成原生日文字形，程式、queue tile IDs 及資料表完全不改，與主 ROM 相差的 93 bytes 全部位於點陣 payload。四組真實 6502 呼叫已核對完整 RAM、暫存器及 CPU cycles 相同，顯示字形則與原版一致。
- 像素／數值／事件 phase／queue 熵及 RNG 狀態對上述顯示控制 ROM 比較；獨立保留的 `f5a578…` 舊版繼續提供真正未改側欄的零讀取／未用 padding 證據，唔用顯示控制 ROM 冒充原生安全證明。兩者都不可取代受保護的日版原 ROM。診斷控制 ROM 不分發。
- 最新三方驗收已通過全部 **186 張快照、127 個中文欄位、477 個原生數字 tiles**，中文字以外像素差異為 **0**；控制 phase、`$0300–$03FF` queue 與 `$05BA/$05BB` RNG 狀態均與顯示對照完全一致。新版本真正半場清屏在 frame **20897**，target digit-0 獨立 callback／counter 校準同為 **876,768 reads**；最終 match flag 為 0，完整 **131,072 bytes** CHR 相符。原生未改側欄路線仍為 frame 20562／937,392 reads，兩條路線唔冒認相同 RNG 結果。
- 六條故事／名單出場路線的舊驗證器曾把新的合法比賽字模誤判為「未還原」：其中五條 final flag 為 1，實際只差精確的 14 個 match tiles，其餘原圖完全相符。因此故事驗證器只在 flag=1 且其他中文字庫均離場時接受共用 helper 重建的精確 overlay；flag=0 仍須全部原圖，其他值拒絕。另加 active tile、其他 CHR 頁、錯誤 flag 及未知 flag 負例，唔跳過任何圖形 bytes。八組原版／改版回歸已按新 ROM／Lua 重錄，**56 tests 全通過**，Flips 獨立套用逐 byte 相同，兩份受保護原版雜湊不變。

### 比賽射門選項及 literal 提示（原文來源）

- Bank 2 `$C794` 從 `$069E,Y` 取得射門 ID 放入 `$0699`，再呼叫 `$C7AA`；呢條係 **18 個射門選項**，唔係一般盤球／傳球 popup。`$F3E2` 的 18 個連續指標指向 length-prefixed 原文，第一筆在 `$F406`；`$C7AA` 複製至 `$0681`（長度）及 `$0682…`，再設定 `$65/$66=$0681`、`$67=1`、`$68=length` 交給 `$C926`。
- [射門原文目錄](../text/raw/match_shots.json) 的 18 筆均經真正 6502 複製及上下兩個 queue pass，共 36 組。自然原版路線另確認普通射門 `00` 的 PNG／上下行字模；唔代表其餘 17 招已自然展示，全部射門名稱仍未翻譯寫入。
- 一般 popup 經 `$C616/$C66B`；`$F8A8` 是 46-entry descriptor 指標表。已獨立驗證三個 literal：index `$03 → $F913`，raw 在 file `0xB924`；`$09 → $F941`，raw 在 `0xB952`；`$11 → $F979`，raw 在 `0xB98A`。兩個「どうする ？」均為 `5D020C283A37`，中間「だれにパス？」為 `592915E88C37`；各六個字元後接 `FF FF`。
- [提示抽取器](../scripts/extract_story_text.py) 核對來源 SHA-1、三個真實 pointer 及 terminators，產生 [三筆原文](../text/raw/match_prompts.json)。descriptor 首 byte 的 `21/01/03` 只記錄為原生 prefix，唔冒認為絕對 PPU 座標；抽取器本身亦唔把 `scene_screenshot_verified` 改成 true。
- 原版 185-action 自然路線觀測 `$F913` 的上下行各 84 次字元 callback、`$F979` 各 6 次，另 2 次普通射門 buffer callback；另一條只改方向鍵的自然路線確認 `$F941` 上下行。每次 `$C65A` 的輸入 byte 均逐項對回原 ROM。射門 buffer、pointer、原文與這三條實際讀取路線有自動測試，唔借用參考語言包譯文。

### 比賽兩個「點做？」提示（0677 版本，歷史驗收）

- [提示譯文](../text/zh_hk/match_prompts.json) 只接入 `$F913/$F979`。中文「點做」使用現有開源字形，佔 24px；接原生 `37` 問號（上 tile `00`、下 tile `5D`）及兩格空白，維持原六格／48px，無新增缺字或擴闊框。`$F941` 傳球對象問題仍未譯。
- 原 `$C65A: JSR $8029` 改為 `JMP $FC90`。helper 首先核對真正 literal callsite `$C68B` 留在 stack 的返回地址 `$C68D`，再核對 descriptor、索引 `1–6` 及上下行 `0/1`。僅看 descriptor 會誤改殘留同一指標的姓名呼叫：CPU 實測 `$C92A` 原應排入 `39`，未加 caller guard 時錯寫 `FA`；已加實際 callsite 回歸，其他姓名／指令一律走原生 decoder。
- 正式路徑先確保字庫已載入，再完整執行原 `$8029` 及 `$C65D` 的 store／skip、X 遞增及 flags 副作用，最後只覆寫該次 queue byte，還原 A/X/Y/P/SP。冷／熱字庫、未譯 descriptor、錯誤索引／row、姓名 caller 及 X=`FF` wrap 均與原版對照，顯示控制另核對 CPU cycles。
- `$FC90–$FCF7` 為 104-byte helper；12-byte 詞表在 `$FDF0–$FDFB`。共用 packet 仍從 `$FE20` 起，現為 20 tiles／341 bytes，終點 `$FF75`（exclusive），不侵入 `$FFC0`，新增 PRG 餘額仍為 5,698 bytes。保留原 14 個側欄 tiles，提示使用 `F9 FA FB FC FD FE`，總預算 20；所有 slots 均不可能由原 decoder 的任何 256 個輸入回傳，亦在重錄的原生半場路線零讀取。
- 控制 ROM 的側欄仍為原生 JP bitmaps；六個提示字模則明確使用 plane-1 反相，原問號不變。唔再聲稱整份控制 ROM 顯示日文。與中文 ROM 的 **141 個差異 bytes 全在 bitmap payload**；程式、字表、排入 queue 的 IDs 及執行 cycles 均相同。CPU bus 會記錄 `$2007` 最後一次寫入的點陣 byte；此 write-only PPU latch 唔冒充 CPU RAM 相等。
- 新三方驗收為 [原生安全路線](../build/qa-howdo-native-half)、[bitmap 控制](../build/qa-howdo-control-full) 及 [中文路線](../build/qa-howdo-full)：**186 快照、151 個中文側欄、53 個中文提示、523 個數字 tiles**，文字以外像素變更 **0**，控制 phase、queue `$0300–$03FF` 及 RNG `$05BA/$05BB` 逐次相符。兩個提示實際出現在 `$222B/$226B`；最終 ROM 的 `$F913` 上下行各 90 次字元 callback，`$F979` 各 12 次。
- 快照 `138` 的側欄下行已清除，上行仍可見；驗證器逐行同時核對 PPU tile IDs 與 PNG 字形，不再要求下行存在才驗上行。新增上行破字、中文提示破字、原問號破字及「target/control 同時損壞最後 CHR byte」負例；後者直接對原版圖形驗，唔因兩邊同錯就通過。
- 原生安全路線 digit-0 callback／counter 仍同為 **937,392**，清屏 frame **20562**；中文及顯示控制的真半場清屏同在 **18261**，校準同為 **979,056**。未改賽程、時計或 RNG。中文快照 `152–172` 的完整 4,096-byte font page 等同原版；最後已進入下半場，match flag 再為 1，故最終 **131,072 bytes** 應等於原版加精確 20-tile overlay，唔係全部原圖。實際有 **130,855 bytes** 等同原版，其餘 217 bytes 精確屬該 overlay；其他頁一律原樣。
- 八組故事／名單原版及 target 路線已按當前 Lua／ROM 配對重錄，**59 tests 全通過**；Flips 獨立套用全部 262,160 bytes 相同，兩份受保護來源雜湊不變。主 ROM SHA-256：`0677d4ddd4bdcc07098b14410d82a3d3c6f36265ca281e9e7443251098e663b8`；BPS **134,510 bytes**。仍非完整漢化，亦仍未遷移 MMC3。

```powershell
& .\build\.venv\Scripts\python.exe scripts\verify_match.py build\qa-howdo-native-half build\qa-howdo-full --baseline-rom build\qa-match-menu-baseline\baseline.nes --independent-rom build\flips-verified-story.nes --rendering-control build\qa-howdo-control-full
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 開機片頭七行字幕（FF520B84 版本，歷史驗收）

以下保留當時驗收結果。50466D7E 新增完整標題 nametable 檢查後，發現此舊版自然轉標題會留下中文上半行；舊驗收的字庫還原不代表完整標題畫面正確，現已由下節修復及覆蓋。

- 原版 bank 1 的五-entry pointer table 在 CPU `$D05E`／file `0x506E`，內容為 `68 D0 7F D0 93 D0 A5 D0 CE D0`。真正 reader 是 `$C3D9: LDA $D05E,X` 及 `$C3DE: LDA $D05F,X`；唔係先前只搜尋過的 absolute-Y。五段分別有 `1/1/1/2/2` 行，每行為 `[length,ppuLo,ppuHi,encoded bytes...]`，每段最後一個 header-length `00` 結束。七行原長為 `19/16/14/16/18/15/15`；下行 PPU 分別為 `$22A7/$22A8/$2269/$2268/$22A7/$2269/$22A9`。
- `$C3D5` 初始化 pointer／索引；`$C3EC` 每次先遞減 `$22`，繪字後設回 4，因此維持每五次 update 出一欄。`$C421: JSR $8029` 回傳下 tile 於 A、上 tile 於 Y，queue 為兩個單格 record。已把每段完整走完，逐欄與原生 6502、PPU 及原版 PNG 核對，唔只驗 pointer 或文字目錄。
- 字形頁是 physical CHR 31，唔能用 font 0 的 kana 語義直接解碼：例如同一 byte 在此頁對應「サ／ッ／ト」，另有片假名「ロベルト」。[抽取器](../scripts/extract_story_text.py) 用此頁專屬小型映射，無改全局 `ct1_jp.tbl`；[七行原文](../text/raw/intro_captions.json) 保留原 bytes／位置，抽取本身仍不冒認 `scene_screenshot_verified=true`。[譯文](../text/zh_hk/intro_captions.json) 只用已確認的「戴志偉／羅拔圖」，沒有新增待批專名。
- 原版 PNG 證實字幕的兩個 bitplanes 都有相同筆劃，用 palette color **3**（`$30` 白色）；不能直接照搬比賽字模只用 plane 1，否則會變成 color 2。新 packet 每個非空 8×8 tile 只存八個 bitmap bytes，由 uploader 讀兩次寫入兩個 planes；無額外 WRAM 點陣 cache，所以 bitmap control 的 internal RAM／WRAM 亦可逐 byte 一致。
- [片頭編譯器](../scripts/intro_text.py) 產生五個 scoped profiles，共 **2,337 PRG bytes**。原版七行場景的 nametable 不引用 `80–FE`，FF 及低位插圖 tiles 必須保留；每次載入先清 `80–FE` 再寫當前 profile，避免較短字庫殘留上一段的 tiles。原 record headers、行數、PPU 位址、段落終止及字欄數完全不變，只把 body bytes 改成當段 column-pair 索引。每行按原 8px 欄位寬度嚴格驗長，沒有縮字或擴框。
- 共用 boot-copy 區：[ASM](../asm/opening_text.asm) 的 `$6C40–$6C61` 是標題還原 wrapper，`$6C80–$6CBD` 是 62-byte 雙 plane uploader，`$6CC0–$6CCB` 是 decoder，`$6D50–$6DC6` 是 119-byte setup／reader。五個三-byte descriptors 在 `$6DE0–$6DEE`，builder 先驗該處仍為未佔用的 EA；pair table 使用 `$6E00–$6E7F`，跟其他場景的 staging buffer 分時共用。原 `$C3E3` 四 bytes 改 `JSR $6D50 / NOP`；setup 先照原版做 `LDX #0 / STX $21`。原 `$C421` 改呼叫 `$6CC0`。所有這些地址都由來源 bytes、組譯邊界及實際 CPU 執行驗證。
- 新 `$6F1B` 只記錄片頭 profile `1–5`，0 為原頁；冷啟動明確清零。共用解壓器只有在 physical page **31** 被替換時清此 flag，載入 page 0／1 不會誤清；page 0 的比賽 cache 規則不變。原標題 `$C122: JSR $8005` 改進 `$6C40`：先保留原 NMI wait，再在 dirty 時完整還原 CHR 31，最後恢復原 A/X/Y/P/SP、ZP、CHR 及 PRG mapping。自然播完、Start 跳過及標題後自然循環均已實際觀測。
- 自然三方路線為 [原版](../build/qa-intro-original)、[中文](../build/qa-intro-full) 及 [bitmap 控制](../build/qa-intro-control)：**13 張快照、15 個字幕欄位**，七行都曾完整、白色可見地逐像素核對，亦包含尚未打完的第二行。字幕外 PNG pixels 與控制相差 **0**；原版非字幕 nametable／attributes 完全一致，physical sprite page 30 及無關 font page 0 均逐 byte 保留。控制與中文的 internal RAM／WRAM／OAM 全同。快照 10 的原標題字庫完整還原，12 已自然回到第一段；最終 131,072 bytes 精確按「原版＋當前片頭 profile」核對，唔冒認最後已是全原圖。
- [驗證器](../scripts/verify_intro.py) 對原版＋精確 profile 驗全部字模，並驗 PNG 的每個字幕像素；即使 target/control 同時損壞，亦會被原版插圖 nametable／完整 CHR 檢查拒絕。新增中文字破字、非文字像素破壞，以及兩邊同錯的 nametable／最後 CHR byte 負例。比賽驗證器亦只在已逐像素驗證的片頭欄位增加許可區，無放寬其他畫面。
- 片頭改變開機 queue／亂數相位，原 185-action 比賽路線在此版本只走到上半場 `0:40`，不能當成半場驗收。已把原生安全／中文／控制三條路線一致延長至 **227 actions／228 快照**，只加真正的 Up／A／A 輸入，無改時計、賽程或 RNG。新比賽驗收為 **147 個中文側欄、60 個中文提示、526 個原生數字 tiles**，文字以外像素差異 **0**。原生安全路線仍在 frame **20562** 清屏，digit-0 校準 **1,046,544**；中文與控制同在 frame **22805** 真半場清屏，校準同為 **999,104**。快照 **200–222** 的完整 font page 0 等同原版；最後已進入下半場，精確 20-tile overlay 再次生效，其餘頁原樣。
- 新路線沒有自然拍到「只剩上行」的側欄，因此舊 0677 的 138 號快照不再當成當前證據。測試改由真實雙行欄位製作明確標示的下行清除 fixture：先要求單獨上行可通過，再破壞上行像素要求失敗，保留原有 regression，而不靠過時的快照號或放寬檢查。
- 八組原有劇情／名單 target 路線均按當前 ROM 重錄並與原有相同條件的原版 route 配對；英格蘭路線保留真正 `EnglandBriefing` 標記，沒有手改 manifest 充數。**63 tests 全通過**；Flips 獨立套用全部 262,160 bytes 相同；兩份原版 SHA-256 不變。主 ROM SHA-256 為 `ff520b84c9210c54f2ccc235bbb57ee5b6ddf257ba482ece82548fc317d0788b`，BPS **134,839 bytes**，新增 PRG 餘額 **3,361 bytes**。標題圖及 KICK OFF／CONTINUE 仍未譯，亦仍非完整漢化／MMC3。

```powershell
& .\build\.venv\Scripts\python.exe scripts\verify_intro.py build\qa-intro-original build\qa-intro-full --rendering-control build\qa-intro-control --independent-rom build\flips-verified-story.nes
& .\build\.venv\Scripts\python.exe scripts\verify_match.py build\qa-howdo-native-half build\qa-howdo-full --baseline-rom build\qa-match-menu-baseline\baseline.nes --independent-rom build\flips-verified-story.nes --rendering-control build\qa-howdo-control-full
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 繁中標題及開賽／續關（50466D7E 版本，歷史標題驗收）

- 原版 bank 1 的 CPU `$C3C8`／file `0x43D8` 六 bytes 為 `20 23 80 00 00 60`，即 `JSR $8023 / inline word / RTS`。`$C12C` 起複製至 RAM `$03D0`，`$C13B/$C148` 用 absolute-X 讀 `$D518/$D519`，填入 `$03D3/$03D4`，再 `JSR $03D0`。pointer list 位於 file `0x5528–0x553F`：`D530 D567 D599 D5CA D5FC D635 D663 D696 D6FC D6B5 D71F 0000`，11 組 prefab，CPU `$D52E` 是零 terminator。首組真正資料在 file **`0x5540`**，不是先前偵察時估計的 `0x553C`；後者其實是最後一個 pointer。
- `$8023 -> $8471` **不是即時 queue copy**：它讀 JSR 返回位置後的 inline word，修正返回位址、把 pointer 登記在 `$0306/$0307`，增加 `$0305`。真正 NMI consumer 是 `$812F`，經 `$818D` 讀 `[length,ppuLo,ppuHi,direct tile IDs...]`，最後 `00` 結束。`$8326` 是 PPU palette/address latch reset，亦不是 source pointer advance。所有 11 個原版 prefab 都由真實 6502 登記／NMI 執行，最終完整 1,024-byte nametable 與原版標題一致。
- KICK OFF 在 file `0x560F`，8 bytes `74 5E 73 74 00 3C 46 46`，PPU `$220C`；CONTINUE 在 `0x561A`，`73 3C 75 78 5E 75 79 45`，PPU `$224C`。這些是直接 tile IDs，不經姓名／kana decoder。[繁中標題譯文](../text/zh_hk/title.json) 為「足球小將／開賽／續關」。[編譯器](../scripts/title_text.py) 用既有開源字形產生三倍點陣、有外框的標題及置中 16px 選單；標題使用 palette 0 的青色／白色，選單使用 color 2 白色，沒有改全局 palette。
- 只使用 CHR 31 的 `80–DC` 共 **93 個**非空 tiles，低位版權英文字模及 FF 保留。單一 packet **1,710 bytes**，包括固定 128-byte staging、tile count 及 17-byte uploads；實際 resident prefab **66 bytes**。descriptor 在 `$6DEF–$6DF1`／file `0x20BFF`，與五個片頭 descriptors 相鄰但不重疊；與片頭／開場分時共用 `$6E00–$6E7F`。新 `$6F1B=6` 表示標題，原 1–5 仍是片頭，沒有猜用其他已分配 WRAM。
- 標題 `$C122` 仍先做原 `$8005` NMI wait，`$6C40` wrapper 保存狀態、還原原頁後用 `$6CCC` 載入專用字庫；重用原 `$6440` 16-byte uploader。共享 `$7400` clear hook 先執行原 `$838F` 清屏，再呼叫 `$6B50`：只有 flag 6 才完整還原 CHR 31，避免新場景或自然片頭重播沿用標題字模。兩個操作離場及自然循環均由真實手掣／遊戲流程驗證，無改原 Select／Start state machine。
- 自然最後一段片頭的中文上半行位於 `$2249/$2289`，各 15 格。原 `$D696` prefab 只清日文濁點，無法清掉完整中文字；舊 FF520B84 的自然標題已有 15 個殘留 tile IDs。現在把第 7 組（零起算）pointer 在 file `0x5536` 的 `96 D6` 改為 `00 6E`：完整清上半行，並合併重畫續關上下行及開賽下行。其餘 10 組保留原 pointer／record 長度，只改標題及選單字圖／文字屬性；11 次原生等待、版權、飛機及游標保持。
- 第一草稿把額外兩行加到最長 `$D71F` prefab；雖然抽象 CPU 字模測試通過，Mesen 實際出現空白 tile 0 四個 bytes 損壞及選單下半行錯位。現已改用上述短 clear prefab、合併重複寫入，沒有放寬 timing guard：原 `$812F` consumer 11 組成本分別為 `1216/1093/1074/1093/1338/1045/1140/788/927/1492/1666` cycles，新組為 **1,453**，低於原版最長 **1,666**。測試亦明確建構舊超時配置，要求其超過上限。
- [標題驗證器](../scripts/verify_title.py) 對原版＋編譯結果逐 byte 驗完整 font／nametable，並從獨立原版 PNG 取得顏色對照；按真實 OAM、pattern、翻轉及每掃描線八 sprites 限制核對標題全部像素，飛機覆蓋位置亦與原版比對。開賽路線 **8 snapshots／41,472 pixels**，續關路線 **6／27,648**，均觀察到選項 `0 -> 1` 及真正 Start 離場，兩條路線最後整個 4,096-byte CHR 31 還原。標題／選單以外與原版 PNG 差異 **0**；target/control internal RAM、WRAM、OAM 完全一致。另有破中文字、飛機／非文字 PNG、兩邊同錯空白 tile／nametable 的拒絕測試。
- 自然片頭三方路線重錄至本版，仍為 **13 snapshots／15 fields／七行全部完整可見**；第 10 張標題完整 nametable 現已精確等於編譯結果，無中文上半行殘留，第 12 張自然回第一段。最終 131,072-byte CHR 精確等於原版＋當前片頭 profile。原有八組 story／squad／lineup target 路線亦全部按原 manifest 條件重錄，英格蘭保留 `EnglandBriefing` 標記，沒有手改 manifest。
- 原 227-action 真實比賽路線重新跑 target/control，仍自然到半場及下半場，無注入時計／RNG。現在是 **228 snapshots、162 個中文側欄、66 個提示、608 個原生數字 tiles**，文字以外差異 **0**；兩邊 phase／queue／RNG 相同，同在 frame **23042** 真清屏，digit-0 讀取校準同為 **1,015,936**。快照 **203–221** 的完整 font 0 還原，最後精確 20-tile overlay 再次生效，其餘 CHR 全部原樣。
- **67 tests 全通過（79.092 秒）**。Flips 獨立套用全部 262,160 bytes 相同；兩份來源 SHA-256 仍為 `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563`。主 ROM SHA-256 **`50466d7edcf1d2997fabb1a20cab30f0c14676a3821086270d1e7201db8cb626`**；control **`818dc5f95a6709644866f2744a47b4c78befc4098d11da695132ea189b9eeaf8`**；BPS **135,279 bytes**；新增 PRG 餘額 **1,651 bytes**。同名帶 `50466d7e` 的 ROM／BPS／report／control checkpoint 已保存，FF520B84 及 0677 舊 checkpoint 亦保留。仍非完整漢化／MMC3。

```powershell
& .\build\.venv\Scripts\python.exe scripts\verify_title.py build\qa-title-select-original build\qa-title-select-full --rendering-control build\qa-title-select-control
& .\build\.venv\Scripts\python.exe scripts\verify_title.py build\qa-title-continue-original build\qa-title-continue-full --rendering-control build\qa-title-continue-control
& .\build\.venv\Scripts\python.exe scripts\verify_intro.py build\qa-intro-original build\qa-intro-full --rendering-control build\qa-intro-control --independent-rom build\flips-verified-story.nes
& .\build\.venv\Scripts\python.exe scripts\verify_match.py build\qa-howdo-native-half build\qa-howdo-full --baseline-rom build\qa-match-menu-baseline\baseline.nes --independent-rom build\flips-verified-story.nes --rendering-control build\qa-howdo-control-full
```

### 傳球對象及收窄比賽字模預算（0053F93C 版本，當前驗收）

- 原版 literal descriptor `$F941`／file `0xB951` 為 `01 59 29 15 E8 8C 37 FF FF`，原文「だれにパス？」。真正 caller 仍為 `$C68B`，JSR 返回地址 `$C68D`；上下行分兩次經 `$C65A`，原字模上行 `58 00 00 59 00 00`、下行 `35 4F 3B 91 84 5D`。原版 `qa-match-prompt-left-original/19` 與舊 5046 `qa-pass-context-5046/19` 均實際到達此畫面，上行在 `$222B`、下行在 `$224B`。同時仍顯示 `$22B3/$22F3` 兩個側欄，不能藉傳球狀態覆寫盤球字模。球場上半部 nametable 的 FC／FD／FE 不代表使用實體 font 0，不能只掃 tile IDs 就判斷字模生命週期。
- [提示譯文](../text/zh_hk/match_prompts.json) 新增「傳誰」，保留原 `$37` 問號及六欄寬度；正文仍為 24px，完整欄位仍為 48px。「畀邊個」的字模超過原預算，沒有硬塞、截字或擴框。`$6F0C` 現為 `0=無有效中文比賽字庫、1=點做、2=傳誰`；側欄 writer 在 1／2 均保留當前 profile，只有真正 literal prompt 才切換。保留姓名 caller `$C92A`、不合法 descriptor／index／row 的原生 fallback，以及 `$C65D` 的 store/skip、DEX/X-wrap、queue 計數等副作用。
- 第一草稿 `3F2C7357` 的 CPU 測試雖通過，新 230-action 原版路線卻實際讀取 **F7=12、FC=4、FD=34、FE=52** 次。嚴格驗證器因此拒絕原 20-slot 預算；沒有把這些讀取直接當成已見破圖，也沒有放寬安全 guard。把所有 256 個原文字碼可回傳 tiles 排除，再取舊 227／新 230-action 兩份校準讀取紀錄的交集，得到 **18 個未被讀取 slots**：`02 03 0B 0E 1F 23 71 72 74 76 77 F0 F1 F4 F8 F9 FA FB`。02／03 是兩條實際原版路線均量到零讀取後才新增，四個舊位置全部移除。這是兩條路線的證據，不冒認全遊戲安全。
- [比賽編譯器](../scripts/match_labels.py) 將兩個側欄改成 **16px 字格**，仍在原 32px 文字範圍內，共用「球」的點陣後由 14 降至 **12 個側欄 tiles**。兩種提示各需另 6 個，兩個 profile 都只用上述 18 個 slots；提示本身仍沿用 12px advance。原「點做」基本 packet 現為 **307 bytes**，位於 `$FE20–$FF52`；另一份 **103-byte／6-tile delta** 位於 `$FD80–$FDE6`，每次完整覆寫所有提示 slots，不保留上一種提示字模。新 12-byte word table 在 `$FD44–$FD4F`；原 `$FDF0` 的點做表及 `$FE00` 的側欄表保持。全在已 guard 的原 bank-2 padding，新增 PRG 餘額仍為 **1,651 bytes**。
- [ASM](../asm/match_labels.asm) 五段實測長度為 `$FC40=68`、`$FC90=108`、`$FD00=64`、`$FD50=29`、`$FD70=15` bytes，均有獨立上界。default ensure 在 profile 1／2 均不重載；literal selector 在冷啟動傳球問題時先載共用側欄，再載 delta，亦可從 2 完整還原 1。重用已組譯確認的 resident `$6C00` 保存／`$6C13` 還原，沿用 `$6F20–$6F2A` 暫存，沒有另猜 WRAM 或從切走的 PRG bank 繼續執行。共用 `$6440` uploader、原生 palette、問號字模及實體 font-0 失效機制保持。
- 共用「球」後，同一中文 tile 不可能同時對應兩個不同日文欄位，因此 bitmap-only control 改為**反相所有已配置的中文比賽字模**，不再聲稱側欄仍是日文；blank tile 0、原生問號及其他原字模不變。控制 ROM 的程式、queue IDs、載入／分支次數完全相同。驗證器逐 byte 比對獨立編譯的整頁 font、檢查原生 glyph 保留、逐像素驗正文／問號，並要求所有允許文字範圍外的 PNG 差異為零；不是兩個輸出同錯就當成功。
- 新路線 **230 actions／231 snapshots**：第 19 張完整「傳誰？」、第 20 張真正 B 取消返回「點做？」；profile 順序 **1→2→1**。共驗 **150 個側欄、65 個提示、618 個原生數字 tiles**，文字以外像素差異 **0**。兩邊同在 frame **21041** 原生清屏，digit-0 callback／counter 校準同為 **1,086,224**；快照 **182–196** 完整原字庫還原。無注入時計／RNG，實際進入半場人物對白並重回比賽。
- 原 227-action 路線亦重新錄製：**228 snapshots、181 個側欄、79 個提示、656 個數字 tiles**，文字外差異 **0**；兩邊同在 frame **19078** 清屏，讀取校準同為 **1,210,224**，快照 **163–179** 完整原字庫還原。兩條路線最後均有精確 **18-tile** overlay，其餘原圖不變；完整 **131,072 bytes** 檢查，其中 **130,894 bytes** 與原圖相同。
- 原路線第 **162** 張亦實際落在原生解壓途中：前一張仍為完整 profile 1，當張 cache 已清零、CPU PC=`$6180`、背景／sprites 均關閉、**61,440 個像素全黑**；下一張完整 4,096-byte 原字庫才還原。`upload_stream` 是在解壓前清 cache，所以 `0` 不能直接解作「已還原」。[驗證器](../scripts/verify_match.py) 只對全黑畫面、雙方實際 PPU 關閉且 PC 在原生 resident graphics loader 內的情況接受未完成狀態，並要求兩邊共享同一個精確「原版前綴／上一份字庫尾段」分界，本次合法分界為 byte **1920–3840**；未完成狀態不計作還原。新增測試會拒絕黑幕中出現可見像素，亦拒絕兩邊同時破壞已載入的原生 byte，沒有因 loading 就放過任意字模。
- 從 cached 開源字型正式重建，僅增加 **「誰」U+8AB0**，既有 **429** 個字模全部逐 byte 不變；目前 **430 glyphs／27,520 CHR bytes**。原有 14 組 title／intro／story／squad／lineup target/control 路線全部依原 manifest 條件真正重錄，英格蘭 fixture 標記保持，沒有手改 manifest。
- **69 tests 全通過（75.833 秒）**。包含冷載 profile 2、反覆 1／2 切換、側欄保持、音樂 banking、真正清屏、literal caller／原生 register/flags、bitmap-control cycles/RAM、完整提示 PNG，以及兩邊同錯字模的拒絕案例。Flips 獨立套用 **262,160 bytes** 全同；兩份原版 SHA-256 仍為 `a5f04fa7c50135826ca3bf15155997c6d2f1029305ace135f8d8a0bfd7ba9563`。主 ROM **`0053f93cfff00e13232da66c9f8b340b4c9fb1c33741d713515db0532084b4ac`**；control **`26c7b87851e69c6cb5d524bed35369e9ba899ae064d040deff2ef01c9f5f5f57`**；BPS **135,349 bytes**。仍非全局漢化／MMC3；18 個射門選項、其餘指令／數值標示、比賽姓名／旁述、其他劇情及全章節回歸仍未完成。完整文本驗收仍明確拒絕 `story_message_00` 的兩個表外人名。

```powershell
& .\build\.venv\Scripts\python.exe scripts\verify_match.py build\qa-pass-native-half build\qa-pass-full --baseline-rom build\qa-match-menu-baseline\baseline.nes --independent-rom build\flips-verified-story.nes --rendering-control build\qa-pass-control --require-pass
& .\build\.venv\Scripts\python.exe scripts\verify_match.py build\qa-howdo-native-half build\qa-howdo-full --baseline-rom build\qa-match-menu-baseline\baseline.nes --independent-rom build\flips-verified-story.nes --rendering-control build\qa-howdo-control-full
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### MMC3 原生遷移：硬件及執行記錄，尚未接入遊戲

- 沒有覆寫上述 `0053F93C` 補丁。新增的是自製硬件 probe 及原版分析工具，不是已完成的 MMC3《足球小將》。原 MMC1 `$83FD` 並非一組可直接改成 MMC3 的絕對 `STA`：它用 `$9E/$9F`、`Y=$FF` 間接連寫五個 bits；兩條真正原版路線的 RAM 快照均見 `$9E=0`。原 reset footer 在每個 16 KiB bank 重複，設定 control `$1A` 後 `JMP ($8000)`；原 bank 0 的首個 word `$809B` 是指標，不是 opcode。不能只改 header 或把所有看似地址的兩個 bytes 盲改。
- [自製 probe](../asm/mmc3_probe.asm) 及 [builder](../scripts/build_mmc3_probe.py) 完全不讀遊戲 ROM。產物 `MMC3_mapper_probe.nes` 為 256 KiB PRG、256 KiB CHR RAM、MMC3／NES 2.0；SHA-256 `2e58b5328997cbec5cd69f74cea479aa663dd3a3457370a885735c1d76fde9a1`。[Lua](../scripts/mesen_mmc3_probe.lua) 直接 assert 真正 PPU readback、實體 CHR bytes 及 bank windows，全部成功才寫完成標記。Mesen 實測：
  - mode 0 的 `$8000/$A000/$C000/$E000`：`04 05 1E 1F`；mode 1：`1E 05 04 1F`。
  - 實體 CHR `$20000/$00000/$3FC00` 與 PPU buffered readback 同為 `55 AA C3`，沒有把 `$20000` 或最高 1 KiB bank 當成地址截斷後的低頁。
  - 經新 native-compatible frontend 選 PRG 5 後：`1E 0A 0B 1F`；兩個 4 KiB CHR 半頁映到八個 1 KiB markers：`34 35 36 37 78 79 7A 7B`；vertical／horizontal nametable 寫讀：`55 AA CC CC`，錯誤狀態 `00`。
- 採用的候選 layout 改為 **MMC3 mode 1**：保留原固定 `$8000–$9FFF`，將原固定 `$A000–$BFFF` 移至 `$E000–$FFFF`，原 switchable `$C000–$FFFF` 移至 `$A000–$DFFF`，低／高 8 KiB 分別用 R7／R6。這是比整個 16 KiB 對調更少改動的方案，不代表已移好所有指標。僅短路線中已有 **325** 個 ROM 讀取／呼叫／間接向量 operands 可保持原 `$8000–$9FFF` 地址。已觀察路線沒有跨新固定邊界的 relative branch／absolute-indexed base，但分析器仍會明確標出該種 branch。
- [156-byte adapter](../asm/mmc3_mapper.asm) 放 `$6260–$62FB`，接在既有 32×3-byte CHR descriptors `$6200–$625F` 後；暫存／明確錯誤碼在 `$62FE/$62FF`。沒有佔用已被標題、片頭及對白 staging 使用的 `$6E00`，亦不覆寫 `$6700` descriptors 或 `$7000` indexed-story 程式。此 adapter **尚未安裝到驗收版 ROM**；現有 bootstrap 仍只複製原 96-byte descriptor table，真正 port 必須另載 adapter。
- Adapter 支援原版實測的 control `$1A/$1B`、32 個 CHR 頁及原生 PRG bank 0–7。CPU 測試逐一對原 `$83FD` 核對 A/X/Y/P/SP、整個 2 KiB internal RAM（包括 `$93/$9F`）及 busy early-return；不是只比畫面。原版的 single-screen／其他 PRG mode 或關閉 PRG RAM 不能用此 layout 直接代替，會寫 `$62FF=$E1` 並停住，不會悄悄當成 horizontal。不是 cycle-equivalent 保證，NMI／音樂／DPCM 及新 bank-write timing 仍待真正遊戲 port 驗證。
- 新 [CDL wrapper](../scripts/mesen_cdl.lua) 配合 [runner](../scripts/run_mesen.ps1) 的可選 `-LuaScript`，沒有修改舊 `mesen_trace.lua` 或其 hash。它保存真正載入執行的 base-script bytes、0-based `getCdlData(nesPrgRom)` 及真正 `exec` callback 的 physical-offset／CPU-PC 配對。Mesen 的 code/data flags 為 `01/02/04/08 = code/data/jump/subroutine`；**execCount 連 operand fetch 都會計**，自製 `LDX #$FF` 的 opcode 及 operand counter 都是 1，因此不能把該 counter 冒認為 instruction-start map。
- 原版短路線為 13 actions／14 PNG；加上全範圍 exec observer 後 **14 張 PNG 全部逐 byte 等於舊原版路線**，base-script SHA-256 仍為 `3a6bd05a98ece1714424448a04aebf5093001b80461dbbd983c853d007127b25`，記錄耗時 49.336 秒。另以同一原版、純 controller 輸入跑 230 actions／231 snapshots，耗時 555.085 秒；沒有注入時計、賽程或 RNG。這是原版長路線 coverage，不冒認與舊 CHR-RAM 路線在每張圖發生同一亂數事件。兩條原版路線的 PRG-RAM read/write/execute observer 均無存取，control 值分別為 `$1A/$1B`；長路線為 1／4 次。
- [Inventory](../scripts/mmc3_inventory.py) 合併兩條 native 路線後，確認 **10,707 個 instruction starts／22,128 個 code bytes**，但 **bank 4 完全未觀察**。目前仍有 **250 個未定型 high-immediate、324 個 indirect reads、85 個 indirect writes**，以及 data pointer tables、RAM 執行模板和未走到的路徑；報告明確 `rom_written=false`、`global_coverage_verified=false`，不產生修改 ROM。
- 嚴格解析也實際揭露 native overlapping code：`$AA60 BIT $06A0` 與 `$AA61 LDY #$06` 均真正執行，不能按連續 CDL code bytes 單一路線反組譯。另一處 `$AB57 BIT $AF69` 與 `$AB58 ADC #$AF` 共用 bytes，盲改前者的 ROM operand 會同時破壞後者 immediate。分析器保留兩個真正入口並列出 shared operands，沒有硬把原程式判成壞碼或自動改掉。
- **19 個相關 CPU／圖形／inventory 測試通過（6.399 秒）**，包含上述重疊、mapper write 與 ROM read 的分類、缺漏／不一致證據、跨 window branch、完整 frontend register/flags、兩個 CHR 半頁、mirroring 及明確拒絕不支援模式。這些是新增分析／adapter 的驗證，不等同整隻遊戲的 MMC3 已可玩。

```powershell
& .\build\.venv\Scripts\python.exe scripts\build_mmc3_probe.py
& .\scripts\run_mesen.ps1 -Rom 'build\MMC3_mapper_probe.nes' -Output 'build\qa-mmc3-mapper-probe' -Actions 'Wait:1' -LuaScript 'scripts\mesen_mmc3_probe.lua' -EmulatorTimeoutSeconds 30
$env:CT1_CDL_BASE_SCRIPT = (Resolve-Path -LiteralPath 'scripts\mesen_trace.lua').Path
# Native captures must use the original ROM and separate output folders.
# Replay the desired recorded actions with -LuaScript 'scripts\mesen_cdl.lua'.
& .\build\.venv\Scripts\python.exe scripts\mmc3_inventory.py build\qa-mmc3-cdl-native-story-opcodes build\qa-mmc3-cdl-native-long
& .\build\.venv\Scripts\python.exe -m unittest discover -s tests -p test_chr_ram.py -v
```

### MMC3 日文遊戲原型：已冷啟動，尚未通過遊玩驗收

- 新增 [native builder](../scripts/build_mmc3_native.py)、[bootstrap](../asm/mmc3_native_boot.asm) 及 [execution guard](../scripts/mesen_mmc3_native.lua)。獨立輸出 `Captain_Tsubasa_MMC3_native_experiment.nes`：512 KiB PRG、原有 128 KiB **CHR ROM**，不是最終 CHR RAM，也沒有把港化補丁合進去。最新 hash、指標改動及仍未完成項寫在 `build\mmc3_native_report.json`，明確保留 `global_coverage_verified=false`；不覆寫 `0053F93C` 發行候選。
- Bootstrap 從獨立 bank 複製整個 `$6200` page，包括 `$6260` adapter，然後從固定 ROM／WRAM 安全切走 bootstrap bank；不能在自己已切走的 `$A000` 繼續取指。共用 trace 的 physical `$009B` boot hook 在此原型對應最後 fixed bank，僅由原型 wrapper 調整，沒有改舊 `mesen_trace.lua`，昂貴的原版 CDL 證據仍有效。
- 原型最初重用實際 10,707 個 opcode starts，補正常 command 路線及明示 RNG fixture 後增至 **10,725**，拒絕未審核重疊 operand；只有原版 `$AB48–$AB60` **整段完全相符**才允許保留 `$AB57 BIT $AF69`，避免破壞共享的 `ADC #$AF`。CPU 測試更換該讀取值及多組 A／flags／`$5F`，核對完整結果。另對全部 128 個 bank／entry 組合驗 `$84D2` 計算的入口 `$C000→$A000`。
- 原版有不在 absolute operand 內的 computed pointers：已分別核對 `$B96F→$F96F` 固定 palette base 及 bank-5 `$E849→$C849` palette base，25／13 組實際 CPU 呼叫的 palette writes、暫存器及 flags 相同，只有 pointer representation 按新 layout 改動。沒有把 250 個 high-immediate 一律當成地址。
- [指標 observer](../scripts/mesen_pointer_calls.lua) 直接記錄已知 consumer 讀取的 **PRG word 位置／consumer／原值**，包括 inline jump table、indexed data table、bank-6 的內嵌文字指標及字串替代查表。只接受完整、連續的 PRG word；失敗會記錄原因及非零退出。Builder 核對原版 ROM、observer、實際 base-script snapshot 及完成標記，拒絕來源值不符或不明 consumer。擴充 observer 後另錄 `qa-mmc3-pointers-v2-native-short`／`long`，不改舊 capture 的 manifest 充數。早期兩種 consumer 的原版觀測已證明 14／14 及 231／231 PNG 逐 byte 相同。
- 音樂確實有另一層資料結構，不能由 bank 編號猜：bank 1 `$DB00` 附近實際寫 APU `$4000–$4015`。按原版 handler 的 operand 長度解析 66 個 song slots／61 個不重複 header、153 個 stream roots、5,590 個 VM opcode starts，定型 521 個音樂指標 word，其中 215 個是 `E8/E9` 內嵌 jump／call。全部這類指標用原版 6502 handler 核對 stream、return state、stack residue 及 RAM；沒有關掉音樂來掩蓋搬址問題。
- 同時新增真正的 [bank-5 對白目錄](../text/raw/bank5_dialogue.json)：`$F2B2` 的 63 組一基索引，**180 條 record／147 段不重複文字 payload**。每條是 PPU low／high-flags／CPU text pointer；high 的低六位為零時是兩 byte 終結，不是另一個文字指標。允許跨組共用字串，不把共用資料誤認為損壞。來源、table extent、邊界、長度及 consumer 均有 guard；全部 record 執行原版 `$E515/$E52E` 讀取流程及兩行 glyph 輸出測試通過。這是抽取／解碼，`zh_hk` 仍空白，**不是新增 180 條中文**。
- 已按 consumer 定型原 intro graphics、音樂、bank-5 scene image、bank-6 PPU RLE 及 scene descriptor 等資料家族；PPU addresses、palette bytes、音符及圖像 tile 值不作 CPU relocation。早期原型前三張 intro／轉標題快照已與原版逐像素相同，但後續仍曾出現畫面錯誤及文字 buffer 越界。現在會在 `$03CA` 被寫成超出八項 dispatch table 的值時記錄第一個 producer、最近 64 個 opcode 及 2 KiB RAM，不會把「Lua 跑完／只執行已知 opcode」當成遊戲正確。
- 最新 `test_chr_ram.py` 共 **56 項通過**，包括實際 CPU reader／dispatcher、完整 internal RAM、暫存器及 flags 對照；文字抽取類別另有 16 項通過。不是全遊戲驗收。bank 4 未觀察路徑、未定型指標／high-immediate、全局中文字庫整合及全局繁中仍未完成。
- bank-5 另外定型 opening portrait 的 `F00A–F016` pointer table（7 entry）、scene image packet `E992`、sprite packet alias（`D71C/D729` 的 cursor），以及 scene-script／choice/statistics packet。先前把 `C080` 當成單純「未觀察分支」並不準確：後續 source/native producer 對照證明 sprite 根表、背景 packet 及 actor 資料指標漏搬會先污染狀態，再跳進合法但錯誤的 handler。**沒有放寬 execution guard**；修上游 producer 後，`AA97`、`C17B`、`C023` 及 `A206` 等停止亦隨之消失。
- 新增的靜態資料家族（以下均為原版 bank／CPU address）：bank 1 `$D75C` 的 16 個背景 row RLE roots；bank 3 `$C4ED–$C63A` 的 167 個 sprite roots，連五／九方向表及 stream jumps 共 658 個 data words，加 `$C070` 的 8 個 dispatcher words；bank 5 `$C0BF` 的 18 個 phase handlers、`$C4FC` 147／`$CB9B` 63／`$CE3B` 12／`$CEDE` 20 個 actor resource words。後者保留 parameter packets 及 frame streams，沒有停用精靈。
- bank 2 背景的 `$CAC8–$D857` 是 **62 scenes × 28 metatiles = 1,736 個 pointer words**，不是一般 tile 值；targets 為 `$D858–$F078` 的 16-byte aligned blocks。`$CAC8` map base、`$D858` tile base 及 `$F088` attribute base 的 computed high operands 必須一起搬，實際 CPU 測試核對所有 tile／attribute calculations。另有 `$C064` 四項 phase dispatcher、`$F586` 22／`$F33C` 5 個 UI packet roots。
- 比賽框／文字另有 bank 2 `$F7D2` 的 20 個矩形 packet roots、`$F8A8` 的 **46 個文字 stream roots**，及 `$C69B` 的 **28 個 E4–FF control handlers**。46 個實際 stream header reads 及全部 control dispatch 經 source/native CPU 等價測試；沒有略過控制碼或用清空文字繞過搬址。這些文字路徑仍需抽取／翻譯／中文回寫，修指標本身不是漢化。
- 新的 [比賽文字 observer](../scripts/mesen_match_text_pointers.lua) 獨立觀測 fixed `$B67B`（PRG `$0367B`）的 `$27/$28+Y` pointer consumer，不改舊昂貴 capture 的 producer。短／長原版 captures 分別記錄 4／68 個 words，且 **14/14、231/231 PNG byte-identical**；builder 核對 provenance 後合併為 68 個 runtime match-text words。另保留 327 個既有 runtime words 及 91 個 graphics words（其中 25 個 packed）。
- 修完 overlay 的該輪原型 SHA-256 `fcf8f7740cce82e42f0e783f17da4cbd79f20b857d396371bf8ff1fa54965eea`，共 **5,129 個 typed pointer words**。`qa-mmc3-native-match-overlay-text` 已跑完 14 張短路線，無 guard bypass；00–04、06、10 PNG 完全相同，05、07–09 只差 y=128，11–12 雖有可見時序差異，但 frame-end **整份 PPU dump 完全相同**。13 的 pattern tables 現已相同，但場上球員／文字／palette 狀態仍不同；不能聲稱逐幀 parity、整局可玩驗收或全局繁中完成。長路線必須另行驗證，不沿用原版 observer 的 231/231 結果冒充原型結果。
- 後續長路線揭示 bank 3 `$FD68–$FDBF` 的 **44 個 player shot-list roots** 仍未搬：舊 `$FDC0` 被讀成 fixed-bank bytes，產生不存在的 shot ID，錯入 `$C459`。現已搬址並以全部 44 種 player type 的實際 CPU reader、count 及完整 shot-ID list 核對；typed words 增至 **5,173**。`qa-mmc3-native-player-shots-long` 取得 76 張快照後，停於 source fixed `$9A9D`，不是長路線通過。
- `$9A9D` 前的 `$9A96` 讀取 `$05BB`，該 byte 的 producer 是 `$82B7 ADC`／`$82BA STA` 及 `$82C5 ROR` 的亂數更新路徑；低於 8 時執行三個額外指令。為免把亂數罕見路徑直接加入 guard，新增獨立 [原版 RNG branch fixture](../scripts/mesen_cdl_rng_fixture.lua)：只在原版 physical `$01A96` 第一次執行時把 `$05BB` 設為 `$06`，記錄原值及 fixture 值。此 capture **有改 RAM，不是未改動的自然路線，也不作畫面 parity 證據**。Inventory 必須同時核對獨立 producer hash、原 CDL wrapper snapshot、base script、原 ROM、完成 manifest 及恰好一項 fixture log；既有原版 captures 不需重錄，遊戲原型沒有新增亂數強制碼。
- `qa-mmc3-cdl-native-low-rng-fixture` 已完成，記錄原 `$E2→$06`，原版真實執行 `$9A9D/$9AA0/$9AA2`。連同正常 `qa-mmc3-cdl-native-down-commands` 合併後的 CHR-ROM baseline hash 為 `b9e14c678eb45a22cbd97610cd4db905d3b8a58fceef8b1ad2704b4c76363463`；current report 保留未驗收標示。Guard 的最近 64 項紀錄改為儲存數字、失敗時才格式化，仍逐 opcode 檢查，沒有刪掉任何檢查條件。
- 隨後 `qa-mmc3-native-chrram-expanded-long` 取得 **124 張快照**，在 `$8F9B` 停止；最新建置的前 14 張仍與 CHR-RAM 短路線 14/14 相同。RAM 實證為 player record `$0499`、體力 **13**、消耗 **40**、action 3、modifier 1：這次是正常體力不足分支，不是把損壞指標當合法新路徑。
- 此分支另列為**靜態 bytes＋原版 CPU 邊界回歸審核**，不冒稱 CDL 覆蓋：builder 對 `$8F9B–$8FAE` 全部 20 bytes 做 exact signature，定型 10 個精確 instruction starts，再與原 inventory 共同重新檢查 instruction overlap；新 `JSR $ADEC` 必須搬成 `$EDEC`。測試實跑 8 組體力 × 5 組消耗 × 5 種 action（200 cases），核對全部 RAM／registers／flags／stack，涵蓋 13<40、零、等值、正餘額、低體力歸零及 `$38` event dispatch。Report 分開記錄 10,725 observed views 與 10 reviewed views；不是允許整段未審核 ROM 執行。
- 體力歸零後另走 `$9A73/$9A75 LSR $6E`：只有 `$05E3=0`、action `$05E7=3`，且原版 `$86A0` 讀取 player record 的兩 byte 體力均為零時才把 stat 除四。新增 224 組實際 CPU predicate／flags 對照，核對所有 RAM／registers／stack；兩指令做獨立 exact-byte signature。其後動畫使用 sprite `$80`，合法落在 167 個 roots 範圍內，需 bank 3 `$C023 INC $32` 的 root-table page carry；這次已有全部 167 roots 的 CPU 實測，不同於早前錯誤 actor ID 導致的假路徑。僅將這一條 exact-byte 指令另列審核，沒有允許整個 bank 執行。
- 最終 report 為 **10,725 observed＋13 reviewed views**。CHR-ROM baseline 更新為 `fe15c966a967670f84eee553fe5188be1c3d57b4d06c115a830a450c6dca44c2`，與 CHR-RAM 版使用相同 relocated code；兩版 hash 不同，不能混用 report。
- 新增 [46 個 overlay streams 原文目錄](../text/raw/match_overlays.json)，包含 descriptor、逐 byte 原文、escaped controls 及 FC 的一 byte operand；不是把每個 FF 都當終結，真正終結為 `FF FF`。新增測試讓全部 46 條執行原版 `$C66B` VM 至真正 return，逐項比對 literals、controls、operands 及完整 byte coverage；無未解碼 glyph。原有三個 prompt 仍保留原 IDs，這個較完整目錄的 `zh_hk` 仍空白。

### MMC3 / CHR-RAM 原型：原圖已實際載入，尚未接全局中文字庫

- `--chr-ram` 獨立輸出 `Captain_Tsubasa_MMC3_native_chr_ram_experiment.nes` 及 `mmc3_native_chr_ram_report.json`，不覆寫 CHR-ROM 原型或 `0053F93C`。NES 2.0 header 指定 mapper 4、512 KiB PRG、**256 KiB CHR RAM、零 CHR ROM**；不能只改 header 而不載圖。
- [Loader](../asm/mmc3_chr_ram_boot.asm) 在 PPU disabled 時等兩次 vblank，再從新增 PRG banks 9–16 搬全部原版 128 KiB 圖像；在 WRAM `$6300` 執行，避免切走 `$A000` 自己的 code。每次設定六個 CHR registers 對應 8 KiB，先還原 bootstrap PRG bank 才 RTS。只在首次進入原遊戲 `$809B` 之前允許自製 bootstrap／loader 執行，不放寬進遊戲後的 opcode guard。
- CPU 測試逐 byte 核對 128 KiB 原圖、額外 128 KiB sentinel 完全未變及返回的 PRG bank。Mesen `qa-mmc3-native-chrram-warmup-short` 完整 14 張短路線的 PNG **14/14 與先前 CHR-ROM 原型完全相同**，不是 14/14 與日版相同；實際 dump 的 **131,072 bytes physical CHR RAM 與原圖全部相同**。
- 上述已驗短路線的 CHR-RAM 原型 SHA-256 `3fdb20347a2a35a66d4232daf22a3e549a5a1bcf206a7b847851b2695c8339b1`；補實測 instruction evidence 的 124 張版本為 `ec4041c9198390901c9c96acab2e321aa17b8d2d7036c9067c7d60011ade1ae6`；最新體力分支修正建置為 `d15d3aacdac0a0b61f452b6e5d9311ad3a522328073b3d107660c51d0a880190`，長路線另驗。額外 CHR RAM 未有全局中文字庫／font-page 調度；仍是日文相容性研究，不能當成全局漢化發行。
- `qa-mmc3-native-chrram-sprite-carry-long` 已完成 **231 張快照**，無未審核 opcode／phase overrun／mapper rejection；前 14 張仍與 CHR-RAM 短路線完全相同，結束時 physical CHR-RAM 的 131,072 bytes 亦與原圖完全相同。**這仍不是遊玩通過**：後段多張黑屏／碎圖，RAM 時鐘在 124–230 長段維持 0:10，230 的場景與原版不同。原圖 preload 沒有被破壞，不代表 CHR 選頁、場景指標、動畫狀態或進度皆正確；根因尚待追查。不能以 `completed=true` 或通過 guard 代替畫面／進度驗收，更不能當作全局繁中成品。

```powershell
# Preserve the original ROM and replay each existing original-route manifest with the current observer.
$env:CT1_CDL_BASE_SCRIPT = (Resolve-Path -LiteralPath 'scripts\mesen_trace.lua').Path
$route = Get-Content -Raw 'build\qa-mmc3-cdl-native-story-opcodes\trace_manifest.json' | ConvertFrom-Json
& .\scripts\run_mesen.ps1 -Output 'build\qa-mmc3-pointers-v2-native-short' -Actions $route.actions -WaitForGameBoot:([bool]$route.wait_for_game_boot) -LuaScript 'scripts\mesen_pointer_calls.lua' -EmulatorTimeoutSeconds 180
$route = Get-Content -Raw 'build\qa-mmc3-cdl-native-long\trace_manifest.json' | ConvertFrom-Json
& .\scripts\run_mesen.ps1 -Output 'build\qa-mmc3-pointers-v2-native-long' -Actions $route.actions -WaitForGameBoot:([bool]$route.wait_for_game_boot) -LuaScript 'scripts\mesen_pointer_calls.lua' -EmulatorTimeoutSeconds 600
# Additional CDL captures below include a normal command route and an explicitly RAM-modified RNG fixture.
& .\build\.venv\Scripts\python.exe scripts\build_mmc3_native.py build\qa-mmc3-cdl-native-story-opcodes build\qa-mmc3-cdl-native-long build\qa-mmc3-cdl-native-down-commands build\qa-mmc3-cdl-native-low-rng-fixture --pointer-traces build\qa-mmc3-pointers-v2-native-short build\qa-mmc3-pointers-v2-native-long --graphics-pointer-traces build\qa-mmc3-graphics-pointers-short build\qa-mmc3-graphics-pointers-long --match-text-pointer-traces build\qa-mmc3-match-text-pointers-short build\qa-mmc3-match-text-pointers-long
$env:CT1_MMC3_OPCODE_GUARD = (Resolve-Path -LiteralPath 'build\mmc3_native_guard.tsv').Path
$route = Get-Content -Raw 'build\qa-mmc3-cdl-native-story-opcodes\trace_manifest.json' | ConvertFrom-Json
# Use a fresh output folder for each replay; preserve existing evidence.
& .\scripts\run_mesen.ps1 -Rom 'build\Captain_Tsubasa_MMC3_native_experiment.nes' -Output 'build\qa-mmc3-native-check-next' -Actions $route.actions -WaitForGameBoot -LuaScript 'scripts\mesen_mmc3_native.lua' -EmulatorTimeoutSeconds 180
# Add --chr-ram to the same builder command for the separate graphics-RAM prototype.
# Replay it with -DumpChrRam to save final.chr-ram for all-byte verification.
```

## 尚未完成

全劇情／選單抽取與翻譯、所有球員及比賽中姓名、中文控制碼及長度檢查、全遊戲字庫調度、MMC3 長路線／全路徑遷移、全章節與實機回歸都未完成。CHR RAM 原圖 preload 已另行驗證，但未等於中文字庫整合。唔應該由字庫清單推算遊戲碼表，亦唔應該單改 header 當成 mapper 遷移。今次已確認譯名；各球員是否出場及所屬記錄仍按 ROM 證據獨立核對。

已逐頁比較原版 32 個 4 KiB CHR 頁，全部內容不同，無法直接靠合併完全重複頁騰位；呢個唔代表已證明每一頁全遊戲都會用。目前未有驗證過可安全替換嘅整頁，以上十個暫用 tile 亦不足以擴展成完整中文字庫。完整版本因此仍卡喺全字庫調度／其他讀字路徑及 mapper 改造，唔係等用戶批准一個已完成嘅版本。

分發只用測試補丁及授權／說明，唔打包原版或修改 ROM。[測試版說明](name_poc_readme.txt) 清楚標示限制；涉及 Ark Pixel 衍生字形嘅包附上原版 OFL 版權及授權文字。
