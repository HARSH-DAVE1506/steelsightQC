"""Factory SOP intelligence: local BM25 retrieval + Llama running on ExecuTorch (Arm CPU).
If Llama is not available the API says so and returns SOP passages only. It never imitates the model."""
import math, os, re, subprocess, threading, time
from collections import Counter
from .config import cfg, path

KB = path("knowledge")
_lock = threading.Lock()                       # one Llama process at a time: protects RAM
STOP = set("the a an and or of to in on for is are be with this that it as at by from what how why do should".split())


def tok(s):
    return [w.rstrip("s") for w in re.findall(r"[a-z0-9]+", s.lower().replace("_", " ")) if w not in STOP]


def chunks():
    out = []
    for f in sorted(KB.glob("*.md")):
        title = f.stem
        for part in re.split(r"(?m)^(?=#{1,3} )", f.read_text(errors="ignore")):
            lines = part.strip().splitlines()
            if not lines:
                continue
            if lines[0].startswith("# "):
                title = lines[0][2:]
            body = "\n".join(lines[1:]).strip()
            if body:
                out.append({"file": f.name, "doc": title, "section": lines[0].lstrip("# "), "text": body[:900]})
    return out


def search(query, k=3):
    docs = chunks()
    if not docs:
        return []
    toks = [tok(d["section"] + " " + d["section"] + " " + d["text"]) for d in docs]
    avg = sum(map(len, toks)) / len(toks)
    df = Counter(w for t in toks for w in set(t))
    scored = []
    for d, t in zip(docs, toks):
        tf, s = Counter(t), 0.0
        for w in set(tok(query)):
            if tf[w]:
                idf = math.log(1 + (len(docs) - df[w] + .5) / (df[w] + .5))
                s += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (.25 + .75 * len(t) / avg))
        if s > 0:
            scored.append((s, d))
    return [d for _, d in sorted(scored, key=lambda x: -x[0])[:k]]


def status():
    c = cfg["llama"]
    missing = [k for k in ("binary", "model", "tokenizer") if not path(c[k]).exists()]
    return {"ready": not missing, "missing": [c[k] for k in missing], "runtime": "ExecuTorch (llama_main, XNNPACK, Arm CPU)",
            "busy": _lock.locked(), "documents": len(list(KB.glob("*.md")))}


def build_prompt(question, passages, facts=""):
    ctx = "\n\n".join(f"[{i}] {p['doc']} - {p['section']}\n{p['text'][:650]}" for i, p in enumerate(passages, 1))
    system = ("You are a quality-control assistant in a steel plant. Use only the SOP extracts and inspection facts. "
              "Cite extracts as [1], [2]. If they do not cover the question, say so. "
              "Call causes 'probable', never certain. Never change a pass, rework or reject decision. Be brief.")
    user = f"SOP extracts:\n{ctx}\n\n" + (f"Inspection facts:\n{facts}\n\n" if facts else "") + f"Task: {question}"
    user = user.replace("<|", "< |")            # documents must not inject chat control tokens
    return ("<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n" + system +
            "<|eot_id|><|start_header_id|>user<|end_header_id|>\n\n" + user +
            "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n")


def parse_output(raw, prompt):
    """llama_main echoes the prompt and prints stats; keep only the generated answer."""
    raw = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    marker = "<|start_header_id|>assistant<|end_header_id|>"
    if marker in raw:
        raw = raw.rsplit(marker, 1)[1]
    elif prompt in raw:
        raw = raw.split(prompt, 1)[1]
    raw = re.split(r"<\|eot_id\|>|<\|end_of_text\|>|PyTorchObserver", raw)[0]
    lines = [l for l in raw.splitlines() if not re.match(r"^[IEDW] \d\d:\d\d:\d\d", l)]
    return "\n".join(lines).strip()


def ask(question, facts="", query=None):
    passages = search(query or question)
    sources = [{k: p[k] for k in ("file", "doc", "section", "text")} for p in passages]
    if not passages:
        return {"llm": False, "answer": "No matching SOP section was found. Add the document under Knowledge.", "sources": []}
    st = status()
    if not st["ready"]:
        return {"llm": False, "sources": sources,
                "answer": "Llama is not installed (missing: " + ", ".join(st["missing"]) + "). Showing matching SOP sections only."}
    if not _lock.acquire(blocking=False):
        return {"llm": False, "sources": sources, "answer": "The advisor is busy with another request. Try again shortly."}
    try:
        c = cfg["llama"]
        prompt = build_prompt(question, passages, facts)
        cmd = [str(path(c["binary"])), f"--model_path={path(c['model'])}", f"--tokenizer_path={path(c['tokenizer'])}",
               f"--prompt={prompt}", f"--seq_len={c['seq_len']}", f"--temperature={c['temperature']}", *c["extra_args"]]
        lib = str(path(c["binary"]).parent)
        env = dict(os.environ, LD_LIBRARY_PATH=lib + os.pathsep + os.environ.get("LD_LIBRARY_PATH", ""))
        t = time.time()
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=c["timeout_s"], env=env,
                           preexec_fn=lambda: os.nice(5))
        text = parse_output(p.stdout, prompt)
        if p.returncode or not text:
            return {"llm": False, "sources": sources, "answer": f"Llama failed (exit {p.returncode}): {p.stderr[-300:]}"}
        stats = re.search(r"PyTorchObserver (\{.*\})", p.stdout + p.stderr)
        return {"llm": True, "answer": text, "sources": sources, "seconds": round(time.time() - t, 1),
                "observer": stats.group(1) if stats else None}
    except subprocess.TimeoutExpired:
        return {"llm": False, "sources": sources, "answer": "Llama timed out. Showing matching SOP sections only."}
    except OSError as e:
        return {"llm": False, "sources": sources, "answer": f"Could not run llama_main: {e}"}
    finally:
        _lock.release()
