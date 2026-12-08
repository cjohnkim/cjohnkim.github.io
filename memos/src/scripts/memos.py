#!/usr/bin/env python3
"""Import Apple Voice Memos, browse recent reports, and file passages locally."""
import argparse
import fcntl
import hashlib
import json
import mmap
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from memo_report import AREAS, clock, summarize
import transcribe_local

from paths import CODE, ROOT, MEDIA, EXPORTER
LIBRARY = Path.home() / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"

MANIFEST = ROOT / "manifest.json"
INBOX = ROOT / "Inbox"
VIEWS = ROOT / "Library"
STATE = ROOT / ".memos"
TRANSCRIPTS = ROOT / "transcripts"
ARCHIVE_TAGS = {
    "Work": {"work", "product-management", "business-fundamentals", "product-idea", "work-leadership", "team-building", "competitive-strategy"},
    "Plays": {"playwriting", "theater-staging", "theater"},
    "Pieces": {"songwriting", "song-sketch", "freestyle-rap", "short-story", "short-film", "monologue"},
}


def read(p):
    return json.loads(p.read_text())


def write(path, value):
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)+"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() == text:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        out.write(text)
    os.replace(out.name, path)


def metadata(path):
    args = ["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags=creation_time,voice-memo-uuid,title",
            "-of", "json", str(path)]
    if shutil.which("ffprobe"):
        fmt = json.loads(subprocess.check_output(args, stderr=subprocess.DEVNULL))["format"]
    else:
        fmt = json.loads(subprocess.check_output([MEDIA, "metadata", path]))
    tags = fmt.get("tags", {})
    stamp = tags.get("creation_time")
    if stamp:
        dt = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
    else:
        parsed = transcribe_local.recorded_at(path.stem)
        dt = datetime.fromisoformat(parsed) if parsed else datetime.fromtimestamp(path.stat().st_mtime)
    return tags, dt, float(fmt["duration"])


def apple_segments(path):
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as media:
        pos = media.rfind(b'tsrp{')
        if pos < 4:
            return []
        size = int.from_bytes(media[pos-4:pos], "big")
        if not 8 < size <= len(media)-pos+4:
            return []
        try:
            data = json.loads(media[pos+4:pos-4+size])["attributedString"]
            runs = data["runs"]
            segments = []
            for text, idx in zip(runs[::2], runs[1::2]):
                start, end = data["attributeTable"][idx]["timeRange"]
                if not segments or start-segments[-1]["end"] >= 3 or start-segments[-1]["start"] >= 20:
                    segments.append({"start":start, "end":end, "text":text})
                else:
                    segments[-1]["end"] = end
                    segments[-1]["text"] += text
            return segments
        except (KeyError, ValueError, TypeError, IndexError):
            return []


def title(entry):
    if entry.get("synthesized_title") or entry.get("title"):
        return entry.get("synthesized_title") or entry["title"]
    return " · ".join(entry.get("topics", [])[:2]).replace("-", " ") or entry["id"]


def link(label, path, fragment=""):
    label = " ".join(label.split()).replace("[","\\[").replace("]","\\]")
    return f"[{label}]({quote(str(path))}{fragment})"


def audio_digest(path):
    # Apple's Share export can wrap the same audio in a different container.
    if not shutil.which("ffmpeg"):
        return None
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
         "-c:a", "pcm_s16le", "-f", "hash", "-hash", "sha256", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    if result.returncode == 0 and result.stdout.startswith("SHA256="):
        return result.stdout.strip()
    return None


def ingest(path, manifest, cutoff=None):
    tags, dt, duration = metadata(path)
    if cutoff and dt < cutoff:
        return False
    uuid = tags.get("voice-memo-uuid", "").lower()
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    for e in manifest["files"]:
        if (uuid and uuid == e.get("apple_uuid")) or digest == e.get("sha256"):
            return False
        if not e.get("sha256") and e["size_bytes"] == path.stat().st_size:
            original = ROOT/"raw"/e["source_filename"]
            if original.is_file():
                with original.open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() == digest:
                        return False
    # Compare decoded audio only when the recording time and length already match.
    same_time = [e for e in manifest["files"]
                 if e.get("recorded_at") == dt.isoformat()
                 and abs(e.get("duration_seconds", 0) - duration) < 0.1]
    if same_time:
        incoming = audio_digest(path)
        for e in same_time:
            prior = ROOT / "raw" / e["source_filename"]
            if incoming and prior.is_file() and audio_digest(prior) == incoming:
                return False
    fid = dt.strftime("%Y%m%d %H%M%S-") + (re.sub(r"[^a-zA-Z0-9-]","",uuid) or digest)[:12]
    dest = ROOT/"raw"/(fid + path.suffix.lower())
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as out, path.open("rb") as src:
            shutil.copyfileobj(src,out)
        with open(out.name,"rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:
                Path(out.name).unlink()
                raise ValueError("Recording changed during export")
        os.replace(out.name,dest)
    else:
        with dest.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:
                raise ValueError("Existing audio differs from incoming recording")
    e = dict(id=fid, source_path=str(dest), source_filename=dest.name, title=tags.get("title") or path.stem,
             recorded_at=dt.isoformat(),duration_seconds=duration,size_bytes=dest.stat().st_size,
             apple_uuid=uuid,sha256=digest,needs_chunking=dest.stat().st_size>25*1024*1024)
    raw = TRANSCRIPTS/(fid+".raw.json")
    raw_md = TRANSCRIPTS/(fid+".raw.md")
    segments = apple_segments(dest)
    if segments:
        write(raw,dict(id=fid,source_filename=dest.name,recorded_at=e["recorded_at"],duration_seconds=duration,
                       transcript_source="Apple Voice Memos",segments=segments,text="".join(s["text"] for s in segments)))
    elif shutil.which("ffmpeg") and shutil.which("whisper-cli") and transcribe_local.MODELS["small.en"].is_file():
        transcribe_local.transcribe(e,transcribe_local.MODELS["small.en"], transcripts=TRANSCRIPTS, work=ROOT/"chunks")
        segments=read(raw)["segments"]
    write(raw_md,"# "+e["title"]+"\n\n"+"\n\n".join(
        f'<a id="t-{int(s["start"])}"></a>**[{clock(s["start"])}]** {s["text"].strip()}' for s in segments)+"\n")
    r=summarize(segments,e["title"])
    if not segments and not raw.exists():
        r.update(summary="This recording is ready to play. No embedded transcript was available.", mode="Audio only")
    e.update(synthesized_title=r["title"],summary=r["summary"],topics=r["topics"],passages=r["passages"],report_mode=r["mode"])
    report=TRANSCRIPTS/(fid+".md")
    if not report.exists():
        lines=["# "+title(e),"",f'{dt:%Y-%m-%d %H:%M} · {clock(duration)} · {r["mode"]}',"",r["summary"]]
        for p in r["passages"]:
            location=int(p["start"])
            lines += ["",f'{link(clock(location), raw_md.name, f"#t-{location}")} · {p["text"]}']
        lines += ["",link("Transcript",raw_md.name)+" · "+link("Audio",Path("../raw")/dest.name)]
        write(report,"\n".join(lines).strip()+"\n")
    manifest["files"].append(e)
    manifest.update(count=len(manifest["files"]),total_duration_seconds=round(sum(x["duration_seconds"] for x in manifest["files"]),2),
                    generated_at=datetime.now().isoformat())
    write(MANIFEST,manifest)
    return True


def recent(m):
    return sorted(m["files"],key=lambda e:e.get("recorded_at",""),reverse=True)


def views(m):
    filings=read(STATE/"filings.json") if (STATE/"filings.json").exists() else {}
    pages={a:[] for a in AREAS}
    related = {area: [] for area in AREAS}
    catalog=[]
    tag_index={}
    for e in recent(m):
        fid=e["id"]
        path=Path("../transcripts")/(fid+".md")
        if not (TRANSCRIPTS/path.name).is_file():
            path=Path("../transcripts")/(fid+".raw.md")
        row=f'- {e.get("recorded_at","")[:16].replace("T"," ")} · {link(title(e),path)}'
        tags=e.get("topics",[])
        catalog.append(row+(" · "+", ".join(tags) if tags else ""))
        for tag in tags:
            tag_index.setdefault(tag,[]).append(row)
        if "passages" not in e:
            for area, vocabulary in ARCHIVE_TAGS.items():
                matches = sorted(set(tags) & vocabulary)
                if matches:
                    related[area].append(f'- {link(title(e),Path("..")/path)} · {", ".join(matches)}')
        passages=e.get("passages",[])
        for p in passages + filings.get(fid,[]):
            for a in p["areas"]:
                ref=link(title(e),Path("..")/path)
                time=clock(p["start"])
                source=f'[{time}]({quote("../../raw/"+e["source_filename"])}#t={int(p["start"])})'
                pages[a].append(f'- {ref} · {source} · {p["text"]}')
    # Keep the original chronological catalog up to date as new recordings arrive.
    index = ROOT/"index.md"
    expected = f'- {m["count"]} recordings,'
    if not index.exists() or expected not in index.read_text():
        subprocess.run([sys.executable,str(CODE/"scripts/build_index.py")],check=True)
    write(VIEWS/"Recent.md","# Recent voice memos\n\n"+"\n".join(catalog)+"\n")
    write(VIEWS/"Tags.md","# Topics\n\n"+"\n\n".join("## "+tag+"\n\n"+"\n".join(rows) for tag,rows in sorted(tag_index.items()))+"\n")
    for a,rows in pages.items():
        sections = ["# " + a]
        if rows:
            sections.extend(["## Filed passages", "\n".join(rows)])
        if related[a]:
            sections.extend(["## Recordings with matching tags", "\n".join(related[a])])
        write(VIEWS/a/"Index.md", "\n\n".join(sections) + "\n")


def export_synced_recordings(manifest, cutoff, cached, status):
    """Read through the folder grant owned by Memo Exporter.app."""
    def run(*args, stdout):
        result = subprocess.run([str(EXPORTER), *args], stdout=stdout, stderr=subprocess.PIPE)
        if result.returncode:
            reason = result.stderr.decode(errors="replace").strip()
            raise RuntimeError(reason or f"Memo Exporter exited with status {result.returncode}")
        return result

    listing = run("list", str(cutoff.timestamp()), stdout=subprocess.PIPE)
    recordings = json.loads(listing.stdout)
    status["library_source"] = "Memo Exporter"
    status["exported"] = 0
    for recording in sorted(recordings, key=lambda row: row["name"]):
        name = recording["name"]
        if name != Path(name).name or Path(name).suffix.lower() not in {".m4a", ".qta"}:
            raise ValueError("Unexpected recording filename")
        signature = [recording["size"], recording["modified"]]
        key = "export/" + name
        if cached.get(key) == signature:
            continue
        try:
            # Familiar timestamped filenames can skip metadata-only changes to older memos.
            recorded = transcribe_local.recorded_at(Path(name).stem)
            # Library names may be in UTC. Use a day of slack; the media timestamp is authoritative.
            if recorded and datetime.fromisoformat(recorded).date().toordinal() < cutoff.date().toordinal()-1:
                cached[key] = signature
                continue
            with tempfile.TemporaryDirectory(dir=STATE) as stage:
                audio = Path(stage) / name
                with audio.open("xb") as out:
                    run("export", name, stdout=out)
                if audio.stat().st_size != recording["size"]:
                    raise ValueError("Source changed during export; will retry")
                os.utime(audio, (recording["modified"], recording["modified"]))
                status["imported"] += int(ingest(audio, manifest, cutoff))
                status["exported"] += 1
            cached[key] = signature
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            status["errors"].append(f"{name}: {error}")


def scan(m):
    marker=STATE/"since"
    if not marker.exists():
        write(marker,datetime.now().isoformat())
    cutoff=datetime.fromisoformat(marker.read_text())
    cached=read(STATE/"seen.json") if (STATE/"seen.json").exists() else {}
    status={"checked_at":datetime.now().astimezone().isoformat(),"imported":0,"errors":[]}
    if (STATE / "connected").exists():
        try:
            export_synced_recordings(m, cutoff, cached, status)
        except (OSError, RuntimeError, ValueError) as error:
            status["errors"].append(f"Recordings: {error}")
    for src in [INBOX]:
        paths = sorted(p for p in src.iterdir() if p.suffix.lower() in {".m4a", ".qta"})
        for p in paths:
            try:
                # Apple names library files by recording time; skip history on first install.
                if src==LIBRARY and re.match(r"^\d{8}",p.name) and p.name[:8]<cutoff.strftime("%Y%m%d"):
                    continue
                st=p.stat()
                key=str(p)
                signature=[st.st_size,st.st_mtime_ns]
                if cached.get(key)==signature:
                    continue
                status["imported"]+=int(ingest(p,m,cutoff if src==LIBRARY else None))
                cached[key]=signature
            except Exception as exc:
                status["errors"].append(f"{p.name}: {exc}")
    write(STATE/"seen.json",cached)
    views(m)
    write(STATE/"status.json",status)
    print(json.dumps(status,ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmds=parser.add_subparsers(dest="action",required=True)
    for action in ("scan","status","views"):
        cmds.add_parser(action)
    ls = cmds.add_parser("list")
    ls.add_argument("--limit", type=int, default=5)
    imp = cmds.add_parser("import")
    imp.add_argument("audio", type=Path)
    put = cmds.add_parser("file")
    put.add_argument("id")
    put.add_argument("area", choices=AREAS)
    put.add_argument("seconds", type=float)
    put.add_argument("description")
    args=parser.parse_args()
    if args.action=="status":
        status=STATE/"status.json"
        service = f"gui/{os.getuid()}/local.voice-memos.processor"
        loaded = subprocess.run(["launchctl", "print", service], capture_output=True)
        print("Five-minute job:", "loaded" if loaded.returncode == 0 else "not loaded")
        print(status.read_text() if status.exists() else "No completed scan yet.")
        return
    STATE.mkdir(exist_ok=True)
    INBOX.mkdir(exist_ok=True)
    with (STATE/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        m=read(MANIFEST)
        if args.action=="list":
            for e in recent(m)[:max(0,args.limit)]:
                print(f'{e["recorded_at"]} | {title(e)} | {", ".join(e.get("topics",[])[:4])} | {e["id"]}')
        elif args.action=="scan":
            scan(m)
        elif args.action=="file":
            e=next((e for e in m["files"] if e["id"]==args.id),None)
            if not e or not 0<=args.seconds<=e["duration_seconds"]:
                parser.error("Unknown recording or timestamp outside its duration")
            p=STATE/"filings.json"
            filings=read(p) if p.exists() else {}
            row=dict(start=args.seconds,text=args.description,areas=[args.area])
            rows=filings.setdefault(args.id,[])
            if row not in rows:
                rows.append(row)
            write(p, filings)
            views(m)
        else:
            if args.action=="import":
                print("Imported" if ingest(args.audio,m) else "Already in archive")
            views(m)


if __name__=="__main__":
    main()
