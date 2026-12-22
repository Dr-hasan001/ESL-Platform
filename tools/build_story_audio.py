"""Record every story sentence once with a neural voice, for the story page's read-aloud.

Runs on the teacher's laptop, not on Render (edge-tts is a dev tool, not in requirements.txt):
    pip install edge-tts
    python tools/build_story_audio.py            # all books with stories, only missing files
    python tools/build_story_audio.py 1          # one book
    python tools/build_story_audio.py --prune    # also delete recordings no sentence uses any more

Files go to app/static/tts/<hash>.mp3 (hash of voice + rate + sentence text, see app/sentences.py),
so re-running after editing a story records only the changed sentences. Commit the new files.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.sentences import AUDIO_DIR, RATE, VOICE, audio_name, split_story  # noqa: E402

CONCURRENCY = 6


def all_sentences(books: list[int]) -> set[str]:
    texts: set[str] = set()
    for b in books:
        path = ROOT / "tools" / f"stories_book{b}.json"
        if not path.exists():
            continue
        for story in json.loads(path.read_text(encoding="utf-8")).values():
            texts.update(split_story(story.get("story_html", ""))[1])
    return texts


async def record(text: str, sem: asyncio.Semaphore, failures: list[str]) -> None:
    import edge_tts

    out = os.path.join(AUDIO_DIR, audio_name(text))
    async with sem:
        for attempt in range(3):
            try:
                tmp = out + ".part"
                await edge_tts.Communicate(text, VOICE, rate=RATE).save(tmp)
                if os.path.getsize(tmp) < 1000:
                    raise RuntimeError("empty audio")
                os.replace(tmp, out)
                return
            except Exception as exc:  # network hiccups: retry, then report
                if attempt == 2:
                    failures.append(f"{text[:60]}... ({exc})")
                await asyncio.sleep(2 * (attempt + 1))


async def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    books = [int(a) for a in args] or [1, 2, 3, 4, 5, 6]
    os.makedirs(AUDIO_DIR, exist_ok=True)

    texts = all_sentences(books)
    todo = [t for t in sorted(texts) if not os.path.exists(os.path.join(AUDIO_DIR, audio_name(t)))]
    print(f"{len(texts)} sentences, {len(texts) - len(todo)} already recorded, {len(todo)} to record")

    failures: list[str] = []
    sem = asyncio.Semaphore(CONCURRENCY)
    done = 0
    for i in range(0, len(todo), 60):
        await asyncio.gather(*(record(t, sem, failures) for t in todo[i:i + 60]))
        done += len(todo[i:i + 60])
        print(f"  {done}/{len(todo)}")

    if "--prune" in sys.argv:
        keep = {audio_name(t) for t in all_sentences([1, 2, 3, 4, 5, 6])}
        removed = 0
        for name in os.listdir(AUDIO_DIR):
            if name.endswith(".mp3") and name not in keep:
                os.remove(os.path.join(AUDIO_DIR, name))
                removed += 1
        print(f"pruned {removed} unused recordings")

    if failures:
        print(f"FAILED {len(failures)}:")
        for f in failures:
            print("  ", f)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
