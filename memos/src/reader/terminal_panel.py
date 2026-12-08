#!/usr/bin/env python3
"""Mouse-driven memo reader for an iTerm split beside Codex."""
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
import curses
import os
import re
import shutil
import signal
import subprocess
import textwrap
import time
from datetime import datetime

import reader
import research
import remix
import stories
import sys


def clock(seconds):
    m, s = divmod(max(0, int(seconds)), 60)
    return f"{m}:{s:02d}"


class Panel:
    def __init__(self, screen):
        self.screen = screen
        self.entries = {}
        self.groups = {}
        self.group = None
        self.memo = None
        self.view = "Topics"
        self.layer = "Thread"
        self.offset = self.cursor = 0
        self.menu_index = None
        self.targets = {}
        self.rows = []
        self.player = None
        self.timeline = []
        self.starts = []
        self.follow_playhead = True
        self.pending_time = None
        self.position = 0
        self.started = None
        self.message = ""
        self.link_style = curses.A_UNDERLINE
        self.story_future = None
        self.story_list = []
        self.mix = None
        self.mix_path = None
        self.render_future = None
        self.mix_seek = None
        self.renderer = ThreadPoolExecutor(max_workers=1)
        self.restore_focus = True
        self.last_chat_focus = None
        self.refresh()

    def refresh(self):
        entries = reader.catalog()
        self.entries = {e["id"]: e for e in entries}
        self.groups = research.groups(entries)

    def focus(self):
        record = dict(groups=[self.group] if self.group else [], view=self.view,
                      surface="terminal", selected_at=datetime.now().astimezone().isoformat())
        if self.mix and self.view == "Remix":
            clip = self.mix["clips"][self.mix_index()]
            record.update(key=self.mix["key"], id=clip["memo"], title=clip["title"],
                          position=round(self.source_time(),2))
        if self.memo:
            record.update(id=self.memo["id"], title=self.memo["title"])
            if self.view == "Recording":
                record["position"] = int(self.elapsed())
        reader.memos.write(reader.ROOT / ".memos/reader-focus.json", record)

    def follow_chat(self):
        focus = reader.dispatch({"action":"focus"}) or {}
        first = self.restore_focus
        self.restore_focus = False
        if not isinstance(focus,dict) or focus == self.last_chat_focus:
            return
        if focus.get("surface") != "chat" and not (first and focus.get("surface") == "terminal"):
            return
        self.last_chat_focus = focus
        self.refresh()
        view = focus.get("view", "Memos")
        key = focus.get("remix_key") or (focus.get("key") if view == "Remix" else None)
        if key:
            try:
                self.open_mix(reader.dispatch(dict(action="remix",key=key)))
                return
            except (OSError, ValueError, KeyError):
                self.message = "The saved remix is unavailable."
        memo_id = focus.get("id")
        if view not in ("Report","Transcript","Recording","Notes","Topics","Memos"):
            view = "Memos"
        if view in ("Topics","Memos") or memo_id not in self.entries:
            memo_id = None
            if view != "Topics":
                view = "Memos"
        if self.mix or not self.memo or self.memo["id"] != memo_id:
            self.stop()
        self.mix = self.mix_seek = self.render_future = None
        self.memo = reader.document(self.entries[memo_id]) if memo_id else None
        self.group = next((g for g in focus.get("groups", []) if g in self.groups), None)
        self.load_moments()
        self.view = view
        self.reset_selection()
        self.message = ""

    def elapsed(self):
        return self.position + (time.monotonic() - self.started if self.started is not None else 0)

    def load_moments(self):
        self.timeline = []
        if self.memo:
            for seg in self.memo["segments"]:
                text = " ".join(seg["text"].split())
                if text:
                    self.timeline.append((seg["start"], False, text))
            for item in reader.flags(self.memo["id"]):
                self.timeline.append((item["start"], True, item["label"]))
        self.timeline.sort(key=lambda item: (item[0], item[1]))
        self.starts = [item[0] for item in self.timeline]
        self.follow_playhead = True
        self.pending_time = None

    def jump(self, step):
        if not self.starts:
            self.message = "No marked moments yet. Press f while listening."
            return
        current = max(0, bisect_right(self.starts, self.elapsed() + 0.01) - 1)
        target = max(0, min(len(self.starts)-1, current+step))
        self.play(self.starts[target])

    def flag(self):
        position = min(self.elapsed(), self.memo["duration"])
        item = reader.flag_moment(self.entries[self.memo["id"]], position)
        self.load_moments()
        self.pending_time = item["start"]
        self.message = "Flagged " + clock(item["start"]) + " · " + item["label"]

    def stop(self):
        if self.player and self.player.poll() is None:
            os.kill(self.player.pid, signal.SIGCONT)
            self.player.terminate()
            try:
                self.player.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.player.kill()
                self.player.wait()
        self.player = self.started = None
        self.position = 0

    def start_audio(self, audio, duration, start=None):
        if self.player and self.player.poll() is None and start is None:
            if self.started is None:
                os.kill(self.player.pid, signal.SIGCONT)
                self.started = time.monotonic()
            else:
                self.position = self.elapsed()
                os.kill(self.player.pid, signal.SIGSTOP)
                self.started = None
        else:
            self.stop()
            from paths import MEDIA
            self.position = max(0, min(start or 0, max(0,duration-0.05)))
            self.player = subprocess.Popen([MEDIA, "play", audio, str(self.position)], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.started = time.monotonic()

    def play(self, start=None):
        audio = reader.dispatch(dict(action="audio", id=self.memo["id"]))
        self.start_audio(audio, self.memo["duration"], start)
        if self.view != "Recording":
            self.view = "Recording"
            self.reset_selection()
        if start is not None or self.cursor < 0:
            self.follow_playhead = True
            self.pending_time = self.position
        self.focus()

    def open_stories(self):
        self.stop()
        self.memo = self.mix = self.render_future = None
        self.story_list = stories.shelf()
        self.view = "Stories"
        self.reset_selection()
        self.focus()

    def discover_story(self, prompt):
        self.open_stories()
        if not self.story_future:
            ids = self.groups[self.group] if self.group else self.entries
            entries = [self.entries[mid] for mid in ids]
            self.story_future = self.renderer.submit(stories.discover, prompt, entries)
        self.message = "Reading scenes across recordings…"

    def open_mix(self, mix):
        self.stop()
        self.memo = None
        self.mix, self.view = mix, "Remix"
        self.mix_path = self.mix_seek = None
        self.render_future = None
        self.reset_selection()
        self.follow_playhead = True
        self.focus()

    def prompt_mix(self):
        h,w = self.screen.getmaxyx()
        label = "> "
        chars = []
        self.screen.timeout(-1)
        curses.curs_set(1)
        try:
            if h >= 2:
                self.screen.move(h-2,0)
                self.screen.clrtoeol()
                self.screen.addnstr(h-2,0,"What would you like to hear?  Enter to create · Esc to cancel",w-1)
            while True:
                self.screen.move(h-1,0)
                self.screen.clrtoeol()
                visible = max(1,w-len(label)-2)
                self.screen.addnstr(h-1,0,label+"".join(chars[-visible:]),w-1)
                self.screen.refresh()
                key = self.screen.get_wch()
                if key in ("\n","\r",curses.KEY_ENTER):
                    break
                if key == "\x1b":
                    return
                if key in ("\x7f","\b",curses.KEY_BACKSPACE):
                    if chars: chars.pop()
                elif isinstance(key,str) and key.isprintable() and len(chars)<1000:
                    chars.append(key)
        finally:
            curses.curs_set(0)
            self.screen.timeout(350)
        prompt = "".join(chars).strip()
        if not prompt:
            return
        if re.search(r"\bstor(?:y|ies)\b",prompt,re.I):
            self.discover_story(prompt)
            return
        self.open_mix(remix.select(prompt, self.entries.values(),
                                   self.groups.get(self.group) if self.group else None))

    def mix_index(self):
        return max(0,bisect_right([c["offset"] for c in self.mix["clips"]],self.elapsed()+0.001)-1)

    def source_time(self):
        clip = self.mix["clips"][self.mix_index()]
        return min(clip["end"],clip["start"]+max(0,self.elapsed()-clip["offset"]))

    def play_mix(self, index=None):
        start = self.mix["clips"][index]["offset"] if index is not None else None
        if self.mix_path:
            self.start_audio(self.mix_path,self.mix["duration"],start)
            self.follow_playhead = True
            self.focus()
            return
        self.mix_seek = start or 0
        if self.render_future is None:
            self.render_future = self.renderer.submit(remix.render,self.mix["key"])
        self.message = "Assembling continuous audio…"

    def poll_mix(self):
        if self.story_future and self.story_future.done():
            future,self.story_future = self.story_future,None
            try:
                story = future.result()
                if self.view == "Stories":
                    self.message = ""
                    self.open_mix(story)
            except (ValueError,OSError) as exc:
                self.message = str(exc)
        if self.view != "Remix" or not self.render_future or not self.render_future.done():
            return
        future,self.render_future = self.render_future,None
        try:
            self.mix_path = str(future.result())
            self.start_audio(self.mix_path,self.mix["duration"],self.mix_seek)
            self.message = ""
            self.follow_playhead = True
            self.focus()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self.message = str(exc)

    def navigate(self, action):
        kind, value = action
        self.message = ""
        if kind == "stories":
            self.open_stories()
            return
        if kind == "story":
            self.open_mix(reader.dispatch(dict(action="remix",key=value)))
            self.play_mix(0)
            return
        if kind == "discover":
            self.discover_story("Find a good story across these recordings")
            return
        if kind == "newmix":
            self.prompt_mix()
            return
        if kind == "mixclip":
            self.play_mix(value)
            return
        if kind == "mixsource":
            clip = self.mix["clips"][self.mix_index()]
            pos = self.source_time()
            self.navigate(("memo",clip["memo"]))
            self.play(pos)
            return
        if kind == "flag":
            if self.view == "Remix":
                clip = self.mix["clips"][self.mix_index()]
                item = reader.flag_moment(self.entries[clip["memo"]],self.source_time())
                self.message = "Flagged "+clock(item["start"])+" in "+clip["title"]
            else:
                self.flag()
            return
        if kind == "jump":
            if self.view == "Remix":
                self.play_mix(max(0,min(len(self.mix["clips"])-1,self.mix_index()+value)))
            else:
                self.jump(value)
            return
        if kind == "moment":
            self.play(self.timeline[value][0])
            return
        if kind == "play":
            self.play(value)
            return
        if kind == "seek":
            self.play(self.elapsed() + value)
            return
        if kind == "layer":
            self.layer = value
            kind, value = "view", "Topics"
        if kind == "group":
            self.stop()
            self.group, self.memo, self.view = value, None, "Memos"
        elif kind == "memo":
            doc = reader.dispatch(dict(action="open", id=value))
            self.stop()
            self.memo, self.view = doc, "Report"
            self.load_moments()
        elif kind == "view":
            self.view = value
            if value in ("Topics", "Memos"):
                self.stop()
                self.memo = None
                if value == "Topics":
                    self.group = None
                    self.refresh()
        if self.view != "Remix":
            self.mix = self.mix_seek = None
            self.render_future = None
        self.reset_selection()
        self.focus()

    def back(self):
        if self.memo:
            self.navigate(("view", "Memos"))
        elif self.view in ("Remix","Stories"):
            self.navigate(("view","Memos"))
        elif self.view == "Memos":
            self.navigate(("view", "Topics"))

    def build(self, width):
        self.rows = []
        def add(text, action=None, style=0, link_prefix=None):
            lines = textwrap.wrap(str(text), max(4, width-2), replace_whitespace=False) or [""]
            for index, line in enumerate(lines):
                link_length = len(line) if link_prefix is None else (len(link_prefix) if index == 0 else 0)
                self.rows.append((line, action, style, link_length if action else 0))
        if self.view == "Stories":
            for item in self.story_list:
                add(item["title"]+"  ·  "+clock(item["duration"]),("story",item["key"]),curses.A_BOLD)
            add("Find another story across recordings",("discover",None))
        elif self.view == "Topics":
            add(f"All recordings  ({len(self.entries)})", ("group", None), curses.A_BOLD)
            for name, ids in self.groups.items():
                if name.startswith(self.layer + "/"):
                    add(f"{name.split('/',1)[1]}  ({len(ids)})", ("group", name), curses.A_BOLD)
        elif self.view == "Memos":
            ids = set(self.groups[self.group]) if self.group else self.entries.keys()
            for key, entry in self.entries.items():
                if key in ids:
                    add(reader.memos.title(entry), ("memo", key), curses.A_BOLD)
                    add(entry["recorded_at"][:10] + "  ·  " + clock(entry["duration_seconds"]), ("memo", key), link_prefix="")
        elif self.view == "Remix":
            active = self.mix_index()
            for i,clip in enumerate(self.mix["clips"]):
                label = ("▶ " if i==active else "")+clock(clip["offset"])+"  "+clip["title"]
                add(label,("mixclip",i),curses.A_BOLD)
                add(clock(clip["start"])+"–"+clock(clip["end"])+"  "+textwrap.shorten(clip["text"],max(30,width*2),placeholder="…"),("mixclip",i),link_prefix="")
        elif self.view == "Report":
            for line in self.memo["report"].splitlines():
                if line.startswith("# ") or ("../raw/" in line and ".raw.md" in line):
                    continue
                text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
                stamp = re.match(r"^\[(\d+:\d\d)\]\([^)]*#t-(\d+)\)", line)
                if stamp:
                    add(text, ("play", int(stamp[2])), link_prefix=stamp[1])
                else:
                    add(text.strip("*").lstrip("> "))
        elif self.view == "Notes":
            notes = reader.memo_notes(self.memo["id"])
            for note in reversed(notes):
                stamp = datetime.fromisoformat(note["created"])
                add(stamp.strftime("%b %d, %Y · %H:%M"), style=curses.A_BOLD)
                for turn in note["turns"]:
                    add(turn["speaker"], style=curses.A_BOLD)
                    for line in turn["text"].splitlines():
                        add(line)
                    add("")
            if not notes:
                add('Say “note” in the chat to save our discussion here.')
        elif self.view == "Transcript":
            for seg in self.memo["segments"]:
                stamp = clock(seg["start"])
                add(stamp + "  " + seg["text"].strip(), ("play", seg["start"]), link_prefix=stamp)
            if not self.rows:
                add("No transcript available.")
        else:
            active = bisect_right(self.starts, self.elapsed()+0.01)-1
            for i,(stamp,flag,label) in enumerate(self.timeline):
                prefix = ("▶ " if i == active else "") + ("⚑ " if flag else "") + clock(stamp)
                excerpt = textwrap.shorten(label, width=max(32, width*2-14), placeholder="…")
                add(prefix + "  " + excerpt, ("moment", i),
                    curses.A_BOLD if i == active or flag else 0, link_prefix=prefix)
            if not self.timeline:
                add("Press f at any point to mark your first moment.")

    def reset_selection(self):
        self.offset = 0
        self.cursor = -1 if self.memo else 0
        self.menu_index = None

    def menu(self):
        if self.view == "Stories":
            return [("‹ Memos",("view","Memos")),("New story",("discover",None)),("Make a remix",("newmix",None))]
        if self.view == "Remix":
            return [("‹ Memos",("view","Memos")),("Ⅱ Pause" if self.started is not None else "▶ Play remix",("mixclip",None)),
                    ("Source",("mixsource",None)),("Make a remix",("newmix",None))]
        if self.memo:
            tabs = [("‹ Memos",("view","Memos"))]+[(v,("view",v)) for v in ("Report","Transcript","Recording","Notes")]
            if self.view != "Recording":
                tabs.append(("Ⅱ Pause" if self.started is not None else "▶ Play", ("play", None)))
        elif self.view == "Memos":
            tabs = [("‹ Topics",("view","Topics"))]
        else:
            tabs = [(label,("layer",layer)) for label,layer in (("Threads","Thread"),("Tags","Tag"),("Collections","Collection"))]
        if self.view == "Recording" and self.memo:
            tabs.append(("Ⅱ Pause" if self.started is not None else "▶ Play", ("play", None)))
        return tabs + [("Make a remix",("newmix",None)),("Stories",("stories",None))]

    def current_tab(self, tabs):
        return next((i for i, (_, action) in enumerate(tabs)
                     if action[1] in (self.view, self.layer)), 0)

    def move_menu(self, step):
        tabs = self.menu()
        index = self.current_tab(tabs) if self.menu_index is None else self.menu_index
        self.menu_index = (index + step) % len(tabs)

    def move_item(self, step):
        self.follow_playhead = False
        if self.menu_index is not None:
            if step < 0:
                return
            kind, value = self.menu()[self.menu_index][1]
            if ((kind == "layer" and value != self.layer) or
                    (kind == "view" and self.memo and value not in (self.view, "Memos"))):
                self.navigate((kind, value))
                self.build(self.screen.getmaxyx()[1])
                self.cursor = -1
        # A title, its wrapped lines and its date all activate the same memo.
        stops = [i for i, (_, action, _, _) in enumerate(self.rows)
                 if action and (i == 0 or action != self.rows[i-1][1])]
        if self.cursor < 0 and step < 0 and self.offset == 0:
            self.menu_index = self.current_tab(self.menu())
            return
        if not stops:
            self.menu_index = None
            self.offset = max(0, min(max(0, len(self.rows)-self.page), self.offset+step))
            return
        if self.menu_index is not None or self.cursor < 0:
            target = next((i for i in stops if i >= self.offset), stops[-1])
        elif step > 0:
            target = next((i for i in stops if i > self.cursor), stops[-1])
        else:
            target = next((i for i in reversed(stops) if i < self.cursor), None)
            if target is None:
                self.menu_index = self.current_tab(self.menu())
                return
        self.menu_index = None
        self.cursor = target
        self.offset = max(target-self.page+1, min(self.offset, target))

    def draw(self):
        win = self.screen
        h,w = win.getmaxyx()
        win.erase()
        self.targets = {}
        def paint(y,x,s,style=0,action=None):
            if 0 <= y < h and x < w-1:
                win.addnstr(y,x,s,max(0,w-x-1),style)
                if action:
                    for col in range(x,min(w,x+len(s)+1)):
                        self.targets[y,col] = action
        paint(0,1,"MEMOS   /   " + self.view, curses.A_BOLD)
        tabs = self.menu()
        x,y=1,1
        for i,(label,action) in enumerate(tabs):
            if x+len(label)>=w and x>1:
                y,x=y+1,1
            style = self.link_style
            if action[1] in (self.view,self.layer):
                style |= curses.A_BOLD
            if self.menu_index == i:
                style |= curses.A_REVERSE
                paint(y,x-1,"›",curses.A_BOLD)
            paint(y,x,label,style,action)
            x+=len(label)+2
        heading=self.memo["title"] if self.memo else (self.group.split("/",1)[1] if self.group else ("All recordings" if self.view=="Memos" else "Choose a topic"))
        if self.view == "Stories":
            heading = "Choose a story to play"
        if self.view == "Remix":
            heading = self.mix["prompt"]
        for line in textwrap.wrap(heading,max(4,w-2))[:2]:
            y+=1
            paint(y,1,line,curses.A_BOLD)
        if self.memo and self.view == "Recording":
            pos = min(self.elapsed(), self.memo["duration"])
            duration = self.memo["duration"]
            y += 1
            paint(y,1,clock(pos)+" / "+clock(duration),curses.A_BOLD)
            bar = max(1, min(48,w-3))
            head = min(bar-1, int((bar-1)*pos/max(duration,0.001)))
            y += 1
            paint(y,1,"━"*head+"●"+"─"*(bar-head-1),curses.A_BOLD)
            for i in range(bar):
                self.targets[y,1+i] = ("play", duration*i/max(1,bar-1))
            x=1
            y+=1
            for label, action in [("↑ Prev",("jump",-1)),("↓ Next",("jump",1)),
                                  ("⚑ Flag",("flag",None)),("−15s",("seek",-15)),("+15s",("seek",15))]:
                if x+len(label)>=w and x>1:
                    y+=1
                    x=1
                paint(y,x,label,self.link_style,action)
                x+=len(label)+2
        if self.view == "Remix":
            clip=self.mix["clips"][self.mix_index()]
            for label in (clock(self.elapsed())+" / "+clock(self.mix["duration"])+"  ·  Remix",
                          str(self.mix_index()+1)+"/"+str(len(self.mix["clips"]))+"  "+clip["title"],
                          "Source "+clock(self.source_time())+" / "+clock(clip["duration"])):
                y+=1
                paint(y,1,label,curses.A_BOLD)
            y+=1
            for x,label,action in [(1,"↑ Prev",("jump",-1)),(9,"↓ Next",("jump",1)),(17,"⚑ Flag",("flag",None))]:
                paint(y,x,label,self.link_style,action)
        self.top=y+2
        self.page=max(1,h-self.top-1)
        self.build(w)
        if self.view == "Recording" and self.timeline and self.follow_playhead and self.menu_index is None:
            position = self.elapsed() if self.pending_time is None else self.pending_time
            self.pending_time = None
            index = max(0,bisect_right(self.starts,position+0.01)-1)
            target = next((i for i,row in enumerate(self.rows) if row[1] == ("moment",index)),0)
            self.cursor = target
            if not self.offset <= target < self.offset+self.page:
                self.offset = max(0,target-self.page//2)
        if self.view == "Remix" and self.follow_playhead and self.menu_index is None:
            active=self.mix_index()
            target=next((i for i,row in enumerate(self.rows) if row[1]==("mixclip",active)),0)
            self.cursor=target
            if not self.offset <= target < self.offset+self.page:
                self.offset=max(0,target-self.page//2)
        self.offset=max(0,min(self.offset,len(self.rows)-self.page))
        if self.cursor >= 0:
            self.cursor=max(self.offset,min(self.cursor,self.offset+self.page-1,max(0,len(self.rows)-1)))
        for i,(line,act,style,link_length) in enumerate(self.rows[self.offset:self.offset+self.page],self.offset):
            row=self.top+i-self.offset
            if link_length:
                paint(row,1,line[:link_length],style | self.link_style)
            if link_length < len(line):
                paint(row,1+link_length,line[link_length:],style)
            if act:
                if self.menu_index is None and i==self.cursor:
                    paint(row,0,"›",curses.A_BOLD)
                for col in range(w):
                    self.targets[row,col]=act
        hint = "↑↓ select · Enter play · [ ] jump · f flag" if self.view=="Recording" else "←→ menu · ↑↓ items · Enter open · Esc back"
        paint(h-1,0,self.message or hint,curses.A_DIM)
        win.refresh()

    def run(self):
        if curses.has_colors():
            try:
                curses.use_default_colors()
                curses.init_pair(1, curses.COLOR_CYAN, -1)
                self.link_style |= curses.color_pair(1)
            except curses.error:
                pass  # Underlines also work on terminals without default-color support.
        curses.curs_set(0)
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        curses.mouseinterval(100)
        if hasattr(curses, "set_escdelay"):
            curses.set_escdelay(100)
        self.screen.keypad(True)
        self.screen.timeout(350)
        while True:
            self.follow_chat()
            self.poll_mix()
            if self.player and self.player.poll() is not None:
                if self.player.returncode:
                    self.message = "Playback failed. Open another recording or try again."
                duration=(self.mix if self.view=="Remix" else self.memo)["duration"]
                self.position=min(self.elapsed(),duration) if self.player.returncode else duration
                self.player=self.started=None
            self.draw()
            key=self.screen.getch()
            try:
                if key==curses.KEY_MOUSE:
                    _,x,y,_,state=curses.getmouse()
                    if state & getattr(curses,"BUTTON4_PRESSED",0):
                        self.follow_playhead=False
                        self.offset-=3
                    elif state & getattr(curses,"BUTTON5_PRESSED",0):
                        self.follow_playhead=False
                        self.offset+=3
                    elif state & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED) and (y,x) in self.targets:
                        self.navigate(self.targets[y,x])
                elif key in (curses.KEY_LEFT,curses.KEY_RIGHT):
                    self.move_menu(1 if key==curses.KEY_RIGHT else -1)
                elif key in (curses.KEY_DOWN,curses.KEY_UP):
                    self.move_item(1 if key==curses.KEY_DOWN else -1)
                elif key in (curses.KEY_NPAGE,curses.KEY_PPAGE):
                    self.menu_index = None
                    self.follow_playhead=False
                    self.offset+=self.page*(1 if key==curses.KEY_NPAGE else -1)
                elif key in (10,13,curses.KEY_ENTER):
                    if self.menu_index is not None:
                        action = self.menu()[self.menu_index][1]
                        self.menu_index = None
                        self.navigate(action)
                    elif 0 <= self.cursor < len(self.rows) and self.rows[self.cursor][1]:
                        self.navigate(self.rows[self.cursor][1])
                elif key==27 and (self.memo or self.mix) and self.menu_index is None:
                    self.menu_index = self.current_tab(self.menu())
                elif key in (27,curses.KEY_BACKSPACE):
                    self.back()
                elif key in (ord("r"),ord("t"),ord("a"),ord("n")) and self.memo:
                    self.navigate(("view",{ord("r"):"Report",ord("t"):"Transcript",ord("a"):"Recording",ord("n"):"Notes"}[key]))
                elif key in (ord("x"),ord("X")): self.prompt_mix()
                elif key==ord("f") and self.view in ("Recording","Remix"): self.navigate(("flag",None))
                elif key in (ord("["),ord("]")) and self.view in ("Recording","Remix"):
                    self.navigate(("jump",1 if key==ord("]") else -1))
                elif key==32 and self.view=="Remix": self.play_mix()
                elif key==32 and self.memo: self.play()
                elif key==ord("q"): return
            except (ValueError, OSError, curses.error) as exc:
                self.message=str(exc)


def main(screen):
    panel=Panel(screen)
    try:
        if sys.argv[1:2] == ["stories"]:
            panel.restore_focus = False
            panel.last_chat_focus = reader.dispatch({"action":"focus"})
            panel.open_stories()
            title = " ".join(sys.argv[2:]).strip().casefold()
            if title:
                found = next((v for v in panel.story_list if v["title"].casefold()==title),None)
                if found:
                    panel.navigate(("story",found["key"]))
                else:
                    panel.message = "Choose a saved story below."
        panel.run()
    finally:
        panel.stop()
        panel.renderer.shutdown(wait=False,cancel_futures=True)


if __name__=="__main__":
    curses.wrapper(main)
