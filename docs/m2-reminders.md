# M+2 · Telegram 私人提醒

預設只供預覽。喺「設定」睇到嘅內容來自登入者本人嘅 PostgreSQL 紀錄，唔會發訊息。
唔讀舊版 Sheets、Streamlit 設定、`TELEGRAM_BOT_TOKEN` 或舊版綁定，亦唔會啟動排程。

## 提醒規則（香港時間）

- 每朝：只計未完成（`open`）、今日到期或已逾期嘅個案。冇就唔發。
- 星期日晚：由星期一至當日，計 `points` 非空嘅活動次數，唔係分數總和。
  達到 `WEEKLY_MIN_ACTS`、Leader 同暫免打卡成員（包括 KK、Bella、Royce）都唔發。
  平日預覽按目前進度計算，排程只喺星期日處理週報。
- 只處理已連接、有效、毋須先改密碼嘅 Member 或 Leader。通知冇客戶姓名、備註或連結；
  每週提醒會有本人嘅 M+2 登入名。

## 正式環境啟用（須另行批准）

1. 用 `python -m m2_api.db` 喺指定 `M2_DATABASE_URL` 安裝或更新 schema，包含可重跑嘅
   `reminders.sql`。唔好將測試庫用作正式庫。
2. 用專屬私人提醒 bot，唔好共用 webhook、舊排程或其他 `getUpdates` 程序。
   只喺正式 API 同排程程序嘅伺服器秘密設定加入 `M2_TELEGRAM_BOT_TOKEN`。
   唔好放喺前端、命令列或日誌。設定 `M2_STAGING_DATABASE_URL` 或 `M2_LOCAL_HTTP=1`
   會停用連接同發送，即使有 token 都一樣。
3. 成員自行撳「連接 Telegram」→「開啟 Telegram」→ 喺私人對話撳 Start → 返嚟「確認連接」。
   一次性連結 10 分鐘有效，重發即取代舊連結，唔好轉發。確認只檢查最近 100 個更新；
   如訊息太多或連結過期，請重新產生連結再試。唔會發測試或確認訊息。
   同一個 Telegram 私人對話只可連接一個帳戶。正式環境「解除連接」會刪除待確認資料及
   chat ID，唔影響已經提交嘅訊息；停用 token 後仍然可以解除。
4. 先喺倉庫根目錄試算，兩個命令預設都唔會連接 Telegram、寫發送紀錄或列出個人資料：

   ```sh
   python -m m2_api.reminders daily
   python -m m2_api.reminders weekly --dry-run
   ```

5. 獲批後先由外部排程器喺相同命令加 `--send`（取代 `--dry-run`）。建議香港每日 08:30
   同星期日 18:00，即 UTC `30 0 * * *` 同 `0 10 * * 0`。時間由排程器控制。
   新舊系統唔會互相去重，正式切換前先核對舊排程安排。停用發送請停排程並移除 token。

輸出只有日期、類型、試算標記同計數。`eligible` 係本次可嘗試數，`duplicate` 係已有紀錄，
`sent` 係 Telegram 已接受，`errors` 非零會以失敗狀態退出。發送前先按帳戶、類型同香港日期
提交唯一紀錄，並行執行、重跑或重新連接都唔會重發。逾時、程序中斷可能令當次漏發；
`error` 或 `claimed` 唔代表收件人一定冇收到，唔好自動清除紀錄重試。
資料庫及備份包含私人 chat ID，須限制存取；勿記錄 HTTP 內容、出站 URL 或 SQL 參數。
