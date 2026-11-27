#!/usr/bin/env python3
"""Your GitHub projects, ranked by how well they fit a job description.

  python3 scripts/github_projects.py sync              # read your repos + READMEs from GitHub (free)
  python3 scripts/github_projects.py rank --jd applications/<dir>/jd.md [--top 8]
  python3 scripts/github_projects.py show <repo-name>  # README facts of one repo, for writing about it

Public repos need nothing. To include private repos, put a read-only token in .env:
  GITHUB_TOKEN=github_pat_...   (github.com/settings/personal-access-tokens, "Contents: read-only")
The script reads only that one line of .env; nothing is sent anywhere except to GitHub.

Saved to github/projects.json. Forks are skipped (they are other people's code).
"""
import argparse
import datetime as dt
import json
import math
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "github" / "projects.json"
API = "https://api.github.com"
README_NAMES = ("README.md", "readme.md", "Readme.md", "README.MD", "README.rst", "README.txt", "README")
README_CHARS = 8000

# Tech terms. Each key is one "term"; the list holds the ways it is written. Matching these counts 3x.
VOCAB = {
    "python": ["python"], "javascript": ["javascript", "js"], "typescript": ["typescript"], "java": ["java"],
    "kotlin": ["kotlin"], "android": ["android"], "c++": ["c++", "cpp"], "sql": ["sql", "mysql", "sqlite", "postgresql", "postgres"],
    "llm": ["llm", "llms", "large language model", "large language models", "gpt", "gpt-4", "gpt-4o", "llama", "qwen", "gemini", "mistral"],
    "genai": ["genai", "generative ai", "gen ai"], "rag": ["rag", "retrieval-augmented", "retrieval augmented", "retrieval"],
    "agents": ["agent", "agents", "agentic", "multi-agent", "ai agents", "autonomous agent"],
    "langchain": ["langchain"], "langgraph": ["langgraph"], "llamaindex": ["llamaindex", "llama index"],
    "prompt engineering": ["prompt engineering", "prompting", "prompt", "prompts"],
    "fine-tuning": ["fine-tune", "fine-tuning", "fine-tuned", "finetune", "finetuning", "lora", "qlora", "peft"],
    "evaluation": ["evaluation", "evals", "eval", "llm-as-judge", "judge", "benchmark", "red-team", "red teaming", "hallucination"],
    "testing": ["testing", "pytest", "unit test", "tests", "qa"],
    "vector db": ["vector database", "vector db", "faiss", "chromadb", "chroma", "pinecone", "qdrant", "weaviate", "milvus", "pgvector"],
    "embeddings": ["embedding", "embeddings", "sentence-transformers", "sentence transformers", "bge", "minilm"],
    "semantic search": ["semantic search", "reranking", "reranker", "cross-encoder", "hybrid search"],
    "nlp": ["nlp", "natural language processing", "text classification", "ner", "summarization", "summarize", "translation", "multilingual"],
    "computer vision": ["computer vision", "opencv", "yolo", "yolo11", "image classification", "object detection", "ocr", "easyocr"],
    "deep learning": ["deep learning", "neural network", "pytorch", "tensorflow", "keras", "cnn", "transformer", "transformers"],
    "machine learning": ["machine learning", "ml", "scikit-learn", "sklearn", "xgboost", "classification", "regression"],
    "hugging face": ["hugging face", "huggingface"], "ollama": ["ollama"], "vllm": ["vllm"], "onnx": ["onnx"],
    "openai api": ["openai", "openai api"], "mcp": ["mcp", "model context protocol"],
    "data analysis": ["data analysis", "pandas", "numpy", "eda", "analytics"], "power bi": ["power bi", "powerbi", "dax"],
    "visualization": ["dashboard", "dashboards", "visualization", "tableau", "matplotlib", "plotly"],
    "fastapi": ["fastapi"], "flask": ["flask"], "django": ["django"], "streamlit": ["streamlit"], "gradio": ["gradio"],
    "rest api": ["rest api", "rest apis", "api", "apis", "backend"], "node.js": ["node.js", "nodejs", "node", "express"],
    "react": ["react", "react.js", "reactjs", "redux"], "frontend": ["frontend", "front-end", "html", "css", "tailwind"],
    "docker": ["docker", "container", "containers"], "kubernetes": ["kubernetes", "k8s"],
    "ci/cd": ["ci/cd", "github actions", "continuous integration", "gitlab ci"], "mlops": ["mlops", "mlflow", "model deployment", "model serving", "kubeflow"],
    "cloud": ["aws", "azure", "gcp", "oracle cloud", "cloud"], "mongodb": ["mongodb", "mongo"], "redis": ["redis"],
    "browser extension": ["browser extension", "chrome extension", "firefox extension", "firefox add-on"],
    "chatbot": ["chatbot", "chat bot", "conversational ai", "assistant"], "pypi": ["pypi", "pip install"],
    "fraud": ["fraud", "fraud detection", "anomaly detection", "anomaly"], "finance": ["finance", "financial", "fintech"],
    "speech": ["speech", "asr", "whisper", "tts", "voice"], "mobile": ["mobile", "android app", "ios", "flutter", "react native"],
}
STOP = set("""a an the and or of to in on for with by at from as is are be been being it its this that these those you your we our
they their he she will can should would may must not no yes have has had do does did more most other into over under
about than then so such who what when where which how all any each few some per via etc also using use used work working
team role job experience years year strong good great plus ability skills skill knowledge understanding required preferred
candidate responsibilities requirements including include build building develop developing developer engineer engineering
company looking join opportunity apply new ensure across within well based help like make made one two three""".split())


ALL_FORMS = {f for forms in VOCAB.values() for f in forms}


def is_portfolio(r, user):
    """Your portfolio / profile repo lists all your projects, so it would match every JD. Left out of the ranking."""
    n = r["name"].lower()
    return n in {"resume", "portfolio", "cv", user.lower(), f"{user.lower()}.github.io"} or \
        "portfolio" in (r["description"] or "").lower()


def read_token():
    """Only GITHUB_TOKEN from .env, nothing else."""
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if line.strip().startswith("GITHUB_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def github_user():
    prof = ROOT / "profile.md"
    if not prof.exists():
        sys.exit("ERROR: profile.md not found. Run: cp profile.example.md profile.md  and fill it in.")
    m = re.search(r"github\.com/([A-Za-z0-9-]+)", prof.read_text())
    if not m:
        sys.exit("ERROR: no GitHub link in profile.md (line like '- GitHub: https://github.com/you').")
    return m[1]


def get(url, token=None, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "jobx-local",
                                               "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, e.headers
        if e.code in (401, 403) and e.headers.get("X-RateLimit-Remaining") == "0":
            reset = dt.datetime.fromtimestamp(int(e.headers.get("X-RateLimit-Reset", "0")))
            sys.exit(f"ERROR: GitHub's free limit (60 requests an hour without a token) is used up. Try again after {reset:%H:%M}.")
        if e.code == 401:
            sys.exit("ERROR: GitHub rejected GITHUB_TOKEN in .env (expired or wrong). Make a new one or remove the line.")
        raise


def clean_readme(md):
    md = re.sub(r"<!--.*?-->", " ", md, flags=re.S)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", md)                 # images and badges
    md = re.sub(r"\[!\[.*?\]\(.*?\)\]\(.*?\)", " ", md)
    md = re.sub(r"<img[^>]*>", " ", md, flags=re.I)
    md = re.sub(r"<[^>]+>", " ", md)                               # other html tags
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)               # [text](link) -> text
    md = re.sub(r"[ \t]+", " ", md)
    md = re.sub(r"\n\s*\n+", "\n\n", md)
    return md.strip()


def first_paragraph(text, n=260):
    for para in text.split("\n\n"):
        p = " ".join(l.strip("#>*- ") for l in para.splitlines()).strip()
        if len(p) > 40 and not p.lower().startswith(("table of contents", "contents", "install")):
            return p[:n] + ("..." if len(p) > n else "")
    return ""


def sync():
    user, token = github_user(), read_token()
    old = {p["name"]: p for p in json.loads(CACHE.read_text())["repos"]} if CACHE.exists() else {}
    url = f"{API}/user/repos?per_page=100&affiliation=owner&sort=pushed" if token else \
          f"{API}/users/{user}/repos?per_page=100&sort=pushed"
    body, _ = get(url, token)
    repos, fetched, kept = [], 0, 0
    for r in json.loads(body or "[]"):
        if r["fork"]:
            continue
        name, branch = r["name"], r["default_branch"]
        prev = old.get(name)
        if prev and prev.get("pushed_at") == r["pushed_at"] and prev.get("readme") is not None:
            readme = prev["readme"]; kept += 1           # unchanged since last sync: no need to download again
        else:
            readme = ""
            if r["private"]:
                txt, _ = get(f"{API}/repos/{r['full_name']}/readme", token, raw=True)
                readme = txt or ""
            else:                                         # raw files don't count against GitHub's API limit
                for fn in README_NAMES:
                    txt, _ = get(f"https://raw.githubusercontent.com/{r['full_name']}/{branch}/{fn}")
                    if txt:
                        readme = txt; break
            readme = clean_readme(readme)[:README_CHARS]; fetched += 1
        repos.append({"name": name, "url": r["html_url"], "description": r["description"] or "", "language": r["language"] or "",
                      "topics": r.get("topics") or [], "stars": r["stargazers_count"], "homepage": r.get("homepage") or "",
                      "private": r["private"], "created_at": r["created_at"][:10], "pushed_at": r["pushed_at"],
                      "readme": readme})
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps({"user": user, "synced_at": dt.datetime.now().isoformat(timespec="seconds"),
                                 "with_token": bool(token), "repos": repos}, indent=1))
    skipped = [r for r in repos if not r["readme"] and not r["description"]]
    print(json.dumps({"user": user, "repos": len(repos), "private_included": bool(token),
                      "downloaded_readmes": fetched, "unchanged": kept,
                      "no_readme_or_description": [r["name"] for r in skipped],
                      "saved": str(CACHE.relative_to(ROOT))}, indent=1))


# ---------- ranking ----------

def terms(text):
    """Text -> set of terms: VOCAB terms (multi-word aware) + other content words."""
    t = " " + re.sub(r"[^a-z0-9+#./-]+", " ", text.lower()) + " "
    found = set()
    for key, forms in VOCAB.items():
        for f in forms:
            if f" {f} " in t or (len(f) > 4 and re.search(rf"(?<![a-z0-9]){re.escape(f)}(?![a-z0-9])", t)):
                found.add("@" + key); break
    for w in re.findall(r"[a-z][a-z0-9+#-]{4,}", t):
        if w not in STOP and w not in ALL_FORMS:
            found.add(w.rstrip("s") if len(w) > 5 else w)
    return found


def resume_projects():
    """Projects and jobs in resume/master.md: name, GitHub repo (if linked), text."""
    f = ROOT / "resume" / "master.md"
    if not f.exists():
        return []
    out, cur, section = [], None, ""
    for line in f.read_text().splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        if line.startswith("### "):
            title = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line[4:]).split("|")[0].split(" — ")[0].strip()
            repo = re.search(r"github\.com/[^/\s)]+/([^/\s)#]+)", line)
            cur = {"name": title, "repo": repo[1] if repo else None, "text": line, "section": section}
            out.append(cur)
        elif line.startswith("## "):
            cur = None
        elif cur is not None:
            cur["text"] += "\n" + line
    return [p for p in out if not section_is(p, "education")]


def section_is(p, word):
    return word in p["section"].lower()


def rank(jd_text, top):
    if not CACHE.exists():
        sys.exit("ERROR: run 'github_projects.py sync' first.")
    data = json.loads(CACHE.read_text())
    res = resume_projects()
    by_repo = {p["repo"].lower(): p for p in res if p["repo"]}
    items = []
    portfolio = [r["name"] for r in data["repos"] if is_portfolio(r, data["user"])]
    for r in data["repos"]:
        if r["name"] in portfolio:
            continue
        rp = by_repo.pop(r["name"].lower(), None)
        head = " ".join([r["name"].replace("-", " ").replace("_", " "), r["description"], " ".join(r["topics"]), r["language"]])
        items.append({"name": rp["name"] if rp else r["name"], "repo": r["name"], "url": r["url"],
                      "where": (f"in your resume ({rp['section']})" if rp else "GitHub only (not in your resume)"),
                      "private": r["private"], "stars": r["stars"], "last_push": r["pushed_at"][:10],
                      "summary": r["description"] or first_paragraph(r["readme"]),
                      "_head": terms(head), "_body": terms(r["readme"] + " " + (rp["text"] if rp else ""))})
    # a GitHub-only repo whose README title is a resume project is just another copy of it
    names = {re.sub(r"\s*\(.*?\)", "", p["name"]).strip().lower(): p["name"] for p in res}
    copies = {}
    for it in items:
        if it["where"].startswith("GitHub only"):
            title = next((l[2:].strip() for l in next(r for r in data["repos"] if r["name"] == it["repo"])["readme"].splitlines()
                          if l.startswith("# ")), "")
            title = re.sub(r"[^\w\s()/-]", "", title).strip().lower()
            hit = next((full for short, full in names.items() if short and short in title), None)
            if hit:
                copies[it["repo"]] = hit
    items = [it for it in items if it["repo"] not in copies]
    for p in res:                                    # resume entries without a GitHub repo (e.g. freelance work)
        if not p["repo"] or p["repo"].lower() in by_repo:
            items.append({"name": p["name"], "repo": None, "url": None, "where": f"in your resume ({p['section']}, no GitHub repo)",
                          "private": False, "stars": 0, "last_push": None, "summary": "",
                          "_head": terms(p["name"]), "_body": terms(p["text"])})
    jd = terms(jd_text)
    n = len(items)
    df = {}
    for it in items:
        for t in it["_head"] | it["_body"]:
            df[t] = df.get(t, 0) + 1
    for it in items:
        score, hits = 0.0, []
        for t in jd:
            if t in it["_head"] or t in it["_body"]:
                idf = math.log((n + 1) / (df.get(t, 0) + 1)) + 1     # rare terms count more than common ones
                w = (3 if t.startswith("@") else 1) * idf * (2 if t in it["_head"] else 1)
                score += w; hits.append((w, t.lstrip("@")))
        if it["last_push"]:
            age = (dt.date.today() - dt.date.fromisoformat(it["last_push"])).days
            score *= 1.1 if age < 180 else 1.0                       # small boost for recent work
        if not it["_body"] - it["_head"] and not it["summary"]:
            it["note"] = "no README or description on GitHub, so it can't be judged; add a README"
        it["score"] = score
        hits.sort(reverse=True)
        it["matched"] = [t for _, t in hits if t in VOCAB][:8]                  # skills the JD and the project share
        it["also_mentions"] = [t for _, t in hits if t not in VOCAB][:5]        # other JD words found in the README
        del it["_head"], it["_body"]
    best = max((it["score"] for it in items), default=0) or 1
    for it in items:
        it["fit"] = round(100 * it["score"] / best)
        del it["score"]
    items.sort(key=lambda x: -x["fit"])
    shown = [it for it in items if it["fit"] > 0][:top]
    print(json.dumps({"synced_at": data["synced_at"], "jd_terms": sorted(t.lstrip("@") for t in jd if t.startswith("@")),
                      "ranked": shown, "left_out_portfolio_repos": portfolio,
                      "copies_of_resume_projects": copies,
                      "not_relevant": [it["name"] for it in items if it not in shown]}, indent=1))


def show(name):
    data = json.loads(CACHE.read_text()) if CACHE.exists() else sys.exit("ERROR: run sync first.")
    for r in data["repos"]:
        if r["name"].lower() == name.lower():
            print(json.dumps({k: r[k] for k in ("name", "url", "description", "language", "topics", "stars", "homepage",
                                                "private", "created_at", "pushed_at")}, indent=1))
            print("\n--- README (cleaned) ---\n" + (r["readme"] or "(no README)"))
            return
    sys.exit(f"ERROR: no repo named {name}. Known: {', '.join(r['name'] for r in data['repos'])}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync")
    r = sub.add_parser("rank"); r.add_argument("--jd", required=True, help="JD file, or - for stdin"); r.add_argument("--top", type=int, default=8)
    s = sub.add_parser("show"); s.add_argument("name")
    a = ap.parse_args()
    if a.cmd == "sync":
        sync()
    elif a.cmd == "rank":
        rank(sys.stdin.read() if a.jd == "-" else (ROOT / a.jd).read_text(), a.top)
    else:
        show(a.name)


if __name__ == "__main__":
    main()
