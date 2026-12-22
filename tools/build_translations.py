"""Make the Arabic translations for "Translate" buttons once, on the teacher's laptop.

Covers every story sentence and story question in the database (DATABASE_URL), and every
exercise instruction and sentence in app/content/book*_exercises.json. Uses Google
Translate's free web endpoint, in batches, only for lines not translated yet.

    set DATABASE_URL=sqlite:///C:/path/full.db     # seeded like render.yaml's buildCommand
    python tools/build_translations.py             # translate only what is missing
    python tools/build_translations.py --prune     # also drop lines nothing uses any more

Output: app/content/translations_ar.json  {key: {"en": ..., "ar": ...}}. Commit it.
A translation can be corrected by hand in that file; the builder never overwrites one.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.speech import split_story  # noqa: E402
from app.translate import PATH, key, source_text  # noqa: E402

BATCH_CHARS = 1500
URL = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ar&dt=t&q="


def collect() -> set[str]:
    from app.database import SessionLocal
    from app.models.book import UnitStory

    lines: set[str] = set()
    db = SessionLocal()
    try:
        for html, questions in db.query(UnitStory.story_html, UnitStory.story_questions).all():
            lines.update(split_story(html or "")[1])
            for q in questions or []:
                lines.add(q.get("q") or q.get("question_text") or "")
    finally:
        db.close()
    for path in glob.glob(str(ROOT / "app" / "content" / "book*_exercises.json")):
        with open(path, encoding="utf-8") as f:
            for unit in json.load(f).values():
                for sec in unit.get("sections", []):
                    lines.add(sec.get("title", ""))
                    for item in sec.get("items", []):
                        lines.add(item.get("text", ""))
    return {source_text(t) for t in lines if source_text(t)}


def _google(text: str) -> str:
    req = urllib.request.Request(URL + urllib.parse.quote(text), headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            return "".join(seg[0] for seg in data[0] if seg and seg[0])
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
    return ""


def translate(lines: list[str]) -> dict[str, str]:
    """One request per batch of lines joined by newlines; a batch whose line count comes
    back different is redone one line at a time."""
    out: dict[str, str] = {}
    batches, cur = [], []
    for line in lines:
        if cur and sum(len(x) + 1 for x in cur) + len(line) > BATCH_CHARS:
            batches.append(cur)
            cur = []
        cur.append(line)
    if cur:
        batches.append(cur)
    for n, batch in enumerate(batches, 1):
        parts = [p.strip() for p in _google("\n".join(batch)).split("\n")]
        if len(parts) != len(batch):
            parts = [_google(line).strip() for line in batch]
        out.update(zip(batch, parts))
        print(f"  batch {n}/{len(batches)}", flush=True)
        time.sleep(0.4)
    return out


def main() -> None:
    prune = "--prune" in sys.argv
    table = {}
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8") as f:
            table = json.load(f)
    lines = collect()
    missing = sorted(t for t in lines if key(t) not in table)
    print(f"{len(lines)} lines, {len(missing)} to translate")
    for en, arabic in translate(missing).items():
        if arabic:
            table[key(en)] = {"en": en, "ar": arabic}
    if prune:
        used = {key(t) for t in lines}
        table = {k: v for k, v in table.items() if k in used}
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(table.items())), f, ensure_ascii=False, indent=0)
    left = [t for t in lines if key(t) not in table]
    print(f"saved {len(table)}; still missing {len(left)}")


if __name__ == "__main__":
    main()
