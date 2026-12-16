"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Camera, CircleCheck, KeyRound, ShieldCheck, UserPlus } from "lucide-react";
import { api, type User } from "./client";
import Reminders from "./Reminders";
import s from "./settings.module.css";

type Profile = { avatar: string; team: string; protected: boolean };
type Account = { username: string; role: string; active: boolean; must_change: boolean; locked: boolean };
const actions = { reset: "重設密碼", enable: "重新啟用", disable: "停用", create: "開戶" };
type Health = {
  staging: boolean; drive: boolean; telegram: boolean;
  counts: { accounts: number; cases: number; events: number; reports: number };
  log: { actor: string; account: string; action: keyof typeof actions; recorded_at: string }[];
};

function Settings({user, profile, avatar}: {user:User; profile: Profile; avatar: (image:string)=>void}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function save(e: FormEvent<HTMLFormElement>, photo: boolean) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      if (photo) {
        const file = data.get("photo") as File;
        if (!file?.size || file.size > 2_000_000) throw new Error("請揀 2 MB 以內嘅 JPG 或 PNG。");
        const image = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(",")[1]);
          reader.onerror = () => reject(new Error("未能讀取相片。"));
          reader.readAsDataURL(file);
        });
        avatar((await api<{avatar:string}>("/profile/avatar", "POST", {image})).avatar);
        setMessage("已更新頭像。");
      } else {
        if (data.get("password") !== data.get("confirm")) throw new Error("兩次密碼唔一致。");
        await api("/profile/password", "POST", {current:data.get("current"), password:data.get("password")});
        setMessage("密碼已更新，其他裝置需要重新登入。");
      }
      form.reset();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  return <>
    <h1>個人設定</h1>
    <div className="dashboard">
      <div className="stack">
        <section className="card stack">
          <div className={s.person}>
            {profile.avatar ? <img alt="頭像" src={profile.avatar}/> : <b className="initial">{user.username[0]}</b>}
            <div><h2>{user.username}</h2><p className="sub">{profile.team || "Tim Team"} · {user.role === "Leader" ? "團隊經理" : "團隊成員"}</p></div>
          </div>
          <form className={s.row} onSubmit={e => save(e, true)}>
            <input aria-label="選擇頭像" name="photo" type="file" accept="image/jpeg,image/png" required/>
            <button className="lightBtn" disabled={busy}><Camera size={16}/>更新頭像</button>
          </form>
        </section>
        {error && <div className="notice" role="alert">{error}</div>}
        {message && <p role="status">{message}</p>}
        <section className="card stack">
          <h2><KeyRound size={18}/>更改密碼</h2>
          {profile.protected ? <p className="sub">示範帳戶使用測試版部署密碼。新開嘅個人測試帳戶可以自行改密碼。</p>
            : <form className="stack" onSubmit={e => save(e, false)}>
              <label>現時密碼<input name="current" type="password" autoComplete="current-password" required/></label>
              <label>新密碼<input name="password" type="password" autoComplete="new-password" minLength={6} required/></label>
              <label>確認新密碼<input name="confirm" type="password" autoComplete="new-password" required/></label>
              <button className="btn" disabled={busy}>更新密碼</button>
            </form>}
        </section>
      </div>
      <div className="stack">
        <Reminders/>
        <section className="card"><h2>加到手機主畫面</h2>
          <p className="sub">iPhone：用 Safari 開啟，按「分享」→「加入主畫面」。</p>
          <p className="sub">Android：用 Chrome 開啟，按選單 →「加到主畫面」。</p>
        </section>
      </div>
    </div>
  </>;
}

function Accounts() {
  const [rows, setRows] = useState<Account[]>();
  const [error, setError] = useState("");
  const [issued, setIssued] = useState<{name:string; password:string}>();
  const [busy, setBusy] = useState(false);
  const load = () => api<Account[]>("/admin/accounts").then(setRows).catch(e => setError(e.message));
  useEffect(() => { void load(); }, []);
  async function update(username:string, action:keyof typeof actions, role?:string) {
    if (busy || issued) return;
    if ((action !== "create" || role === "Leader") &&
        !window.confirm(`確認${actions[action]}：${username}？${role === "Leader" ? "經理有權管理其他成員。" : "現有登入會失效。"}`)) return;
    setBusy(true); setError("");
    try {
      const result = action === "create"
        ? await api<{temporary:string}>("/admin/accounts", "POST", {username,role})
        : await api<{temporary:string|null}>("/admin/manage", "POST", {username,action});
      if (result.temporary) setIssued({name:username,password:result.temporary});
      window.dispatchEvent(new Event("m2:refresh"));
      await load();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); window.scrollTo(0,0); }
  }
  return <>
    <h1>帳戶管理</h1>
    {error && <div className="notice" role="alert">{error}</div>}
    {issued && <section className={`card stack ${s.receipt}`} role="status">
      <h2>{issued.name} · 臨時密碼</h2>
      <code>{issued.password}</code><p>只會顯示一次，請私下交俾本人。首次登入必須改密碼。</p>
      <button className="btn" onClick={() => setIssued(undefined)}>已記低，隱藏密碼</button>
    </section>}
    <section className="card stack">
      <h2><UserPlus size={18}/>新增帳戶</h2>
      <form className={s.row} onSubmit={e => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        void update(String(fields.get("name")).trim(), "create", String(fields.get("role")));
      }}>
        <label>登入名<input name="name" placeholder="英文開頭，2 至 20 字" pattern={"[A-Za-z][A-Za-z0-9_.\\-]{1,19}"} required autoComplete="off"/></label>
        <label>角色<select name="role"><option value="Member">團隊成員</option><option value="Leader">團隊經理</option></select></label>
        <button className="btn" disabled={busy || !!issued}>開戶及產生臨時密碼</button>
      </form>
    </section>
    <section className="card">
      <h2>現有帳戶{rows ? ` · ${rows.length}` : ""}</h2>
      {!rows && !error && <p role="status">載入中…</p>}
      {rows?.map(r => <div className={s.line} key={r.username}>
        <div><strong>{r.username}</strong><p className="sub">{r.role} · {!r.active ? "已停用" : r.must_change ? "首次登入需改密碼" : "使用中"}</p></div>
        {!r.locked && <div className={s.buttons}>
          {r.active && <button className="link" disabled={busy || !!issued} onClick={() => update(r.username,"reset")}>重設密碼</button>}
          <button className="lightBtn" disabled={busy || !!issued} onClick={() => update(r.username,r.active ? "disable":"enable")}>
            {r.active ? "停用":"重新啟用"}</button></div>}
      </div>)}
    </section>
  </>;
}

function HealthPanel() {
  const [health, setHealth] = useState<Health>();
  const [error, setError] = useState("");
  useEffect(() => { api<Health>("/admin/health").then(setHealth).catch(e => setError(e.message)); }, []);
  if (error) return <div role="alert">{error}</div>;
  if (!health) return <p role="status">檢查中…</p>;
  return <>
    <h1>系統狀態</h1>
    <div className="dashboard">
      <section className="card stack">
        <h2><CircleCheck size={20}/>PostgreSQL 已連線</h2>
        <div className="twoStats"><div>啟用帳戶<b>{health.counts.accounts}</b></div><div>個案<b>{health.counts.cases}</b></div></div>
        <div className="twoStats"><div>活動與跟進<b>{health.counts.events}</b></div><div>業績紀錄<b>{health.counts.reports}</b></div></div>
      </section>
      <section className="card"><h2><ShieldCheck size={18}/>服務設定</h2>
        <p className="sub">{health.staging ? "測試版 · 外部服務已停用" : "服務設定狀態，並非即時連線測試"}</p>
        <div className={s.line}>Google Drive<b>{health.drive ? "已設定":"未啟用"}</b></div>
        <div className={s.line}>Telegram<b>{health.telegram ? "已設定":"未啟用"}</b></div>
      </section>
    </div>
    <section className="card"><h2>最近帳戶操作</h2>
      {!health.log.length && <p className="sub">未有操作紀錄。</p>}
      {health.log.map((item,i) => <div key={i} className={s.line}>
        <span>{item.actor} · {actions[item.action]} · {item.account}</span>
        <time className="sub">{new Date(item.recorded_at).toLocaleString("zh-HK",{timeZone:"Asia/Hong_Kong"})} HKT</time>
      </div>)}
    </section>
  </>;
}

export default function Admin(props: {page:"settings"|"accounts"|"health"; user:User; profile:Profile; avatar:(image:string)=>void}) {
  return <div className={`stack ${s.root}`}>
    {props.page === "settings" ? <Settings {...props}/> : props.user.role === "Leader" &&
      (props.page === "accounts" ? <Accounts/> : <HealthPanel/>)}
  </div>;
}
