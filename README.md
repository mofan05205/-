# 二手機收購比價

每天自動抓取保衛站、Q哥、機刻救援的手機與平板收購價，
整理成 docs/data.json，由 docs/index.html 提供搜尋比價。

## 設定步驟
1. 在 GitHub 建一個新的 repository（名稱建議 used-price，必須是 Public）。
2. 上傳 scraper 資料夾、docs 資料夾、README.md。
3. 在網頁上新增檔案 .github/workflows/update.yml，貼上排程內容。
4. Settings → Actions → General → Workflow permissions → Read and write permissions → Save。
5. Actions → update-used-prices → Run workflow（只按一次），等綠勾勾。
6. Settings → Pages → Deploy from a branch → main → /docs → Save。
7. 網址：https://你的帳號.github.io/used-price/

## 狀態判讀
查詢頁最下方列出每個來源的筆數、抓取時間、站方標示的更新日期。
來源出現 ⚠ 表示該次抓取失敗（顯示的是舊資料）。

## 要修改的地方
- 新增來源／改網址：scraper/scrape.py 的 SOURCES
- 更新頻率：.github/workflows/update.yml 的 cron
