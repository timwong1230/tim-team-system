"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import {
  ArrowLeft, CalendarDays, Check, ChevronRight, CircleCheck, ClipboardCheck,
  ExternalLink, History, Pencil, Plus, Search, UserPlus, Users,
} from "lucide-react";
import { api, type Case } from "./client";
import Commission from "./Commission";
import s from "./customers.module.css";

type Mode = "list" | "new" | "detail" | "checkin";
type Props = {
  cases: Case[];
  today: string;
  focus: string | null;
  mode: Mode;
  navigate: (mode: Mode, caseId?: string) => void;
  refresh: () => Promise<void>;
};
type Profile = Case & {
  factfind: string;
  coverage: string;
  proposal_url: string;
  selling_products: string;
  product_summary?: string;
  events: {
    id: string;
    case_id: string | null;
    act_date: string;
    outcome: string;
    points: number | null;
    stage: string;
    next_action: string;
    next_date: string | null;
    note: string;
  }[];
};

const stages = {
  做數: ["3Q", "Fact finding", "落 concept", "落 Sales Kit", "Handling Rejection", "Closing"],
  招募: ["Recruitment 3Q", "Fact Finding", "講 Recruitment Kit", "見經理", "報考試", "出 Code"],
};
const activities = {
  做數: ["見面 (1分)", "傾保險 (2分)", "簽單 (5分)"],
  招募: ["傾招募 (2分)", "新人報考試 (3分)", "新人出code (8分)"],
};
const unscored = ["已發送資料", "未能聯絡", "已約下次見面", "改期", "暫停跟進", "完成提醒"];
export const statuses: Record<string, string> = { open: "進行中", won: "已成交", paused: "已暫停", done: "已完成" };
const short = (id: string) => `#${id.slice(0, 8)}`;
const pathFor = (id: string) => `/cases/${encodeURIComponent(id)}`;
export const normal = (text: string) => text.normalize("NFKC").toLowerCase().replace(/\s/g, "");
export const amount = (value: number) => `$${value.toLocaleString("en-HK", { maximumFractionDigits: 2 })}`;
const field = (data: FormData, key: string) => String(data.get(key) ?? "").trim();
const message = (error: unknown) => error instanceof Error ? error.message : "連線出錯，請再試。";

function safeProposal(value: string) {
  if (!value.startsWith("https://") || /[\s\\]/.test(value)) return null;
  try {
    const url = new URL(value);
    return !url.username && !url.password && url.port !== "0" ? url.href : null;
  } catch {
    return null;
  }
}

function Due({ item, today }: { item: Case; today: string }) {
  const date = item.next_date;
  if (item.status !== "open") return <span className={s.tag}>{statuses[item.status] ?? item.status}</span>;
  if (!date) return <span className={s.muted}>未排日期</span>;
  return (
    <span className={date < today ? s.overdue : date === today ? s.today : s.due}>
      <CalendarDays size={15} />
      <time dateTime={date}>{date === today ? "今日" : `${date < today ? "逾期 · " : ""}${date}`}</time>
    </span>
  );
}

function Directory({ cases, mode, today, navigate }: Props) {
  const [query, setQuery] = useState("");
  const [track, setTrack] = useState("");
  const [status, setStatus] = useState("");
  const [limit, setLimit] = useState(24);
  const picking = mode === "checkin";
  const term = normal(query).replace(/^#/, "");
  const rows = cases.filter(c =>
    (!track || c.track === track) && (!status || c.status === status) &&
    (!term || [c.name, c.case_id, c.customer_id].some(value => normal(value).includes(term))),
  );
  rows.sort((a, b) => {
    if (a.status !== "open" || b.status !== "open") return Number(b.status === "open") - Number(a.status === "open");
    if (!a.next_date || !b.next_date) return Number(!!b.next_date) - Number(!!a.next_date);
    return a.next_date.localeCompare(b.next_date);
  });

  return <>
    <header className={s.header}>
      <div>
        <h1>{picking ? "打卡" : "客戶中心"}</h1>
        <p className={s.muted}>{picking ? "先揀要記錄嘅個案" : `${new Set(cases.map(c => c.customer_id)).size} 位客戶 · ${cases.length} 宗個案`}</p>
      </div>
      <button className={s.primary} onClick={() => navigate("new")}><UserPlus size={18} />新增客戶</button>
    </header>
    <section className={s.panel} aria-label="個案清單">
      <div className={s.filters} onChange={() => setLimit(24)}>
        <label className={s.search}>
          <Search size={19} />
          <input type="search" aria-label="搜尋姓名、客戶或個案編號" placeholder="搜尋姓名或編號" value={query} onChange={e => setQuery(e.target.value)} />
        </label>
        <select aria-label="類別" value={track} onChange={e => setTrack(e.target.value)}>
          <option value="">全部類別</option><option>做數</option><option>招募</option>
        </select>
        <select aria-label="個案狀態" value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">全部狀態</option>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </div>
      {rows.length ? <>
        <div className={s.caption} role="status">{rows.length} 宗個案 · 按跟進日期排列</div>
        {rows.slice(0, limit).map(c => (
          <button key={c.case_id} className={s.row} onClick={() => navigate(picking ? "checkin" : "detail", c.case_id)}>
            <span className={s.avatar} data-recruit={c.track === "招募"} aria-hidden>{Array.from(c.name)[0]}</span>
            <span className={s.identity}>
              <strong>{c.name}</strong>
              <small>{c.track} · {c.stage || "未填階段"} · {short(c.case_id)}</small>
            </span>
            <span className={s.action}>{c.status === "open" ? c.next_action || "未安排下一步" : c.fyc ? `FYC ${amount(c.fyc)}` : ""}</span>
            <Due item={c} today={today} />
            <ChevronRight className={s.chevron} size={18} />
          </button>
        ))}
        {rows.length > limit && <button className={s.more} onClick={() => setLimit(limit + 24)}>顯示更多（餘下 {rows.length - limit} 宗）</button>}
      </> : (
        <div className={s.empty}>
          <Users size={30} />
          <p role="status">{cases.length ? "搵唔到符合條件嘅個案" : "未有個案，先新增第一位客戶。"}</p>
          {!!cases.length && <button className={s.secondary} onClick={() => { setQuery(""); setTrack(""); setStatus(""); }}>清除篩選</button>}
        </div>
      )}
    </section>
  </>;
}

type Actions = {
  saved: (id: string, notice: string, form: HTMLFormElement) => Promise<void>;
  cancel: () => void;
  reload: () => void;
};

function SaveForm({ path, method = "POST", payload, label, notice, children, saved, cancel, reload }: Actions & {
  path: string;
  method?: "POST" | "PATCH";
  payload: (data: FormData) => object;
  label: string;
  notice: string;
  children: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const last = useRef<{ key: string; id: string } | null>(null);
  return (
    <form className={s.form} onInvalidCapture={e => {
      const section = (e.target as Element).closest("details");
      if (section) section.open = true;
    }} onSubmit={async e => {
      e.preventDefault();
      if (pending.current) return;
      const form = e.currentTarget;
      pending.current = true;
      setError("");
      setBusy(true);
      try {
        const body = payload(new FormData(form));
        // A retry after a lost response must describe the exact same operation.
        const key = JSON.stringify(body);
        if (last.current?.key !== key) last.current = { key, id: crypto.randomUUID() };
        const result = await api<{ case_id: string }>(path, method, { ...body, operation_id: last.current.id });
        await saved(result.case_id, notice, form);
      } catch (err) {
        pending.current = false;
        setBusy(false);
        setError(message(err));
      }
    }}>
      <fieldset disabled={busy}>
        {children}
        {error && <div className={s.error} role="alert">
          {error}
          {path !== "/cases" && <button type="button" className={s.link} onClick={reload}>放棄今次輸入並重新載入</button>}
        </div>}
        <div className={s.buttons}>
          <button type="submit" className={s.primary}><Check size={18} />{busy ? "儲存中…" : label}</button>
          <button type="button" className={s.secondary} onClick={cancel}>取消</button>
        </div>
      </fieldset>
    </form>
  );
}

function Stage({ track, stage }: Pick<Case, "track"> & { stage?: string }) {
  return <label>現時階段
    <select key={track} name="stage" defaultValue={stage}>
      {stages[track].map(option => <option key={option}>{option}</option>)}
    </select>
  </label>;
}

function FollowUp({ required = false, date }: { required?: boolean; date?: string }) {
  return <div className={s.pair}>
    <label>下一步{!required && "（選填）"}
      <input name="next_action" required={required} placeholder="例如：WhatsApp 約下次見面" />
    </label>
    <label>跟進日期{!required && "（選填）"}
      <input type="date" name="next_date" required={required} defaultValue={date} />
    </label>
  </div>;
}

export function prospectYears(today: string, cases: Case[]) {
  const year = Number(today.slice(0, 4));
  const years = new Set([year + 1, year, year - 1, year - 2]);
  for (const item of cases) if (item.year) years.add(item.year);
  return [...years].sort((a, b) => b - a);
}

function ProspectFields({ track, today, cases, profile }: Pick<Props, "today" | "cases"> & {
  track: Case["track"]; profile?: Profile;
}) {
  const categories = new Set(["Organic", "IRP", "MCV"]);
  if (profile?.recruit_category) categories.add(profile.recruit_category);
  return <>
    <div className={s.pair}>
      <label>名單年份（選填）
        <select name="year" defaultValue={profile?.year ?? ""}>
          <option value="">未定</option>
          {prospectYears(today, profile ? [...cases, profile] : cases).map(year => <option key={year}>{year}</option>)}
        </select>
      </label>
      <label>季度（選填）
        <select name="quarter" defaultValue={profile?.quarter ?? ""}>
          <option value="">未定</option>
          {[1, 2, 3, 4].map(q => <option value={q} key={q}>Q{q}</option>)}
        </select>
      </label>
    </div>
    {track === "招募" && <label>招募類別（選填）
      <select name="recruit_category" defaultValue={profile?.recruit_category ?? ""}>
        <option value="">未分類</option>
        {[...categories].map(category => <option key={category}>{category}</option>)}
      </select>
    </label>}
  </>;
}

function FactFind({ initial = "" }: { initial?: string }) {
  const id = useId();
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function insert() {
    setBusy(true);
    setError("");
    try {
      const { template } = await api<{ template: string }>("/factfind-template");
      setText(current => current ? `${current}\n\n${template}` : template);
    } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  return <div>
    <div className={s.header}>
      <label htmlFor={id}>客戶背景（Fact Find）</label>
      {!text.includes("【Fact find background】") && <button type="button" className={s.link} onClick={insert} disabled={busy}>
        <Plus size={16} />{busy ? "載入中…" : `${text ? "喺文末加入" : "加入"} 15 題範本`}
      </button>}
    </div>
    {error && <p role="alert">{error}</p>}
    <textarea id={id} name="factfind" rows={text.length > 200 ? 10 : 5} value={text} onChange={e => setText(e.target.value)} />
  </div>;
}

function DetailsFields({ profile, track }: { profile?: Profile; track: Case["track"] }) {
  return <>
    {track === "招募" && <label>建議產品<textarea name="selling_products" rows={2} defaultValue={profile?.selling_products} /></label>}
    <FactFind initial={profile?.factfind} />
    <label>現有保障<textarea name="coverage" rows={3} defaultValue={profile?.coverage} /></label>
    <label>計劃書連結（HTTPS）<input type="url" name="proposal_url" maxLength={4096} placeholder="https://" defaultValue={profile?.proposal_url} /></label>
  </>;
}

function detailsData(data: FormData, original?: Profile) {
  if (data.has("commission_pending")) throw new Error("請先套用或取消 FYC 試算，再儲存個案。");
  const proposal_url = field(data, "proposal_url");
  if (proposal_url && !safeProposal(proposal_url)) throw new Error("請填寫完整嘅 HTTPS 計劃書連結。");
  const fields = {
    year: Number(field(data, "year")) || null,
    quarter: Number(field(data, "quarter")) || null,
    recruit_category: data.has("recruit_category") ? field(data, "recruit_category") : original?.recruit_category ?? "",
    fyc: data.has("fyc") ? Number(field(data, "fyc")) : original?.fyc ?? 0,
    selling_products: String(data.get("selling_products") ?? ""),
    factfind: String(data.get("factfind") ?? ""),
    coverage: String(data.get("coverage") ?? ""),
    proposal_url,
  };
  if (!original) return fields;
  const changes = Object.entries(fields).filter(([key, value]) => value !== original[key as keyof typeof fields]);
  if (!changes.length) throw new Error("資料未有改動。");
  return Object.fromEntries(changes);
}

function NewCase({ cases, today, customer, ...actions }: Actions & Pick<Props, "cases" | "today"> & { customer?: Case }) {
  const [name, setName] = useState(customer?.name ?? "");
  const [track, setTrack] = useState<Case["track"]>("做數");
  const namesake = !customer && name.trim() && cases.some(c => normal(c.name) === normal(name));
  return <>
    <h1>{customer ? "新增個案" : "新增客戶"}</h1>
    <section className={`${s.panel} ${s.pad}`}>
      <SaveForm {...actions} path="/cases" label={customer ? "建立個案" : "建立客戶"} notice={customer ? "已新增個案" : "已新增客戶"} payload={data => {
        if (!name.trim()) throw new Error("請填寫姓名。");
        const next_action = field(data, "next_action");
        const next_date = field(data, "next_date") || null;
        if (!!next_action !== !!next_date) throw new Error("如要安排跟進，請一併填寫下一步同跟進日期。");
        return {
          ...detailsData(data), name: name.trim(), customer_id: customer?.customer_id, track,
          stage: field(data, "stage"), next_action, next_date,
        };
      }}>
        {customer ? <div className={s.info}>
          <strong>{customer.name} · 客戶 {short(customer.customer_id)}</strong>
          <p>新個案會共用客戶時間線，原有提醒維持不變。</p>
        </div> : <label>姓名
          <input required maxLength={200} value={name} onChange={e => setName(e.target.value)} placeholder="客戶或準增員姓名" autoComplete="off" />
        </label>}
        {namesake && <p className={s.info} role="status">已有同名客戶。繼續會建立獨立檔案；如果係同一人，請喺原有檔案揀「新增個案」。</p>}
        <div className={s.pair}>
          <label>個案類別
            <select value={track} onChange={e => setTrack(e.target.value as Case["track"])}><option>做數</option><option>招募</option></select>
          </label>
          <Stage track={track} />
        </div>
        <ProspectFields cases={cases} today={today} track={track} />
        {track === "做數" && <Commission/>}
        <FollowUp />
        <details className={s.optional}>
          <summary>補充資料（選填）</summary>
          <DetailsFields track={track}/>
        </details>
      </SaveForm>
    </section>
  </>;
}

function Checkin({ item, today, ...actions }: Actions & { item: Case; today: string }) {
  const [outcome, setOutcome] = useState("");
  const scored = activities[item.track];
  const active = !["暫停跟進", "完成提醒", scored[scored.length - 1]].includes(outcome);
  const next = new Date(`${today}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 3);
  return <>
    <h1>打卡</h1>
    <section className={`${s.panel} ${s.pad}`}>
      <div className={s.info}>
        <div className={s.header}><h2>{item.name}</h2><Due item={item} today={today} /></div>
        <p>{item.track} · {item.stage || "未填階段"} · 個案 {short(item.case_id)}</p>
        {item.status === "open" && item.next_action && <p>原定跟進：{item.next_action}</p>}
      </div>
      <SaveForm {...actions} path={`${pathFor(item.case_id)}/events`} label={unscored.includes(outcome) ? "確認記錄（不計分）" : "確認打卡"}
        notice="已記錄跟進結果" payload={data => {
          const act_date = field(data, "act_date");
          const next_action = active ? field(data, "next_action") : "";
          const next_date = active ? field(data, "next_date") : null;
          if (active && !next_action) throw new Error("請填寫下一步跟進行動。");
          if (next_date && next_date < act_date) throw new Error("跟進日期唔可以早過活動日期。");
          return {
            version: item.version, outcome, stage: field(data, "stage"), act_date,
            next_action, next_date, note: field(data, "note"),
          };
        }}>
        <div className={s.pair}>
          <label>跟進結果
            <select required value={outcome} onChange={e => setOutcome(e.target.value)}>
              <option value="" disabled>請選擇結果</option>
              <optgroup label="計分活動">{scored.map(value => <option key={value}>{value}</option>)}</optgroup>
              <optgroup label="其他跟進（不計分）">{unscored.map(value => <option key={value}>{value}</option>)}</optgroup>
            </select>
          </label>
          <Stage track={item.track} stage={item.stage} />
        </div>
        <div hidden={!active}><FollowUp required={active} date={next.toISOString().slice(0, 10)} /></div>
        {!active && <p className={s.info}>確認後會結束今次提醒。日後可以喺客戶檔案再開跟進。</p>}
        <details className={s.optional}>
          <summary>詳細打卡 · 活動日期及筆記</summary>
          <label>活動日期<input name="act_date" type="date" defaultValue={today} max={today} required /></label>
          <label>跟進筆記（選填）<textarea name="note" rows={4} placeholder="記低今次傾過嘅重點…" /></label>
        </details>
      </SaveForm>
    </section>
  </>;
}

function Detail({ item, cases, today, navigate, ...actions }: Actions & Pick<Props, "cases" | "today" | "navigate"> & { item: Profile }) {
  const [editing, setEditing] = useState(false);
  const other = cases.filter(c => c.customer_id === item.customer_id && c.case_id !== item.case_id);
  const proposal = safeProposal(item.proposal_url);
  return <>
    <header className={s.header}>
      <div>
        <h1>{item.name}</h1>
        <p className={s.muted}>客戶 {short(item.customer_id)} · 個案 {short(item.case_id)}</p>
      </div>
      <button className={s.primary} onClick={() => navigate("checkin", item.case_id)}><ClipboardCheck size={18} />打卡</button>
    </header>
    <section className={`${s.panel} ${s.pad}`}>
      <div className={s.header}>
        <h2>{item.track} · {item.stage || "未填階段"}</h2>
        <span className={s.tag}>{statuses[item.status] ?? item.status}</span>
      </div>
      {item.status === "open" && <div className={s.info}>
        <div className={s.header}><strong>下次跟進</strong><Due item={item} today={today} /></div>
        <p>{item.next_action || "未安排下一步"}</p>
      </div>}
      <div className={s.header}>
        <h2>個案資料</h2>
        {!editing && <button className={s.link} onClick={() => setEditing(true)}><Pencil size={16} />編輯</button>}
      </div>
      {editing ? (
        <SaveForm {...actions} cancel={() => setEditing(false)} path={pathFor(item.case_id)} method="PATCH" label="儲存修改" notice="已更新個案資料"
          payload={data => ({ ...detailsData(data, item), version: item.version })}>
          <ProspectFields cases={cases} today={today} track={item.track} profile={item} />
          {item.track === "做數" && <Commission value={item.fyc} initial={item.selling_products} summary={item.product_summary}/>}
          <DetailsFields profile={item} track={item.track}/>
        </SaveForm>
      ) : (
        <dl className={s.facts}>
          <dt>名單季度</dt><dd>{item.year ?? "未定年份"} · {item.quarter ? `Q${item.quarter}` : "未定季度"}</dd>
          {item.track === "招募" && <><dt>招募類別</dt><dd>{item.recruit_category || "未分類"}</dd></>}
          {item.track === "做數" && <><dt>預計 FYC</dt><dd>{amount(item.fyc)}</dd></>}
          <dt>建議產品</dt><dd>{item.product_summary || item.selling_products || "—"}</dd>
          <dt>客戶背景</dt><dd>{item.factfind || "—"}</dd>
          <dt>現有保障</dt><dd>{item.coverage || "—"}</dd>
          <dt>計劃書</dt><dd>{proposal
            ? <a className={s.link} href={proposal} target="_blank" rel="noopener noreferrer">開啟計劃書 <ExternalLink size={15} /></a>
            : item.proposal_url ? "連結無效，請編輯資料。" : "—"}</dd>
        </dl>
      )}
    </section>
    <section className={`${s.panel} ${s.pad}`}>
      <div className={s.header}>
        <h2>同一客戶嘅其他個案</h2>
        <button className={s.link} onClick={() => navigate("new", item.case_id)}><Plus size={17} />新增個案</button>
      </div>
      {other.map(c => <button key={c.case_id} className={s.related} onClick={() => navigate("detail", c.case_id)}>
        <span>{c.track} · {c.stage || "未填階段"} · {short(c.case_id)}</span><ChevronRight size={17} />
      </button>)}
      {!other.length && <p className={s.muted}>暫時只有呢宗個案。</p>}
    </section>
    <section className={`${s.panel} ${s.pad}`}>
      <h2><History size={19} />客戶時間線</h2>
      {!item.events.length && <p className={s.muted}>未有跟進紀錄。</p>}
      {item.events.map(event => <article key={event.id} className={s.event}>
        <div className={s.header}>
          <strong>{event.outcome.replace(/ \(\d+分\)$/, "")}</strong>
          <span className={s.tag}>{event.points ? `+${event.points} 分` : "不計分"}</span>
        </div>
        <small>{[event.act_date, event.stage, event.case_id && short(event.case_id)].filter(Boolean).join(" · ")}</small>
        {event.next_action && <p>下一步：{event.next_action}{event.next_date && `（${event.next_date}）`}</p>}
        {event.note && <p>{event.note}</p>}
      </article>)}
    </section>
  </>;
}

function Focused({ props, actions }: { props: Props; actions: Actions }) {
  const { mode, focus, cases, today, navigate } = props;
  const [item, setItem] = useState<Profile>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!focus) return;
    let current = true;
    api<Profile>(pathFor(focus)).then(
      result => { if (current) setItem(result); },
      err => { if (current) setError(message(err)); },
    );
    return () => { current = false; };
  }, [focus]);
  if (error) return <div className={s.error} role="alert">{error}<button className={s.link} onClick={actions.reload}>重新載入</button></div>;
  if (focus && !item) return <p role="status">載入個案中…</p>;
  if (mode === "new") return <NewCase {...actions} customer={item} cases={cases} today={today} />;
  if (!item) return null;
  return mode === "checkin" ? <Checkin {...actions} item={item} today={today} />
    : <Detail {...actions} item={item} cases={cases} today={today} navigate={navigate} />;
}

export default function Customers(props: Props) {
  const { mode, focus, navigate, refresh } = props;
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState<{ id: string; text: string }>();
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(undefined), 8000);
    return () => window.clearTimeout(timer);
  }, [notice]);
  const directory = mode === "list" || (!focus && mode !== "new");
  const actions: Actions = {
    cancel: () => focus && mode !== "detail" ? navigate("detail", focus) : navigate("list"),
    reload: () => setRevision(n => n + 1),
    saved: async (id, text, form) => {
      try { await refresh(); } catch { text += "。清單未能更新，請重新整理，毋須再提交。"; }
      if (!form.isConnected) return;
      setNotice({ id, text });
      setRevision(n => n + 1);
      navigate("detail", id);
    },
  };
  return <div className={s.workspace}>
    {directory ? <Directory {...props} /> : <>
      <button className={s.link} onClick={actions.cancel}><ArrowLeft size={17} />{focus && mode !== "detail" ? "返回客戶檔案" : "返回清單"}</button>
      {mode === "detail" && notice && notice.id === focus && <div role="status" className={s.success}><CircleCheck size={18} />{notice.text}</div>}
      <Focused key={`${mode}:${focus}:${revision}`} props={props} actions={actions} />
    </>}
  </div>;
}
