"use client";

import { Bell, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "./client";
import styles from "./reminders.module.css";

type Preview = {
  today: string; enabled: boolean; linked: boolean; participates: boolean;
  daily: string | null; weekly: string | null;
};

export default function Reminders() {
  const [data, setData] = useState<Preview>();
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setError("");
    api<Preview>("/reminders").then(result => {
      if (active) setData(result);
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [refresh]);

  async function update(action: "link" | "confirm" | "unlink") {
    setBusy(true);
    setError("");
    try {
      if (action === "link") {
        const result = await api<{ url: string }>("/reminders/link", "POST");
        setUrl(result.url);
      } else {
        const result = await api<{ linked: boolean }>(`/reminders/${action}`, "POST");
        setData(current => current && { ...current, linked: result.linked });
        setUrl("");
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="card" aria-busy={busy}>
    <div className="between">
      <h2><Bell size={19}/>Telegram 提醒</h2>
      {data && <span role="status" className={`badge ${data.linked ? "soon" : ""}`}>
        {data.linked ? "已連接" : data.enabled ? "未連接" : "只供預覽"}
      </span>}
    </div>
    {!data && !error && <p className="sub">載入提醒中…</p>}
    {data && <>
      <p className="sub">按你而家嘅紀錄預覽 · 香港時間 {data.today}</p>
      <div className={styles.preview}>
        <strong>每日朝早 · 跟進</strong>
        <p>{data.daily ?? "今日冇到期或者逾期個案，唔會發送提醒。"}</p>
      </div>
      {data.participates && <div className={styles.preview}>
        <strong>星期日晚 · 打卡</strong>
        <p>{data.weekly ?? "今個星期已經達標，唔會發送提醒。"}</p>
      </div>}
      <p className="sub">{!data.enabled ? "呢個環境未開放發送 Telegram 提醒。"
        : "連接後，提醒會傳去你嘅 Telegram 私人對話，唔會包括客戶姓名或筆記。"}</p>
      {data.linked
        ? <button type="button" className="lightBtn" disabled={busy} onClick={() => update("unlink")}>解除連接</button>
        : data.enabled && <>
          {url && <p className="sub">開啟 Telegram 撳「Start」，再返嚟確認。連結 10 分鐘內有效，請勿轉發。</p>}
          <div className={styles.actions}>
            {url && <>
              <a className="lightBtn" href={url} target="_blank" rel="noopener noreferrer">
                開啟 Telegram <ExternalLink size={15}/>
              </a>
              <button type="button" className="btn" disabled={busy} onClick={() => update("confirm")}>確認連接</button>
            </>}
            <button type="button" className={url ? "link" : "btn"} disabled={busy} onClick={() => update("link")}>
              {url ? "重新產生連結" : "連接 Telegram"}
            </button>
          </div>
        </>}
    </>}
    {error && <p role="alert">{error} <button className="link" type="button" disabled={busy}
      onClick={() => { setUrl(""); setRefresh(n => n + 1); }}>重新載入</button></p>}
  </section>;
}
