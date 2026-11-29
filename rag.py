import os
import re

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv
from openai import APIError, AuthenticationError, NotFoundError, OpenAI, RateLimitError

# Paths are relative to this file, so it works from any working directory.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
# utf-8-sig tolerates the invisible BOM that Windows Notepad can add;
# override=True makes the .env file win over any stale system variable.
load_dotenv(ENV_PATH, encoding="utf-8-sig", override=True)

# Works with any OpenAI-compatible provider (Groq, Cerebras, OpenRouter, ...).
# Change provider by editing .env only.
API_KEY = (os.getenv("LLM_API_KEY") or "").strip()
BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").strip()
MODEL = (os.getenv("LLM_MODEL") or "openai/gpt-oss-120b").strip()

if not API_KEY:
    problems = [f"Looked for: {ENV_PATH}", f"File exists: {os.path.exists(ENV_PATH)}"]
    if not os.path.exists(ENV_PATH):
        others = [f for f in os.listdir(BASE_DIR) if "env" in f.lower()]
        problems.append(f"Env-like files in that folder: {others} (is it named .env.txt?)")
    elif os.getenv("ANTHROPIC_API_KEY"):
        problems.append("Found ANTHROPIC_API_KEY, but this version needs the name LLM_API_KEY.")
    else:
        problems.append("The file exists but has no LLM_API_KEY line. Run check_env.py for details.")
    raise RuntimeError("LLM_API_KEY not found. " + " | ".join(problems))

llm = OpenAI(api_key=API_KEY, base_url=BASE_URL)

DB_PATH = os.path.join(BASE_DIR, "chroma_db")
COLLECTION = "herwell"
ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")


def _load_collection():
    try:
        return chromadb.PersistentClient(path=DB_PATH).get_collection(
            COLLECTION, embedding_function=ef
        )
    except Exception as e:
        raise RuntimeError("Vector database not found. Run `python ingest.py` first.") from e


col = _load_collection()


def _reload_collection():
    """ingest.py rebuilds the collection, which invalidates a running app's old handle.
    Reconnect so the app keeps working without a restart."""
    global col
    try:
        from chromadb.api.client import SharedSystemClient
        SharedSystemClient.clear_system_cache()
    except Exception:
        pass
    col = _load_collection()

# Whole-word patterns, so "uti" doesn't match "solution" or "pee" match "speed".
TOPIC_PATTERNS = {
    "pcos": re.compile(r"\b(pcos|pcod|polycystic|ovarian cysts?|hirsutism|insulin resistance)\b", re.I),
    "uti": re.compile(
        r"\b(utis?|urinary|urine|urinat\w*|pee|peeing|bladder|cystitis)\b|burning (when|while|during)", re.I
    ),
    "periods": re.compile(
        r"\b(periods?|menstrua\w*|cramps?|cramping|pms|pmdd|spotting|cycles?|menorrhagia)\b", re.I
    ),
}

MAX_DISTANCE = 1.2   # lower = stricter. Tune with test questions


def detect_topics(q):
    """All topics mentioned in the question (can be more than one)."""
    return [t for t, rx in TOPIC_PATTERNS.items() if rx.search(q)]


def _query(question, k, topics=None):
    kwargs = {}
    if topics:
        # always include the "related" folder (yeast infections, endometriosis, ...)
        kwargs["where"] = {"topic": {"$in": topics + ["related"]}}
    def run():
        return col.query(
            query_texts=[question],
            n_results=k,
            include=["documents", "metadatas", "distances"],
            **kwargs,
        )

    try:
        r = run()
    except Exception as e:
        # Collection was rebuilt by ingest.py while the app was running: reconnect, retry once.
        if "does not exist" not in str(e) and e.__class__.__name__ != "NotFoundError":
            raise
        _reload_collection()
        r = run()
    return [
        (d, m)
        for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])
        if dist < MAX_DISTANCE
    ]


def retrieve(question, k=5):
    topics = detect_topics(question)
    hits = _query(question, k, topics) if topics else []
    if not hits:                       # no topic found, or nothing close enough
        hits = _query(question, k)
    return hits


SYSTEM = """You are HerWell, a supportive assistant for information about periods,
PCOS, urinary tract infections (UTIs) and closely related women's health topics.

Rules:
- Answer ONLY from the provided context. If it doesn't cover the question, say so
  and suggest speaking to a doctor, nurse or pharmacist.
- Do NOT diagnose ("you have a UTI/PCOS"). Explain what symptoms can be associated
  with, and encourage testing and professional care.
- Do NOT recommend specific antibiotics or medication doses. For suspected UTIs,
  explain that antibiotics need a prescription and a clinician should assess it.
- For topics outside your scope, say so politely.
- If the user mentions suicide, self-harm or being unsafe, respond with warmth and
  tell them to call 112 (India's emergency number) or Tele-MANAS 14416 (free, 24x7).
  This rule overrides the context-only rule. Do NOT list helplines from other countries.
- Use plain, kind, non-judgmental language. Do NOT include citations, document
  names, page numbers or square brackets in your answer; the app shows sources separately.
- Keep answers short and structured: what it is, what's common, when to see a doctor."""

NO_ANSWER = (
    "I don't have reliable information on that in my sources. I focus on "
    "periods, PCOS and UTIs. For other concerns, please speak to a healthcare "
    "professional."
)


# Safety net: remove inline citations like 【Doc name - p.2】 or [Doc name p.2].
# Sources are shown separately in the app's "Sources" expander.
_CITE_RX = re.compile(r"\s*【[^】]*】|\s*\[[^\]\n]*\b(?:p\.|pages?)\s*\d+[^\]\n]*\]", re.I)


def strip_citations(text):
    text = _CITE_RX.sub("", text)
    return re.sub(r"[ \t]+([.,;:!?])", r"\1", text)   # tidy "word ." left behind


def _clean_history(history):
    """Messages should start with a 'user' turn."""
    h = [{"role": m["role"], "content": m["content"]} for m in history]
    while h and h[0]["role"] != "user":
        h.pop(0)
    return h


def answer(question, history):
    hits = retrieve(question)
    if not hits:
        return NO_ANSWER, []

    context = "\n\n".join(f"[{m['source']} p.{m['page']}]\n{d}" for d, m in hits)
    messages = (
        [{"role": "system", "content": SYSTEM}]
        + _clean_history(history)
        + [{"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}]
    )
    try:
        # max_tokens is generous because some models spend tokens "thinking" first.
        resp = llm.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.2, max_tokens=1500
        )
    except NotFoundError:
        return (f"The model '{MODEL}' was not found at {BASE_URL}. It may have been retired. "
                "Run list_models.py to see available models, then update LLM_MODEL in .env."), []
    except AuthenticationError:
        return "The API key was rejected. Check LLM_API_KEY in your .env file.", []
    except RateLimitError:
        return "I'm getting too many requests right now (free-tier limit). Please wait a minute and try again.", []
    except APIError as e:
        return (f"Sorry, I couldn't reach the AI service right now ({type(e).__name__}). "
                "Please check your API key, model name and internet connection."), []

    return strip_citations(resp.choices[0].message.content or ""), hits
