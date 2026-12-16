"use client";

import { useEffect, useRef, useState } from "react";
import { Check, CloudDownload, FileSpreadsheet, History, Users } from "lucide-react";
import { api, ApiError } from "./client";
import s from "./reports.module.css";

type Kind = "daily" | "mdrt";
type Source = "upload" | "drive";
type Member = { username: string; code: string | null };
type RecordEntry = {
  id: number; synced_at: string; leader: string; kind: Kind; source: Source; periods: string[]; updated: number;
};
type Settings = { members: Member[]; history: RecordEntry[]; month: string; drive: Record<Kind, boolean> };
type Preview = {
  token: string | null; filename: string; unmatched: number; invalid: number;
  changes: (Member & { month: string; amount: string; previous: string | null })[];
};

const titles = { daily: "每月 FYC", mdrt: "MDRT 暫時進度" };
const money = new Intl.NumberFormat("en-HK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const time = new Intl.DateTimeFormat("zh-HK", { timeZone: "Asia/Hong_Kong", dateStyle: "short", timeStyle: "short" });
const period = (key: string) => key.replace("MDRT_", "MDRT ");
const message = (error: unknown) => error instanceof Error ? error.message : "未能完成操作，請再試。";

function readFile(file: File) {
  if (!file.size || file.size > 8 * 1024 * 1024) throw new Error("請選擇非空白、8 MB 以內嘅報告。");
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("讀取失敗，請重新選擇檔案。"));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}

export default function Reports() {
  const input = useRef<HTMLInputElement>(null);
  const [data, setData] = useState<Settings | null>(null);
  const [kind, setKind] = useState<Kind>("daily");
  const [month, setMonth] = useState("");
  const [member, setMember] = useState("");
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    api<Settings>("/reports").then(result => {
      if (active) {
        setMonth(result.month);
        setData(result);
      }
    }).catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [retry]);

  function reset() {
    setPreview(null);
    setError("");
    setNotice("");
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setPreview(null);
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  function prepare(source: Source) {
    setPreview(null);
    void run(async () => {
      const file = input.current?.files?.[0];
      if (source === "upload" && !file) throw new Error("請先選擇報告檔案。");
      const upload = source === "upload" && file ? { filename: file.name, content: await readFile(file) } : {};
      setPreview(await api<Preview>("/reports/preview", "POST", {
        kind, source, month: kind === "daily" ? month : null, ...upload,
      }));
    });
  }

  function confirm() {
    if (!data || !preview?.token) return;
    void run(async () => {
      const entry = await api<RecordEntry>("/reports/confirm", "POST", { token: preview.token, confirm: true });
      setData({ ...data, history: [entry, ...data.history].slice(0, 10) });
      setPreview(null);
      if (input.current) input.current.value = "";
      setNotice(`已同步 ${entry.updated} 筆${titles[entry.kind]}。`);
      window.dispatchEvent(new Event("m2:refresh"));
    });
  }

  function saveAgent() {
    if (!data || !member) return;
    void run(async () => {
      const members = await api<Member[]>("/reports/agent", "PUT", { username: member, code: code.trim() });
      setData({ ...data, members });
      setPreview(null);
      setNotice(`已更新 ${member} 嘅 IRIS 編號對應。請重新預覽報告。`);
      setMember("");
      setCode("");
    });
  }

  if (!data) return error ? <p role="alert">{error} <button className="link" onClick={() => {
    setError(""); setRetry(n => n + 1);
  }}>重試</button></p> : <p role="status">載入報告設定中…</p>;

  const daily = kind === "daily";
  return <div className="stack">
    <div className={s.intro}>
      <h1>業績報告同步</h1>
      <p className="sub">預覽後先確認寫入。只更新已對應嘅團隊成員，唔會改動 YTD 或 Team SC。</p>
    </div>
    <div className={s.grid} aria-busy={busy}>
      <div className="stack">
        <section className={`card ${s.panel}`}>
          <h2><FileSpreadsheet size={20}/>選擇報告</h2>
          <div className={s.kinds}>
            {(["daily", "mdrt"] as const).map(k =>
              <button key={k} disabled={busy} aria-pressed={kind === k} onClick={() => {
                if (k !== kind) { reset(); setKind(k); }
              }}>
                {titles[k]}<small>{k === "daily" ? "Daily Production" : "MDRT Progress"}</small>
              </button>)}
          </div>
          <p className="sub">{daily
            ? "讀取 MTD_Comp_FYC（已完成），唔計 MTD_Sub_FYC（已提交）。"
            : "只讀取 Total Credit eligible for MDRT，更新排行榜暫時進度。PDF 欄位未對齊可能會略過部分行，請核對人數及金額。"}</p>
          {daily && <label>報告無月份時使用
            <input type="month" value={month} disabled={busy} min="2000-01" max="2099-12"
              onChange={e => { reset(); setMonth(e.target.value); }}/>
          </label>}
          <label>上傳 {daily ? "XLSX、CSV" : "XLSX、CSV 或文字版 PDF"}（上限 8 MB）
            <input key={kind} ref={input} type="file" disabled={busy} onChange={reset}
              accept={daily ? ".xlsx,.csv" : ".xlsx,.csv,.pdf"}/>
          </label>
          <div className={s.buttons}>
            <button className="btn" disabled={busy || (daily && !month)} onClick={() => prepare("upload")}>預覽報告</button>
            {data.drive[kind] && <button className="lightBtn" disabled={busy || (daily && !month)}
              onClick={() => prepare("drive")}><CloudDownload size={17}/>預覽 Drive 最新報告</button>}
          </div>
        </section>
        {busy && <p className="sub" role="status">處理中，請稍候…</p>}
        {error && <p className="notice" role="alert">{error}</p>}
        {notice && <p role="status" className={s.success}>{notice}</p>}
        {preview && <section className={`card ${s.panel}`}>
          <h2>核對{titles[kind]}</h2>
          <p>{preview.filename}</p>
          <p className="sub">可同步 {preview.changes.length} 筆 · 未對應 {preview.unmatched} 行 · 金額或月份無效 {preview.invalid} 行</p>
          {preview.token ? <>
            <div className={s.list}>
              {preview.changes.map(row => <div className={s.row} key={`${row.username}:${row.month}`}>
                <div><strong>{row.username}</strong>{row.code && <span className="sub"> · {row.code}</span>}
                  <p className="sub">{period(row.month)}</p></div>
                <div className={s.amount}>
                  <p className="sub">{row.previous === null ? "新增" : `原有 $${money.format(Number(row.previous))}`}</p>
                  <strong>${money.format(Number(row.amount))}</strong>
                </div>
              </div>)}
            </div>
            <p className="sub">確認後會以報告金額取代以上紀錄。預覽有效期為 15 分鐘。</p>
            <div className={s.buttons}>
              <button className="btn" disabled={busy} onClick={confirm}><Check size={17}/>確認同步 {preview.changes.length} 筆</button>
              <button className="lightBtn" disabled={busy} onClick={reset}>取消</button>
            </div>
          </> : <p>未有可同步嘅紀錄。請核對 IRIS 編號或報告內容。</p>}
        </section>}
      </div>
      <div className="stack">
        <section className={`card ${s.panel}`}>
          <h2><Users size={19}/>顧問對應</h2>
          <p className="sub">報告有編號就按編號對應；無編號時，姓名須同登入名完全相符。未對應嘅資料會略過。</p>
          <label>團隊成員
            <select disabled={busy} value={member} onChange={e => {
              const name = e.target.value;
              reset();
              setMember(name);
              setCode(data.members.find(m => m.username === name)?.code ?? "");
            }}>
              <option value="">請選擇成員</option>
              {data.members.map(m => <option key={m.username} value={m.username}>{m.username} · {m.code ?? "未設定"}</option>)}
            </select>
          </label>
          {member && <>
            <label>IRIS 編號（留空可解除對應）
              <input value={code} disabled={busy} maxLength={40} autoComplete="off" placeholder="例如 30947"
                onChange={e => { reset(); setCode(e.target.value); }}/>
            </label>
            <button className="lightBtn" disabled={busy || code.trim().toUpperCase() ===
              (data.members.find(m => m.username === member)?.code ?? "")} onClick={saveAgent}>
              {code.trim() ? "儲存對應" : "解除對應"}
            </button>
          </>}
        </section>
        <section className={`card ${s.panel}`}>
          <h2><History size={19}/>最近同步</h2>
          {!data.history.length && <p className="sub">未有同步紀錄。</p>}
          {data.history.map(entry => <div className={s.log} key={entry.id}>
            <strong>{titles[entry.kind]} · {entry.updated} 筆</strong>
            <p className="sub">{entry.periods.map(period).join("、")}</p>
            <p className="sub">{time.format(new Date(entry.synced_at))} · {entry.leader} · {entry.source === "drive" ? "Drive" : "上傳"}</p>
          </div>)}
        </section>
      </div>
    </div>
  </div>;
}
