import math
import shutil
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

import reader
import remix
import research


class ListeningTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(reader, "ROOT", root))
        self.enterContext(patch.object(research, "STORE", root/"Research"))
        entries = []
        for number,freq in enumerate((300,800)):
            mid = str(number)
            p = root/"raw"/(mid+".wav")
            p.parent.mkdir(exist_ok=True)
            with wave.open(str(p),"wb") as out:
                out.setparams((1,2,24000,0,"NONE",""))
                out.writeframes(array("h",(round(10000*math.sin(2*math.pi*freq*i/24000)) for i in range(72000))).tobytes())
            entry = dict(id=mid,source_filename=p.name,title="Tone "+mid,recorded_at="2026-01-0"+str(number+1),duration_seconds=3)
            entries.append(entry)
            reader.memos.write(root/"transcripts"/(mid+".raw.json"),dict(segments=[dict(start=1,end=2,text="garden bell "+mid)]))
        reader.memos.write(root/"manifest.json",dict(files=entries))
        self.entries=entries

    def test_flags_and_scope(self):
        one=reader.flag_moment(self.entries[0],1.36)
        self.assertEqual(one["label"],"garden bell 0")
        self.assertEqual(reader.flag_moment(self.entries[0],1.4),one)
        self.assertIn("0:02",reader.flag_moment(self.entries[1],2.6)["label"])
        self.assertEqual(len(reader.flags("0")),1)
        self.assertEqual([c["memo"] for c in remix.select("garden",self.entries,ids=["1"])["clips"]],["1"])
        with self.assertRaises(ValueError):
            remix.select("astronaut",self.entries)

    @unittest.skipUnless(shutil.which("ffmpeg"),"ffmpeg needed for sample verification")
    def test_renders_one_ordered_stream(self):
        mix=remix.select("bell",list(reversed(self.entries)))
        self.assertEqual([(c["memo"],c["offset"],c["start"]) for c in mix["clips"]],[("0",0,1),("1",1,1)])
        with wave.open(str(remix.render(mix["key"]))) as audio:
            self.assertEqual(audio.getnframes(),48000)
            pcm=array("h",audio.readframes(48000))
        for start,expected in [(0,300),(24000,800)]:
            middle=pcm[start+1200:start+22800]
            crossings=sum(a<=0<b for a,b in zip(middle,middle[1:]))
            self.assertAlmostEqual(crossings/0.9,expected,delta=2)
        self.assertEqual(pcm[23999:24001].tolist(),[0,0])
