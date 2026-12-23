FC《足球小將》香港繁中姓名渲染測試版

重要：呢個唔係完整漢化版，亦未驗證全遊戲安全性。

內容
- 只將賽前球員名單中「つばさ」改成原譯名表確認嘅「戴志偉」。
- 名單左邊及右上角姓名欄均會改名。
- 其他球員、劇情、選單及比賽中嘅文字仍然係日文。
- 原版 Mapper 1（MMC1）不變，未做 MMC3／CHR RAM 遷移。

套用
1. 自備原版 Captain Tsubasa (Japan).nes，保留備份。
2. 連 iNES header 嘅原版 SHA-1 必須為：
   6ab664136f99766b209a41c0f41413f65e95dbb8
3. 使用 Floating IPS（Flips）將 ct1_name_poc.bps 套用到原版嘅副本，
   輸出為另一個 .nes，唔好覆寫原版。
4. 用 NES 模擬器啟動新檔，進入賽前球員名單查看。
   唔需要、亦唔應該使用舊版 ROM 嘅即時存檔。

限制
- 測試版暫用 CHR 圖塊 0E/0F、71/72、74–77、D6/D7。原版喺所記錄
  流程無讀取過呢十塊，但其他場景仍可能用到；唔保證全程無破圖。
- verification_report.json 只記錄指定流程嘅抽樣截圖比較，唔係逐幀、
  全章節或實機測試，亦唔代表完整漢化已完成。
- 請勿當成最終遊玩版或完整中文版本發佈。

字形
本測試版使用 Ark Pixel 12px 香港字形；字形來源及版權聲明隨附於
OFL-Ark-Pixel.txt，按 SIL Open Font License 1.1 使用。
衍生字形測試名稱為 CT1 HK Name PoC，並非 Ark Pixel 原版字型。
原始字型：https://github.com/TakWolf/ark-pixel-font

工具
補丁格式為 BPS。包內無遊戲 ROM、模擬器或商用遊戲字庫。
Floating IPS：https://github.com/Sir-Walrus/Flips
