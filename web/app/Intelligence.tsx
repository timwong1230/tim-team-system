"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  BookOpen, ChevronDown, Copy, ExternalLink, MessageCircle, Send, Share2, Sparkles, Trash2, Upload,
} from "lucide-react";
import { api, type User, type Overview } from "./client";
import s from "./intelligence.module.css";

type Props = { user: User; overview: Overview };
type Library = {
  documents: { id: string; title: string; pages: number; chars: number }[];
  topics: { id: string; question: string }[];
  gemini: boolean;
};
type Reply = { answer: string; source: "local" | "Gemini" };
type Hit = { title: string; text: string };
type Message = Reply & { question: string; hits?: Hit[]; note?: string };
type Story = {
  pillar: string; pillar_label: string; title: string; source: string;
  url: string | null; wa_text: string;
};
type Brief = { day: string; sample: boolean; items: Story[] };

export default function Intelligence({ page, user, overview }: Props & { page: "coach" | "news" }) {
  return page === "coach" ? <Coach key={user.username} user={user} overview={overview}/>
    : <News key={overview.today}/>;
}

function useResource<T>(path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    api<T>(path).then(value => { if (active) setData(value); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [path, revision]);
  function reload() {
    setError("");
    setData(undefined);
    setRevision(n => n + 1);
  }
  const status = error ? <div role="alert">{error} <button className="link" onClick={reload}>重試</button></div>
    : !data && <p role="status" className="sub">載入中…</p>;
  return { data, status, reload };
}

function Coach({ user, overview }: Props) {
  const library = useResource<Library>("/coach/knowledge");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [topic, setTopic] = useState("");
  const [consent, setConsent] = useState(false);
  const selected = library.data?.topics.find(t => t.id === topic) ?? library.data?.topics[0];
  const gemini = library.data?.gemini;

  async function ask(q: string, practiceId?: string) {
    if (busy || !q.trim()) return;
    setBusy(true);
    setError("");
    setConsent(false);
    try {
      let message: Message;
      if (practiceId) {
        const external = Boolean(gemini && consent);
        const reply = await api<Reply>("/coach/practice", "POST", { topic: practiceId, consent: external });
        message = { question: q, ...reply, note: external && reply.source === "local"
          ? "Gemini 暫時用唔到，已改用本機示範。" : undefined };
      } else {
        const body = { question: q.trim() };
        const [reply, references] = await Promise.all([
          api<{ answer: string }>("/coach", "POST", body),
          api<{ hits: Hit[] }>("/coach/knowledge/search", "POST", body).catch(() => null),
        ]);
        message = { question: body.question, ...reply, source: "local", hits: references?.hits,
          note: !references ? "知識庫暫時未能搜尋。" : undefined };
        if (q === question) setQuestion("");
      }
      setMessages(old => [message, ...old]);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <div className={`stack ${s.root}`}>
    <h1>AI Tim</h1>
    <div className="dashboard">
      <section className={`card ${s.panel}`}>
        <h2><Sparkles size={20}/>想由邊度開始？</h2>
        <p className="sub">本機教練模式 · 按你嘅業績同跟進紀錄提供建議，亦會搜尋團隊知識庫。問題唔會傳送至外部 AI，亦唔會代你改資料。</p>
        <div className={s.actions}>
          {["今日優先做咩？", "本週活動", "MDRT 進度", "未來 7 日", "招募進度"].map(q =>
            <button className="lightBtn" key={q} disabled={busy} onClick={() => ask(q)}>{q}</button>)}
        </div>
        <form className={s.composer} onSubmit={e => { e.preventDefault(); void ask(question); }}>
          <input aria-label="問題" maxLength={1000} placeholder="問 AI Tim 或輸入文件關鍵字…" value={question}
            disabled={busy} onChange={e => setQuestion(e.target.value)}/>
          <button className="btn" aria-label="送出" disabled={busy || !question.trim()}><Send size={18}/></button>
        </form>
        {selected && <details className={s.practice}>
          <summary>對話練習 · {gemini ? "可選 Gemini" : "本機示範"}</summary>
          <div className={s.panel}>
            <label>選擇練習題
              <select value={selected.id} disabled={busy} onChange={e => { setTopic(e.target.value); setConsent(false); }}>
                {library.data?.topics.map(t => <option key={t.id} value={t.id}>{t.question}</option>)}
              </select>
            </label>
            <p>{selected.question}</p>
            {gemini ? <label className={s.consent}>
              <input type="checkbox" checked={consent} disabled={busy} onChange={e => setConsent(e.target.checked)}/>
              同意今次將上面嘅預設題目傳送至 Google Gemini（可能收費）。唔會傳送對話、客戶資料或文件。
            </label> : <p className="sub">未啟用外部 AI，練習會用本機示範。</p>}
            <button className="lightBtn" disabled={busy} onClick={() => ask(selected.question, selected.id)}>
              {gemini && consent ? "傳送題目至 Gemini" : "睇本機示範"}
            </button>
          </div>
        </details>}
        {error && <p role="alert">{error}</p>}
        <div aria-live="polite">
          {busy && <p role="status">整理資料中…</p>}
          {messages.map((message, i) => <article key={messages.length - i} className={s.reply}>
            <div className="between"><strong>{message.question}</strong>
              <span className="badge soon">{message.source === "local" ? "本機" : "Gemini"}</span></div>
            {message.note && <small>{message.note}</small>}
            <p className={s.text}>{message.answer}</p>
            {message.hits?.map((h, index) => <details key={index} open={index === 0}>
              <summary>知識庫摘錄 · {h.title}</summary><p className={s.extract}>{h.text}</p>
            </details>)}
          </article>)}
        </div>
      </section>
      <aside className="stack">
        <section className={`card ${s.panel}`}>
          <h2><BookOpen size={19}/>團隊知識庫</h2>
          {library.status}
          {library.data && <Documents library={library.data} leader={user.role === "Leader"} reload={library.reload}/>}
        </section>
        {!!overview.tips.length && <section className="card tips">
          <h2><Sparkles size={19}/>今日建議</h2>
          {overview.tips.map((tip, i) => <article key={i}>
            <strong>{tip.subject}</strong><small>{tip.reason}</small><p>{tip.action}</p>
          </article>)}
        </section>}
      </aside>
    </div>
  </div>;
}

function readPDF(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("讀唔到文件，請重新選擇。"));
    reader.readAsDataURL(file);
  });
}

function Documents({ library, leader, reload }: { library: Library; leader: boolean; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  async function change(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await action(); reload(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  function upload(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const file = new FormData(e.currentTarget).get("pdf");
    if (!(file instanceof File) || !file.size || file.size > 5 * 1024 * 1024) {
      setError("請選擇 5 MB 以內嘅 PDF。");
      return;
    }
    void change(async () => {
      const result = await api<{ duplicate: boolean }>("/coach/knowledge", "POST",
        { title: title.trim(), pdf: await readPDF(file) });
      if (result.duplicate) throw new Error("知識庫已有相同內容，唔使重複上載。");
    });
  }
  return <>
    <p className="sub">{library.documents.length ? `共 ${library.documents.length} 份文件 · 喺問題輸入關鍵字就可以搵到相關摘錄。`
      : "暫時未有文件。Leader 可以加入團隊培訓資料。"}</p>
    {library.documents.map(doc => <div className={`between ${s.document}`} key={doc.id}>
      <div><strong>{doc.title}</strong><p className="sub">{doc.pages} 頁 · {doc.chars.toLocaleString()} 字</p></div>
      {leader && <button disabled={busy} aria-label={`移除 ${doc.title}`} onClick={() => {
        if (window.confirm(`確定從全隊知識庫移除《${doc.title}》？`)) {
          void change(async () => { await api(`/coach/knowledge/${doc.id}`, "DELETE"); });
        }
      }}><Trash2 size={18}/></button>}
    </div>)}
    {leader && <details>
      <summary>匯入 PDF</summary>
      <form className={s.panel} onSubmit={upload}>
        <p className={s.notice}>全隊都可以搜尋文件內容。只限團隊教材，唔好上載客戶資料或保單。</p>
        <label>文字版 PDF · 上限 5 MB / 25 萬字
          <input type="file" accept=".pdf,application/pdf" name="pdf" required disabled={busy}
            onChange={e => setTitle((e.target.files?.[0]?.name ?? "").replace(/\.pdf$/i, "").slice(0, 120))}/>
        </label>
        <label>文件標題<input value={title} required maxLength={120} disabled={busy} onChange={e => setTitle(e.target.value)}/></label>
        <button className="btn" disabled={busy || !title.trim()}><Upload size={17}/>{busy ? "處理中…" : "加入團隊知識庫"}</button>
      </form>
    </details>}
    {error && <p role="alert">{error}</p>}
  </>;
}

function News() {
  const { data, status, reload } = useResource<Brief>("/news");
  const [filter, setFilter] = useState("全部");
  const items = data?.items ?? [];
  const filters = ["全部", ...new Set(items.map(item => item.pillar_label))];
  const visible = items.filter(item => filter === "全部" || item.pillar_label === filter);
  return <div className={`stack ${s.root}`}>
    <div className="between"><h1>每日重點新聞</h1><span className="sub">{data?.day}</span></div>
    {status}
    {data?.sample && <p className={s.notice}>示例 · 以下係模擬話題，唔係真實新聞。分享時會保留示例標記。</p>}
    {data && !items.length && <section className="card">今日暫時未有新聞。<button className="link" onClick={reload}>再試</button></section>}
    {!!items.length && <>
      <div className={s.actions} role="group" aria-label="新聞分類">
        {filters.map(label => <button key={label} className="lightBtn" aria-pressed={label === filter}
          onClick={() => setFilter(label)}>{label}</button>)}
      </div>
      <section className={`card ${s.stories}`}>
        {visible.map(item => <Headline key={item.title} item={item}/>)}
      </section>
    </>}
  </div>;
}

function Headline({ item }: { item: Story }) {
  const [notice, setNotice] = useState("");
  const text = item.wa_text + (item.url ? `\n\n${item.url}` : "");
  async function share(native: boolean) {
    setNotice("");
    try {
      if (native && navigator.share) {
        await navigator.share({ text });
      } else {
        await navigator.clipboard.writeText(text);
        setNotice(native ? "裝置唔支援直接分享，已複製文字。" : "已複製");
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setNotice("請長按上面嘅文字，手動複製。");
    }
  }
  return <details className={s.story}>
    <summary>
      <span><small>{item.pillar_label} · {item.source}</small><strong>{item.title}</strong></span>
      <ChevronDown size={20}/>
    </summary>
    <p className={s.text}>{text}</p>
    <div className={s.actions}>
      <button className="btn" onClick={() => share(true)}><Share2 size={16}/>分享</button>
      <button className="lightBtn" onClick={() => share(false)}><Copy size={16}/>複製</button>
      {item.url && <>
        <a className="lightBtn" href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer">
          <MessageCircle size={16}/>WhatsApp</a>
        <a className="link" href={item.url} target="_blank" rel="noreferrer">原文<ExternalLink size={15}/></a>
      </>}
    </div>
    {notice && <p role="status" className="sub">{notice}</p>}
  </details>;
}
