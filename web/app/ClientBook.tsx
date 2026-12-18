"use client";

import { useEffect, useRef, useState } from "react";
import { Cake, Download, ExternalLink, FileSpreadsheet, ShieldAlert, Upload } from "lucide-react";
import { api, ApiError, download } from "./client";
import s from "./client-book.module.css";

type Person = {
  person_key: string; display_name: string; name_zh: string; name_en: string;
  phone: string; dob: string | null; policy_count: number; upsell: string[];
  birthday_today: boolean;
};
type Renewal = {
  person_key: string; display_name: string; policy_no: string; premium_due: string;
  days_left: number; whatsapp: string; wa_url: string; phone: string;
};
type Birthday = Person & { whatsapp: string; wa_url: string };
type Preview = {
  token: string; filename: string; person_count: number; cover_count: number;
  policy_count: number; skipped: number; agent_codes: string[];
  sample: { display_name: string; phone: string }[];
};
type Overview = {
  today: string;
  people: Person[];
  summary: {
    person_count: number; cover_count: number; policy_count: number;
    birthdays_today: number; renewals_30d: number; upsell_count: number;
  };
  reminders: { birthdays: Birthday[]; renewals: Renewal[] };
  history: {
    id: number; imported_at: string; filename: string;
    person_count: number; cover_count: number; policy_count: number;
  }[];
};
type Detail = {
  person: Person & { email: string; gender: string };
  policies: {
    policy_no: string; policy_status: string; premium_due: string | null;
    currency: string; premium_total: number; payment_cycle: string;
    benefits: { name: string; pillar: string; premium: number; status: string }[];
  }[];
  pillars: { 保單類型: string; 短名: string; status: string; status_label: string }[];
  upsell: string[];
  whatsapp: {
    birthday: { text: string; url: string };
    upsell: { text: string; url: string } | null;
    renewals: { policy_no: string; text: string; url: string }[];
  };
};

const message = (error: unknown) => error instanceof Error ? error.message : "未能完成操作，請再試。";

function readFile(file: File) {
  if (!file.size || file.size > 8 * 1024 * 1024) throw new Error("請選擇非空白、8 MB 以內嘅 CSV。");
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("讀取失敗，請重新選擇檔案。"));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}

export default function ClientBook() {
  const input = useRef<HTMLInputElement>(null);
  const [data, setData] = useState<Overview | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    api<Overview>("/book").then(result => { if (active) setData(result); })
      .catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [retry]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); }
    catch (err) {
      if (err instanceof ApiError && err.status === 409) setPreview(null);
      setError(message(err));
    } finally { setBusy(false); }
  }

  function prepare() {
    void run(async () => {
      const file = input.current?.files?.[0];
      if (!file) throw new Error("請先選擇 portal 匯出嘅 CSV。");
      setPreview(await api<Preview>("/book/preview", "POST", {
        filename: file.name, content: await readFile(file),
      }));
    });
  }

  function confirm() {
    if (!preview?.token) return;
    void run(async () => {
      const entry = await api<Overview["history"][0]>("/book/confirm", "POST", {
        token: preview.token, confirm: true,
      });
      setPreview(null);
      if (input.current) input.current.value = "";
      setNotice(`已匯入 ${entry.person_count} 位客戶、${entry.policy_count} 張保單。`);
      setRetry(n => n + 1);
    });
  }

  function openPerson(key: string) {
    void run(async () => {
      setDetail(await api<Detail>(`/book/people/${encodeURIComponent(key)}`));
    });
  }

  const people = (data?.people ?? []).filter(p => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return [p.display_name, p.name_en, p.phone, p.name_zh].join(" ").toLowerCase().includes(q);
  });

  return <div className="stack">
    <h1>在保客戶</h1>
    <p className="sub">上傳公司 portal 客戶名單後，可出救命紙、睇 upsell、續保同生日提醒（WhatsApp 草稿由同事自行發送）。</p>
    {error && <div className="notice" role="alert">{error}</div>}
    {notice && <div className="notice ok" role="status">{notice}</div>}

    <section className="card">
      <h2><Upload size={18}/> 匯入 portal CSV</h2>
      <p className="sub">每次確認會以今次檔案覆寫你名下嘅在保客戶冊。唔好分享真實檔案去公開地方。</p>
      <input ref={input} type="file" accept=".csv,text/csv" disabled={busy}/>
      <div className="row">
        <button disabled={busy} onClick={prepare}><FileSpreadsheet size={16}/>預覽</button>
        {preview && <button disabled={busy} onClick={confirm}>確認匯入</button>}
      </div>
        {preview && <div className={`stack ${s.tight}`}>
        <p>將匯入 <strong>{preview.person_count}</strong> 人／
          <strong>{preview.policy_count}</strong> 單／
          <strong>{preview.cover_count}</strong> 項保障
          {preview.skipped ? `（略過 ${preview.skipped} 行）` : ""}</p>
        {preview.agent_codes.length > 0 && <p className="sub">營業員編號：{preview.agent_codes.join(", ")}</p>}
        <ul>{preview.sample.map(p => <li key={p.display_name + p.phone}>{p.display_name} {p.phone}</li>)}</ul>
      </div>}
    </section>

    {data && <>
      <section className={`card ${s.metrics}`}>
        <div><strong>{data.summary.person_count}</strong><span>客戶</span></div>
        <div><strong>{data.summary.policy_count}</strong><span>保單</span></div>
        <div><strong>{data.summary.birthdays_today}</strong><span>今日生日</span></div>
        <div><strong>{data.summary.renewals_30d}</strong><span>30 日內續保</span></div>
        <div><strong>{data.summary.upsell_count}</strong><span>有 upsell</span></div>
      </section>

      {(data.reminders.birthdays.length > 0 || data.reminders.renewals.length > 0) && (
        <section className="card">
          <h2>今日／近期提醒</h2>
          <p className="sub">每個提醒都可直接開客戶卡下載救命紙。</p>
          {data.reminders.birthdays.map(b => (
            <div className={`row ${s.item}`} key={`b-${b.person_key}`}>
              <Cake size={16}/><strong>{b.display_name}</strong><span>生日</span>
              <a href={b.wa_url} target="_blank" rel="noreferrer">開 WhatsApp <ExternalLink size={14}/></a>
              <button className="link" disabled={busy} onClick={() => openPerson(b.person_key)}>救命紙</button>
            </div>
          ))}
          {data.reminders.renewals.map(r => (
            <div className={`row ${s.item}`} key={`r-${r.person_key}-${r.policy_no}`}>
              <ShieldAlert size={16}/>
              <strong>{r.display_name}</strong>
              <span>保單 {r.policy_no} · {r.premium_due}（餘 {r.days_left} 日）</span>
              <a href={r.wa_url} target="_blank" rel="noreferrer">續保訊息 <ExternalLink size={14}/></a>
              <button className="link" disabled={busy} onClick={() => openPerson(r.person_key)}>救命紙</button>
            </div>
          ))}
        </section>
      )}

      <section className="card">
        <div className="row">
          <h2>客戶名單</h2>
          <input value={query} onChange={e => setQuery(e.target.value)} placeholder="搜尋姓名／電話"/>
        </div>
        {people.length === 0 && <p className="sub">未有資料——先上傳 portal CSV。</p>}
        <ul className={s.people}>
          {people.map(p => (
            <li key={p.person_key}>
              <button className="link" onClick={() => openPerson(p.person_key)}>
                <strong>{p.display_name}</strong>
                <span>{p.policy_count} 張保單{p.birthday_today ? " · 今日生日" : ""}</span>
                {p.upsell.length > 0 && <span className={s.tag}>缺 {p.upsell.map(u => u.replace("保險","")).join("／")}</span>}
              </button>
            </li>
          ))}
        </ul>
      </section>

      {data.history.length > 0 && <section className="card">
        <h2>最近匯入</h2>
        <ul>{data.history.map(h => (
          <li key={h.id}>{h.imported_at} · {h.filename || "CSV"} · {h.person_count} 人／{h.policy_count} 單</li>
        ))}</ul>
      </section>}
    </>}

    {detail && <section className={`card ${s.detail}`}>
      <div className="row">
        <h2>{detail.person.display_name}</h2>
        <button className="link" onClick={() => setDetail(null)}>關閉</button>
      </div>
      <p className="sub">
        {[detail.person.phone, detail.person.email, detail.person.dob].filter(Boolean).join(" · ")}
      </p>
      <div className="row">
        <button disabled={busy} onClick={() => void run(async () => {
          await download(
            `/book/people/${encodeURIComponent(detail.person.person_key)}/lifesaver.pdf`,
            {},
            `救命紙-${detail.person.display_name || "client"}.pdf`,
          );
        })}><Download size={16}/>下載救命紙 PDF</button>
        <a href={detail.whatsapp.birthday.url} target="_blank" rel="noreferrer">生日 WhatsApp</a>
        {detail.whatsapp.upsell && (
          <a href={detail.whatsapp.upsell.url} target="_blank" rel="noreferrer">Upsell WhatsApp</a>
        )}
      </div>
      <h3>四大保障</h3>
      <ul className={s.pillars}>
        {detail.pillars.map(p => (
          <li key={p.保單類型} data-status={p.status}>{p.短名}：{p.status_label}</li>
        ))}
      </ul>
      <h3>保單</h3>
      {detail.policies.map(pol => (
        <div key={pol.policy_no} className={s.policy}>
          <strong>{pol.policy_no}</strong>
          <span>{pol.policy_status} · {pol.payment_cycle}
            {pol.premium_due ? ` · 到期 ${pol.premium_due}` : ""}</span>
          <ul>{pol.benefits.map((b, i) => (
            <li key={i}>[{b.pillar.replace("保險","")}] {b.name}
              {b.premium ? ` · ${pol.currency} ${b.premium.toLocaleString("en-HK", { minimumFractionDigits: 2 })}` : ""}
            </li>
          ))}</ul>
          {detail.whatsapp.renewals.filter(r => r.policy_no === pol.policy_no).map(r => (
            <a key={r.policy_no} href={r.url} target="_blank" rel="noreferrer">續保 WhatsApp</a>
          ))}
        </div>
      ))}
    </section>}
  </div>;
}
