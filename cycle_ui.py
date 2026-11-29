"""Cycle tracker screen for HerWell: cycle wheel, phase card, calendar, symptom log.

The wheel and calendar are drawn as small SVG pictures with their own pink card
background, so they look right in light or dark mode.
"""
import base64
import calendar
import html
import math
from datetime import date, timedelta

import streamlit as st

from safety import EMERGENCY_NUMBER
from tracker import cycle_state, date_flags, estimate_cycle, export_csv, phase_for_day

# ------------------------------------------------------------------ look
COLORS = {
    "period": "#D6336C",       # rose
    "follicular": "#FFB38A",   # peach
    "fertile": "#9B7EDE",      # lavender
    "luteal": "#F4A6C6",       # soft pink
}
LEGEND = [("Period", "period"), ("Follicular", "follicular"), ("Fertile", "fertile"), ("Luteal", "luteal")]
INK, SOFT, CARD_LINE = "#3B2F33", "#7A6A70", "#F4B6CC"

# title, general text, question to ask HerWell about it
PHASE_INFO = {
    "period": (
        "🩸 Period",
        "Your period is likely under way. Cramps, tiredness and mood changes are common for some people.",
        "What can help with period cramps and pain?",
    ),
    "follicular": (
        "🌱 Follicular phase",
        "The days after your period and before your estimated fertile window. Everyone's experience is different.",
        "What happens in each phase of the menstrual cycle?",
    ),
    "fertile": (
        "🌸 Fertile window",
        "Your estimated fertile window: pregnancy is more likely on these days. This is only an estimate "
        "and is not reliable contraception.",
        "What is ovulation and how does the fertile window work?",
    ),
    "luteal": (
        "🌙 Luteal phase",
        "The days before your next period. Some people notice PMS symptoms such as cramps, bloating or mood changes.",
        "What is PMS and what can help with the symptoms?",
    ),
    "due": (
        "⏰ Period expected today",
        "Your period is expected around today. Cycles often vary by a few days, so log it when it starts.",
        "What are common reasons for a late or missed period?",
    ),
    "late": (
        "⏳ Period not logged yet",
        "Your estimated date has passed. Cycles often vary, so a few days either way is common. "
        "Log your period when it starts.",
        "What are common reasons for a late or missed period?",
    ),
}

FLOWS = ["None", "Spotting", "Light", "Medium", "Heavy"]
FEELINGS = ["😊 Happy", "😌 Calm", "⚡ Energetic", "😔 Low", "😤 Irritable", "😰 Anxious", "😴 Tired"]
SYMPTOMS = ["Cramps", "Headache", "Bloating", "Back pain", "Breast tenderness", "Acne", "Nausea", "Cravings"]


# ------------------------------------------------------------------ pictures (SVG)
def _esc(text):
    return html.escape(str(text), quote=True)


def svg_img(svg, alt, max_width=380):
    """Wrap an SVG string as an <img> so Streamlit can show it with st.markdown."""
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (
        f'<img alt="{_esc(alt)}" src="data:image/svg+xml;base64,{b64}" '
        f'style="display:block;margin:0 auto;width:100%;max-width:{max_width}px;"/>'
    )


def _plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def center_text(s):
    """Three lines shown in the middle of the wheel."""
    if s["phase"] == "late":
        return "Period was due", _plural(s["late_by"], "day"), "ago · log it when it starts"
    if s["phase"] == "due":
        return "Period", "today", "expected (estimate)"
    if s["phase"] == "period":
        return "Period · day", str(s["cycle_day"]), f"next in {_plural(s['days_until'], 'day')}"
    return "Period in", _plural(s["days_until"], "day"), f"Day {s['cycle_day']} of {s['cycle_len']}"


def wheel_alt(s):
    title = PHASE_INFO[s["phase"]][0].split(" ", 1)[1]
    return (f"Cycle wheel: day {min(s['cycle_day'], s['cycle_len'])} of {s['cycle_len']}, {title}; "
            f"next period estimated {s['next_start']:%d %b}.")


def wheel_svg(s):
    """A ring of dots, one per cycle day, coloured by phase. Today's dot is highlighted."""
    n = s["cycle_len"]
    today_i = min(s["cycle_day"], n)
    cx, cy, radius = 170, 168, 122
    dot = min(6.5, (2 * math.pi * radius / n) / 2.7)

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 340 400" '
        'font-family="Helvetica, Arial, sans-serif">',
        '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#FFD6E7"/><stop offset="0.55" stop-color="#FFF0F5"/>'
        '<stop offset="1" stop-color="#E8DAFF"/></linearGradient></defs>',
        '<rect width="340" height="400" rx="28" fill="url(#bg)"/>',
    ]
    for i in range(1, n + 1):
        angle = -math.pi / 2 + 2 * math.pi * (i - 1) / n
        x, y = cx + radius * math.cos(angle), cy + radius * math.sin(angle)
        color = COLORS[phase_for_day(i, n, s["period_len"])]
        if i == today_i:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot + 9:.1f}" fill="{color}" opacity="0.22"/>')
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot + 4:.1f}" fill="{color}" '
                         f'stroke="#FFFFFF" stroke-width="3"/>')
        else:
            opacity = 0.5 if i < today_i else 1
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot:.1f}" fill="{color}" opacity="{opacity}"/>')

    line1, big, line3 = center_text(s)
    parts.append(f'<text x="{cx}" y="{cy - 30}" text-anchor="middle" font-size="15" fill="{SOFT}">{_esc(line1)}</text>')
    parts.append(f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="40" font-weight="700" '
                 f'fill="{INK}">{_esc(big)}</text>')
    parts.append(f'<text x="{cx}" y="{cy + 44}" text-anchor="middle" font-size="14" fill="{SOFT}">{_esc(line3)}</text>')

    for x, (label, key) in zip([24, 98, 192, 270], LEGEND):
        parts.append(f'<circle cx="{x}" cy="372" r="6" fill="{COLORS[key]}"/>')
        parts.append(f'<text x="{x + 12}" y="376" font-size="12" fill="{INK}">{label}</text>')
    parts.append("</svg>")
    return "".join(parts)


def calendar_svg(year, month, flags, today):
    """One month. Rose = logged period, dashed = predicted, lavender = fertile window."""
    width, pad = 360, 16
    cell = (width - 2 * pad) / 7
    weeks = calendar.monthcalendar(year, month)          # weeks start on Monday
    header_h, row_h, legend_h = 78, 44, 46
    height = header_h + len(weeks) * row_h + legend_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'font-family="Helvetica, Arial, sans-serif">',
        f'<rect width="{width}" height="{height}" rx="24" fill="#FFF0F5" stroke="{CARD_LINE}"/>',
        f'<text x="{width / 2}" y="38" text-anchor="middle" font-size="20" font-weight="700" fill="{INK}">'
        f'{_esc(calendar.month_name[month])} {year}</text>',
    ]
    for c, letter in enumerate("MTWTFSS"):
        parts.append(f'<text x="{pad + cell * (c + 0.5):.1f}" y="64" text-anchor="middle" '
                     f'font-size="12" fill="{SOFT}">{letter}</text>')

    for r, week in enumerate(weeks):
        for c, day in enumerate(week):
            if day == 0:
                continue
            d = date(year, month, day)
            x = pad + cell * (c + 0.5)
            y = header_h + r * row_h + row_h / 2 - 2
            text_color = INK
            if d in flags["logged"]:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="16" fill="{COLORS["period"]}"/>')
                text_color = "#FFFFFF"
            elif d in flags["predicted"]:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="16" fill="#FFD6E7" '
                             f'stroke="{COLORS["period"]}" stroke-width="1.5" stroke-dasharray="3 2"/>')
            elif d in flags["fertile"]:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="16" fill="#E8DAFF"/>')
                text_color = "#4B2FA0"
            if d == today:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="19" fill="none" stroke="{INK}" stroke-width="2"/>')
            parts.append(f'<text x="{x:.1f}" y="{y + 5:.1f}" text-anchor="middle" font-size="14" '
                         f'fill="{text_color}">{day}</text>')

    ly = height - 22
    parts.append(f'<circle cx="28" cy="{ly}" r="7" fill="{COLORS["period"]}"/>'
                 f'<text x="40" y="{ly + 4}" font-size="12" fill="{INK}">Period</text>')
    parts.append(f'<circle cx="100" cy="{ly}" r="7" fill="#FFD6E7" stroke="{COLORS["period"]}" '
                 f'stroke-dasharray="3 2"/><text x="112" y="{ly + 4}" font-size="12" fill="{INK}">Predicted</text>')
    parts.append(f'<circle cx="190" cy="{ly}" r="7" fill="#E8DAFF"/>'
                 f'<text x="202" y="{ly + 4}" font-size="12" fill="{INK}">Fertile</text>')
    parts.append(f'<circle cx="270" cy="{ly}" r="7" fill="none" stroke="{INK}" stroke-width="2"/>'
                 f'<text x="282" y="{ly + 4}" font-size="12" fill="{INK}">Today</text>')
    parts.append("</svg>")
    return "".join(parts)


# ------------------------------------------------------------------ screen
def _shift_month(delta):
    st.session_state.cal_offset = max(-24, min(12, st.session_state.cal_offset + delta))


def _this_month():
    st.session_state.cal_offset = 0


def _tab_today(today, ask_in_chat):
    ss = st.session_state
    with st.expander("➕ Log the first day of a period", expanded=not ss.periods):
        new = st.date_input("First day of period", value=today, max_value=today, key="period_date")
        c1, c2, c3 = st.columns(3)
        if c1.button("Add date", key="add_period"):
            if new in ss.periods:
                st.info("That date is already logged.")
            else:
                ss.periods.append(new)
        if c2.button("Remove last", key="remove_period"):
            if ss.periods:
                ss.periods.pop()
        if c3.button("Clear all", key="clear_periods"):
            ss.periods = []
        st.slider("Usual period length (days)", 2, 10, key="period_len")
        if ss.periods:
            st.caption("Logged: " + ", ".join(d.strftime("%d %b %Y") for d in sorted(ss.periods)))

    state = cycle_state(ss.periods, today, ss.period_len)
    if not state:
        st.info("Log the first day of your last period to see your cycle wheel, phase and predictions.")
        return

    st.markdown(svg_img(wheel_svg(state), wheel_alt(state)), unsafe_allow_html=True)
    if state["used_default"]:
        st.caption("Using a typical 28-day cycle until you've logged at least two periods.")

    title, text, question = PHASE_INFO[state["phase"]]
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.write(text)
        st.button("💬 Ask HerWell about this", key="ask_phase", on_click=ask_in_chat, args=(question,))

    result = estimate_cycle(ss.periods)
    if result and result["valid"]:
        rows = []
        for i, u in enumerate(result["upcoming"], start=1):
            window = (f"{u['fertile_start']:%d %b} to {u['fertile_end']:%d %b}"
                      if u["fertile_start"] else "not estimated")
            rows.append({
                "Cycle": f"Next {i}" if i > 1 else "Next",
                "Fertile window": window,
                "Period starts": f"{u['start']:%a, %d %b %Y}",
            })
        st.markdown("**Upcoming estimates**")
        st.table(rows)
        st.caption("Estimates get less accurate the further ahead they are.")
        for note in result["notes"]:
            st.info(note)
    elif result:
        for note in result["notes"]:
            st.warning(note)


def _tab_calendar(today):
    ss = st.session_state
    year, month0 = divmod(today.year * 12 + today.month - 1 + ss.cal_offset, 12)
    month = month0 + 1
    last_day = calendar.monthrange(year, month)[1]

    c1, c2, c3 = st.columns([1, 1, 1])
    c1.button("‹ Prev", key="cal_prev", on_click=_shift_month, args=(-1,))
    c2.button("This month", key="cal_now", on_click=_this_month)
    c3.button("Next ›", key="cal_next", on_click=_shift_month, args=(1,))

    flags = date_flags(ss.periods, today, ss.period_len, until=date(year, month, last_day))
    st.markdown(
        svg_img(calendar_svg(year, month, flags, today), f"Calendar for {calendar.month_name[month]} {year}"),
        unsafe_allow_html=True,
    )
    if ss.periods:
        st.caption("Predictions are estimates and get less accurate the further ahead they are.")
    else:
        st.info("Log a period on the Today tab to see predictions here.")


def _tab_log(today):
    ss = st.session_state
    st.markdown("**How are you feeling?**")
    log_date = st.date_input("Log for", value=today, max_value=today, key="log_date")
    flow = st.radio("Flow", FLOWS, horizontal=True, key="log_flow")
    if flow == "Heavy":
        st.caption(
            "If you're soaking a pad or tampon every hour, or feel dizzy or faint, "
            f"get medical help now (call {EMERGENCY_NUMBER})."
        )
    feelings = st.multiselect("Feelings", FEELINGS, key="log_feelings")
    symptoms = st.multiselect("Symptoms", SYMPTOMS, key="log_symptoms")

    c1, c2 = st.columns(2)
    if c1.button("Save entry", key="save_log"):
        ss.symptom_log[log_date] = {"flow": flow, "feelings": list(feelings), "symptoms": list(symptoms)}
        st.success(f"Saved for {log_date:%d %b %Y}.")
    if c2.button("Clear log", key="clear_log"):
        ss.symptom_log = {}

    if ss.symptom_log:
        st.markdown("**Recent entries**")
        rows = []
        for d in sorted(ss.symptom_log, reverse=True)[:7]:
            e = ss.symptom_log[d]
            rows.append({
                "Date": f"{d:%d %b}",
                "Flow": e["flow"],
                "Feelings": ", ".join(e["feelings"]) or "-",
                "Symptoms": ", ".join(e["symptoms"]) or "-",
            })
        st.table(rows)

    if ss.periods or ss.symptom_log:
        st.download_button(
            "⬇️ Download my data (CSV)",
            data=export_csv(ss.periods, ss.symptom_log).encode("utf-8-sig"),
            file_name="herwell_cycle_data.csv",
            mime="text/csv",
            key="download_csv",
        )
        st.caption("HerWell doesn't store your data. Download a copy if you want to keep it.")


def render_tracker(ask_in_chat):
    """Draw the whole cycle tracker screen. `ask_in_chat(question)` switches to the chat."""
    ss = st.session_state
    ss.setdefault("periods", [])
    ss.setdefault("symptom_log", {})
    ss.setdefault("cal_offset", 0)
    ss.setdefault("period_len", 5)
    today = date.today()

    st.subheader("📅 Cycle tracker")
    st.caption(
        "Estimates only. Cycles vary, and estimates are less reliable with irregular cycles "
        "(for example with PCOS). Do not use this for contraception. Log only the FIRST day of "
        "each period. Your data is kept only for this browser session."
    )
    tab_today, tab_calendar, tab_log = st.tabs(["🌸 Today", "🗓️ Calendar", "📝 Log & data"])
    with tab_today:
        _tab_today(today, ask_in_chat)
    with tab_calendar:
        _tab_calendar(today)
    with tab_log:
        _tab_log(today)
