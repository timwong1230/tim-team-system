"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowRight, ChartNoAxesCombined, ChevronRight, Ellipsis, ExternalLink, House,
  KeyRound, LogOut, Plus, RotateCw, Sparkles, Target, UserRound, Users, X,
} from "lucide-react";
import Customers from "./Customers";
import { api, ApiError, type User, type Case, type Overview } from "./client";
import { Coach, Home, Plan, Sales, Team } from "./panels";

const menu = [
  ["home", "我的主頁", House], ["list", "客戶中心", UserRound],
  ["checkin", "打卡", Plus], ["coach", "AI Tim", Sparkles],
  ["sales", "銷售進度", ChartNoAxesCombined], ["plan", "MDRT 試算", Target],
  ["team", "團隊總覽", Users],
] as const;
export type Page = typeof menu[number][0] | "detail" | "new";
export type Navigate = (page: Page, id?: string) => void;
const oldApp = "https://tim-team-system.streamlit.app/";
const staging = process.env.NEXT_PUBLIC_M2_STAGING === "1";

function Logo() {
  return <div className="logo">M<span>+</span>2<small>TIM TEAM</small></div>;
}

function Login({ change, done }: { change: boolean; done: (user: User) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const password = fields.get("password");
    if (change && password !== fields.get("confirm")) return setError("兩次密碼唔一致。");
    setError(""); setBusy(true);
    try {
      done(await api<User>(change ? "/change-password" : "/login", "POST",
        change ? { password } : { username: fields.get("username"), password }));
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  return <main className="entrance">
    <div className="loginBox">
      <div className="cover"><Logo /><p>每次跟進，<br />都由了解開始。</p></div>
      <form className="loginForm" onSubmit={submit}>
        <div className="eyebrow">TIM TEAM &nbsp; / &nbsp; WORKSPACE</div>
        <h1>{change ? "設定新密碼" : "歡迎返嚟"}</h1>
        <p>{change ? "首次登入需更改密碼，最少 6 個字。" : staging
          ? "測試版 · 只用示範帳戶及測試密碼，請勿輸入真實客戶資料。"
          : "用你嘅團隊帳戶登入工作台。"}</p>
        {!change && <label>登入名<input name="username" autoComplete="username" required autoCapitalize="none" /></label>}
        <label>{change ? "新密碼" : "密碼"}<input type="password" name="password" autoComplete={change ? "new-password" : "current-password"} required /></label>
        {change && <label>確認密碼<input type="password" name="confirm" autoComplete="new-password" required /></label>}
        {error && <span role="alert">{error}</span>}
        <button className="btn" disabled={busy}>{busy ? "處理中…" : change ? "儲存並進入" : "登入工作台"}<ArrowRight size={18}/></button>
        {!staging && <a href={oldApp}>使用原版 Streamlit <ExternalLink size={14}/></a>}
      </form>
    </div>
  </main>;
}

function Workspace({ user, expired }: { user: User; expired: () => void }) {
  const [view, setView] = useState<{ page: Page; id?: string }>({ page: "home" });
  const [more, setMore] = useState(false);
  const [data, setData] = useState<{ cases: Case[]; overview: Overview }>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const [historyKey] = useState(() => crypto.randomUUID());
  const active = view.page === "new" || view.page === "detail" ? "list" : view.page;
  const pages = menu.filter(([key]) => key !== "team" || user.role === "Leader");

  async function refresh() {
    const id = ++latest.current;
    setLoading(true); setError("");
    try {
      const [cases, overview] = await Promise.all([api<Case[]>("/cases"), api<Overview>("/overview")]);
      if (latest.current === id) setData({ cases, overview });
    } catch (e) {
      if (latest.current === id) setError((e as Error).message);
      throw e;
    } finally { if (latest.current === id) setLoading(false); }
  }
  useEffect(() => {
    history.replaceState({}, "", location.pathname);
    void refresh().catch(() => {});
    const back = (event: PopStateEvent) => {
      setView(event.state?.key === historyKey ? event.state.workspace : { page: "home" });
      setMore(false);
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  const navigate: Navigate = (page, id) => {
    history.pushState({ key: historyKey, workspace: { page, id } }, "", `#${page}`);
    setMore(false); setView({ page, id }); window.scrollTo(0, 0);
  };
  async function logout() {
    try { await api("/logout", "POST"); expired(); }
    catch { setError("未能登出，請再試。"); setMore(false); }
  }
  const navItems = pages.map(([key, label, Icon], i) =>
    <button key={key} onClick={() => navigate(key)} aria-current={active === key ? "page" : undefined}
      className={`navItem ${key}`}>
      <Icon size={20} strokeWidth={1.85}/><span>{label}</span>
      {i === 0 && data && <small>{data.cases.filter(c => c.status === "open" && c.next_date && c.next_date <= data.overview.today).length}</small>}
    </button>);
  const extra = <>
    {navItems.slice(4)}
    {!staging && <>
      <a className="navItem" target="_blank" rel="noopener noreferrer" href={oldApp}>
        <ExternalLink size={18}/>原版工具與報表</a>
      <p className="hint">計劃書、IRIS、Drive 等工具仍在原版，兩邊資料獨立。</p>
    </>}
  </>;
  const account = <div className="identity">
    <b className="initial">{user.username[0]}</b>
    <div><strong>{user.username}</strong><small>{user.role === "Leader" ? "團隊經理" : "團隊成員"}</small></div>
    <button title="登出" aria-label="登出" onClick={logout}><LogOut size={19}/></button>
  </div>;
  const date = data && new Date(data.overview.today).toLocaleDateString("zh-HK",
    { timeZone: "Asia/Hong_Kong", year: "numeric", month: "long", day: "numeric", weekday: "long" });

  return <div className="shell">
    <aside className="rail">
      <Logo />
      <nav aria-label="主選單"><div className="eyebrow">工作空間</div>
        {navItems.slice(0, 4)}
        <div className="eyebrow">業務分析</div>{extra}
      </nav>
      {account}
    </aside>
    <main className="main">
      <div className="topline">
        <div className="crumb">工作台<ChevronRight size={15}/><strong>{pages.find(([key]) => key === active)?.[1]}</strong></div>
        <Logo />
        <span className="date">{date}</span>
        <button disabled={loading} className="refresh" aria-label="重新整理" title="重新整理" onClick={() => void refresh().catch(() => {})}><RotateCw size={17}/></button>
        <button className="btn" onClick={() => navigate("checkin")}><Plus size={18}/>打卡</button>
      </div>
      {staging && <aside className="trialNotice"><strong>測試版</strong>只用模擬資料，請勿輸入真實客戶資料。</aside>}
      {error && <div className="notice" role="alert">{error} <button onClick={() => void refresh().catch(() => {})}>重試</button></div>}
      {!data && !error && <p role="status">載入工作台中…</p>}
      {data && <>
        {view.page === "home" && <Home {...data} user={user} navigate={navigate}/>}
        {(view.page === "list" || view.page === "detail" || view.page === "new" || view.page === "checkin") &&
          <Customers cases={data.cases} today={data.overview.today} mode={view.page}
            focus={view.id ?? null} navigate={navigate} refresh={refresh}/>}
        {view.page === "sales" && <Sales {...data} navigate={navigate}/>}
        {view.page === "plan" && <Plan overview={data.overview}/>}
        {view.page === "team" && user.role === "Leader" && <Team overview={data.overview}/>}
        {view.page === "coach" && <Coach overview={data.overview}/>}
      </>}
    </main>
    <nav className="dock" aria-label="手機選單">
      {navItems.slice(0, 4)}
      <button className="navItem" aria-expanded={more} onClick={() => setMore(!more)}
        aria-current={pages.slice(4).some(([key]) => key === active) ? "page" : undefined}>
        <Ellipsis size={20}/>更多
      </button>
    </nav>
    {more && <div className="sheetBackdrop" onClick={() => setMore(false)}>
      <section className="sheet" aria-label="更多功能" onClick={e => e.stopPropagation()}>
        <div className="between"><h2>更多功能</h2><button onClick={() => setMore(false)} aria-label="關閉"><X size={20}/></button></div>
        {extra}{account}
      </section>
    </div>}
  </div>;
}

export default function Page() {
  const [user, setUser] = useState<User | null>();
  const [error, setError] = useState("");
  useEffect(() => {
    let restoring = true;
    const expired = () => { restoring = false; setUser(null); };
    window.addEventListener("m2:expired", expired);
    api<User>("/session").then(value => { if (restoring) setUser(value); }).catch(e => {
      if (restoring && !(e instanceof ApiError && e.status === 401)) setError(e.message);
    });
    return () => {
      restoring = false;
      window.removeEventListener("m2:expired", expired);
    };
  }, []);
  useEffect(() => {
    if (!user) return;
    let timer: number;
    let deadline: number;
    function reset() {
      window.clearTimeout(timer);
      deadline = Date.now() + 30 * 60 * 1000;
      timer = window.setTimeout(() => setUser(null), deadline - Date.now());
    }
    function check() { if (Date.now() >= deadline) setUser(null); }
    reset();
    window.addEventListener("m2:active", reset);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("m2:active", reset);
      document.removeEventListener("visibilitychange", check);
    };
  }, [user]);
  if (error) return <main className="entrance"><div className="notice" role="alert">{error}<button onClick={() => location.reload()}>重試</button></div></main>;
  if (user === undefined) return <main className="entrance" role="status"><KeyRound size={24}/> 正在開啟工作台…</main>;
  if (!user || user.must_change) return <Login key={user?.username || "login"} change={!!user} done={setUser}/>;
  return <Workspace user={user} expired={() => setUser(null)}/>;
}
