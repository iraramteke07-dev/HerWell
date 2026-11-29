import glob
import os
import re
from collections import Counter

import chromadb
from chromadb.utils import embedding_functions
from pypdf import PdfReader

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_DIR = os.path.join(BASE_DIR, "chroma_db")
COLLECTION = "herwell"
SUPPORTED = (".pdf", ".txt", ".md")

client = chromadb.PersistentClient(path=DB_DIR)
ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")

# Rebuild from scratch each run, so deleted or edited files leave no stale chunks.
try:
    client.delete_collection(COLLECTION)
except Exception:
    pass
col = client.create_collection(COLLECTION, embedding_function=ef)


def chunk(text, size=800, overlap=150):
    text = re.sub(r"\s+", " ", text).strip()      # tidy messy PDF whitespace
    step = size - overlap
    return [text[i:i + size] for i in range(0, len(text), step) if text[i:i + size].strip()]


def load_pages(path):
    """Return a list of (page_number, text) for any supported file type."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return [(n, p.extract_text() or "")
                for n, p in enumerate(PdfReader(path).pages, start=1)]
    if ext in (".txt", ".md"):
        with open(path, "r", encoding="utf-8") as f:
            return [(1, f.read())]               # no pages, so treat as page 1
    return []


ids, docs, metas = [], [], []
per_topic = Counter()
empty_pages = Counter()

for path in sorted(glob.glob(os.path.join(DATA_DIR, "*", "*"))):
    if not path.lower().endswith(SUPPORTED):
        continue
    topic = os.path.basename(os.path.dirname(path))      # "pcos", "uti", ...
    name = os.path.basename(path)
    try:
        pages = load_pages(path)
    except Exception as e:
        print(f"SKIPPED {name}: {e}")
        continue
    for page_no, text in pages:
        if not text.strip():
            empty_pages[name] += 1
            continue
        for j, c in enumerate(chunk(text)):
            ids.append(f"{topic}-{name}-p{page_no}-{j}")
            docs.append(c)
            metas.append({"source": name, "page": page_no, "topic": topic})
            per_topic[topic] += 1

BATCH = 100
for i in range(0, len(ids), BATCH):
    col.add(ids=ids[i:i + BATCH], documents=docs[i:i + BATCH], metadatas=metas[i:i + BATCH])

print("Chunks stored:", col.count())
for topic, n in per_topic.items():
    print(f"  {topic}: {n}")
for name, n in empty_pages.items():
    print(f"WARNING: {name} has {n} page(s) with no extractable text (scanned PDF?)")
if not ids:
    print(f"No documents found. Put files in {os.path.join(DATA_DIR, '<topic>')}/")
