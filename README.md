# Épure Biostat｜生物統計工作室

原創精品風格的生物統計與科學繪圖網頁。所有使用者資料在瀏覽器記憶體中處理；不設伺服器、帳號或資料庫。首頁的光學儀器為原創概念插圖，不是實驗結果。`sample.csv` 完全為合成資料。

## 路線 A：本地測試 → GitHub → GitHub Pages

解壓縮後，在含有 `index.html` 的資料夾啟動 HTTP server：

```sh
python -m http.server 8000
```

若沒有 Python，可以使用 Node.js：

```sh
node serve.cjs
```

瀏覽器開啟 `http://localhost:8000`。不要直接雙擊 HTML，因為 Web Worker 及範例 CSV 需透過 HTTP 讀取。

將此資料夾內容（含 `.nojekyll`）推送至新的 GitHub repository `epure-biostat` 的 `main`，在 Settings → Pages → Build and deployment 設定 Deploy from a branch → main / (root) → Save。公開儲存庫只應放此程式與合成範例，不可放真實醫學研究資料。

## 使用方式

1. 讀取 CSV、TSV、TXT、JSON 或 Excel（.xlsx、.xls），第一列必須是欄名；Excel 可切換工作表。上限為 20 MB、10 萬列、200 欄，仍受裝置記憶體限制。
2. 檢閱數值／類別欄位、缺失格數與前八列。缺失值為空白、NA、N/A、NaN、NULL、null；數值欄的無限值亦視為缺失。預設僅對此次操作涉及的欄位做完整案例排除，不自動填補。數字型識別碼可作分組或類別欄位（類別數量有限制），請確認欄位意義。
3. 「清理與分組」：資料健檢（完整率、Little's MCAR、極端值、缺失代碼）、缺失值清理（刪除勾選欄位的缺失列，或自動插補）、連續變數分組（中位數、平均值、分位數、自訂、最佳切點）。清理結果另存為新資料表，原始資料保留；低組預設為 Cox 參考組。
4. 執行描述性統計、Welch 雙尾獨立樣本 t 檢定、等變異 One-way ANOVA、Pearson 卡方獨立性檢定（無 Yates 校正）或 Pearson 雙尾相關。顯著水準可選，能查看統計量、自由度、p 值、相關的效果指標、信賴區間或診斷提醒。
5. 設定 seaborn 盒鬚圖、散布圖、小提琴圖、直方圖或類別次數圖。可調色彩、字型與大小、圖尺寸、DPI、標題及座標軸。中文圖表字型請選自訂字型並上傳具有中文字形的 TTF / OTF（例如思源黑體）；未配置時可能有缺字，平台會提示。
6. 下載 PNG（150/300/600 DPI）與 SVG（文字轉路徑確保外觀可攜性）。圖表是否符合投稿規範，仍須依期刊要求核對。清除資料按鈕將終止 worker 並清理目前工作階段。

## 技術與限制

- Edition II 的光學主視覺為自製 SVG，Jost 字型採 SIL Open Font License（授權文件位於 `assets/JOST-LICENSE.txt`）；沒有引用其他品牌的商標或圖片。

- HTML/CSS/JavaScript、Web Worker；Pyodide 0.27.7 在瀏覽器執行 Python。
- SciPy 1.14.1、pandas 2.2.3、NumPy 2.0.2、Matplotlib 3.8.4、seaborn 0.13.2、openpyxl 3.1.5、xlrd 2.0.1。
- 第一次匯入會從 jsDelivr 與網站內附的固定版本 wheel下載科學運算環境，需網路且可能需要一段時間。檔案、字型及結果本身不經網路傳送；本網頁沒有遙測、外部分析 API 或儲存資料的程式。
- 統計工具供教學與研究，不是臨床決策工具。另提供 Table 1、雙因子／共變數／重複量數變異數分析、無母數與配對檢定、多變項迴歸、混合模型、Kaplan–Meier、Cox（含比例風險檢查）、DeLong ROC、一致性分析、樣本數計算與 20 多種 seaborn 圖形（`extra.py`、`extra.js`）。自動插補為單次插補，不反映插補不確定性。數據分析前須確認獨立性、分布及研究設計。
- 現代桌面及行動瀏覽器可嘗試，行動裝置記憶體較少，首次載入較慢。
