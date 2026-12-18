# M+2 · 在保客戶冊（portal 匯入）

同事喺公司 portal 下載現有客戶／保單 CSV，上傳到工作台「在保客戶」後，系統會按顧問帳戶保存名單，支援：

1. **救命紙 PDF（A+B）**：緊急保單卡 + 四大保障有／無摘要  
2. **Upsell**：按產品名稱分類（醫療／危疾／人壽／意外），標出缺口  
3. **續保提醒**：`保費到期日` 未來 30 日內，預製 WhatsApp 訊息（同事自行發送）  
4. **生日提醒**：生日當日預製祝福 WhatsApp

其他公司保單唔喺 portal 檔入面，要同事自己同客戶溝通後再補（暫用手記／保障缺口工具）。

## Streamlit 舊站

選單 **🗂️ 在保客戶**（Member／Leader）。資料存 Google Sheets：`book_people`／`book_covers`／`book_log`。  
第一次匯入會自動建表；確認匯入會覆寫**該登入帳戶**嘅冊，唔影響其他同事。

## 匯入格式

預期欄位同 FWD portal 匯出一致（見 `templates/fwd_client_list_sample.csv`）：

`營業員編號,營業員名字,關係,英文姓名,中文姓名,性別,可直銷,出生日期,手提電話,電郵,保單編號,…,保障名稱,保障狀態,被保人,…,每期保費,附加保費`

- 一行 = 一項保障（同一保單可多行）  
- Excel 公式欄（例如 `="30947"`）會自動清乾淨  
- 每次「確認匯入」會**覆寫**該登入帳戶嘅在保客戶冊  

**唔好**把真實客戶 CSV 提交入 git 或公開測試站。

## API（需登入；訪客不可用）

- `POST /api/book/preview` — base64 CSV  
- `POST /api/book/confirm` — 套用預覽  
- `GET /api/book` — 名單、提醒、統計  
- `GET /api/book/people/{key}` — 詳情 + WhatsApp 草稿  
- `POST /api/book/people/{key}/lifesaver.pdf` — 救命紙  

Schema：`m2_api/client_book.sql`（`python -m m2_api.db` 會一齊安裝）。
