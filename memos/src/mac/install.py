"""Install the versioned engine and launch it in the signed-in user's login session."""
import json
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

LABEL = "io.github.cjohnkim.memos-beta"
BASE = Path.home() / "Library/Application Support/Memos Beta"
SOURCE = Path(__file__).resolve().parent
PYTHON = Path(sys.executable).absolute()


def install():
    import fcntl
    BASE.mkdir(parents=True, exist_ok=True)
    with (BASE / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        activate()


def activate():
    build = (SOURCE / "BUILD").read_text().strip()
    engine = BASE / "versions" / build
    engine.parent.mkdir(exist_ok=True)
    if not engine.exists():
        with tempfile.TemporaryDirectory(dir=engine.parent) as stage:
            dest = Path(stage) / "engine"
            shutil.copytree(SOURCE, dest, symlinks=True)
            dest.rename(engine)
    cmd = BASE / "memos"
    wrapper = '#!/bin/sh\nexec '+shlex.quote(str(PYTHON))+' '+shlex.quote(str(engine / "reader/cli.py"))+' "$@"\n'
    staged = BASE / "memos.new"
    staged.write_text(wrapper)
    staged.chmod(0o700)
    staged.replace(cmd)
    domain = "gui/" + str(os.getuid())
    plist = Path.home() / "Library/LaunchAgents" / (LABEL+".plist")
    plist.parent.mkdir(parents=True, exist_ok=True)
    spec = dict(Label=LABEL, ProgramArguments=[str(PYTHON), str(engine / "reader/service.py")],
                EnvironmentVariables={"PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
                RunAtLoad=True, KeepAlive=True, ThrottleInterval=15,
                StandardErrorPath=str(BASE/"service.err"))
    data = plistlib.dumps(spec)
    changed = not plist.exists() or plist.read_bytes() != data
    service = domain+"/"+LABEL
    loaded = subprocess.run(["launchctl","print",service],capture_output=True).returncode == 0
    if changed:
        if loaded:
            subprocess.run(["launchctl","bootout",service],check=True)
            loaded = False
        staged = plist.with_suffix(".new")
        staged.write_bytes(data)
        staged.replace(plist)
    if not loaded:
        subprocess.run(["launchctl","bootstrap",domain,str(plist)],check=True)
    opener = build_opener(ProxyHandler({}))
    for _ in range(100):
        try:
            endpoint = json.loads((BASE/"Library/.memos/endpoint.json").read_text())
            if endpoint.get("build") != build:
                raise ValueError("Waiting for new service")
            url = "http://127.0.0.1:"+str(int(endpoint["port"]))+"/"
            with opener.open(url+"health", timeout=1) as response:
                if json.load(response).get("build") != build:
                    raise ValueError("Waiting for reader")
            subprocess.run(["/usr/bin/open",url],check=True)
            return
        except (OSError, ValueError):
            time.sleep(0.2)
    raise SystemExit("The reader did not start. See ~/Library/Application Support/Memos Beta/service.err")


if __name__ == "__main__":
    os.umask(0o077)
    install()
