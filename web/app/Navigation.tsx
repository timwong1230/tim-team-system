"use client";

import {
  Activity, ArrowRight, BookOpenCheck, BriefcaseBusiness, ChartNoAxesCombined, ChevronRight,
  CircleUserRound, ClipboardList, ContactRound, FileText, FolderOpen, Gift, HeartPulse, House, Landmark,
  LayoutDashboard, Newspaper, Plus, RefreshCw, Scale, ShieldCheck, Sparkles, Target,
  Trophy, UserRound, UserRoundCog, Users, Wallet,
} from "lucide-react";
import type { Navigate } from "./page";

export const menu = {
  home: ["我的主頁", House], list: ["客戶中心", UserRound], checkin: ["打卡", Plus], coach: ["AI Tim", Sparkles],
  prospects: ["準客戶名單", ClipboardList], book: ["在保客戶", ContactRound],
  dashboard: ["團隊業績", LayoutDashboard],
  ranking: ["龍虎榜", Trophy], sales: ["銷售進度", ChartNoAxesCombined], plan: ["MDRT 試算", Target],
  tools: ["客戶工具", BriefcaseBusiness], resources: ["業務資源", FolderOpen],
  proposals: ["計劃書", FileText, "揀選產品、整理建議及製作 PDF"],
  gap: ["保障缺口", ShieldCheck, "比較現有保障同家庭需要"],
  cashflow: ["收支分析", Wallet, "整理每月收入、支出同現金流"],
  medical: ["醫療融資", HeartPulse, "試算醫療開支同融資安排"],
  pfin: ["保費融資", Landmark, "比較貸款成本同保單回報"],
  underwriting: ["疾病核保", BookOpenCheck, "查閱常見疾病核保指引"],
  recruit: ["招募工具", Scale, "對比唔同公司嘅新人 Package"],
  news: ["每日新聞", Newspaper, "掌握市場消息同客戶話題"],
  offers: ["季度優惠", Gift, "查看客戶優惠同營業員獎賞"],
  forms: ["常用表格", FolderOpen, "按分類搜尋同下載文件"],
  team: ["團隊總覽", Users], reports: ["業績報告同步", RefreshCw],
  accounts: ["帳戶管理", UserRoundCog], health: ["系統狀態", Activity], settings: ["個人設定", CircleUserRound],
} as const;

export type MenuKey = keyof typeof menu;
export const pinned = ["home","list","checkin","coach"] as const;
export const business = ["prospects","book","dashboard","ranking","sales","plan"] as const;
export const tools = ["proposals","gap","cashflow","medical","pfin","underwriting"] as const;
export const resources = ["news","offers","forms","recruit"] as const;
export const admin = ["team","reports","accounts","health"] as const;
export function group(key: MenuKey) {
  if (tools.some(k => k === key)) return "tools";
  if (resources.some(k => k === key)) return "resources";
}

export function ToolHub({page, navigate}: {page:"tools"|"resources"; navigate:Navigate}) {
  const links = page === "tools" ? tools : resources;
  return <div className="stack">
    <h1>{menu[page][0]}</h1>
    <div className="hub">
      {links.map(key => {
        const [name, Icon, text] = menu[key];
        return <button className="card" onClick={() => navigate(key)} key={key}>
          <span className="initial"><Icon size={22}/></span><strong>{name}</strong>
          <span className="sub">{text}</span><ArrowRight size={17}/>
        </button>;
      })}
    </div>
  </div>;
}

export function Shortcuts({navigate}: {navigate:Navigate}) {
  return <nav className="shortcuts" aria-label="常用功能">
    {(["tools", "resources","ranking","news"] as const).map(key => {
      const [label, Icon] = menu[key];
      return <button key={key} onClick={() => navigate(key)}>
        <Icon size={19}/>{label}<ChevronRight size={14}/>
      </button>;
    })}
  </nav>;
}
