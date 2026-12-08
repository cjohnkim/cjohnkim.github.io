"""Build transcript-based listening sequences with a reversible source-time map."""
from array import array
import shutil
import wave
import json
import math
import os
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import reader
import research

FILLER = set("please show find hear listen listening snippet excerpt section clip moment talk talking tell give make create remix related relevant said where mention mentioned topic around some something across".split())


def select(prompt, entries, ids=None, limit=8):
    prompt = str(prompt).strip()[:1000]
    terms = research.terms(prompt) - FILLER
    if not terms and not ids:
        raise ValueError("Enter a topic or choose a group of recordings.")
    allowed = set(ids) if ids is not None else None
    candidates = []
    frequencies = Counter()
    for entry in entries:
        if allowed is not None and entry["id"] not in allowed:
            continue
        rows = reader.segments(entry)
        duration = entry["duration_seconds"]
        for i, row in enumerate(rows):
            text = row["text"].strip()
            hits = research.terms(text) & terms
            if not text or (terms and not hits):
                continue
            start, end = max(0, row["start"]), min(duration, row["end"])
            if end <= start:
                continue
            frequencies.update(hits)
            # Pad short Whisper units with adjoining whole transcript segments.
            for neighbor in rows[i+1:i+8]:
                if end-start >= 7 or neighbor["start"]-end > 1.5 or neighbor["end"]-start > 28:
                    break
                end = min(duration, max(end, neighbor["end"]))
                text += " " + neighbor["text"].strip()
            candidates.append((dict(memo=entry["id"], title=reader.memos.title(entry),
                                    start=start, end=end, duration=duration, text=text), hits))
    ranked = []
    for clip,hits in candidates:
        score = sum(1+math.log((len(candidates)+1)/(frequencies[t]+1)) for t in hits)
        if prompt and prompt.casefold() in clip["text"].casefold():
            score += 4
        ranked.append((score,clip))
    ranked.sort(key=lambda x:-x[0])
    chosen, counts = [], Counter()
    while ranked and len(chosen)<limit:
        best = max(range(len(ranked)),key=lambda i: (ranked[i][0]+1)/(1+counts[ranked[i][1]["memo"]]))
        _,clip = ranked.pop(best)
        if any(c["memo"]==clip["memo"] and c["start"]<clip["end"]+0.4 and clip["start"]<c["end"]+0.4 for c in chosen):
            continue
        chosen.append(clip)
        counts[clip["memo"]] += 1
    if not chosen:
        raise ValueError("No matching transcript passages. Try a word spoken in the recordings.")
    order = {e["id"]: e["recorded_at"] for e in entries}
    chosen.sort(key=lambda c:(order[c["memo"]],c["memo"],c["start"]))
    elapsed = 0
    for clip in chosen:
        clip["offset"] = elapsed
        elapsed += clip["end"]-clip["start"]
    data = dict(version=1, prompt=prompt, duration=elapsed, clips=chosen)
    key = research.save("remixes",data)
    return dict(data,key=key)


def render(key):
    mix = research.read("remixes",key)
    cache = reader.ROOT / ".memos/remix-audio"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (key+".wav")
    if target.is_file():
        return target
    installed = Path(__file__).resolve().parents[1] / "media"
    helper = installed if installed.is_file() else reader.ROOT / ".memos/bin/memo-media"
    ffmpeg = shutil.which("ffmpeg")
    rate = 24000
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        dest = Path(tmp)/"mix.wav"
        with wave.open(str(dest),"wb") as out:
            out.setparams((1,2,rate,0,"NONE",""))
            for clip in mix["clips"]:
                source = reader.dispatch({"action":"audio","id":clip["memo"]})
                seconds = clip["end"] - clip["start"]
                if ffmpeg:
                    args = [ffmpeg,"-nostdin","-v","error","-ss",str(clip["start"]),"-i",source,
                            "-t",str(seconds),"-map","0:a:0","-ac","1","-ar",str(rate),"-f","s16le","-"]
                else:
                    args = [helper,"pcm",source,str(clip["start"]),str(clip["end"])]
                result = subprocess.run(args,capture_output=True,timeout=120)
                if result.returncode or not result.stdout:
                    raise ValueError("Could not decode a clip in "+clip["title"])
                pcm = array("h")
                pcm.frombytes(result.stdout)
                frames = round((clip["offset"]+seconds)*rate)-round(clip["offset"]*rate)
                if len(pcm)+rate//4 < frames:
                    raise ValueError("Source ended early in "+clip["title"])
                del pcm[frames:]
                pcm.extend([0]*(frames-len(pcm)))
                fade = min(round(rate*0.012),len(pcm)//2)
                for i in range(fade):
                    pcm[i] = round(pcm[i]*i/fade)
                    pcm[-1-i] = round(pcm[-1-i]*i/fade)
                out.writeframes(pcm.tobytes())
        os.replace(dest,target)
    return target

# Only explicitly opened listening links enter this per-user playback cache.
LINKS = Path.home() / "Library/Application Support/Memos Listening"

def listen_link(key):
    mix = research.read("remixes", key)
    audio = render(key)
    LINKS.mkdir(mode=0o700,parents=True,exist_ok=True)
    dest = LINKS/(key+".wav")
    if not dest.exists():
        try:
            os.link(audio,dest)
        except FileExistsError:
            pass
        except OSError:
            with tempfile.TemporaryDirectory(dir=LINKS) as temp:
                staged = Path(temp)/"mix.wav"
                shutil.copyfile(audio,staged)
                os.replace(staged,dest)
    reader.memos.write(LINKS/(key+".json"),mix)
    endpoint = Path.home()/"Library/Application Support/Memos Beta/Library/.memos/endpoint.json"
    port = reader.load(endpoint,{"port":8766})["port"]
    return dict(url=f"http://127.0.0.1:{port}/listen/{key}",key=key)
