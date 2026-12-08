"""Private, per-user state for the distributable reader."""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("MEMOS_LIBRARY", Path.home() / "Library/Application Support/Memos Beta/Library"))
MEDIA = CODE / "media"
EXPORTER = CODE / "Memo Exporter.app/Contents/MacOS/MemoExporter"
