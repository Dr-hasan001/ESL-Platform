"""Record the site's read-aloud audio once with a neural voice: every story sentence and
every unit word. Runs on the teacher's laptop, not on Render (edge-tts is a dev tool).

It reads stories and words from the database in DATABASE_URL, so it covers content from
every seed script. Locally, seed a throwaway SQLite database first with the same commands
as render.yaml's buildCommand, then:

    pip install edge-tts            # ffmpeg must be on PATH (cuts words recorded in a phrase)
    set DATABASE_URL=sqlite:///C:/path/full.db
    python tools/build_audio.py              # record only what is missing
    python tools/build_audio.py --prune      # also delete recordings nothing uses any more
    python tools/build_audio.py --redo-context   # re-record the WORD_CONTEXT words

Files: app/static/tts/<hash>.mp3 (names from app/speech.py). Commit them.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.speech import (  # noqa: E402
    AUDIO_DIR, RATE, VOICE, WORD_RATE, audio_name, spoken_word, split_story,
    word_audio_name, word_context,
)

CONCURRENCY = 6


def load_content() -> tuple[set[str], dict[str, str | None]]:
    """(story sentences, {word: context phrase or None}) from the database."""
    from app.database import SessionLocal
    from app.models.book import UnitStory, Word

    db = SessionLocal()
    try:
        sentences: set[str] = set()
        for (html,) in db.query(UnitStory.story_html).all():
            sentences.update(split_story(html or "")[1])
        words: dict[str, str | None] = {}
        for w, pos in db.query(Word.word, Word.part_of_speech).all():
            if w and w.strip():
                words[spoken_word(w)] = words.get(spoken_word(w)) or word_context(w, pos)
        return sentences, words
    finally:
        db.close()


async def _with_retry(job, label: str, failures: list[str]) -> None:
    for attempt in range(3):
        try:
            await job()
            return
        except Exception as exc:  # network hiccups: retry, then report
            if attempt == 2:
                failures.append(f"{label[:60]} ({exc})")
            await asyncio.sleep(2 * (attempt + 1))


async def record_plain(text: str, rate: str, out: str) -> None:
    import edge_tts

    tmp = out + ".part"
    await edge_tts.Communicate(text, VOICE, rate=rate).save(tmp)
    if os.path.getsize(tmp) < 1000:
        raise RuntimeError("empty audio")
    os.replace(tmp, out)


async def record_in_context(word: str, phrase: str, out: str) -> None:
    """Say the phrase (which starts with the word), then keep only the word: from just
    before it to where the next word begins, with short fades."""
    import edge_tts

    audio, bounds = bytearray(), []
    async for chunk in edge_tts.Communicate(phrase, VOICE, rate=WORD_RATE, boundary="WordBoundary").stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            bounds.append((chunk["offset"] / 1e7, chunk["duration"] / 1e7, chunk["text"].lower()))
    target = word.lower() if len(phrase.split()) > 1 else phrase.lower().strip(".,!?")
    hits = [i for i, b in enumerate(bounds) if b[2].strip(".,!?") == target]
    if not hits:
        raise RuntimeError(f"'{target}' not found in '{phrase}'")
    i = hits[0]
    start = max(0.0, bounds[i][0] - 0.05)
    end = bounds[i][0] + bounds[i][1] + 0.12
    if i + 1 < len(bounds):
        end = min(end, bounds[i + 1][0])
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "phrase.mp3")
        Path(src).write_bytes(bytes(audio))
        dur = end - start
        cmd = [
            "ffmpeg", "-loglevel", "error", "-y", "-i", src, "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
            "-af", f"afade=t=in:d=0.015,afade=t=out:st={max(0.0, dur - 0.04):.3f}:d=0.04",
            "-ac", "1", "-ar", "24000", "-b:a", "48k", out + ".part.mp3",
        ]
        subprocess.run(cmd, check=True)
    os.replace(out + ".part.mp3", out)


async def main() -> int:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    sentences, words = load_content()
    redo = "--redo-context" in sys.argv

    jobs = []
    for text in sorted(sentences):
        out = os.path.join(AUDIO_DIR, audio_name(text))
        if not os.path.exists(out):
            jobs.append((text, lambda t=text, o=out: record_plain(t, RATE, o)))
    n_sent = len(jobs)
    for word, phrase in sorted(words.items()):
        out = os.path.join(AUDIO_DIR, word_audio_name(word))
        if os.path.exists(out) and not (redo and phrase):
            continue
        job = (lambda w=word, p=phrase, o=out: record_in_context(w, p, o)) if phrase else \
              (lambda w=word, o=out: record_plain(w, WORD_RATE, o))
        jobs.append((word, job))
    print(f"{len(sentences)} story sentences, {len(words)} words "
          f"({sum(1 for p in words.values() if p)} said in a phrase); "
          f"to record: {n_sent} sentences, {len(jobs) - n_sent} words")

    failures: list[str] = []
    sem = asyncio.Semaphore(CONCURRENCY)

    async def run(label, job):
        async with sem:
            await _with_retry(job, label, failures)

    for i in range(0, len(jobs), 60):
        await asyncio.gather(*(run(lbl, job) for lbl, job in jobs[i:i + 60]))
        print(f"  {min(i + 60, len(jobs))}/{len(jobs)}", flush=True)

    if "--prune" in sys.argv:
        keep = {audio_name(t) for t in sentences} | {word_audio_name(w) for w in words}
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
