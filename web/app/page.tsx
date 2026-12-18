"use client";

import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft, ArrowRight, ChevronRight, Ellipsis, ExternalLink, KeyRound, LogOut, Plus, RotateCw, X,
} from "lucide-react";
import { api, ApiError, type User, type Case, type Overview } from "./client";
import { Home, Plan, Sales, Team } from "./panels";
import { admin, business, group, menu, pinned, resources, tools, ToolHub, type MenuKey } from "./Navigation";

const Customers = lazy(() => import("./Customers"));
const Performance = lazy(() => import("./Performance"));
const Prospects = lazy(() => import("./Prospects"));
const Calculators = lazy(() => import("./Calculators"));
const Proposals = lazy(() => import("./Proposals"));
const Reports = lazy(() => import("./Reports"));
const Resources = lazy(() => import("./Resources"));
const Intelligence = lazy(() => import("./Intelligence"));
const Settings = lazy(() => import("./Settings"));
const ClientBook = lazy(() => import("./ClientBook"));

export type Page = MenuKey | "detail" | "new";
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
  const [profile, setProfile] = useState<{avatar:string; team:string; protected:boolean}>();
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const [historyKey] = useState(() => crypto.randomUUID());
  const active = view.page === "new" || view.page === "detail" ? "list" : view.page;
  const parent = group(active);
  const leader = user.role === "Leader";
  const page = view.page;
  const drawer = useRef<HTMLDialogElement>(null);

  async function refresh() {
    const id = ++latest.current;
    setLoading(true); setError("");
    try {
      const [cases, overview, account] = await Promise.all([
        api<Case[]>("/cases"), api<Overview>("/overview"), api<NonNullable<typeof profile>>("/profile"),
      ]);
      if (latest.current === id) {
        setData({ cases, overview });
        setProfile(account);
      }
    } catch (e) {
      if (latest.current === id) setError((e as Error).message);
      throw e;
    } finally { if (latest.current === id) setLoading(false); }
  }
  useEffect(() => {
    history.replaceState({}, "", location.pathname);
    const reloadSummary = () => { void refresh().catch(() => {}); };
    reloadSummary();
    const back = (event: PopStateEvent) => {
      setView(event.state?.key === historyKey ? event.state.workspace : { page: "home" });
      setMore(false);
    };
    window.addEventListener("popstate", back);
    window.addEventListener("m2:refresh", reloadSummary);
    return () => {
      window.removeEventListener("popstate", back);
      window.removeEventListener("m2:refresh", reloadSummary);
    };
  }, []);
  useEffect(() => {
    if (more) drawer.current?.showModal();
    else drawer.current?.close();
  }, [more]);
  const navigate: Navigate = (page, id) => {
    history.pushState({ key: historyKey, workspace: { page, id } }, "", `#${page}`);
    setMore(false); setView({ page, id }); window.scrollTo(0, 0);
  };
  async function logout() {
    try { await api("/logout", "POST"); expired(); }
    catch { setError("未能登出，請再試。"); setMore(false); }
  }
  function navItem(key: MenuKey) {
    const [label, Icon] = menu[key];
    return <button key={key} onClick={() => navigate(key)} aria-current={active === key || parent === key ? "page" : undefined}
      className={key === "checkin" ? "navItem checkin" : "navItem"}>
      <Icon size={20} strokeWidth={1.85}/><span>{label}</span>
      {key === "home" && data && <small>{data.cases.filter(c => c.status === "open" && c.next_date && c.next_date <= data.overview.today).length}</small>}
    </button>;
  }
  function section(label:string, pages:readonly MenuKey[]) {
    return <div className="menuGroup"><div className="eyebrow">{label}</div>{pages.map(navItem)}</div>;
  }
  const account = <div className="identity">
    <button className="profileLink" aria-label="個人設定" onClick={() => navigate("settings")}>
      {profile?.avatar ? <img className="initial" src={profile.avatar} alt=""/> : <b className="initial">{user.username[0]}</b>}
      <span><strong>{user.username}</strong><small>{leader ? "團隊經理" : "團隊成員"} · 設定</small></span>
    </button>
    <button title="登出" aria-label="登出" onClick={logout}><LogOut size={19}/></button>
  </div>;
  const date = data && new Date(data.overview.today).toLocaleDateString("zh-HK",
    { timeZone: "Asia/Hong_Kong", year: "numeric", month: "long", day: "numeric", weekday: "long" });

  return <div className="shell">
    <aside className="rail">
      <Logo />
      <nav aria-label="主選單">
        {section("工作空間", pinned)}
        {section("業務分析", business)}
        {section("工具與資訊", ["tools","resources"])}
        {leader && section("管理", admin)}
      </nav>
      {account}
    </aside>
    <main className="main">
      <div className="topline">
        <div className="crumb">工作台<ChevronRight size={15}/><strong>{menu[active][0]}</strong></div>
        <Logo />
        <span className="date">{date}</span>
        <button disabled={loading} className="refresh" aria-label="重新整理" title="重新整理" onClick={() => void refresh().then(() => setRevision(v => v+1)).catch(() => {})}><RotateCw size={17}/></button>
        <button className="btn" onClick={() => navigate("checkin")}><Plus size={18}/>打卡</button>
      </div>
      {staging && <aside className="trialNotice"><strong>測試版</strong>只用模擬資料，請勿輸入真實客戶資料。</aside>}
      {error && <div className="notice" role="alert">{error} <button onClick={() => void refresh().catch(() => {})}>重試</button></div>}
      {!data && !error && <p role="status">載入工作台中…</p>}
      {parent && <button className="link returnHub" onClick={() => navigate(parent)}><ArrowLeft size={16}/>{menu[parent][0]}</button>}
      {data && profile && <Suspense fallback={<p role="status">載入功能中…</p>}>
        {view.page === "home" && <Home {...data} user={user} navigate={navigate}/>}
        {(view.page === "list" || view.page === "detail" || view.page === "new" || view.page === "checkin") &&
          <Customers cases={data.cases} today={data.overview.today} mode={view.page}
            focus={view.id ?? null} navigate={navigate} refresh={refresh}/>}
        {view.page === "sales" && <Sales {...data} navigate={navigate}/>}
        {view.page === "plan" && <Plan overview={data.overview}/>}
        {view.page === "team" && user.role === "Leader" && <Team overview={data.overview}/>}
        {(page === "tools" || page === "resources") && <ToolHub page={page} navigate={navigate}/>}
        {page === "prospects" && <Prospects cases={data.cases} today={data.overview.today} navigate={navigate} refresh={refresh}/>}
        {page === "book" && <ClientBook/>}
        {(page === "dashboard" || page === "ranking") && <Performance key={`${page}${revision}`} page={page} user={user}/>}
        {(page === "cashflow" || page === "gap" || page === "medical" || page === "pfin") && <Calculators key={page} page={page}/>}
        {page === "proposals" && <Proposals/>}
        {(page === "coach" || page === "news") && <Intelligence key={page} page={page} user={user} overview={data.overview}/>}
        {(page === "offers" || page === "forms" || page === "underwriting" || page === "recruit") &&
           <Resources key={`${page}${revision}`} page={page} user={user}/>}
        {page === "reports" && leader && <Reports/>}
        {(page === "settings" || (leader && (page === "accounts" || page === "health"))) &&
          <Settings key={page} page={page} user={user} profile={profile} avatar={avatar => setProfile({...profile,avatar})}/>}
      </Suspense>}
    </main>
    <nav className="dock" aria-label="手機選單">
      {pinned.map(navItem)}
      <button className="navItem" aria-expanded={more} onClick={() => setMore(!more)}
        aria-current={!pinned.some(key => key === active) ? "page" : undefined}>
        <Ellipsis size={20}/>更多
      </button>
    </nav>
    <dialog ref={drawer} className="sheetBackdrop" aria-label="更多功能" onClose={() => setMore(false)} onClick={() => setMore(false)}>
      <section className="sheet" onClick={e => e.stopPropagation()}>
        <div className="between"><h2>更多功能</h2><button onClick={() => setMore(false)} aria-label="關閉"><X size={20}/></button></div>
        {account}
        {section("業務分析", business)}
        {section("客戶工具", tools)}
        {section("業務資源", resources)}
        {leader && section("管理", admin)}
      </section>
    </dialog>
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
