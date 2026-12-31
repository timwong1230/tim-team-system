"""M+2 page section: dashboard.

Executed inside app.py's per-run namespace by tt_core.page_loader (not imported),
so it shares app.py globals such as `st`, `user` and `is_leader`.
"""

def _esc(s) -> str:
    return (
        str(s or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _render_whatsapp_share(
    report: str,
    *,
    key: str,
    caption: str = "",
    pdf_title: str = "",
    pdf_client: str = "",
    pdf_tool: str = "",
    pdf_footer: str = "",
    pdf_data: dict | None = None,
) -> None:
    """Show copyable summary + WhatsApp + optional one-click PDF report."""
    try:
        from tt_core.whatsapp_share import wa_me_url
    except Exception:
        wa_me_url = lambda t: f"https://wa.me/?text={urllib.parse.quote(t or '')}"  # noqa: E731

    st.markdown("##### 📤 帶得走：WhatsApp／PDF")
    if caption:
        st.caption(caption)
    else:
        st.caption("可開 WhatsApp 傳摘要，或預覽／下載 PDF 用 report 形式同客戶講解。")
    st.code(report, language=None)

    preview_flag = f"{key}_pdf_show"
    c1, c2 = st.columns(2)
    with c1:
        st.link_button(
            "打開 WhatsApp 傳送",
            wa_me_url(report),
            use_container_width=True,
        )
    with c2:
        if st.button(
            "預覽／下載 PDF",
            use_container_width=True,
            key=f"{key}_pdf_toggle",
            type="primary" if not st.session_state.get(preview_flag) else "secondary",
        ):
            st.session_state[preview_flag] = not bool(st.session_state.get(preview_flag))
            st.rerun()

    if not st.session_state.get(preview_flag):
        return

    try:
        from tt_core.client_pdf import build_client_pdf, pdf_filename

        pdf_bytes = build_client_pdf(
            title=pdf_title or "客戶報告",
            body=report,
            client=pdf_client or "",
            tool_name=pdf_tool or "",
            agent=str(st.session_state.get("user") or ""),
            footer=pdf_footer or "",
            pdf_data=pdf_data,
        )
        fname = pdf_filename(title=pdf_title, client=pdf_client, tool=pdf_tool)
        b64 = base64.b64encode(pdf_bytes).decode("ascii")

        st.info(
            "手機建議撳「新分頁開啟」——睇完合上／返回分頁就返到呢度，"
            "唔會困喺系統 Preview。若用下載，撳左上「完成」或向下掃即可返回。"
        )
        a1, a2, a3 = st.columns(3)
        with a1:
            # Open in a new browser tab — keeps Streamlit session underneath
            components.html(
                f"""
<div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <a href="data:application/pdf;base64,{b64}"
     download="{fname}"
     target="_blank" rel="noopener"
     style="display:block;text-align:center;padding:0.55rem 0.75rem;
            background:#1C2430;color:#F0D078;text-decoration:none;
            border-radius:10px;font-weight:600;font-size:0.95rem;">
    新分頁開啟
  </a>
</div>
""",
                height=48,
            )
        with a2:
            st.download_button(
                "下載到檔案",
                data=pdf_bytes,
                file_name=fname,
                mime="application/pdf",
                use_container_width=True,
                key=f"{key}_pdf_dl",
            )
        with a3:
            if st.button("關閉預覽", use_container_width=True, key=f"{key}_pdf_close"):
                st.session_state[preview_flag] = False
                st.rerun()

        # Inline viewer (desktop / Android Chrome); iOS may show blank — new-tab is fallback
        components.html(
            f"""
<div style="border:1px solid #E6E8EC;border-radius:12px;overflow:hidden;background:#F8F9FA;">
  <object data="data:application/pdf;base64,{b64}" type="application/pdf"
          width="100%" height="520">
    <p style="padding:16px;color:#6B7280;font-family:sans-serif;font-size:14px;">
      呢個瀏覽器唔支援內嵌預覽，請撳上面「新分頁開啟」。
    </p>
  </object>
</div>
""",
            height=540,
            scrolling=False,
        )
    except Exception as e:
        st.caption(f"PDF 暫時未能產生：{e}")


def _avatar_url(row) -> str:
    av = row.get("avatar", "")
    name = str(row.get("username", "U"))
    if isinstance(av, str) and (av.startswith("http") or av.startswith("data:image")):
        return av
    return f"https://ui-avatars.com/api/?name={urllib.parse.quote(name)}&background=d4af37&color=fff&size=128"


def render_dashboard_kpis(team_sc: float, team_rec: int, team_act: int) -> None:
    """KPI tiles via components.html (Streamlit markdown drops custom CSS)."""
    html = f"""
<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  html, body {{ margin:0; padding:0; overflow:visible; background:transparent;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }}
  .wrap {{ display:grid; grid-template-columns:1fr; gap:10px; padding-bottom:4px; }}
  @media(min-width:720px) {{ .wrap {{ grid-template-columns:repeat(3,1fr); }} }}
  .kpi {{ background:#fff; border:1px solid #E6E8EC; border-radius:14px;
          padding:14px 14px 16px; box-shadow:0 6px 18px rgba(28,36,48,.05); }}
  .k {{ font-size:11px; letter-spacing:.08em; text-transform:uppercase; color:#6B7280; margin-bottom:6px; }}
  .v {{ font-family:Georgia,'Times New Roman',serif; font-size:30px; color:#1C2430;
        line-height:1.25; padding-bottom:2px; word-break:break-word; }}
</style></head><body>
<div class="wrap">
  <div class="kpi"><div class="k">Team SC</div><div class="v">${team_sc:,.0f}</div></div>
  <div class="kpi"><div class="k">Recruits</div><div class="v">{team_rec}</div></div>
  <div class="kpi"><div class="k">Activities</div><div class="v">{team_act}</div></div>
</div>
</body></html>
"""
    # Mobile stacks 3 cards — give enough height so Activities digits are not clipped
    components.html(html, height=280 if MOBILE else 120, scrolling=False)


def render_rank_cards(
    df: pd.DataFrame,
    *,
    mode: str = "mdrt",
    month_label: str = "",
    prior_mdrt: list | None = None,
) -> None:
    """
    Card-style leaderboard.
    mode='mdrt'   → 2027 MDRT temporary progress vs MDRT_TARGET
    mode='monthly'→ progress vs that month's team max (min scale 20k)
    """
    ranked = df.sort_values(by="fyc", ascending=False).reset_index(drop=True)
    month_scale = float(ranked["fyc"].max()) if not ranked.empty else 0.0
    if mode == "monthly":
        bar_target = max(month_scale, 20000.0)
        target_label_fn = lambda _fyc: f"{month_label} 本月排名" if month_label else "本月排名"
    else:
        bar_target = float(MDRT_TARGET)
        target_label_fn = lambda _fyc: f"2027 MDRT 目標 ${MDRT_TARGET:,.0f}"

    parts = []
    for i, row in ranked.iterrows():
        rank = i + 1
        fyc = float(row["fyc"])
        pct = min(max(fyc / bar_target * 100, 0), 100) if bar_target else 0
        rank_bg = (
            "linear-gradient(135deg,#F0D078,#C5A028)"
            if rank == 1
            else "linear-gradient(135deg,#EEF1F4,#B8C0C8)"
            if rank == 2
            else "linear-gradient(135deg,#F0D3B8,#C4895A)"
            if rank == 3
            else "#F3F1EB"
        )
        border = "#E2C56A" if rank == 1 else "#E6E8EC"
        bg = "linear-gradient(145deg,#FFFDF5 0%,#FFFFFF 55%)" if rank == 1 else "#FFFFFF"
        medal = str(rank)
        name = _esc(row["username"])
        av = _esc(_avatar_url(row))
        recruit = int(row.get("recruit", 0) or 0)
        score = int(row.get("Total_Score", 0) or 0)
        chip = ""
        if mode == "mdrt" and is_prior_mdrt(row.get("username", ""), prior_mdrt or []):
            chip = (
                '<span style="display:inline-block;margin-left:6px;background:#EEF1F4;color:#4B5563;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">往績 MDRT · 不計</span>'
            )
        elif mode == "mdrt" and pct >= 100:
            chip = (
                '<span style="display:inline-block;margin-left:6px;background:#F7F1DE;color:#7A6420;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">MDRT</span>'
            )
        elif mode == "monthly" and rank == 1 and fyc > 0:
            chip = (
                '<span style="display:inline-block;margin-left:6px;background:#F7F1DE;color:#7A6420;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">月冠</span>'
            )
        top_bar = (
            '<div style="position:absolute;left:0;top:0;right:0;height:4px;'
            'background:linear-gradient(90deg,#D4AF37,#F0D078,#D4AF37);"></div>'
            if rank == 1
            else ""
        )
        sub = target_label_fn(fyc)
        pct_text = f"{pct:.0f}%" if mode == "mdrt" else (f"#{rank}" if fyc > 0 else "—")
        rec_target = float(RECRUIT_YEAR_TARGET) if RECRUIT_YEAR_TARGET else 0.0
        rec_pct = (
            min(max(recruit / rec_target * 100, 0), 100) if rec_target else 0.0
        )
        if mode == "mdrt" and recruit >= RECRUIT_YEAR_TARGET:
            chip += (
                '<span style="display:inline-block;margin-left:6px;background:#D1FAE5;color:#065F46;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">招募達標</span>'
            )
        # Dashboard MDRT cards: performance bar + recruit bar (goal 2/year)
        if mode == "mdrt":
            bars = (
                "<div style='margin-top:10px;height:9px;border-radius:999px;background:#ECE7DC;overflow:hidden;'>"
                + f"<div style='height:100%;width:{pct:.1f}%;border-radius:999px;"
                + "background:linear-gradient(90deg,#D4AF37,#F0D078);'></div></div>"
                + "<div style='display:flex;justify-content:space-between;align-items:center;"
                + "margin-top:8px;color:#6B7280;font-size:12px;'>"
                + f"<span>招募進度</span>"
                + f"<span><strong style='color:#1C2430;'>{recruit}</strong> / {RECRUIT_YEAR_TARGET} 人／年</span>"
                + "</div>"
                + "<div style='margin-top:4px;height:9px;border-radius:999px;background:#ECE7DC;overflow:hidden;'>"
                + f"<div style='height:100%;width:{rec_pct:.1f}%;border-radius:999px;"
                + "background:linear-gradient(90deg,#3D5A4C,#6B8F71);'></div></div>"
                + "<div style='display:flex;gap:14px;margin-top:10px;color:#6B7280;font-size:13px;'>"
                + f"<span>活動分 <strong style='color:#1C2430;'>{score}</strong></span>"
                + f"<span>招募 {rec_pct:.0f}%</span>"
                + "</div>"
            )
        else:
            bars = (
                "<div style='margin-top:10px;height:9px;border-radius:999px;background:#ECE7DC;overflow:hidden;'>"
                + f"<div style='height:100%;width:{pct:.1f}%;border-radius:999px;"
                + "background:linear-gradient(90deg,#D4AF37,#F0D078);'></div></div>"
                + "<div style='display:flex;gap:14px;margin-top:10px;color:#6B7280;font-size:13px;'>"
                + f"<span>招募 <strong style='color:#1C2430;'>{recruit}</strong></span>"
                + f"<span>活動分 <strong style='color:#1C2430;'>{score}</strong></span>"
                + "</div>"
            )
        parts.append(
            "<div style='position:relative;background:"
            + bg
            + ";border:1px solid "
            + border
            + ";border-radius:16px;padding:14px 14px 12px;margin:0 0 12px 0;"
            + "box-shadow:0 8px 22px rgba(28,36,48,.06);overflow:hidden;'>"
            + top_bar
            + "<div style='display:flex;align-items:center;gap:12px;'>"
            + "<div style='width:34px;height:34px;border-radius:50%;display:flex;align-items:center;"
            + "justify-content:center;font-weight:800;font-size:14px;background:"
            + rank_bg
            + ";color:#1C2430;flex-shrink:0;'>"
            + medal
            + "</div>"
            + f"<img src='{av}' alt='{name}' style='width:48px;height:48px;border-radius:50%;"
            + "object-fit:cover;border:2px solid #F0E6C4;flex-shrink:0;background:#eee;'>"
            + "<div style='flex:1;min-width:0;'>"
            + f"<div style='font-weight:700;font-size:16px;color:#1C2430;'>{name}{chip}</div>"
            + f"<div style=\"font-family:Georgia,serif;font-size:22px;color:#1C2430;"
            + f"line-height:1.2;margin-top:2px;\">${fyc:,.0f}</div>"
            + f"<div style='color:#6B7280;font-size:12px;margin-top:2px;'>{sub}</div>"
            + "</div>"
            + f"<div style='flex-shrink:0;text-align:right;font-weight:800;font-size:17px;"
            + f"color:#9A7B1A;min-width:52px;'>{pct_text}</div>"
            + "</div>"
            + bars
            + "</div>"
        )

    n = max(len(parts), 1)
    height = 28 + n * (178 if mode == "mdrt" else 152)
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<style>html,body{margin:0;padding:2px 0 8px;overflow:visible;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;"
        "background:transparent;}</style></head><body>"
        + "".join(parts)
        + "</body></html>"
    )
    components.html(html, height=height, scrolling=False)


def render_leaderboard(df: pd.DataFrame) -> None:
    render_rank_cards(df, mode="mdrt")


def _render_rank_card_list(parts: list[str]) -> None:
    """Shared iframe host for rank cards (mobile-safe, same look as MDRT board)."""
    n = max(len(parts), 1)
    height = 28 + n * 148
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<style>html,body{margin:0;padding:2px 0 8px;overflow:visible;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;"
        "background:transparent;}</style></head><body>"
        + "".join(parts)
        + "</body></html>"
    )
    components.html(html, height=height, scrolling=False)


def _rank_shell(
    *,
    rank: int,
    name: str,
    avatar: str,
    big: str,
    sub: str,
    right: str,
    pct: float,
    meta: str,
    chip: str = "",
) -> str:
    rank_bg = (
        "linear-gradient(135deg,#F0D078,#C5A028)"
        if rank == 1
        else "linear-gradient(135deg,#EEF1F4,#B8C0C8)"
        if rank == 2
        else "linear-gradient(135deg,#F0D3B8,#C4895A)"
        if rank == 3
        else "#F3F1EB"
    )
    border = "#E2C56A" if rank == 1 else "#E6E8EC"
    bg = "linear-gradient(145deg,#FFFDF5 0%,#FFFFFF 55%)" if rank == 1 else "#FFFFFF"
    top_bar = (
        '<div style="position:absolute;left:0;top:0;right:0;height:4px;'
        'background:linear-gradient(90deg,#D4AF37,#F0D078,#D4AF37);"></div>'
        if rank == 1
        else ""
    )
    return (
        "<div style='position:relative;background:"
        + bg
        + ";border:1px solid "
        + border
        + ";border-radius:16px;padding:14px 14px 12px;margin:0 0 12px 0;"
        + "box-shadow:0 8px 22px rgba(28,36,48,.06);overflow:hidden;'>"
        + top_bar
        + "<div style='display:flex;align-items:center;gap:12px;'>"
        + "<div style='width:34px;height:34px;border-radius:50%;display:flex;align-items:center;"
        + "justify-content:center;font-weight:800;font-size:14px;background:"
        + rank_bg
        + ";color:#1C2430;flex-shrink:0;'>"
        + str(rank)
        + "</div>"
        + f"<img src='{avatar}' alt='{name}' style='width:48px;height:48px;border-radius:50%;"
        + "object-fit:cover;border:2px solid #F0E6C4;flex-shrink:0;background:#eee;'>"
        + "<div style='flex:1;min-width:0;'>"
        + f"<div style='font-weight:700;font-size:16px;color:#1C2430;'>{name}{chip}</div>"
        + f"<div style=\"font-family:Georgia,serif;font-size:22px;color:#1C2430;"
        + f"line-height:1.2;margin-top:2px;\">{big}</div>"
        + f"<div style='color:#6B7280;font-size:12px;margin-top:2px;'>{sub}</div>"
        + "</div>"
        + f"<div style='flex-shrink:0;text-align:right;font-weight:800;font-size:17px;"
        + f"color:#9A7B1A;min-width:52px;'>{right}</div>"
        + "</div>"
        + "<div style='margin-top:10px;height:9px;border-radius:999px;background:#ECE7DC;overflow:hidden;'>"
        + f"<div style='height:100%;width:{pct:.1f}%;border-radius:999px;"
        + "background:linear-gradient(90deg,#D4AF37,#F0D078);'></div></div>"
        + f"<div style='display:flex;gap:14px;margin-top:10px;color:#6B7280;font-size:13px;'>{meta}</div>"
        + "</div>"
    )


def render_challenge_cards(df: pd.DataFrame) -> None:
    """Weekly challenge leaderboard — score + activity count cards."""
    if df is None or df.empty:
        st.info("本週暫無數據")
        return
    ranked = df.sort_values(by="wk_score", ascending=False).reset_index(drop=True)
    max_score = float(ranked["wk_score"].max() or 0)
    bar_max = max(max_score, float(WEEKLY_MIN_ACTS), 1.0)
    parts = []
    for i, row in ranked.iterrows():
        rank = i + 1
        score = int(row.get("wk_score", 0) or 0)
        count = int(row.get("wk_count", 0) or 0)
        pct = min(max(score / bar_max * 100, 0), 100)
        name = _esc(row.get("username", ""))
        av = _esc(_avatar_url(row))
        chip = ""
        if rank == 1 and score > 0:
            chip = (
                '<span style="display:inline-block;margin-left:6px;background:#F7F1DE;color:#7A6420;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">👑 MVP</span>'
            )
        if count < WEEKLY_MIN_ACTS:
            chip += (
                '<span style="display:inline-block;margin-left:6px;background:#FEE2E2;color:#991B1B;'
                f'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">欠 {WEEKLY_MIN_ACTS - count} 次</span>'
            )
        else:
            chip += (
                '<span style="display:inline-block;margin-left:6px;background:#D1FAE5;color:#065F46;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">達標</span>'
            )
        meta = (
            f"<span>活動次數 <strong style='color:#1C2430;'>{count}</strong></span>"
            f"<span>最低要求 <strong style='color:#1C2430;'>{WEEKLY_MIN_ACTS}</strong></span>"
        )
        parts.append(
            _rank_shell(
                rank=rank,
                name=name,
                avatar=av,
                big=f"{score} 分",
                sub="本週活動分數",
                right=f"#{rank}",
                pct=pct,
                meta=meta,
                chip=chip,
            )
        )
    _render_rank_card_list(parts)


def render_recruit_cards(df: pd.DataFrame) -> None:
    """Recruitment dragon-tiger board — card list by recruit count vs yearly goal."""
    if df is None or df.empty:
        st.info("暫無招募數據")
        return
    ranked = df.sort_values(by="recruit", ascending=False).reset_index(drop=True)
    bar_max = float(max(RECRUIT_YEAR_TARGET, 1))
    parts = []
    for i, row in ranked.iterrows():
        rank = i + 1
        recruit = int(float(row.get("recruit", 0) or 0))
        pct = min(max(recruit / bar_max * 100, 0), 100)
        name = _esc(row.get("username", ""))
        av = _esc(_avatar_url(row))
        score = int(float(row.get("Total_Score", 0) or 0))
        chip = ""
        if rank == 1 and recruit > 0:
            chip = (
                '<span style="display:inline-block;margin-left:6px;background:#F7F1DE;color:#7A6420;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">🏆 招募王</span>'
            )
        if recruit >= RECRUIT_YEAR_TARGET:
            chip += (
                '<span style="display:inline-block;margin-left:6px;background:#D1FAE5;color:#065F46;'
                'border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;">達標</span>'
            )
        bonus = recruit_challenge_bonus(recruit)
        meta = (
            f"<span>目標 <strong style='color:#1C2430;'>{RECRUIT_YEAR_TARGET}</strong> 人／年</span>"
            f"<span>挑戰獎金 <strong style='color:#1C2430;'>HK${bonus:,}</strong></span>"
            f"<span>全年活動分 <strong style='color:#1C2430;'>{score}</strong></span>"
        )
        parts.append(
            _rank_shell(
                rank=rank,
                name=name,
                avatar=av,
                big=f"{recruit} / {RECRUIT_YEAR_TARGET}",
                sub="招募進度（年度目標）",
                right=f"{pct:.0f}%",
                pct=pct,
                meta=meta,
                chip=chip,
            )
        )
    _render_rank_card_list(parts)


def page_dashboard():
    from tt_core.customer_ui import save

    st.markdown(f"## Dashboard · {st.session_state['user']}")
    if is_leader:
        with st.expander("每週戰報生成器（Leader）", expanded=False):
            st.caption(
                "獎罰唔包 Tim（分數照顯示）；暫時唔計 Bella、Royce。"
                "無人罰款時 Tim 獎 $100 俾最高分同事；若 Tim 最高分則獎第 2 高。"
            )
            if st.button("生成上週結算戰報", key="dash_weekly_report"):
                import importlib

                import tt_core.weekly_report as _wr

                importlib.reload(_wr)
                wk_df, start, end = get_last_week_data()
                report = _wr.build_weekly_settlement_report(wk_df, start, end)
                st.session_state["_dash_weekly_report"] = report
            report = st.session_state.get("_dash_weekly_report")
            from tt_core.weekly_report import report_mentions_skipped

            if report and report_mentions_skipped(report):
                st.session_state.pop("_dash_weekly_report", None)
                report = None
                st.info("舊戰報仍含暫時唔計嘅同事，請再撳「生成上週結算戰報」。")
            if report:
                st.code(report)
                st.link_button(
                    "Send to WhatsApp",
                    f"https://wa.me/?text={urllib.parse.quote(report)}",
                )

    df = get_data("Yearly")
    calc_ytd = float(df["fyc"].sum()) if not df.empty else 0.0
    team_sc = get_team_sc(calc_ytd)
    team_rec = int(df["recruit"].sum()) if not df.empty else 0
    team_act = int(df["Total_Score"].sum()) if not df.empty else 0
    render_dashboard_kpis(team_sc, team_rec, team_act)

    if is_leader:
        with st.expander("編輯 Team SC（Year to date）", expanded=False):
            st.caption(
                f"Dashboard 顯示嘅 Team SC 以呢度輸入為準。"
                f"系統計算出嚟嘅成員 YTD 加總（參考）：${calc_ytd:,.0f}"
            )
            sc_in = st.number_input(
                "Team SC（YTD）",
                min_value=0.0,
                value=float(team_sc),
                step=1000.0,
                format="%.0f",
                key="team_sc_input",
            )
            if st.button("儲存 Team SC", type="primary", use_container_width=True):
                if save(lambda: set_team_sc(float(sc_in)), f"Team SC 已更新為 ${float(sc_in):,.0f}"):
                    st.rerun()

    st.markdown("### Leaderboard")
    st.caption(
        f"2027 MDRT 目標 ${MDRT_TARGET:,.0f} 暫時進度 · "
        f"首位完成 MDRT 有 ${MDRT_FIRST_PRIZE:,}（之前做過 MDRT 唔計） · "
        f"招募目標每人 {RECRUIT_YEAR_TARGET} 人／年（進度條按比例顯示）"
    )
    user_list = df["username"].tolist() if not df.empty else []
    progress_map = get_mdrt_progress_map()
    if df.empty:
        st.info("暫無成員數據")
    else:
        lb = df.copy()
        lb["fyc"] = lb["username"].map(lambda u: lookup_mdrt_progress(u, progress_map))
        render_leaderboard(lb)

    if is_leader:
        with st.expander("編輯各人 2027 MDRT 暫時進度", expanded=False):
            st.caption(
                "呢度輸入每位同事嘅計劃 bonus & other credit 總數"
                f"（計入 2027 MDRT 目標 ${MDRT_TARGET:,.0f}）。"
            )
            if not user_list:
                st.info("暫無成員可編輯")
            else:
                for uname in user_list:
                    st.number_input(
                        f"{uname}",
                        min_value=0.0,
                        value=float(lookup_mdrt_progress(uname, progress_map)),
                        step=1000.0,
                        format="%.0f",
                        key=f"mdrt_progress_{uname}",
                    )
                if st.button("儲存全部暫時進度", type="primary", use_container_width=True):
                    def save_progress():
                        for name in user_list:
                            set_mdrt_progress(name, float(st.session_state[f"mdrt_progress_{name}"]))
                    if save(save_progress, "MDRT 暫時進度已更新"):
                        st.rerun()

        with st.expander("手動調整個人業績 / 招募（備用）"):
            st.caption("日常請用「業績報告同步」上傳 Daily / MDRT report。呢度只係後備人手修正。")
            c_a, c_b, c_c = st.columns(3)
            tgt = c_a.selectbox("User", user_list)
            year = datetime.date.today().year
            mth = c_b.selectbox(
                "Month",
                [f"{year}-{i:02d}" for i in range(1, 13)],
                index=datetime.date.today().month - 1,
            )
            amt = c_c.number_input("Amount", step=1000)
            if st.button("Save FYC"):
                if save(lambda: upd_fyc(tgt, mth, amt, source="manual"), "FYC 已更新"):
                    st.rerun()
            st.divider()
            c_d, c_e = st.columns(2)
            tgt_r = c_d.selectbox("User", user_list, key="r1")
            rec = c_e.number_input("Recruits", step=1)
            if st.button("Save Recruit"):
                if save(lambda: upd_rec(tgt_r, rec), "招募數字已更新"):
                    st.rerun()
