# M+2 正式切換演練（模擬資料已通過）

本文件記錄**本機模擬資料**完整遷移流程，以及之後用**全新 Render** 正式庫時要填嘅設定。  
**唔好**把真實客戶寫入 `m2-workspace-staging`／`m2_staging`。  
**唔好**用根目錄 `render.yaml`（嗰個係 Polar Lounge）。  
正式切換網址、暫停 Streamlit、開 Telegram／Drive／新聞／Gemini，都要另一次明確批准。

## 本機模擬演練結果（已跑通）

環境：本機 PostgreSQL、倉庫根目錄、`m2_api` 依賴已安裝。示範密碼只用於模擬帳戶。

```bash
# 準備兩個可丟棄空庫 + 私人目錄
export PGHOST=127.0.0.1   # 或你嘅本機 socket
createdb m2_rehearse_src
createdb m2_rehearse_bak
umask 077
mkdir -p /private/m2-cutover/snapshot

# 產生五份模擬 CSV（正式時改為你匯出嘅 Sheets）
python -c 'from pathlib import Path; from m2_api.demo import generate; generate(Path("/private/m2-cutover/snapshot"), "temporary-demo-password")'

# 1) 離線試算（唔連資料庫）
unset M2_STAGING_DATABASE_URL
python -m m2_api.transfer import /private/m2-cutover/snapshot
# 預期：dry run m2_users=… m2_cases=… m2_events=… m2_fyc=…

# 2) 安裝完整 schema（唔可以只跑 schema.sql）
export M2_DATABASE_URL=postgresql://127.0.0.1/m2_rehearse_src
python -m m2_api.db

# 3) 匯入 + 逐筆核對
python -m m2_api.transfer import /private/m2-cutover/snapshot --apply
python -m m2_api.transfer verify /private/m2-cutover/snapshot
# 預期：applied … / verified …

# 4) 受限報表（目錄必須「未存在」；唔含客戶姓名、密碼、備註）
python -m m2_api.transfer export /private/m2-cutover/reports-new

# 5) 備份 → 還原到另一空庫 → 再 verify
pg_dump -Fc -f /private/m2-cutover/pre-open.dump "$M2_DATABASE_URL"
pg_restore --exit-on-error --single-transaction -d postgresql://127.0.0.1/m2_rehearse_bak /private/m2-cutover/pre-open.dump
M2_DATABASE_URL=postgresql://127.0.0.1/m2_rehearse_bak python -m m2_api.transfer verify /private/m2-cutover/snapshot
```

模擬跑通時數量：`users=4`、`cases=7`、`events=9`、`fyc=3`；還原後再 `verify` 亦通過。  
有可選資源 CSV（優惠、表格索引、顧問代碼、教練文件、`team_sc`）時，dry-run／verify 會一齊顯示對應表。詳見 [m2-transfer.md](m2-transfer.md)。

### 本機 production 啟動煙測（模擬庫）

匯入通過後，用**同一模擬庫**起正式啟動器（唔設 staging／`M2_LOCAL_HTTP`）：

```bash
# 編譯時寫死 API 代理位址；本機端口被佔可改 8120
export M2_API_ORIGIN=http://127.0.0.1:8120
npm --prefix web ci --include=dev
npm --prefix web run build   # 唔好設 NEXT_PUBLIC_M2_STAGING=1

unset M2_STAGING_DATABASE_URL M2_STAGING_PASSWORD M2_LOCAL_HTTP
export M2_DATABASE_URL=postgresql://127.0.0.1/m2_rehearse_src
export M2_API_PORT=8120
export PORT=8050
python -m m2_api.production
# 另開終端：curl -fsS http://127.0.0.1:8050/healthz
```

預期：`/healthz` 回 `{"status":"ok"}`；首頁 200；`/api/session` 未登入時 401（代表 rewrite 已通）。  
本機演練已通過（API `8120`、Web `8050`，庫 `m2_rehearse_src`）。  
Render 正式站唔使改 `M2_API_PORT`（預設 8020）。本機 Secure cookie 喺純 HTTP 可能影響登入煙測，唔影響健康檢查同代理。

## 新 Render 正式庫（你開收費資源）

目標：**全新** Web + PostgreSQL，同測試站、Polar 完全分開。建議方案用收費 Postgres（有備份）；免費庫 30 日到期、無自動備份，唔適合正式。

### A. 喺 Render 手動開（推薦第一次）

1. Dashboard → **New → PostgreSQL**
   - Name：例如 `m2-postgres`
   - Database：例如 `m2`（**唔好**用 `m2_staging`）
   - Region：同 Web 一樣（例如 Singapore）
   - Plan：Starter 或以上（啟用備份）
   - 限制 IP／唔公開外網（只畀 Render 內網）
2. Dashboard → **New → Web Service**（連 `timwong1230/tim-team-system`，分支 `main`）
   - Name：例如 `m2-workspace`
   - Runtime：Python
   - **Blueprint Path／Root**：唔好揀 Polar 根目錄 `render.yaml`
   - Build：

     ```text
     python -m pip install -r m2_api/requirements.txt &&
     npm --prefix web ci --include=dev &&
     npm --prefix web run build
     ```

     （**唔好**設 `NEXT_PUBLIC_M2_STAGING=1`）
   - Start：

     ```text
     python -m m2_api.production
     ```

   - Health：`/healthz`
   - Auto-Deploy：建議先 **Off**，合併後手動 Deploy
3. Web 環境變數（只放後端）：
   - `PYTHON_VERSION=3.12.13`
   - `NODE_VERSION=22`
   - `NEXT_TELEMETRY_DISABLED=1`
   - `M2_DATABASE_URL` = 新 Postgres 嘅 **Internal** connection string  
     （**唔好**設 `M2_STAGING_DATABASE_URL` / `M2_STAGING_PASSWORD` / `M2_LOCAL_HTTP`）
4. 第一次部署只會起空 schema 健康檢查；**此時仍未匯入客戶**。Streamlit 繼續服務團隊。

### B. 用 Blueprint 檔（可選）

倉庫提供 `m2_api/render.production.yaml`（Web `starter` + Postgres `0.1c-256mb`，**會收費**）。  
New Blueprint → Path 填 **`m2_api/render.production.yaml`**，確認只會新增 `m2-workspace` 同 `m2-postgres`，收費方案無誤，先 Deploy。  
仍然**唔好**改測試站 Blueprint 或 Polar。

## 真實資料匯入（未批准切換前）

1. 團隊暫停 Sheets／Streamlit 寫入同排程，匯出一次一致快照到私人目錄（見 [m2-transfer.md](m2-transfer.md)）。
2. 喺可信任機器（唔係公開測試站）設定 `M2_DATABASE_URL` 指向**新正式庫**，然後：

   ```bash
   python -m m2_api.transfer import /private/snapshot          # dry-run 睇 counts
   python -m m2_api.db                                         # 若尚未安裝
   python -m m2_api.transfer import /private/snapshot --apply
   python -m m2_api.transfer verify /private/snapshot
   pg_dump -Fc -f /private/pre-open.dump "$M2_DATABASE_URL"
   ```

3. 用 Leader／Member 登入**未公開**嘅新站，抽查個案、FYC、打卡、權限。  
4. 對數通過後，先另開一步批准：**改正式網址、停舊站寫入、開外部服務**。

## 切換前核對清單

- [ ] 新庫名唔係 `m2_staging`；測試站密碼同正式帳戶分開
- [ ] dry-run／apply／verify 三步都成功；可選 CSV 有就一齊核對
- [ ] `pg_dump` 備份已落私人位置；還原演練至少做過一次
- [ ] YTD 覆蓋值、MDRT 年份、顧問代碼、Team SC、角色（Leader／Member）已人工抽查
- [ ] 未開 Telegram／Drive／新聞／Gemini，除非另有批准
- [ ] Polar Lounge 同 `m2-workspace-staging` 無被改動

未批准前：團隊繼續用原版 Streamlit；新 Render 只作匯入同對數。
