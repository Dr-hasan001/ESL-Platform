"""
Merge tools/book1_stories_new.txt into tools/stories_book1.json.

- Each paragraph becomes <p>…</p>; the unit's vocabulary (from
  tools/book1_words.json, incl. listed derivatives and regular inflections)
  is wrapped in <span class="vocab">…</span>, like the existing stories.
- Questions keep the book's order for the first 4 (the book's Reading
  Comprehension items); the options of the remaining questions are shuffled
  with a fixed seed so the right answer is not always in the same place.
- Units already in stories_book1.json are left alone unless --force.

Run: python tools/merge_book1_stories.py [--force]
Then publish to the database with: python tools/seed_stories.py 1
(Render runs that on every deploy, so pushing the JSON is enough.)
"""

import html
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tools", "book1_stories_new.txt")
WORDS = os.path.join(ROOT, "tools", "book1_words.json")
OUT = os.path.join(ROOT, "tools", "stories_book1.json")
BOOK_ORDER_QUESTIONS = 4


IRREGULAR = {
    "shake": {"shook", "shaken"}, "lay": {"laid"}, "hang": {"hung"}, "tear": {"tore", "torn"},
    "battery": {"batteries"}, "country": {"countries"}, "lie": {"lying"}, "dive": {"dived", "dove"},
    "ride": {"rode", "ridden"}, "speed": {"sped"}, "lead": {"led"}, "catch": {"caught"},
    "see": {"saw", "seen"}, "hear": {"heard"}, "eat": {"ate", "eaten"}, "bite": {"bit", "bitten"},
    "spread": {"spread"}, "think": {"thought"}, "steal": {"stole"}, "wear": {"wore"},
}


def forms(word: str, derivatives: list[str]) -> set[str]:
    w = word.lower().strip()
    out = {w} | IRREGULAR.get(w, set())
    if " " not in w:
        out |= {w + "s", w + "es", w + "ed", w + "d", w + "ing", w + "er", w + "ly"}
        if w.endswith("y"):
            out |= {w[:-1] + "ies", w[:-1] + "ied"}
        if w.endswith("e"):
            out |= {w[:-1] + "ing"}
        if len(w) > 2 and w[-1] not in "aeiouwy" and w[-2] in "aeiou" and w[-3] not in "aeiou":
            out |= {w + w[-1] + "ed", w + w[-1] + "ing"}
    for d in derivatives or []:
        base = re.sub(r"\(.*?\)", "", d).strip().lower()
        if base:
            out.add(base)
    return out


def highlight(text: str, vocab: set[str]) -> str:
    pattern = r"\b(" + "|".join(sorted(map(re.escape, vocab), key=len, reverse=True)) + r")\b"
    return re.sub(pattern, r'<span class="vocab">\1</span>', text, flags=re.IGNORECASE)


def parse(path):
    units, cur = {}, None
    for n, raw in enumerate(open(path, encoding="utf-8"), 1):
        line = raw.rstrip("\n")
        if line.startswith("# UNIT"):
            num, _, title = line[len("# UNIT"):].partition("|")
            cur = {"unit": int(num), "title": title.strip(), "paras": [], "questions": [], "_buf": []}
            units[cur["unit"]] = cur
            continue
        if line.startswith("#") or cur is None:
            continue
        if line.startswith("Q "):
            q, sep, opts = line[2:].partition("::")
            if not sep:
                sys.exit(f"line {n}: question needs '::'")
            parsed = [o.strip() for o in opts.split(" | ")]
            correct = [i for i, o in enumerate(parsed) if o.startswith("*")]
            if len(correct) != 1:
                sys.exit(f"line {n}: question needs exactly one '*' option")
            cur["questions"].append({"q": q.strip(), "opts": [o.lstrip("*").strip() for o in parsed], "ans": correct[0]})
            continue
        if line.strip():
            cur["_buf"].append(line.strip())
        elif cur["_buf"]:
            cur["paras"].append(" ".join(cur["_buf"]))
            cur["_buf"] = []
    for u in units.values():
        if u["_buf"]:
            u["paras"].append(" ".join(u["_buf"]))
        del u["_buf"]
    return units


def main():
    force = "--force" in sys.argv
    words = json.load(open(WORDS, encoding="utf-8"))
    existing = json.load(open(OUT, encoding="utf-8"))
    units = parse(SRC)
    added = []
    for num, u in sorted(units.items()):
        key = str(num)
        if key in existing and not force:
            print(f"  skip unit {num}: already in stories_book1.json")
            continue
        vocab = set()
        for w in words[key]:
            vocab |= forms(w["word"], w.get("derivatives"))
        body = "".join(f"<p>{highlight(html.escape(p, quote=False), vocab)}</p>" for p in u["paras"])
        qs = u["questions"]
        rng = random.Random(f"book1-unit{num}")
        for q in qs[BOOK_ORDER_QUESTIONS:]:
            right = q["opts"][q["ans"]]
            if any("all of the above" in o.lower() for o in q["opts"]):
                continue
            rng.shuffle(q["opts"])
            q["ans"] = q["opts"].index(right)
        if len(qs) != 10:
            sys.exit(f"unit {num}: expected 10 questions, found {len(qs)}")
        low = body.lower()
        missing = sorted(w["word"] for w in words[key]
                         if not any(re.search(r"\b" + re.escape(f) + r"\b", low)
                                    for f in forms(w["word"], w.get("derivatives"))))
        existing[key] = {"title": u["title"], "story_html": body, "questions": qs}
        added.append(num)
        print(f"  Unit {num}: '{u['title']}' — {len(u['paras'])} paragraphs, "
              f"{body.count('class=\"vocab\"')} highlights"
              + (f"; words not in story: {', '.join(missing)}" if missing else ""))
    ordered = {k: existing[k] for k in sorted(existing, key=int)}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)
    print(f"Done. Added/updated {len(added)} units. stories_book1.json now has {len(ordered)} units.")


if __name__ == "__main__":
    main()
