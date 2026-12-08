#!/usr/bin/env python3
"""Mouse-driven memo reader for an iTerm split beside Codex."""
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
        self.position = 0
        self.started = None
        self.message = ""
        self.link_style = curses.A_UNDERLINE
        self.last_chat_focus = None
        self.refresh()

    def refresh(self):
        entries = reader.catalog()
        self.entries = {e["id"]: e for e in entries}
        self.groups = research.groups(entries)

    def focus(self):
        record = dict(groups=[self.group] if self.group else [], view=self.view,
                      surface="terminal", selected_at=datetime.now().astimezone().isoformat())
        if self.memo:
            record.update(id=self.memo["id"], title=self.memo["title"])
            if self.view == "Recording":
                record["position"] = int(self.elapsed())
        reader.memos.write(reader.ROOT / ".memos/reader-focus.json", record)

    def follow_chat(self):
        focus = reader.dispatch({"action":"focus"}) or {}
        if focus.get("surface") != "chat" or focus == self.last_chat_focus:
            return
        self.last_chat_focus = focus
        self.refresh()
        memo_id = focus.get("id")
        if memo_id and memo_id not in self.entries:
            self.message = "The selected recording is no longer in the library."
            return
        if not self.memo or self.memo["id"] != memo_id:
            self.stop()
        self.memo = reader.document(self.entries[memo_id]) if memo_id else None
        self.group = next((g for g in focus.get("groups", []) if g in self.groups), None)
        self.view = focus["view"]
        self.reset_selection()
        self.message = ""

    def elapsed(self):
        return self.position + (time.monotonic() - self.started if self.started is not None else 0)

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

    def play(self, start=None):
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
            audio = reader.dispatch(dict(action="audio", id=self.memo["id"]))
            from paths import MEDIA
            self.position = max(0, min(start or 0, self.memo["duration"] - 0.1))
            self.player = subprocess.Popen([MEDIA, "play", audio, str(self.position)], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.started = time.monotonic()
        if self.view != "Recording":
            self.view = "Recording"
            self.reset_selection()
        self.focus()

    def navigate(self, action):
        kind, value = action
        self.message = ""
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
        elif kind == "view":
            self.view = value
            if value in ("Topics", "Memos"):
                self.stop()
                self.memo = None
                if value == "Topics":
                    self.group = None
                    self.refresh()
        self.reset_selection()
        self.focus()

    def back(self):
        if self.memo:
            self.navigate(("view", "Memos"))
        elif self.view == "Memos":
            self.navigate(("view", "Topics"))

    def build(self, width):
        self.rows = []
        def add(text, action=None, style=0, link_prefix=None):
            lines = textwrap.wrap(str(text), max(4, width-2), replace_whitespace=False) or [""]
            for index, line in enumerate(lines):
                link_length = len(line) if link_prefix is None else (len(link_prefix) if index == 0 else 0)
                self.rows.append((line, action, style, link_length if action else 0))
        if self.view == "Topics":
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
            add(self.memo["name"] or self.memo["title"])
            add(f"{clock(self.elapsed())} / {clock(self.memo['duration'])}")
            verb = "Pause" if self.started is not None else "Play"
            add(verb, ("play", None), curses.A_BOLD)
            add("Back 15 seconds", ("seek", -15))
            add("Forward 15 seconds", ("seek", 15))

    def reset_selection(self):
        self.offset = 0
        self.cursor = -1 if self.memo else 0
        self.menu_index = None

    def menu(self):
        if self.memo:
            tabs = [("‹ Memos",("view","Memos"))]+[(v,("view",v)) for v in ("Report","Transcript","Recording","Notes")]
            if self.view != "Recording":
                tabs.append(("Ⅱ Pause" if self.started is not None else "▶ Play", ("play", None)))
        elif self.view == "Memos":
            tabs = [("‹ Topics",("view","Topics"))]
        else:
            tabs = [(label,("layer",layer)) for label,layer in (("Threads","Thread"),("Tags","Tag"),("Collections","Collection"))]
        return tabs

    def current_tab(self, tabs):
        return next((i for i, (_, action) in enumerate(tabs)
                     if action[1] in (self.view, self.layer)), 0)

    def move_menu(self, step):
        tabs = self.menu()
        index = self.current_tab(tabs) if self.menu_index is None else self.menu_index
        self.menu_index = (index + step) % len(tabs)

    def move_item(self, step):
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
        for line in textwrap.wrap(heading,max(4,w-2)):
            y+=1
            paint(y,1,line,curses.A_BOLD)
        self.top=y+2
        self.page=max(1,h-self.top-1)
        self.build(w)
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
        paint(h-1,0,self.message or "←→ menu · ↑↓ items · Enter open · Esc back",curses.A_DIM)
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
            if self.player and self.player.poll() is not None:
                if self.player.returncode:
                    self.message = "Playback failed. Open another recording or try again."
                self.player=self.started=None
                self.position=0
            self.draw()
            key=self.screen.getch()
            try:
                if key==curses.KEY_MOUSE:
                    _,x,y,_,state=curses.getmouse()
                    if state & getattr(curses,"BUTTON4_PRESSED",0): self.offset-=3
                    elif state & getattr(curses,"BUTTON5_PRESSED",0): self.offset+=3
                    elif state & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED) and (y,x) in self.targets:
                        self.navigate(self.targets[y,x])
                elif key in (curses.KEY_LEFT,curses.KEY_RIGHT):
                    self.move_menu(1 if key==curses.KEY_RIGHT else -1)
                elif key in (curses.KEY_DOWN,curses.KEY_UP):
                    self.move_item(1 if key==curses.KEY_DOWN else -1)
                elif key in (curses.KEY_NPAGE,curses.KEY_PPAGE):
                    self.menu_index = None
                    self.offset+=self.page*(1 if key==curses.KEY_NPAGE else -1)
                elif key in (10,13,curses.KEY_ENTER):
                    if self.menu_index is not None:
                        action = self.menu()[self.menu_index][1]
                        self.menu_index = None
                        self.navigate(action)
                    elif 0 <= self.cursor < len(self.rows) and self.rows[self.cursor][1]:
                        self.navigate(self.rows[self.cursor][1])
                elif key==27 and self.memo and self.menu_index is None:
                    self.menu_index = self.current_tab(self.menu())
                elif key in (27,curses.KEY_BACKSPACE):
                    self.back()
                elif key in (ord("r"),ord("t"),ord("a"),ord("n")) and self.memo:
                    self.navigate(("view",{ord("r"):"Report",ord("t"):"Transcript",ord("a"):"Recording",ord("n"):"Notes"}[key]))
                elif key==32 and self.memo: self.play()
                elif key==ord("q"): return
            except (ValueError, OSError, curses.error) as exc:
                self.message=str(exc)


def main(screen):
    panel=Panel(screen)
    try:
        panel.run()
    finally:
        panel.stop()


if __name__=="__main__":
    curses.wrapper(main)
