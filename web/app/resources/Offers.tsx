import { useState } from "react";
import { Download, Pencil, Plus } from "lucide-react";
import { api, download } from "../client";
import { fileData, normalize, root, SearchBox, useAction } from "./common";
import s from "../resources.module.css";

const labels = { customer: "客戶優惠", agent: "營業員獎賞" };
const url = `${root}/offers`;
type Item = { section: string; product: string; offer: string; note: string };
type Draft = { rows: Item[]; banner: string; footnote: string };
export type Catalog = Draft & {
  current: string; quarter: string; kind: keyof typeof labels; custom: boolean; version: string;
  quarters: Record<string, { label: string; period: string }>; tokens: string[];
  sections: { title: string; columns: string[]; rows: string[][] }[];
};

function Editor({ data, reload, cancel }: {
  data: Catalog; reload: (message: string) => void; cancel: () => void;
}) {
  const { quarter, kind, version } = data;
  const [draft, setDraft] = useState<Draft>({ rows: data.rows, banner: data.banner, footnote: data.footnote });
  const [active, setActive] = useState(0);
  const [source, setSource] = useState("");
  const [dirty, setDirty] = useState(false);
  const { run, busy, status } = useAction();
  const { rows } = draft;
  const row = rows[active];
  const label = `${quarter} ${labels[kind]}`;
  const invalid = rows.findIndex(item => !item.product.trim() || !item.offer.trim());
  const linked = kind === "customer" && [...new Set(rows.filter(item =>
    data.tokens.some(t => item.product.includes(t))).map(item => item.product))];

  function update(fields: Partial<Draft>) {
    setDraft({ ...draft, ...fields }); setDirty(true);
  }
  function edit(fields: Partial<Item>) {
    update({ rows: rows.map((v, i) => i === active ? { ...v, ...fields } : v) });
  }
  function move(step: number) {
    const next = [...rows];
    next.splice(active, 1); next.splice(active + step, 0, row);
    update({ rows: next }); setActive(active + step);
  }
  function save(reset: boolean) {
    if (!confirm(reset ? `清除 ${label} 所有自訂內容，還原預設？` : `確認發佈 ${label} 共 ${rows.length} 項？`)) return;
    void run(async () => {
      await api(url, "POST", { quarter, kind, version, reset, ...reset ? { rows: [] } : draft });
      reload(reset ? "已還原預設。" : `已儲存 ${label} 共 ${rows.length} 項。`);
    });
  }
  return <section className={`card ${s.group}`}>
    <h2><Pencil size={18} />編輯 {label}</h2>
    <p className="sub">儲存後團隊會見到呢份清單，只影響所選季度及類型。</p>
    <fieldset className={s.group} disabled={busy}>
      <form className={s.inset} onSubmit={e => {
        e.preventDefault();
        if (dirty && !confirm("解析會以已發佈版本為基礎，取代未儲存嘅修改，繼續？")) return;
        const fields = new FormData(e.currentTarget);
        const file = fields.get("pdf") as File;
        void run(async () => {
          const result = await api<Draft & { parsed: number; pages: number }>(`${url}/preview`, "POST", {
            quarter, kind, version, mode: fields.get("mode"), data: await fileData(file),
          });
          update({ rows: result.rows, banner: result.banner, footnote: result.footnote });
          setActive(0); setSource(`${file.name} · ${result.pages} 頁 · 識別到 ${result.parsed} 項，未儲存。`);
        });
      }}>
        <strong>由 PDF 匯入</strong>
        <p className="sub">只用本機關鍵字解析，不會上載到 AI。請逐項核對條件、金額同限期。</p>
        <div className={s.row}>
          <label className={s.grow}>Flash Report／優惠單張（5 MB 內）<input required name="pdf" type="file" accept=".pdf,application/pdf" /></label>
          <label>匯入方式<select name="mode"><option value="merge">合併已發佈項目</option><option value="replace">取代全部項目</option></select></label>
          <button className="lightBtn">解析 PDF</button>
        </div>
        {source && <p className={s.success}>{source}</p>}
      </form>
      <label>推廣期／總覽<textarea maxLength={2000} value={draft.banner} onChange={e => update({ banner: e.target.value })} /></label>
      <label>條款備註<textarea maxLength={2000} value={draft.footnote} onChange={e => update({ footnote: e.target.value })} /></label>
      <div className={s.row}>
        <label className={s.grow}>選擇項目（{rows.length}）
          <select disabled={!rows.length} value={active} onChange={e => setActive(Number(e.target.value))}>
            {rows.map((item, i) => <option key={i} value={i}>{i + 1}. {item.product || "新項目"}</option>)}
          </select>
        </label>
        <button className="lightBtn" onClick={() => {
          update({ rows: [...rows, { section: "", product: "", offer: "", note: "" }] }); setActive(rows.length);
        }}><Plus size={16} />新增項目</button>
      </div>
      {row && <div className={s.inset}>
        <div className={s.grid}>
          <label>分類<input maxLength={200} value={row.section} onChange={e => edit({ section: e.target.value })} /></label>
          <label>產品／項目（必填）<input maxLength={500} value={row.product} onChange={e => edit({ product: e.target.value })} /></label>
        </div>
        <label>詳情（必填）<textarea rows={4} maxLength={5000} value={row.offer} onChange={e => edit({ offer: e.target.value })} /></label>
        <label>備註<textarea maxLength={2000} value={row.note} onChange={e => edit({ note: e.target.value })} /></label>
        <div className={s.row}>
          <button className="lightBtn" disabled={!active} onClick={() => move(-1)}>上移</button>
          <button className="lightBtn" disabled={active === rows.length - 1} onClick={() => move(1)}>下移</button>
          <button className={s.remove} onClick={() => {
            update({ rows: rows.filter((_, i) => i !== active) }); setActive(Math.max(0, active - 1));
          }}>刪除此項</button>
        </div>
      </div>}
      {linked && <p className="sub">符合計劃書產品關鍵字：{linked.join("、") || "暫無"}</p>}
      {invalid >= 0 && <p className="sub">請填寫第 {invalid + 1} 項嘅產品及詳情。</p>}
      {!rows.length && <p className="sub">請新增項目，或還原預設清單。</p>}
      <div className={s.row}>
        <button className="btn" disabled={invalid >= 0 || !rows.length || !dirty} onClick={() => save(false)}>確認儲存 {rows.length} 項</button>
        <button className="lightBtn" onClick={() => { if (!dirty || confirm("放棄未儲存嘅修改？")) cancel(); }}>取消</button>
        {data.custom && <button className={s.remove} onClick={() => save(true)}>還原預設</button>}
      </div>
    </fieldset>
    {status}
  </section>;
}

export function Offers({ data, leader, change, reload }: {
  data: Catalog; leader: boolean; change: (filter: string) => void; reload: (message: string) => void;
}) {
  const { quarter, kind } = data;
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState(false);
  const { run, busy, status } = useAction();
  const term = normalize(query);
  const sections = data.sections.map(section => ({
    ...section, rows: section.rows.filter(row => normalize([section.title, ...row].join(" ")).includes(term)),
  })).filter(section => section.rows.length);
  const count = sections.reduce((n, section) => n + section.rows.length, 0);
  return <>
    <header><h1>季度優惠及獎賞</h1><p className="sub">現時季度 {data.current} · 只供內部參考，條款以官方文件為準。</p></header>
    {editing ? <Editor data={data} reload={reload} cancel={() => setEditing(false)} /> : <>
      <section className={`card ${s.group}`}>
        <div className={s.row}>
          <label className={s.grow}>季度<select value={quarter} onChange={e => change(`offers?quarter=${e.target.value}&kind=${kind}`)}>
            {Object.entries(data.quarters).map(([q, meta]) =>
              <option key={q} value={q}>{q} {meta.label}（{meta.period}）</option>)}
          </select></label>
          <SearchBox hint="搜尋產品、優惠或獎賞" value={query} set={setQuery} />
          {leader && <button className="lightBtn" onClick={() => setEditing(true)}><Pencil size={16} />管理／匯入 PDF</button>}
        </div>
        <div className="tabs">
          {Object.entries(labels).map(([k, label]) => <button key={k} aria-pressed={kind === k}
            onClick={() => { if (kind !== k) change(`offers?quarter=${quarter}&kind=${k}`); }}>{label}</button>)}
        </div>
        {data.banner && <p className={s.callout}>{data.banner}</p>}
        <p className="sub">{data.custom ? "團隊自訂" : "預設清單"} · {sections.length} 個分類 · {count} 項</p>
        {!count && <p>{term ? "搵唔到相關項目，請試其他關鍵字。" : "呢季暫時未有資料，可切換至 Q4 查看預設清單。"}</p>}
      </section>
      {sections.map(section => <section key={section.title} className={`card ${s.group}`}>
        <h2>{section.title}</h2>
        <table className={s.table}>
          <thead><tr>{section.columns.map(col => <th key={col} scope="col">{col}</th>)}</tr></thead>
          <tbody>{section.rows.map((row, i) => <tr key={i}>{section.columns.map((col, j) =>
            <td key={col} data-label={col}>{row[j] || "—"}</td>)}</tr>)}</tbody>
        </table>
      </section>)}
      {data.footnote && <p className="sub">{data.footnote.replace("static/promos/crisis-allsupporter-100pct-q4-2026.pdf", "下方優惠單張")}</p>}
      {quarter === "Q4" && kind === "customer" && <div>
        <button className="lightBtn" disabled={busy} onClick={() => run(() =>
          download(`${url}/leaflet`, {}, "危疾全應援-2026-Q4.pdf"))}><Download size={16} />危疾全應援 · 2026 Q4 優惠單張</button>
        {status}
      </div>}
    </>}
  </>;
}
