"""
Build app/content/book1_exercises.json from tools/book1_exercises.txt.

The .txt is the human-editable source (format documented at its top). The
JSON is what the Exercises page (/units/{id}/exercises) reads at runtime, so
no database change or seeding is needed: commit both files and deploy.

Run: python tools/build_book1_exercises.py            (Book 1)
     python tools/build_book1_exercises.py --book 3   (Book 3)
Fails loudly (exit 1) on any malformed line, so a broken key never ships.
"""

import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Default Book 1; "--book N" builds tools/bookN_exercises.txt instead.
BOOK = int(sys.argv[sys.argv.index("--book") + 1]) if "--book" in sys.argv else 1
SRC = os.path.join(ROOT, "tools", f"book{BOOK}_exercises.txt")
OUT = os.path.join(ROOT, "app", "content", f"book{BOOK}_exercises.json")


def fmt(text: str) -> str:
    """Escape, then turn **bold** and {underline} into safe HTML."""
    t = html.escape(text.strip(), quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\{(.+?)\}", r"<u>\1</u>", t)
    return t


def split_opt(raw: str):
    """Return (text, is_correct). '*x' marks correct; '**x**' is bold, not a mark."""
    o = raw.strip()
    if o.startswith("***") or (o.startswith("*") and not o.startswith("**")):
        return o[1:].strip(), True
    return o, False


def parse(lines):
    units, unit, section, bank = {}, None, None, None
    errors = []
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        s = line.strip()
        if not s:
            continue
        if s.startswith("# UNIT"):
            num = int(s.split()[-1])
            unit = units.setdefault(num, {"unit": num, "sections": []})
            section, bank = None, None
            continue
        if s.startswith("#") and not s.startswith("##"):
            continue  # comment
        if unit is None:
            errors.append(f"line {n}: content before any '# UNIT'")
            continue
        if s.startswith("## "):
            section = {"title": fmt(s[3:]), "items": []}
            unit["sections"].append(section)
            bank = None
            continue
        if section is None:
            errors.append(f"line {n}: item before any '## section'")
            continue
        if s.startswith("bank:"):
            bank = [w.strip() for w in s[5:].split(",") if w.strip()]
            continue
        kind, _, body = s.partition(" ")
        if kind == "T":
            # Two-blank sentence with its own two-word bank:
            #   T w1 / w2 :: sentence ___ ... ___ = answer1 ; answer2
            # becomes two typed items (one per blank); the other blank shows "……".
            words, sep, rest = body.partition("::")
            text, sep2, ans = rest.rpartition(" = ")
            answers = [a.strip() for a in ans.split(";")]
            pair = [w.strip() for w in words.split("/") if w.strip()]
            if not sep or not sep2 or len(answers) != 2 or text.count("___") != 2 or len(pair) != 2:
                errors.append(f"line {n}: T item needs 'w1 / w2 :: text with two ___ = a1 ; a2'")
                continue
            first, middle, last = text.split("___")
            for k, a in enumerate(answers):
                t = first + ("___" if k == 0 else "……") + middle + ("……" if k == 0 else "___") + last
                section["items"].append({"type": "write", "text": fmt(t), "answers": [x.strip() for x in a.split(" / ")], "bank": pair})
            continue
        if kind == "W":
            if " = " not in body:
                errors.append(f"line {n}: W item needs ' = answer'")
                continue
            text, _, rest = body.rpartition(" = ")
            hint = None
            if " ?? " in rest:
                rest, _, hint = rest.partition(" ?? ")
            answers = [a.strip() for a in rest.split(" / ") if a.strip()]
            if "___" not in text and "<u>" not in fmt(text) and "<b>" not in fmt(text):
                errors.append(f"line {n}: W item has no blank, underline or bold part")
            item = {"type": "write", "text": fmt(text), "answers": answers}
            if bank:
                item["bank"] = bank
            if hint:
                item["hint"] = hint.strip()
            elif not bank:
                a = answers[0]
                item["hint"] = f"{a[0]}… ({len(a)} letters)"
            section["items"].append(item)
        elif kind == "M":
            prompt, sep, opts = body.partition("::")
            if not sep:
                errors.append(f"line {n}: M item needs '::'")
                continue
            parsed = [split_opt(o) for o in opts.split(" | ")]
            correct = [i for i, (_, ok) in enumerate(parsed) if ok]
            if len(correct) != 1 or len(parsed) < 2:
                errors.append(f"line {n}: M item needs exactly one '*' option (has {len(correct)})")
                continue
            section["items"].append({
                "type": "choice",
                "text": fmt(prompt) if prompt.strip() else "",
                "options": [fmt(t) for t, _ in parsed],
                "answer": correct[0],
            })
        elif kind == "P":
            parsed = [split_opt(o) for o in body.split(" | ")]
            correct = [i for i, (_, ok) in enumerate(parsed) if ok]
            if len(correct) != 2:
                errors.append(f"line {n}: P item needs exactly two '*' options (has {len(correct)})")
                continue
            section["items"].append({
                "type": "pick2",
                "options": [fmt(t) for t, _ in parsed],
                "answer": correct,
            })
        else:
            errors.append(f"line {n}: unknown line: {s[:60]}")
    return units, errors


def main():
    with open(SRC, encoding="utf-8") as f:
        units, errors = parse(f.readlines())
    for u, data in units.items():
        for sec in data["sections"]:
            if not sec["items"]:
                errors.append(f"unit {u}: empty section '{sec['title']}'")
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    out = {str(k): units[k] for k in sorted(units)}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    total = sum(len(s["items"]) for u in units.values() for s in u["sections"])
    print(f"OK: {len(units)} units, {total} questions -> {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    main()
