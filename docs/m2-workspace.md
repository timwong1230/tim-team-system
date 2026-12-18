# M+2 新工作台（P4 試用版）

呢個版本可以獨立試用，**合併程式唔會切換 Streamlit 網址，亦唔會搬動客戶資料**。
請先用模擬資料試，未完成對數前，團隊繼續以原版為準。

```
瀏覽器 → Next.js（web/）→ 同源 /api → FastAPI（m2_api/）→ PostgreSQL
                                          ↓
                                   tt_core 業務邏輯
```

- 首頁同時讀取個案摘要及業績。切換主要頁面、搜尋、篩選、MDRT 試算喺瀏覽器處理。
  開啟個案先載入保障資料、筆記及時間線；儲存後重新讀取摘要。跨裝置更新請按右上角重新整理，
  重新開啟個案再編輯。撞版本時唔會蓋過其他人已儲存嘅資料。網絡中斷時用原表格原內容重試，
  唔好重新開表格再提交。
- Member、Leader 只可查閱及修改自己嘅個案。Leader 額外睇到全部活躍成員嘅業績及跟進統計，
  冇其他人嘅客戶姓名或筆記。只適用於單一團隊。Guest 同停用帳戶唔開放。香港日期、星期一開始計一週。
- 手機底欄「更多」可開啟個人設定、準客戶名單、季度業績、龍虎榜、客戶工具同業務資源。
  桌面版從左邊選單進入，工具分頁按需載入。個案可儲存 HTTPS 計劃書連結。
- 匯入係一次性，**兩邊唔會同步**。FYC、MDRT 同帳戶初始狀態來自匯入快照；
  試算或標記成交唔會增加實收 FYC。原版之後嘅報表匯入、改密碼、停權亦唔會傳到新版。
  正式切換前先核對年度 YTD 覆蓋值、報表對應、帳戶角色及現有自動化。

## 已有 P3 測試站：更新及驗收

合併至 Render 連接嘅分支後，喺 **m2-workspace-staging → Manual Deploy → Deploy latest commit**。
毋須新增 Blueprint、重建資料庫或更改密碼。啟動會補上 P4 資料表同欄位，保留原有示範個案。
檢查 `/healthz`、登入後「測試版」提示及以下流程。失敗時保留資料庫，先查部署紀錄。

| 使用者 | 操作 | 應見結果 |
| --- | --- | --- |
| Tim | 新增模擬客戶 → 按年繳保費試算 FYC → 危疾應援保 20pay 輸入 10,000 | 示範 YTD 達標時預計 5,500，套用再儲存；重開有產品名及金額 |
| Tim | 準客戶名單 → 選年份季度 → 打卡 → 打卡紀錄 | 原個案、活動日期及積分一致；其他成員無法開啟私人檔案 |
| Tim | 客戶工具 → 計劃書、保障缺口、收支分析、醫療融資、保費融資 | 可試算、製作中文 PDF 及複製摘要；計劃書本身不自動存檔。盈聚只接受有文字層、符合指定計劃嘅美元 5 年供 PDF（最多 3 MB、80 頁） |
| Tim | 疾病核保、招募工具、季度優惠、常用表格、每日新聞、AI Tim | 可搜尋、比較及查閱；測試版只顯示示例新聞、使用本機教練。唔好分享真實資料 |
| Manager | 團隊業績、龍虎榜、團隊總覽、帳戶管理、系統狀態 | 可核對每週結算、更新 Team SC、管理額外測試帳戶；原有四個示範帳戶受保護 |
| Manager | 業績報告同步 → 上載測試 CSV → 預覽 → 確認 | 核對成員、月份及新舊金額，確認先寫入。月度只認已完成 MTD，MDRT 只認合資格 Credit，唔改 YTD 或手動 Team SC |

測試 CSV 可用標題 `Agent Name,MTD_Comp_FYC` 同下一行 `Mia,1234`。唔好上載真實報告、
客戶文件或團隊教材。經理上載嘅表格（最多 5 MB）同知識庫文字會留喺共用測試庫。
額外帳戶限 20 個；輪換部署密碼會登出所有人並停用額外帳戶，唔會清除其資料。

## 外部連接（只供另行批准嘅正式環境）

測試站唔會自動讀 Google Sheets、Drive、即時新聞或外部 AI，亦唔會向 Telegram 發訊息。
WhatsApp 屬用家手動開啟嘅分享操作，分享前請核對內容。以下均係後端設定，唔好加到測試站或前端：

- `M2_DRIVE_SERVICE_ACCOUNT_JSON`：獨立唯讀服務帳戶，只分享批准嘅資料夾。
  `M2_IRIS_DRIVE_FOLDER_ID`、`M2_MDRT_DRIVE_FOLDER_ID` 供經理手動讀取最新報告。
  「常用表格」另設資料夾，手動同步索引。直接上載嘅表格存喺 PostgreSQL，唔會寫返 Drive。
- `M2_NEWS_ENABLED=1`：讀新聞來源並按香港日期快取。`M2_GEMINI_API_KEY` 同可選 `M2_GEMINI_MODEL`：
  只限用家逐次同意嘅預設練習題，可能收費。私人問答及知識庫搜尋留喺本機，唔會代打卡。
- [Telegram 設定及預演](m2-reminders.md)：重新綁定、另設排程，預設只預覽。
  無自動移植舊 bot、Drive 背景同步或通知排程。切換前須分別驗收權限、配額及外部服務。

## 網上測試版（Render，獨立示範資料）

**只限試用，唔好輸入真實客戶資料或使用正式密碼。** 網址嘅登入頁可公開瀏覽，
資料須登入先可查閱。每個示範帳戶嘅紀錄跨裝置共用，唔好公開分享測試密碼。

1. 登入 [Render Blueprints](https://dashboard.render.com/blueprints)，揀 **New → Blueprint**，
   連接 `timwong1230/tim-team-system`，選擇包含測試設定嘅分支。
2. Blueprint Path 一定要填 **`m2_api/render.yaml`**。根目錄嘅 `render.yaml` 係另一個
   收費嘅 Polar 服務，**唔好用預設路徑**。唔需要改 Root Directory。
3. 在 Render 將 `M2_STAGING_PASSWORD` 設為獨立隨機密碼（16–128 字，頭尾無空格）。
   唔需要 Google、Drive、AI 金鑰、正式資料庫或其他環境變數。
4. 確認只會新增 `m2-workspace-staging` 同 `m2-postgres-staging`，兩項都係新加坡 **Free**，
   冇修改其他資源，先按 **Deploy Blueprint**。如有收費或已經用咗免費資料庫名額，請停低。
5. Web Service 顯示 Live 後開啟 Render 提供嘅 HTTPS 網址。登入 `Tim` 試客戶中心及打卡；
   登出後用 `Manager` 試團隊總覽，兩者用步驟 3 嘅密碼。測試版會有提示，冇原版工具連結。

測試版在編譯時設定 `NEXT_PUBLIC_M2_STAGING=1`，Next.js 靜態輸出至 `web/out`，
由 `python -m m2_api.staging` 同一程序提供網頁及原有 API。`/healthz` 檢查資料庫連線。
Blueprint 自動提供新建資料庫內網連線 `M2_STAGING_DATABASE_URL`，停用資料庫外部連線。
程式只接受 `m2_staging` 資料庫，用獨立 `m2_sandbox` schema。首次啟動一次過建立示範紀錄；
重啟保留變更。更換密碼後重新部署會撤銷舊登入。禁止同時設定 `M2_DATABASE_URL` 或 `M2_LOCAL_HTTP`。

自動部署已關閉，程式更新需手動部署。按 [Render 免費方案限制](https://render.com/docs/free)，
閒置後首次開啟有機會較慢，每個 workspace 只有一個免費資料庫名額，資料庫建立後 30 日到期、無備份。
唔好將測試庫升格做正式庫。

## 本機試用（Bash）

需要 Python 3.12、Node.js 22、PostgreSQL 16（已啟動），以下假設本機 PostgreSQL 使用者可透過
`127.0.0.1` 連接，並可建立獨立資料庫。憑證用本機 PostgreSQL 設定或秘密管理器提供，唔好提交入 Git。
由倉庫根目錄執行：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r m2_api/requirements.txt
createdb -h 127.0.0.1 m2demo
export M2_DATABASE_URL=postgresql://127.0.0.1/m2demo
python -m m2_api.db
read -rs -p "設定臨時示範密碼（至少 12 字）: " M2_DEMO_PASSWORD
export M2_DEMO_PASSWORD
python -m m2_api.demo
unset M2_DEMO_PASSWORD
M2_LOCAL_HTTP=1 python -m uvicorn m2_api.app:app --host 127.0.0.1 --port 8020
```

`demo` 只接受本機空白 `m2demo`，透過五份模擬 CSV 建立 Tim、Mia、Ken 同 Manager。
已有資料時唔好重跑。另一個終端由倉庫根目錄執行：

```bash
npm --prefix web ci
npm --prefix web run build
npm --prefix web run typecheck
npm --prefix web run start -- -H 127.0.0.1 -p 3020
```

開啟 <http://127.0.0.1:3020>，用 Tim 試客戶中心、新增客戶、打卡；登出後用 Manager 試團隊總覽。
開發模式可改用 `npm --prefix web run dev -- -H 127.0.0.1 -p 3020`。

## 測試

```bash
source .venv/bin/activate
python -m pip install pytest httpx playwright
createdb -h 127.0.0.1 m2test
M2_TEST_DATABASE_URL=postgresql://127.0.0.1/m2test python -m pytest -q m2_api/tests
```

資料庫測試會建立及移除隨機 schema。唔提供 `M2_TEST_DATABASE_URL` 將跳過整合測試。
如需重跑 Chrome 端到端測試，先啟動上述兩個本機服務並安裝 Google Chrome 或
`python -m playwright install chromium`。用 `read -rs M2_DEMO_PASSWORD` 輸入示範密碼後
`export M2_DEMO_PASSWORD`，再執行 `python -m m2_api.browser_smoke`。每次會新增一個示例個案及一次打卡，
只適用於可棄置示範環境。CI 用獨立 PostgreSQL 服務，唔需要連接正式資料。

## 正式環境準備（未切換）

在保客戶（portal CSV 匯入、救命紙、續保／生日 WhatsApp 草稿）見 [m2-client-book.md](m2-client-book.md)。

模擬遷移演練、新 Render 正式庫填法，以及切換前核對清單見 [m2-cutover.md](m2-cutover.md)。  
**唔好**把測試站或 `m2_staging` 升格做正式庫；**唔好**用根目錄 Polar `render.yaml`。

1. 需要可執行 Node 同 Python 嘅環境，及**獨立收費** PostgreSQL（建議有備份）。
   Streamlit Community Cloud 本身唔會啟動呢兩個服務。只公開 HTTPS 前端。
2. `M2_DATABASE_URL` 只設喺後端。先 `python -m m2_api.db`，再用 [transfer](m2-transfer.md) 匯入。
   **唔好**執行 demo，**唔好**設 `M2_LOCAL_HTTP`／`M2_STAGING_*`。
   登入使用 HttpOnly、Secure cookie；閒置 30 分鐘或登入滿 12 小時需重新登入。
3. Render 正式 Web 可用 `python -m m2_api.production`（Next 對外、API 本機代理）。
   本機分拆時設 `M2_API_ORIGIN`（不含 `/api`，預設 `http://127.0.0.1:8020`）。
   編譯需包含 `tt_core/data_files/harbour.svg`。唔好快取 `/api` 或記錄私人內容。
4. 獲確認先暫停原版寫入、備份、完成匯入及 `verify`。未對好唔好開放新版寫入或改網址。
   如新版已有新增或修改，回退前要先停寫及核對差異，報表 CSV 唔可以用嚟還原完整資料。
