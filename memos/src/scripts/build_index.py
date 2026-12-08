#!/usr/bin/env python3
"""Build index.md — top-level map of the voice-memos-project.

Reads manifest.json + topics/_clusters.json and writes ROOT/index.md with:
- Topic threads (each synthesis doc linked, with member files)
- Chronological catalog of every recording with date, duration, tags, summary, transcript link
"""
from __future__ import annotations
import json
from pathlib import Path
from urllib.parse import quote
from tempfile import NamedTemporaryFile
from os import replace

from paths import ROOT
MANIFEST = ROOT / "manifest.json"
TOPICS = ROOT / "topics"
CLUSTERS_JSON = TOPICS / "_clusters.json"


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    files = manifest["files"]

    # Sort chronologically
    files_sorted = sorted(files, key=lambda e: e.get("recorded_at", ""))

    lines: list[str] = []
    lines.append("# Voice memos")
    lines.append("")
    lines.append("[Recent memos](Library/Recent.md) · [Tags](Library/Tags.md) · [Work](Library/Work/Index.md) · [Plays](Library/Plays/Index.md) · [Pieces](Library/Pieces/Index.md)")
    lines.append("")
    lines.append(f"- {len(files)} recordings, {manifest['total_duration_seconds']/3600:.2f} hours total")
    if files_sorted:
        date_range = f"{files_sorted[0].get('recorded_at','')[:10]} → {files_sorted[-1].get('recorded_at','')[:10]}"
        lines.append(f"- Date range: {date_range}")
    lines.append("")

    # Topic threads
    if CLUSTERS_JSON.exists():
        clusters = json.loads(CLUSTERS_JSON.read_text())
        lines.append("## Topic threads")
        lines.append("")
        for c in clusters["clusters"]:
            n = len(c["file_ids"])
            synth = TOPICS / f"{c['slug']}.md"
            if synth.exists():
                lines.append(f"### [{c['title']}](topics/{c['slug']}.md) — {n} recordings")
            else:
                lines.append(f"### {c['title']} — {n} recording{'s' if n != 1 else ''}")
            lines.append(f"*{c['rationale']}*")
            lines.append("")
            for fid in c["file_ids"]:
                entry = next((e for e in files if e["id"] == fid), None)
                if entry:
                    lines.append(f"- [{fid}](transcripts/{quote(fid)}.md) — {entry.get('summary','')}")
            lines.append("")

    # Chronological catalog
    lines.append("## All recordings (chronological)")
    lines.append("")
    for e in files_sorted:
        date = e.get("recorded_at", "")[:10]
        dur = f"{e['duration_seconds']/60:.1f} min"
        topics = ", ".join(e.get("topics", [])) or "—"
        summary = e.get("summary", "")
        transcript_link = f"[transcript](transcripts/{quote(e['id'])}.md)"
        lines.append(f"### {date} — {e.get('synthesized_title') or e['id']}")
        lines.append(f"- Duration: {dur} · Topics: {topics}")
        lines.append(f"- {summary}")
        lines.append(f"- {transcript_link} · [raw](transcripts/{quote(e['id'])}.raw.md) · [source](raw/{quote(e['source_filename'])})")
        lines.append("")

    with NamedTemporaryFile(mode="w", dir=ROOT, delete=False) as output:
        output.write("\n".join(lines))
    replace(output.name, ROOT / "index.md")
    print(f"Wrote index.md ({len(files)} recordings)")


if __name__ == "__main__":
    main()
