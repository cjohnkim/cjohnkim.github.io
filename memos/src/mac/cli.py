import json
import os
import subprocess
import sys
from urllib.parse import urlencode

import reader
from paths import CODE, ROOT

args = sys.argv[1:]
if args == ["panel"] or args[:1] == ["stories"]:
    os.execv(sys.executable, [sys.executable, str(CODE / "reader/terminal_panel.py"),*(args if args[:1]==["stories"] else [])])
elif args == ["json"]:
    print(json.dumps(reader.dispatch(json.load(sys.stdin)), ensure_ascii=False))
elif args == ["list"]:
    print(json.dumps(reader.dispatch({"action":"library"})[:5], ensure_ascii=False))
elif not args or (len(args) == 2 and args[0] == "open"):
    port = json.loads((ROOT / ".memos/endpoint.json").read_text())["port"]
    url = f"http://127.0.0.1:{port}/"
    if args:
        reader.dispatch(dict(action="open",id=args[1],select=True,surface="chat",view="Report"))
        url += "?" + urlencode({"memo":args[1]})
    subprocess.run(["/usr/bin/open", url],check=True)
else:
    sys.exit("Use memos [list | open ID | panel | json]")
