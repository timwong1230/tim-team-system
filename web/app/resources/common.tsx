import { useState } from "react";
import { Search } from "lucide-react";
import { download } from "../client";
import s from "../resources.module.css";

export const root = "/resources";
export const normalize = (text: string) => text.normalize("NFKC").toLowerCase().replace(/\s/g, "");

export function SearchBox({ hint, value, set }: {
  hint: string; value: string; set: (value: string) => void;
}) {
  return <label className={s.search}>
    <Search size={18} />
    <input type="search" aria-label={hint} placeholder={hint} value={value} onChange={e => set(e.target.value)} />
  </label>;
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function run(task: () => Promise<void | string>) {
    if (busy) return;
    setBusy(true); setMessage(""); setError("");
    try { setMessage(await task() || ""); }
    catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally { setBusy(false); }
  }
  const status = error ? <p role="alert">{error}</p> : busy || message ?
    <p role="status" className="sub">{busy ? "處理中…" : message}</p> : null;
  return { busy, run, status };
}

export function fileData(file: File) {
  return new Promise<string>((resolve, reject) => {
    if (!file.size || file.size > 5 * 1024 * 1024) return reject(new Error("請選擇非空白檔案，上限 5 MB。"));
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("未能讀取檔案，請重新選擇。"));
    reader.readAsDataURL(file);
  });
}

export function Summary({ page, initial, client }: {
  page: "underwriting" | "recruit"; initial: string; client: string;
}) {
  const [text, setText] = useState(initial);
  const { busy, run, status } = useAction();
  const disabled = busy || !text.trim();
  const title = page === "underwriting" ? "健康狀況討論摘要" : "新人 Package 對比報告";
  return <section className={`card ${s.group}`}>
    <h2>WhatsApp 摘要</h2>
    <p className="sub">可先修改內容。分享前請核對收件人同資料，保留免責聲明。</p>
    <textarea aria-label="WhatsApp 摘要" rows={9} value={text} maxLength={8000} onChange={e => setText(e.target.value)} />
    <div className={s.row}>
      <button className="btn" disabled={disabled} onClick={() => run(async () => {
        try { await navigator.clipboard.writeText(text); }
        catch { throw new Error("未能自動複製，請選取上面嘅文字手動複製。"); }
        return "已複製，可以貼到 WhatsApp。";
      })}>複製摘要</button>
      {typeof navigator !== "undefined" && typeof navigator.share === "function" &&
        <button className="lightBtn" disabled={disabled} onClick={() => run(() => navigator.share({ text }))}>分享</button>}
      <button className="lightBtn" disabled={disabled}
        onClick={() => run(() => download(`${root}/report`, { page, text, client }, `${title}.pdf`))}>下載 PDF</button>
      <button className="link" onClick={() => setText(initial)}>還原文字</button>
    </div>
    {status}
  </section>;
}
