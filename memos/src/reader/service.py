"""Bootstrap a private library and run the local web reader and scanner."""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

import reader
import research
from paths import CODE, ROOT, EXPORTER
from web_reader import Handler
from local_models import installed_models

wake = threading.Event()
setup_lock = threading.Lock()


def initialize():
    for name in (".memos", "Inbox", "raw", "transcripts", "topics"):
        (ROOT / name).mkdir(parents=True, exist_ok=True)
    with (ROOT / ".memos/lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name in ("_clusters.json", "research-threads.json"):
            path = ROOT / "topics" / name
            if not path.exists():
                reader.memos.write(path, {"clusters": []})
        if (ROOT / "manifest.json").exists():
            return
        fid = "sample-garden-bells"
        title = "Garden bells · sample"
        segments = [dict(start=i*2, end=i*2+2, text=t) for i,t in enumerate([
            "A low bell opens the phrase.", "The second bell sounds higher.",
            "The highest bell closes the phrase."])]
        summary = "Three rising notes, two seconds apart. This generated sample has a written listening guide."
        dest = ROOT / "raw/garden-bells.m4a"
        shutil.copyfile(CODE / "sample" / dest.name, dest)
        entry = dict(id=fid, recorded_at=datetime.now().isoformat(timespec="seconds"),
                     source_filename=dest.name, source_path=str(dest), duration_seconds=6,
                     size_bytes=dest.stat().st_size, title=title, summary=summary, topics=["sound"],
                     passages=[dict(start=s["start"], text=s["text"], areas=["Pieces"]) for s in segments])
        reader.memos.write(ROOT / "transcripts" / (fid+".raw.json"),
                           dict(segments=segments, transcript_source="Authored listening guide"))
        reader.memos.write(ROOT / "transcripts" / (fid+".md"), "# "+title+"\n\n"+summary)
        reader.memos.write(ROOT / "manifest.json", dict(files=[entry], count=1, total_duration_seconds=6))


def setup(data):
    state = ROOT / ".memos"
    op = data.get("op", "status")
    if op == "connect":
        with setup_lock:
            cutoff = datetime.now().isoformat()
            result = subprocess.run([EXPORTER])
            if result.returncode == 2:
                return {"message":"Folder selection canceled."}
            if result.returncode:
                raise ValueError("Could not connect the Recordings folder.")
            if not (state / "connected").exists():
                reader.memos.write(state / "since", cutoff)
            reader.memos.write(state / "connected", "yes")
    elif op == "disconnect":
        (state / "connected").unlink(missing_ok=True)
    elif op == "inbox":
        subprocess.run(["/usr/bin/open", str(ROOT / "Inbox")], check=True)
    elif op == "skill":
        target = Path.home() / ".agents/skills/memos/SKILL.md"
        target.parent.mkdir(exist_ok=True, parents=True)
        contents = (CODE / "skill/SKILL.md").read_text()
        try:
            with target.open("x") as out:
                out.write(contents)
        except FileExistsError:
            if target.read_text() != contents:
                raise ValueError("A different Memos skill is already installed. It was preserved.")
        return {"message":"Memos skill installed. Open a new Codex chat and type memos."}
    elif op not in ("scan","status"):
        raise ValueError("Unknown setup action")
    if op in ("connect","disconnect","scan"):
        wake.set()
    status = reader.load(state / "status.json", {})
    try:
        models = list(installed_models())
    except (OSError, ValueError):
        models = []
    return dict(connected=(state / "connected").exists(), models=models, scan=status)


def scanner():
    while True:
        wake.clear()
        try:
            subprocess.run([sys.executable, str(CODE / "scripts/memos.py"), "scan"], check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"Scan failed; will retry: {exc}", file=sys.stderr, flush=True)
        wake.wait(300)


def main():
    os.umask(0o077)
    initialize()
    lock = (ROOT / ".memos/service.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    previous = reader.load(ROOT / ".memos/endpoint.json", {})
    try:
        server = ThreadingHTTPServer(("127.0.0.1",int(previous.get("port",0))), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1",0), Handler)
    with server:
        reader.memos.write(ROOT / ".memos/endpoint.json", {"port":server.server_port, "pid":os.getpid(), "build":(CODE / "BUILD").read_text().strip()})
        threading.Thread(target=scanner, daemon=True).start()
        research.start_worker()
        server.serve_forever()


if __name__ == "__main__":
    # Share the scan event with the HTTP handler's import.
    sys.modules["service"] = sys.modules[__name__]
    main()
