#!/usr/bin/env python3
"""Transcribe voice memos locally with whisper.cpp (whisper-cli). No API spend.

Usage: python3 transcribe_local.py <dir-with-m4a> [--model small.en]

- Builds/extends manifest entries for the given files (same schema as build_manifest.py).
- Converts each .m4a to 16kHz mono wav with ffmpeg, runs whisper-cli with JSON output.
- Writes transcripts/<id>.raw.json and transcripts/<id>.raw.md in the same shape
  transcribe.py produced, so clean/topics/index steps are unchanged.
- Idempotent: skips ids that already have .raw.json.
"""
from __future__ import annotations
import json, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path

from paths import ROOT
MANIFEST = ROOT / "manifest.json"
TRANSCRIPTS = ROOT / "transcripts"
WORK = ROOT / "chunks"
MODELS = {
    "small.en": ROOT / "Models/ggml-small.en.bin",
    "base.en": ROOT / "Models/ggml-base.en.bin",
}
FFPROBE = "ffprobe"

def duration(p: Path) -> float:
    return float(subprocess.check_output([FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(p)], text=True).strip())

def recorded_at(name: str) -> str:
    m = re.match(r"(\d{8})\s+(\d{6})", name)
    return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").isoformat() if m else ""

def hms(s: float) -> str:
    h, m, sec = int(s // 3600), int((s % 3600) // 60), int(s % 60)
    return f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

def transcribe(entry: dict, model: Path, *, transcripts: Path = TRANSCRIPTS, work: Path = WORK) -> None:
    fid = entry["id"]
    raw_json, raw_md = transcripts / f"{fid}.raw.json", transcripts / f"{fid}.raw.md"
    if raw_json.exists() and raw_md.exists():
        print(f"  [skip] {fid}"); return
    work.mkdir(exist_ok=True); transcripts.mkdir(exist_ok=True)
    wav = work / f"{fid}.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", entry["source_path"],
                    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)], check=True)
    out_base = work / fid
    t0 = time.time()
    args = ["whisper-cli", "-m", str(model), "-f", str(wav), "-oj", "-of", str(out_base), "-np", "-mc", "0"]
    first = subprocess.run(args, capture_output=True, text=True)
    if first.returncode or not out_base.with_suffix(".json").is_file():
        subprocess.run([*args, "-ng"], check=True, capture_output=True, text=True)
    data = json.loads((out_base.with_suffix(".json")).read_text())
    segs = [{"start": s["offsets"]["from"] / 1000, "end": s["offsets"]["to"] / 1000, "text": s["text"]}
            for s in data.get("transcription", [])]
    payload = {"id": fid, "source_filename": entry["source_filename"], "recorded_at": entry["recorded_at"],
               "duration_seconds": entry["duration_seconds"], "segments": segs,
               "text": " ".join(s["text"].strip() for s in segs).strip()}
    raw_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    lines = [f"# {fid}", "", f"- Recorded: {entry['recorded_at']}", f"- Duration: {entry['duration_seconds']/60:.1f} min",
             f"- Source: `{entry['source_filename']}`", "", "---", ""]
    for s in segs:
        lines += [f"**[{hms(s['start'])}]** {s['text'].strip()}", ""]
    raw_md.write_text("\n".join(lines))
    wav.unlink(missing_ok=True); out_base.with_suffix(".json").unlink(missing_ok=True)
    print(f"  [done] {fid} in {time.time()-t0:.0f}s ({len(segs)} segments)")

def main() -> None:
    src = Path(sys.argv[1]).expanduser()
    model = MODELS[sys.argv[sys.argv.index("--model") + 1]] if "--model" in sys.argv else MODELS["small.en"]
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"files": []}
    known = {e["id"] for e in manifest["files"]}
    files = sorted(p for p in src.iterdir() if p.suffix == ".m4a")
    for p in files:
        fid = p.stem
        if fid in known: continue
        manifest["files"].append({"id": fid, "source_filename": p.name, "source_path": str(p.resolve()),
            "recorded_at": recorded_at(p.name), "duration_seconds": round(duration(p), 2),
            "size_bytes": p.stat().st_size, "needs_chunking": False})
    manifest["files"].sort(key=lambda e: e["id"])
    manifest["count"] = len(manifest["files"])
    manifest["total_duration_seconds"] = round(sum(e["duration_seconds"] for e in manifest["files"]), 2)
    manifest["generated_at"] = datetime.now().isoformat()
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    todo = [e for e in manifest["files"] if Path(e["source_path"]).parent == src.resolve()]
    print(f"{len(todo)} files from {src} ({sum(e['duration_seconds'] for e in todo)/60:.1f} min), model {model.name}")
    for i, e in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {e['id']}")
        try: transcribe(e, model)
        except Exception as ex: print(f"  [ERROR] {ex}", file=sys.stderr)

if __name__ == "__main__":
    main()
