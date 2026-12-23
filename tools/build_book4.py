"""Build Book 4 content from the per-unit source files in tools/book4/unitNN.json.

Each unit file holds the unit's words, story, exercises and hand-written Arabic
(typed from the scanned book 4000 Essential English Words 4, 2nd ed.). This script
writes the files the site already reads:

    tools/book4_words.json          -> tools/seed_book4.py   (words)
    tools/stories_book4.json        -> tools/seed_stories.py 4 (story + questions)
    app/content/book4_exercises.json   (read by the exercises page)
    app/content/translations_ar.json   (the unit's "arabic" lines merged in)

    python tools/build_book4.py           # build + list lines still missing Arabic
    python tools/build_book4.py --dump    # also print every line that needs Arabic

Re-running is safe: units are rebuilt from their files; a hand-fixed translation
already in translations_ar.json is replaced only by the unit file's own Arabic.
"""
from __future__ import annotations

import glob
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.speech import split_story  # noqa: E402
from app.translate import PATH, key, source_text  # noqa: E402

SRC = ROOT / "tools" / "book4"


def story_html(paragraphs: list[str]) -> str:
    out = []
    for p in paragraphs:
        p = html.escape(p, quote=False)
        p = re.sub(r"\[([^\]]+)\]", r'<span class="vocab">\1</span>', p)
        out.append(f"<p>{p}</p>")
    return "".join(out)


def exercises(sections: list[dict]) -> list[dict]:
    out = []
    for sec in sections:
        items = []
        for it in sec["items"]:
            if sec["type"] == "write":  # [text, answer] or [text, answer, own bank]
                text, ans = it[0], it[1]
                bank = it[2] if len(it) > 2 else sec["bank"]
                answers = ans if isinstance(ans, list) else [ans]  # word parts: [whole word, part]
                items.append({"type": "write", "text": text, "answers": answers, "bank": bank})
            elif sec["type"] == "pick2":  # [four words, [i, j]]
                opts, ans = it
                items.append({"type": "pick2", "options": opts, "answer": ans})
            elif "options" in sec:  # one shared list of phrases
                text, ans = it
                items.append({"type": "choice", "text": text, "options": sec["options"], "answer": ans})
            else:  # definition + its own four words
                text, opts, ans = it
                items.append({"type": "choice", "text": f"<b>{text}</b>", "options": opts, "answer": ans})
        out.append({"title": sec["title"], "items": items})
    return out


def main() -> None:
    dump = "--dump" in sys.argv
    words, stories, ex = {}, {}, {}
    arabic: dict[str, str] = {}
    needed: list[tuple[int, str]] = []
    for path in sorted(glob.glob(str(SRC / "unit*.json"))):
        u = json.load(open(path, encoding="utf-8"))
        n = u["unit"]
        words[str(n)] = [dict(w, position=i) for i, w in enumerate(u["words"], 1)]
        s = u["story"]
        h = story_html(s["paragraphs"])
        stories[str(n)] = {"unit": n, "title": s["title"], "story_html": h, "questions": s["questions"]}
        ex[str(n)] = {"unit": n, "sections": exercises(u["exercises"])}
        lines = list(split_story(h)[1]) + [q["q"] for q in s["questions"]]
        for sec in ex[str(n)]["sections"]:
            lines.append(sec["title"])
            lines += [it.get("text", "") for it in sec["items"]]
        for line in lines:
            t = source_text(line)
            if t and (n, t) not in needed:
                needed.append((n, t))
        for en, ar in u.get("arabic", {}).items():
            arabic[source_text(en)] = ar

    def dump_json(p: Path, data) -> None:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)

    dump_json(ROOT / "tools" / "book4_words.json", words)
    dump_json(ROOT / "tools" / "stories_book4.json", stories)
    dump_json(ROOT / "app" / "content" / "book4_exercises.json", ex)

    table = json.load(open(PATH, encoding="utf-8"))
    for en, ar in arabic.items():
        table[key(en)] = {"en": en, "ar": ar}
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(table.items())), f, ensure_ascii=False, indent=0)

    missing = [(n, t) for n, t in needed if key(t) not in table]
    print(f"units {sorted(int(k) for k in words)} | words {sum(len(v) for v in words.values())} | "
          f"lines {len(needed)} | Arabic from unit files {len(arabic)} | missing {len(missing)}")
    for n, t in (needed if dump else missing):
        print(f"  u{n:02d} | {t}")


if __name__ == "__main__":
    main()
