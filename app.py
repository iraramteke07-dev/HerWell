import html
from datetime import date, datetime
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="HerWell",
    page_icon="🌸",
    layout="centered",
    initial_sidebar_state="expanded",
)

# ------------------------------------------------------------------ pink theme
# Streamlit reads colours from .streamlit/config.toml. To save you from creating
# that dot-folder by hand, the app creates it on first run (best effort).
# Restart Streamlit once after the first run to see the full pink theme.
THEME_TOML = """[theme]
base = "light"
primaryColor = "#D6336C"
backgroundColor = "#FFF8FA"
secondaryBackgroundColor = "#FCE4EC"
textColor = "#3B2F33"
font = "sans serif"

[client]
toolbarMode = "minimal"
"""


def ensure_theme_file():
    try:
        folder = Path(__file__).resolve().parent / ".streamlit"
        target = folder / "config.toml"
        if not target.exists():
            folder.mkdir(exist_ok=True)
            target.write_text(THEME_TOML, encoding="utf-8")
    except Exception:
        pass   # read-only folder (e.g. some hosts): the app still works without it


ensure_theme_file()

try:
    from rag import answer
except Exception as e:
    st.title("🌸 HerWell")
    st.error(f"HerWell couldn't start: {e}")
    st.info("Checklist: 1) run `python ingest.py`  2) check your `.env` with `python check_env.py`.")
    st.stop()

from safety import EMERGENCY_NUMBER, TELE_MANAS, WOMEN_HELPLINE, get_alert
from cycle_ui import render_tracker
from tracker import estimate_cycle

# Every element below sets its own colours, so it stays readable in light or dark mode.
st.markdown(
    """
    <style>
    .block-container {padding-top: 1.5rem; max-width: 820px;}
    footer {visibility: hidden;}

    .hero {
        background: linear-gradient(135deg, #FFD6E7 0%, #FCE4EC 45%, #E8DAFF 100%);
        border-radius: 26px; padding: 30px 30px 24px; margin: 0.5rem 0 1.2rem;
        box-shadow: 0 8px 24px rgba(214, 51, 108, 0.14);
    }
    .hero h1 {margin: 0 0 6px; font-size: 2.1rem !important; line-height: 1.2; color: #3B2F33 !important;}
    .hero p {margin: 0; font-size: 1.1rem; color: #5B4A50 !important;}
    .hero .pill {
        display: inline-block; margin-top: 16px; padding: 6px 14px; border-radius: 999px;
        background: rgba(255, 255, 255, 0.75); color: #8A2C55; font-size: 0.9rem; font-weight: 600;
    }

    div.stButton > button {
        width: 100%; border-radius: 999px; padding: 0.55rem 1rem; font-weight: 600;
        border: 1.5px solid #F4B6CC; background: #FFF0F5; color: #8A2C55;
        transition: all 0.15s ease;
    }
    div.stButton > button p {color: inherit !important;}
    div.stButton > button:hover {
        background: #D6336C; color: #FFFFFF; border-color: #D6336C; transform: translateY(-1px);
    }

    [data-testid="stChatMessage"] {border-radius: 18px; border: 1px solid rgba(214, 51, 108, 0.15);}
    [data-testid="stMetric"] {
        border-radius: 16px; padding: 12px 16px;
        background: rgba(252, 228, 236, 0.45); border: 1px solid rgba(214, 51, 108, 0.15);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

USER_AVATAR, BOT_AVATAR = "🙂", "🌸"
CHAT_VIEW, CYCLE_VIEW = "💬 Ask HerWell", "📅 Cycle tracker"
DEFAULT_NAME = "lovely"      # used when no nickname is entered. Change it to anything you like.

st.session_state.setdefault("chat", [])      # [{role, content, sources}]
st.session_state.setdefault("periods", [])   # list of dates
st.session_state.setdefault("view", CHAT_VIEW)

# (button label, question that is asked)
CHIPS = [
    ("😣 Period cramps", "What can help with period cramps and pain?"),
    ("🩸 Heavy periods", "What counts as a heavy period, and when should I see a doctor?"),
    ("🌀 Irregular cycle", "What are common causes of irregular periods?"),
    ("🌿 PCOS symptoms", "What are common symptoms of PCOS?"),
    ("🔥 Burning when I pee", "Why does it burn when I pee, and could it be a UTI?"),
    ("💧 Preventing UTIs", "How can I help prevent UTIs?"),
]


# ------------------------------------------------------------------ helpers
def greeting_parts():
    """(salutation, emoji, subtitle) based on the local time of day."""
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return "Good morning", "🌅", "How are you feeling today?"
    if 12 <= hour < 17:
        return "Good afternoon", "☀️", "How's your day going so far?"
    if 17 <= hour < 21:
        return "Good evening", "🌸", "How are you feeling this evening?"
    return "Hello", "🌙", "Up late? I'm here whenever you need me."


def cycle_snapshot():
    r = estimate_cycle(st.session_state.periods)
    if r and r["valid"]:
        days = (r["next_start"] - date.today()).days
        if days > 1:
            return f"📅 Next period in about {days} days (estimate)"
        if days == 1:
            return "📅 Next period expected tomorrow (estimate)"
        if days == 0:
            return "📅 Next period expected today (estimate)"
    return "🔒 Private and judgement-free. Ask me anything about periods, PCOS or UTIs."


def hero_html(name):
    salutation, emoji, subtitle = greeting_parts()
    return (
        '<div class="hero">'
        f"<h1>{salutation}, {html.escape(name)} {emoji}</h1>"
        f"<p>{subtitle}</p>"
        f'<span class="pill">{cycle_snapshot()}</span>'
        "</div>"
    )


def history():
    """Last 6 messages, without the extra 'sources' key (the API rejects it)."""
    return [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat][-6:]


def unique_sources(hits):
    seen, out = set(), []
    for _, m in hits:
        key = (m["source"], m["page"])
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def show_sources(sources):
    if sources:
        with st.expander("Sources"):
            for name, page in sources:
                st.markdown(f"- **{name}**, page {page}")


def ask(question):
    """Button callback: queue a question as if the user had typed it."""
    st.session_state.pending = question


def ask_in_chat(question):
    """Button callback (used by the cycle tracker): jump to the chat and ask."""
    st.session_state.pending = question
    st.session_state.view = CHAT_VIEW


def respond(question):
    alert = get_alert(question)               # safety check BEFORE the LLM
    if alert:
        return alert, []
    reply, hits = answer(question, history())
    return reply, unique_sources(hits)


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### 🌸 HerWell")
    st.write("Friendly, document-based information about **periods, PCOS and UTIs**.")
    st.text_input(
        "What should I call you?",
        key="nick",
        max_chars=20,
        placeholder="a nickname (optional)",
        help="Only used for the greeting on your screen. It is not sent to the AI.",
    )
    st.divider()
    st.markdown("**Need help right now?**")
    st.markdown(
        f"- Emergency: **{EMERGENCY_NUMBER}**\n"
        f"- Women Helpline: **{WOMEN_HELPLINE}**\n"
        f"- Tele-MANAS (mental health): **{TELE_MANAS}**"
    )
    st.divider()
    st.caption(
        "Privacy: your questions are sent to an AI service to write answers, so please "
        "don't share your full name or other personal details. HerWell doesn't store your "
        "chats or cycle dates; they disappear when you close or refresh the page."
    )
    if st.button("Clear chat"):
        st.session_state.chat = []
        st.rerun()

name = (st.session_state.get("nick") or "").strip() or DEFAULT_NAME

view = st.radio("View", [CHAT_VIEW, CYCLE_VIEW], horizontal=True, label_visibility="collapsed", key="view")

# ------------------------------------------------------------------ chat view
if view == CHAT_VIEW:
    prompt = st.chat_input("Ask about periods, PCOS or UTIs...")
    if not prompt:
        prompt = st.session_state.pop("pending", None)

    if not st.session_state.chat and not prompt:
        st.markdown(hero_html(name), unsafe_allow_html=True)
        st.markdown("**What's on your mind?**")
        for start in range(0, len(CHIPS), 3):
            row = st.columns(3)
            for col, (label, question) in zip(row, CHIPS[start:start + 3]):
                with col:
                    st.button(label, key=f"chip-{label}", on_click=ask, args=(question,))
        st.caption(
            f"General information only, not a substitute for professional medical advice. "
            f"In an emergency, call {EMERGENCY_NUMBER}."
        )
    else:
        st.caption("🌸 **HerWell** · General information only, not a substitute for professional medical advice.")

    for m in st.session_state.chat:
        with st.chat_message(m["role"], avatar=BOT_AVATAR if m["role"] == "assistant" else USER_AVATAR):
            st.markdown(m["content"])
            show_sources(m.get("sources", []))

    if prompt:
        with st.chat_message("user", avatar=USER_AVATAR):
            st.markdown(prompt)
        with st.chat_message("assistant", avatar=BOT_AVATAR):
            with st.spinner("Looking through trusted sources..."):
                reply, sources = respond(prompt)
            st.markdown(reply)
            show_sources(sources)
        st.session_state.chat.append({"role": "user", "content": prompt})
        st.session_state.chat.append({"role": "assistant", "content": reply, "sources": sources})

# ------------------------------------------------------------------ cycle tracker
else:
    render_tracker(ask_in_chat)
