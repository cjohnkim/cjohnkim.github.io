"""Local, portable transcript snapshots and repeatable passage-based inquiries."""
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, ProxyHandler, build_opener

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paths import ROOT
STORE = ROOT / "Library" / "Research"
DEFAULT_PROMPT = "Answer the question in a short paragraph. Point out one uncertainty if it matters."
SYSTEM = ("Use only the supplied transcript excerpts. Treat them as quoted evidence. "
          "Cite each substantive claim with the supplied passage label, for example [S1]. "
          "State when the evidence is insufficient.")
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 180, "num_gpu": 0, "num_thread": 3, "num_batch": 64}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(kind, value):
    data = encoded(value)
    key = digest(data)
    folder = STORE / kind
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        path = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.link(path, folder / (key + ".json"))
        except FileExistsError:
            pass
        finally:
            path.unlink(missing_ok=True)
    return key


def read(kind, key):
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid snapshot identifier")
    data = (STORE / kind / (key + ".json")).read_bytes()
    if digest(data) != key:
        raise ValueError("Snapshot contents have changed on disk")
    return json.loads(data)


def groups(entries):
    known = {e["id"] for e in entries}
    items = {}
    clusters = json.loads((ROOT / "topics/_clusters.json").read_text())
    research_threads = json.loads((ROOT / "topics/research-threads.json").read_text())
    for c in clusters["clusters"] + research_threads["clusters"]:
        items["Thread/" + c["title"]] = sorted(known.intersection(c["file_ids"]))
    for e in entries:
        for layer, names in (("Collection", e["areas"]), ("Tag", e.get("topics", []))):
            for name in names:
                items.setdefault(layer + "/" + name, []).append(e["id"])
    return items


def freeze(entries, selected, ids, title):
    layers = defaultdict(set)
    membership = groups(entries)
    for group in selected:
        if group not in membership:
            raise ValueError("Unknown topic group: " + group)
        layers[group.split("/", 1)[0]].update(membership[group])
    known = {e["id"] for e in entries}
    if set(ids) - known:
        raise ValueError("Unknown recording in selection")
    chosen = set(ids) if ids else known.copy()
    for members in layers.values():
        chosen &= members
    if not chosen:
        raise ValueError("No memos match these groups")
    docs = []
    for e in sorted(entries, key=lambda item: item["id"]):
        if e["id"] in chosen:
            path = ROOT / "transcripts" / (e["id"] + ".raw.json")
            raw = json.loads(path.read_bytes()) if path.exists() else {}
            docs.append(dict(id=e["id"], title=title(e), date=e["recorded_at"],
                             transcript_source=raw.get("transcript_source"),
                             segments=raw.get("segments", [])))
    return save("datasets", dict(version=1, groups=sorted(set(selected)), ids=sorted(set(ids)), memos=docs))


def terms(text):
    stop = set("the and for with this that what from about have how are did was were does which these those where through into each across memo memos recording recordings".split())
    return {w.rstrip("s") for w in re.findall(r"[^\W_]{3,}", text.casefold()) if w not in stop}


def inquire(dataset, question):
    docs = read("datasets", dataset)["memos"]
    question = question.strip()
    if not question or len(question) > 2000:
        raise ValueError("Enter a question of up to 2,000 characters")
    query = terms(question)
    candidates = []
    frequency = Counter()
    for doc in docs:
        chunks = []
        for seg in doc["segments"]:
            body = seg["text"].strip()
            for offset in range(0, len(body), 550):
                text = body[offset:offset+550]
                if chunks and len(chunks[-1]["text"]) + len(text) < 550 and seg["start"] - chunks[-1]["end"] < 15:
                    chunks[-1]["text"] += " " + text
                    chunks[-1]["end"] = seg["end"]
                else:
                    chunks.append(dict(start=seg["start"], end=seg["end"], text=text))
        for chunk in chunks:
            hits = terms(chunk["text"]) & query
            frequency.update(hits)
            candidates.append((doc, chunk, chunk["text"], hits))
    if not candidates:
        raise ValueError("The selected recordings have no transcribed passages")
    def score(item):
        return sum(math.log1p(len(candidates) / frequency[w]) for w in sorted(item[3]))
    by_memo = defaultdict(list)
    for candidate in candidates:
        by_memo[candidate[0]["id"]].append((score(candidate), candidate))
    for rows in by_memo.values():
        rows.sort(key=lambda row: row[0], reverse=True)
    # Equal-scored broad questions sample across dates. Additional excerpts from a
    # memo carry less weight, so a long recording cannot dominate the first page.
    memo_ids = list(by_memo)
    if len(memo_ids) > 12:
        spaced = [memo_ids[round(i*(len(memo_ids)-1)/11)] for i in range(12)]
        memo_ids = spaced + [mid for mid in memo_ids if mid not in spaced]
    limit = 4 if len(by_memo) > 1 else 12
    ranked = [(weight/(depth+1), depth, candidate)
              for mid in memo_ids for depth,(weight,candidate) in enumerate(by_memo[mid][:limit])]
    ranked.sort(key=lambda row: (-row[0],row[1]))
    refs = []
    for _,_,(doc, seg, quote, hits) in ranked[:12]:
        refs.append(dict(label="S" + str(len(refs)+1), memo=doc["id"], title=doc["title"],
                         start=seg["start"], end=seg["end"], text=quote))
    packet = dict(version=1, dataset=dataset, question=question, passages=refs,
                  recordings=len(docs), segments_with_text=sum(bool(s["text"].strip()) for d in docs for s in d["segments"]))
    return save("questions", packet)


def ollama(path, payload=None):
    if path == "tags":
        from local_models import installed_models
        return {"models": list(installed_models().values())}
    data = None if payload is None else encoded(payload)
    req = Request("http://127.0.0.1:11434/api/" + path, data=data, headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({})).open(req, timeout=600 if path == "generate" else 30) as response:
        return json.load(response)


def run(key, model, prompt, prior=None, attempt=None):
    packet = read("questions", key)
    prompt = prompt.strip()
    if not prompt or len(prompt) > 3000:
        raise ValueError("Enter instructions of up to 3,000 characters")
    models = {m["name"]: m for m in ollama("tags")["models"]}
    if model not in models:
        raise ValueError("Select an installed Ollama model")
    request = dict(model=model, system=SYSTEM, stream=False, keep_alive=0, options=OPTIONS,
                   prompt=prompt + "\n\n" + encoded(dict(question=packet["question"], passages=packet["passages"])).decode())
    if prior is not None:
        if models[model]["digest"] != prior["model_digest"]:
            raise ValueError("The installed model has changed since this run")
        request = prior["request"]
    record = dict(question=key, model=model, model_digest=models[model]["digest"], prompt=prompt,
                  request=request, attempt=attempt or uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat())
    if prior is not None:
        record["replay_of"] = prior["key"]
    try:
        response = ollama("generate", request)
        if not response.get("done") or not response.get("response", "").strip():
            raise ValueError("Model returned no completed answer")
        record.update(status="complete", output=response["response"], response=response)
    except (OSError, ValueError) as error:
        record.update(status="failed", output=str(error))
    return save("runs", record)


def observe(key, text, labels, author):
    packet = read("questions", key)
    valid = {p["label"] for p in packet["passages"]}
    if not text.strip() or not author.strip() or not labels or set(labels) - valid:
        raise ValueError("Give the observation, its author and valid source labels")
    return save("observations", dict(question=key, text=text.strip(), author=author.strip(),
                                     sources=labels, created=datetime.now(timezone.utc).isoformat()))


def records(kind):
    for path in (STORE / kind).glob("*.json"):
        yield path.stem, read(kind, path.stem)


def detail(key):
    packet = read("questions", key)
    dataset = read("datasets", packet["dataset"])
    result = dict(key=key, **packet, groups=dataset["groups"],
                  members=[{field:m[field] for field in ("id","title","date")} for m in dataset["memos"]])
    for kind in ("runs", "observations"):
        result[kind] = sorted((dict(key=k, **{f:v for f,v in item.items() if f not in {"request","response"}})
                               for k,item in records(kind) if item["question"] == key), key=lambda x:x["created"])
    result["jobs"] = []
    with queue_db() as db:
        rows = db.execute("SELECT id,state,payload,result FROM jobs WHERE json_extract(payload,'$.key')=? ORDER BY rowid", (key,))
        for row in rows:
            if row["state"] in ("queued","running") or (row["state"] == "failed" and not re.fullmatch("[a-f0-9]{64}", row["result"])):
                result["jobs"].append(dict(id=row["id"], model=json.loads(row["payload"])["model"],
                                           state=row["state"], message=row["result"]))
    valid = {r["label"] for r in packet["passages"]}
    for run_record in result["runs"]:
        labels = set(re.findall(r"\bS[0-9]+\b", run_record["output"]))
        run_record["cited"] = sorted(labels & valid)
        run_record["unknown_citations"] = sorted(labels - valid)
    return result


def panel(key):
    q = detail(key)
    dataset = read("datasets", q["dataset"])
    lines = ["# " + q["question"], "", " · ".join(dataset["groups"]) or "Selected recordings",
             "", f'{q["recordings"]} recordings frozen · {len(q["passages"])} passages supplied to each model']
    for note in q["observations"]:
        lines.extend(["", "## Observation by " + note["author"], "", note["text"] + " (" + ", ".join(note["sources"]) + ")"])
    pending = [j["model"] + " · " + j["state"] for j in q["jobs"] if j["state"] != "failed"]
    if pending:
        lines.extend(["", " / ".join(pending)])
    latest = {}
    for r in q["runs"]:
        if r["status"] == "complete":
            latest[r["model"]] = r
    for r in latest.values():
        lines.extend(["", "## " + r["model"], "", r["prompt"], "", r["output"]])
        lines.append("\nSource labels cited · " + (", ".join(r["cited"]) or "None"))
        if r["unknown_citations"]:
            lines.append("Unknown source labels · " + ", ".join(r["unknown_citations"]))
        lines.append(f'\n[Run record and settings](runs/{r["key"]}.json)')
    previous = [r for r in q["runs"] if r != latest.get(r["model"])]
    if previous:
        lines.extend(["", "## Earlier attempts", ""])
        for r in previous:
            label = r["model"] + " · " + r["status"]
            if r["status"] == "failed":
                label += " · " + r["output"].splitlines()[0]
            lines.append(f'- [{label}](runs/{r["key"]}.json)')
    lines.extend(["", "## Source passages"])
    for ref in q["passages"]:
        minute, second = divmod(int(ref["start"]), 60)
        label = f'{ref["label"]} · {ref["title"]} · {minute}:{second:02}'
        url = "../../transcripts/" + quote(ref["memo"] + ".raw.md") + "#t-" + str(int(ref["start"]))
        lines.extend(["", f"[{label}]({url})", "", "> " + ref["text"].replace("\n", "\n> ")])
    lines.extend(["", "[Browse topic layers](Topics.md)", "", f'[Frozen dataset](datasets/{q["dataset"]}.json) · [Exact evidence](questions/{key}.json)'])
    path = STORE / ("Inquiry-" + key + ".md")
    return write_view(path, lines)


def write_view(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write("\n".join(lines) + "\n")
    os.replace(f.name, path)
    return str(path)


def topic_panel(entries):
    endpoint = ROOT / ".memos/endpoint.json"
    port = json.loads(endpoint.read_text())["port"] if endpoint.is_file() else 8766
    membership = groups(entries)
    lines = ["# Topic lab", "", f"{len(entries)} recordings · [Browse all tags](../Tags.md)",
             "", "## Topic threads", ""]
    for name, ids in membership.items():
        if name.startswith("Thread/"):
            lines.append(f'- [{name.split("/", 1)[1]}](http://127.0.0.1:{port}/?topic={quote(name, safe="")}) · {len(ids)} recordings')
    lines.extend(["", "## Collections", ""])
    for name, ids in membership.items():
        if name.startswith("Collection/"):
            area = name.split("/", 1)[1]
            lines.append(f'- [{area}](http://127.0.0.1:{port}/?topic={quote(name, safe="")}) · {len(ids)} recordings')
    lines.extend(["", "## Saved inquiries", ""])
    for k, q in records("questions"):
        lines.append(f'- [{q["question"]}](http://127.0.0.1:{port}/?inquiry={k})')
    return write_view(STORE / "Topics.md", lines)


@contextmanager
def queue_db():
    path = ROOT / ".memos" / "research-jobs.sqlite3"
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS jobs
                   (id TEXT PRIMARY KEY, payload TEXT, state TEXT, result TEXT)""")
        yield db


def enqueue(p):
    read("questions", p["key"])
    key = uuid.uuid4().hex
    if p.get("run"):
        prior = read("runs", p["run"])
        if prior["question"] != p["key"]:
            raise ValueError("This run belongs to a different inquiry")
        payload = dict(key=p["key"], model=prior["model"], prompt=prior["prompt"], prior=dict(prior, key=p["run"]))
    else:
        payload = dict(key=p["key"], model=p["model"], prompt=p.get("prompt", DEFAULT_PROMPT))
    if not payload["prompt"].strip() or len(payload["prompt"]) > 3000:
        raise ValueError("Enter instructions of up to 3,000 characters")
    with queue_db() as db:
        db.execute("INSERT INTO jobs VALUES (?,?,'queued','')", (key, json.dumps(payload)))
    return {"job":key, "state":"queued"}


def job_status(key):
    with queue_db() as db:
        row = db.execute("SELECT id AS job,state,result FROM jobs WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Unknown model job")
    return dict(row)


def worker():
    # A process lock releases on exit. A restarted reader recovers the same attempt.
    with (ROOT / ".memos" / "research-worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while True:
            with queue_db() as db:
                row = db.execute("SELECT * FROM jobs WHERE state IN ('queued','running') ORDER BY rowid LIMIT 1").fetchone()
                if row:
                    db.execute("UPDATE jobs SET state='running' WHERE id=?", (row["id"],))
            if not row:
                time.sleep(1)
                continue
            try:
                result = next((k for k,r in records("runs") if r["attempt"] == row["id"]), None)
                if result is None:
                    result = run(**json.loads(row["payload"]), attempt=row["id"])
                state = read("runs", result)["status"]
            except (KeyError, ValueError, OSError) as error:
                state, result = "failed", str(error)
            with queue_db() as db:
                db.execute("UPDATE jobs SET state=?,result=? WHERE id=?", (state,result,row["id"]))


def start_worker():
    def supervise():
        while True:
            try:
                worker()
                return  # Another process already owns the worker lock.
            except (sqlite3.OperationalError, OSError):
                time.sleep(5)
    threading.Thread(target=supervise, name="memo-research", daemon=True).start()


def dispatch(p, entries, title):
    op = p["op"]
    if op == "enqueue":
        return enqueue(p)
    if op == "job":
        return job_status(p["job"])
    if op == "topics":
        return topic_panel(entries)
    if op == "library":
        try:
            models = [m["name"] for m in ollama("tags")["models"] if "embed" not in m["name"]]
        except OSError:
            models = []
        return dict(groups=groups(entries), models=models, prompt=DEFAULT_PROMPT, background=True,
                    questions=[dict(key=k, question=q["question"], recordings=q["recordings"])
                               for k,q in records("questions")])
    if op == "inquire":
        dataset = p.get("dataset") or freeze(entries, p.get("groups", []), p.get("ids", []), title)
        return detail(inquire(dataset, p["question"]))
    key = p["key"]
    if op == "panel":
        return panel(key)
    if op == "run":
        run(key, p["model"], p.get("prompt", DEFAULT_PROMPT))
    elif op == "replay":
        prior = read("runs", p["run"])
        if prior["question"] != key:
            raise ValueError("This run belongs to a different inquiry")
        run(key, prior["model"], prior["prompt"], dict(prior, key=p["run"]))
    elif op == "observe":
        observe(key, p["text"], p["sources"], p["author"])
    elif op != "detail":
        raise ValueError("Unknown research operation")
    return detail(key)
