import json
from urllib.request import ProxyHandler, build_opener

def installed_models():
    with build_opener(ProxyHandler({})).open("http://127.0.0.1:11434/api/tags", timeout=3) as response:
        models = json.load(response)["models"]
    return {m["name"]: m for m in models if not (m.get("remote_model") or m.get("remote_host")
            or any(term in m["name"].lower() for term in ("cloud", "embed")))}

def report_model():
    try:
        models = installed_models()
    except (OSError, ValueError, KeyError):
        return None
    return "llama3.2:3b" if "llama3.2:3b" in models else next(iter(models), None)
