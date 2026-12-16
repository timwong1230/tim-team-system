# M+2 新工作台（P3）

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
- AI Tim 使用本機規則及個人紀錄，只提供建議。無外部模型、Telegram 通知或代打卡。
  計劃書、PDF、Drive、IRIS 匯入、帳戶管理等仍在原版，需另外登入。個案可儲存 HTTPS 計劃書連結。
- 匯入係一次性，**兩邊唔會同步**。FYC、MDRT 同帳戶初始狀態來自匯入快照；
  試算或標記成交唔會增加實收 FYC。原版之後嘅報表匯入、改密碼、停權亦唔會傳到新版。
  正式切換前要先落實持續更新業績、帳戶管理及現有自動化嘅安排。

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

## 正式環境準備（未執行）

1. 需要可執行 Node 同 Python 嘅環境，及獨立 PostgreSQL；Streamlit Community Cloud 本身唔會啟動呢兩個服務。
   只公開 HTTPS 前端，API 同資料庫留喺私有網絡。限制存取、啟用資料庫傳輸加密及備份、演練還原。
2. `M2_DATABASE_URL` 只設喺後端。用安裝帳戶執行 `python -m m2_api.db`，
   服務帳戶只授予所需表格讀寫權限。**唔好執行 demo 或設定 `M2_LOCAL_HTTP`**。
   登入使用 HttpOnly、Secure cookie；閒置 30 分鐘或登入滿 12 小時需重新登入。
3. `M2_API_ORIGIN` 在 Next.js **編譯時**設定為受信任嘅內部 API 地址（不含 `/api`，
   預設 `http://127.0.0.1:8020`）。編譯需包含 `tt_core/data_files/harbour.svg`。
   代理須轉發 Cookie、Set-Cookie、X-M2 同 X-M2-Viewer，唔好快取 `/api` 或記錄私人內容。
4. 按[五張工作表遷移及匯出指引](m2-transfer.md)離線驗證、核對資料保留範圍，審核權限同數字。
   獲確認先暫停原版寫入、備份、完成匯入及對數。未對好唔好開放新版寫入。
   如新版已有新增或修改，回退前要先停寫及核對差異，報表 CSV 唔可以用嚟還原完整資料。
