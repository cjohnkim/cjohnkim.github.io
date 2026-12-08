"""Build the Apple silicon friend beta on macOS with the Xcode Command Line Tools."""
import argparse
import hashlib
import json
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "dist"
READER = ["index.html", "reader.css", "reader.js", "reader.py", "remix.py", "stories.py", "listening_page.py", "research.py", "service.py", "terminal_panel.py", "web_reader.py"]
SCRIPTS = ["build_index.py","memo_report.py","memos.py","paths.py","local_models.py","transcribe_local.py"]


def compile_swift(src, dest, cache):
    subprocess.run(["xcrun","swiftc","-O","-target","arm64-apple-macos13","-module-cache-path",cache,
                    ROOT/src,"-o",dest],check=True)
    subprocess.run(["strip","-x",dest],check=True)


def app(path, name, executable, identifier):
    contents = path / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(dict(
        CFBundleName=name, CFBundleIdentifier=identifier, CFBundleExecutable=executable,
        CFBundlePackageType="APPL", CFBundleVersion="5", CFBundleShortVersionString="0.2.2",
        LSMinimumSystemVersion="13.0", NSHighResolutionCapable=True)))
    return contents


def build(identity=None, profile=None):
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        bundle = stage / "Memos Beta.app"
        contents = app(bundle,"Memos Beta","Memos","io.github.cjohnkim.memos-beta.launcher")
        res = contents / "Resources"
        res.mkdir()
        shutil.copyfile(ROOT/"README.md", res/"README.md")
        for folder,names in (("reader",READER),("scripts",SCRIPTS),("sample",["garden-bells.m4a"]),("skill",["SKILL.md"])):
            (res/folder).mkdir()
            for name in names:
                shutil.copyfile(ROOT/folder/name, res/folder/name)
        shutil.copyfile(ROOT/"mac/cli.py",res/"reader/cli.py")
        shutil.copyfile(ROOT/"mac/install.py",res/"install.py")
        shutil.copy(ROOT/"mac/bootstrap",res/"bootstrap")
        cache = stage/"swift-cache"
        compile_swift("mac/launcher.swift", contents/"MacOS/Memos", cache)
        compile_swift("mac/media.swift", res/"media", cache)
        exporter = res/"Memo Exporter.app"
        exp = app(exporter,"Memo Exporter","MemoExporter","io.github.cjohnkim.memos-beta.exporter")
        compile_swift("scripts/exporter/main.swift", exp/"MacOS/MemoExporter", cache)
        ent = stage/"entitlements.plist"
        ent.write_bytes(plistlib.dumps({"com.apple.security.app-sandbox":True,
            "com.apple.security.files.user-selected.read-only":True,"com.apple.security.files.bookmarks.app-scope":True}))
        sign = ["codesign","--force","--sign",identity or "-"]
        if identity:
            sign.extend(["--options","runtime","--timestamp"])
            subprocess.run([*sign,res/"media"],check=True)
        subprocess.run([*sign,"--entitlements",ent,exporter],check=True)
        h = hashlib.sha256()
        for path in sorted(p for p in res.rglob("*") if p.is_file()):
            h.update(str(path.relative_to(res)).encode()+b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
        (res/"BUILD").write_text(h.hexdigest()[:16]+"\n")
        subprocess.run([*sign,bundle],check=True)
        subprocess.run(["codesign","--verify","--deep","--strict",bundle],check=True)
        target = OUT/"Memos-Beta-Mac.zip"
        archive = stage/target.name
        pack = ["ditto","-c","-k","--keepParent",bundle,archive]
        subprocess.run(pack,check=True)
        if profile:
            result = subprocess.run(["xcrun","notarytool","submit",archive,"--keychain-profile",profile,
                                     "--wait","--output-format","json"],capture_output=True,text=True)
            if result.returncode:
                raise SystemExit(result.stderr or result.stdout or "Notarization submission failed.")
            receipt = json.loads(result.stdout)
            if receipt.get("status") != "Accepted":
                raise SystemExit(f"Notarization {receipt.get('status')} for submission {receipt.get('id')}")
            subprocess.run(["xcrun","stapler","staple",bundle],check=True)
            subprocess.run(["xcrun","stapler","validate",bundle],check=True)
            subprocess.run(["spctl","--assess","--type","execute",bundle],check=True)
            archive.unlink()
            subprocess.run(pack,check=True)
        with tempfile.TemporaryDirectory(dir=OUT) as pending:
            staged = Path(pending)/target.name
            shutil.copyfile(archive,staged)
            staged.replace(target)
        print(target, hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--developer-id", help="Developer ID Application identity in the login keychain")
    parser.add_argument("--notary-profile", help="Keychain profile created by xcrun notarytool store-credentials")
    args = parser.parse_args()
    if bool(args.developer_id) != bool(args.notary_profile):
        parser.error("Supply both --developer-id and --notary-profile for a notarized release.")
    build(args.developer_id, args.notary_profile)
