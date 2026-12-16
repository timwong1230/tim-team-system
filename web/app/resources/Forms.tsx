import { useState } from "react";
import { Download, ExternalLink, FileText, Upload } from "lucide-react";
import { api, download } from "../client";
import { fileData, normalize, root, SearchBox, useAction } from "./common";
import s from "../resources.module.css";

type Document = {
  id: string; title: string; filename: string; size_bytes: number; note: string; category: string;
  uploaded_by: string; uploaded_at: string | null; url?: string; example?: boolean;
};
export type Library = {
  forms: Document[]; folder: string; extensions: string[]; categories: string[]; staging: boolean; connected: boolean;
};
type Reload = (message: string) => void;
const url = `${root}/forms`;

function size(bytes: number) {
  if (!bytes) return "";
  if (bytes < 1024) return ` · ${bytes} B`;
  return bytes < 1048576 ? ` · ${(bytes / 1024).toFixed(1)} KB` : ` · ${(bytes / 1048576).toFixed(1)} MB`;
}

function Manage({ data, reload }: { data: Library; reload: Reload }) {
  const { run, busy, status } = useAction();
  const [folder, setFolder] = useState(data.folder);
  const [category, setCategory] = useState(data.categories[0]);
  const [note, setNote] = useState("");
  return <details className="card">
    <summary>管理文件 · 上載{!data.staging && "及 Drive 設定"}</summary>
    <fieldset className={s.group} disabled={busy}>
      <p className="sub">團隊所有成員都可以下載，請勿上載客戶個人資料。{data.staging && "測試環境只用本地檔案。"}</p>
      <div className={s.grid}>
        <label>新文件分類<select value={category} onChange={e => setCategory(e.target.value)}>
          {data.categories.map(c => <option key={c}>{c}</option>)}
        </select></label>
        <label>新文件備註（選填）<input maxLength={500} value={note} onChange={e => setNote(e.target.value)} /></label>
      </div>
      <form className={s.inset} onSubmit={e => {
        e.preventDefault();
        const fields = new FormData(e.currentTarget);
        const file = fields.get("upload") as File;
        void run(async () => {
          await api(url, "POST", { category, note, title: fields.get("title"), filename: file.name, data: await fileData(file) });
          reload(`已上載 ${file.name}。`);
        });
      }}>
        <div className={s.grid}>
          <label>本地檔案（5 MB 內）<input type="file" name="upload" required accept={data.extensions.join(",")} /></label>
          <label>標題（選填）<input name="title" placeholder="預設使用檔案名稱" maxLength={200} /></label>
        </div>
        <div><button className="btn"><Upload size={16} />上載到團隊清單</button></div>
      </form>
      {!data.staging && <div className={s.inset}>
        <strong>Google Drive · 唯讀</strong>
        <p className="sub">請將專用資料夾分享畀服務帳戶檢視。同步只會加入新文件，唔會更改 Drive 權限或刪除原檔。</p>
        {!data.connected && <p className={s.callout}>伺服器未連接 Drive，仍可先儲存設定。</p>}
        <label>資料夾連結或 ID（留空可清除設定）
          <input value={folder} maxLength={1000} onChange={e => setFolder(e.target.value)} placeholder="https://drive.google.com/drive/folders/…" />
        </label>
        <div className={s.row}>
          <button className="lightBtn" disabled={folder === data.folder} onClick={() => run(async () => {
            await api(`${url}/folder`, "POST", { folder });
            reload("已儲存 Drive 資料夾設定。");
          })}>儲存資料夾</button>
          <button className="btn" disabled={!data.connected || !data.folder || data.folder !== folder} onClick={() => run(async () => {
            const result = await api<{ added: number; skipped: number }>(`${url}/sync`, "POST", { category, note });
            reload(`同步完成，新增 ${result.added} 份，略過 ${result.skipped} 份。`);
          })}>同步 Drive 資料夾</button>
        </div>
      </div>}
      {status}
    </fieldset>
  </details>;
}

function DocumentCard({ item, leader, reload, connected }: {
  item: Document; leader: boolean; reload: Reload; connected: boolean;
}) {
  const { run, busy, status } = useAction();
  const id = item.id;
  const date = item.uploaded_at && new Date(item.uploaded_at).toLocaleDateString("zh-HK", { timeZone: "Asia/Hong_Kong" });
  return <article className={`card ${s.group}`}>
    <div className={s.row}><FileText size={18} /><span className={s.tag}>{item.category}</span></div>
    <h2>{item.title}</h2>
    <p className="sub">{item.filename}{size(item.size_bytes)}</p>
    {item.note && <p>{item.note}</p>}
    <p className="sub">{[item.uploaded_by, date].filter(Boolean).join(" · ")}</p>
    <div className={s.row}>
      {(!item.url || connected) && <button className="btn" disabled={busy}
        onClick={() => run(() => download(`${url}/download`, { id }, item.filename))}><Download size={16} />下載</button>}
      {item.url && <a href={item.url} rel="noopener noreferrer" target="_blank" className="lightBtn">Drive 開啟<ExternalLink size={15} /></a>}
      {leader && !item.example && <button className={s.remove} disabled={busy} onClick={() => {
        if (confirm(`從團隊清單刪除「${item.title}」？${item.url ? "Drive 原檔會保留。" : "本地檔案將永久刪除。"}`)) {
          void run(async () => { await api(`${url}/remove`, "POST", { id }); reload("已從清單刪除文件。"); });
        }
      }}>刪除</button>}
    </div>
    {status}
  </article>;
}

export function Forms({ data, leader, reload }: { data: Library; leader: boolean; reload: Reload }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const term = normalize(query);
  const items = data.forms.filter(item => (!category || item.category === category) &&
    normalize([item.title, item.category, item.filename, item.note, item.uploaded_by].join(" ")).includes(term));
  const options = new Set([...data.categories, ...data.forms.map(item => item.category)]);
  return <>
    <header><h1>常用表格</h1><p className="sub">簽單、行政、培訓及招募文件 · 只供團隊使用</p></header>
    {leader && <Manage data={data} reload={reload} />}
    <section className={`${s.row} card`}>
      <SearchBox hint="搜尋文件、備註或上載人" value={query} set={setQuery} />
      <select aria-label="文件分類" value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">全部分類</option>
        {[...options].map(c => <option key={c}>{c}</option>)}
      </select>
      <span className="sub">{items.length} 份文件</span>
    </section>
    {!items.length && <p className="sub">{data.forms.length ? "搵唔到相關文件，請試其他分類或關鍵字。" : "暫時未有文件，請聯絡 Leader 加入文件。"}</p>}
    <div className={s.grid}>
      {items.map(item => <DocumentCard key={item.id} item={item} reload={reload} leader={leader} connected={data.connected} />)}
    </div>
  </>;
}
