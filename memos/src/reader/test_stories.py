import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import reader
import research
import stories
from terminal_panel import Panel


class StoryTests(unittest.TestCase):
    def test_editorial_order_and_older_terminal(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(reader,"ROOT",root))
        self.enterContext(patch.object(research,"STORE",root/"Research"))
        entries=[dict(id=i,title=i,recorded_at=i,duration_seconds=5) for i in ("a","b")]
        reader.memos.write(root/"manifest.json",dict(files=entries))
        for i in ("a","b"):
            reader.memos.write(root/"transcripts"/(i+".raw.json"),dict(segments=[dict(start=1,end=4,text="She went to the door and heard a snap.")]))
        scan=stories.survey(entries)
        self.assertEqual((scan["recordings"],scan["segments"]),(2,2))
        mix=stories.compose("Twigs",[dict(memo=i,first=0,last=0) for i in ("b","a")],entries,"test")
        self.assertEqual([(c["memo"],c["offset"]) for c in mix["clips"]],[("b",0),("a",3)])
        reader.dispatch(dict(action="remix",key=mix["key"],select=True))
        focus=reader.dispatch(dict(action="focus"))
        self.assertEqual((focus["view"],focus["id"],focus["remix_key"]),("Report","b",mix["key"]))
        self.assertEqual(stories.shelf()[0]["key"],mix["key"])

    def test_incomplete_or_unknown_focus_falls_back_to_library(self):
        for focus in (dict(surface="chat",view="Recording"),dict(surface="chat",view="Unknown"),dict(surface="terminal",view="Remix")):
            with patch.object(Panel,"refresh"),patch.object(reader,"dispatch",return_value=focus):
                p=Panel(None)
                try:
                    p.follow_chat();p.build(34)
                    self.assertEqual(p.view,"Memos")
                finally: p.renderer.shutdown()
