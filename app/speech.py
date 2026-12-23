"""Read-aloud audio for the site: story sentences and unit words.

Used at render time (story page, word cards, word search) and by tools/build_audio.py,
so both always agree on what each recording is called.

Stories: split into tappable sentences; each sentence has its own recording. Audio files are named by a hash of
(voice, rate, sentence text): if a story is edited, only the changed sentences
lose their audio, and the page falls back to the browser's own voice for them.
"""
from __future__ import annotations

import hashlib
import html as htmllib
import os
import re

from app import translate

VOICE = "en-US-AvaNeural"
RATE = "-25%"  # the recorded speed is the "Slow" preset; the player changes speed from there
AUDIO_DIR = os.path.join(os.path.dirname(__file__), "static", "tts")
AUDIO_URL = "/static/tts"

_ABBREV = {"mr", "mrs", "ms", "dr", "st", "mt", "jr", "sr", "vs", "etc", "e.g", "i.e", "u.s"}
_TOKEN = re.compile(r"(<[^>]+>)")
_PARA = re.compile(r"(<p\b[^>]*>)(.*?)(</p>)", re.S | re.I)
# sentence end: . ! ? (one or more), optional closing quotes/brackets, then whitespace
_END = re.compile(r"[.!?]+[\"'\u201d\u2019)\]]*(\s+)")
_SPEECH_TAG = re.compile(
    r"(?:[A-Z][\w']*\s+){1,3}(?:said|asked|replied|answered|shouted|cried|yelled|"
    r"whispered|claimed|agreed|explained|called|screamed|thought|told)\b[^.!?\"\u201c]{0,25}[.!?]"
)


WORD_RATE = "-10%"  # single words: a little slower than normal; a second tap plays it slower again

# Words spelled the same but said differently by meaning (tear, bow, lead, desert...).
# Said alone, the voice can pick the wrong one, so it says them at the end of a short
# phrase that fixes the meaning, and the builder cuts the last word out. Where even a
# phrase is ambiguous ("to tear" can mean to cry), a one-word respelling is said instead.
# Keyed by the lower-case word; the part of speech must match (first letter: n / v / a).
# Teacher spot-check list: these 30 words (listen once on the site after a rebuild).
WORD_CONTEXT = {
    # Respellings: the voice says one word that sounds right ("tear" the verb = "tare").
    "tear": ("v", "tare"), "bow": ("n", "beau"), "row": ("n", "roe"), "close": ("v", "cloze"),
    # Phrases that START with the word, so the right stress is chosen and the clip is
    # cut from the start of the audio to the pause after the comma: word only, no
    # "It is ..." before it (Hassan, 2026-12-23: "the pronunciation of the word only").
    # "produce" and "rebel" are said alone (clearest when checked, 2026-12-23).
    "lead": ("v", "Lead, the team."),
    "separate": ("a", "Separate, rooms."), "moderate": ("a", "Moderate, prices."),
    "appropriate": ("a", "Appropriate, clothes."), "approximate": ("a", "Approximate, numbers."),
    "deliberate": ("a", "Deliberate, choices."), "content": ("a", "Content, and happy."),
    "estimate": ("v", "Estimate, the cost."), "associate": ("v", "Associate, with them."),
    "refuse": ("v", "Refuse, the offer."), "resume": ("v", "Resume, the game."),
    "recall": ("v", "Recall, the name."), "insult": ("v", "Insult, nobody."), "suspect": ("v", "Suspect, everyone."),
    "convert": ("v", "Convert, the money."), "increase": ("v", "Increase, the speed."), "decrease": ("v", "Decrease, the speed."),
    "desert": ("n", "Desert, sand."), "object": ("n", "Object, of the game."),
    "contrast": ("n", "Contrast, colors."), "contest": ("n", "Contest, winners."), "contract": ("n", "Contract, terms."),
    "project": ("n", "Project, plans."), "attribute": ("n", "Attribute, values."),
}


def spoken_word(word: str) -> str:
    """What the voice says for a vocabulary word ("Content" -> "content"; names keep capitals)."""
    w = re.sub(r"\s+", " ", (word or "").strip())
    return w.lower() if w[:1].isupper() and w[1:] == w[1:].lower() else w


def word_context(word: str, pos: str | None) -> str | None:
    entry = WORD_CONTEXT.get(spoken_word(word).lower())
    if entry and (pos or "").strip().lower()[:1] == entry[0]:
        return entry[1]
    return None


def word_audio_name(word: str) -> str:
    key = f"{VOICE}|{WORD_RATE}|word|{spoken_word(word)}".encode("utf-8")
    return "w" + hashlib.sha1(key).hexdigest()[:15] + ".mp3"


def word_audio_url(word: str) -> str:
    name = word_audio_name(word)
    return f"{AUDIO_URL}/{name}" if os.path.exists(os.path.join(AUDIO_DIR, name)) else ""


def audio_name(text: str) -> str:
    key = f"{VOICE}|{RATE}|{text}".encode("utf-8")
    return hashlib.sha1(key).hexdigest()[:16] + ".mp3"


def plain(fragment: str) -> str:
    text = htmllib.unescape(_TOKEN.sub("", fragment))
    return re.sub(r"\s+", " ", text).strip()


def _cut_points(text: str) -> list[tuple[int, int]]:
    """(start, end) of the whitespace runs that separate sentences in plain text."""
    cuts = []
    for m in _END.finditer(text):
        ws_start, ws_end = m.span(1)
        nxt = text[ws_end:ws_end + 2]
        if not nxt or not re.match(r"[\"'\u201c\u2018(\[]?[A-Z0-9]", nxt):
            continue  # next word is lower case: not a new sentence ("... said the man.")
        word = re.search(r"([A-Za-z.]+)[.!?]*[\"'\u201d\u2019)\]]*$", text[:m.start(1)])
        if word and word.group(1).rstrip(".").lower() in _ABBREV:
            continue
        # keep a speech tag with its quote: '"Where are you?" Liz asked.'
        if re.search(r"[\"\u201d']$", m.group(0).rstrip()) and _SPEECH_TAG.match(text[ws_end:]):
            continue
        cuts.append((ws_start, ws_end))
    return cuts


def _split_paragraph(inner: str) -> list[str]:
    """Split a paragraph's inner HTML into sentence HTML fragments (tags kept intact)."""
    tokens = _TOKEN.split(inner)
    # plain text with, for each plain char, (token index, char index) and tag depth
    chars, where, depth_at = [], [], []
    depth = 0
    for ti, tok in enumerate(tokens):
        if tok.startswith("<"):
            if tok.startswith("</"):
                depth -= 1
            elif not tok.endswith("/>") and not re.match(r"<(br|img|hr)\b", tok, re.I):
                depth += 1
            continue
        for ci, ch in enumerate(tok):
            chars.append(ch)
            where.append((ti, ci))
            depth_at.append(depth)
    text = "".join(chars)
    # only cut at whitespace outside any inline tag (never split a vocab span)
    cuts = [(a, b) for a, b in _cut_points(text) if all(depth_at[i] == 0 for i in range(a, b))]
    if not cuts:
        return [inner.strip()] if plain(inner) else []

    # rebuild the HTML, closing a sentence at each cut's whitespace
    cut_starts = {where[a]: where[b - 1] for a, b in cuts}
    out, current = [], []
    skip_until = None
    for ti, tok in enumerate(tokens):
        if tok.startswith("<"):
            current.append(tok)
            continue
        buf = []
        for ci, ch in enumerate(tok):
            if skip_until is not None:
                if (ti, ci) == skip_until:
                    skip_until = None
                continue
            if (ti, ci) in cut_starts:
                buf.append("")
                current.append("".join(buf))
                out.append("".join(current))
                current, buf = [], []
                end = cut_starts[(ti, ci)]
                if end != (ti, ci):
                    skip_until = end
                continue
            buf.append(ch)
        current.append("".join(buf))
    out.append("".join(current))
    return [s.strip() for s in out if plain(s)]


def split_story(story_html: str) -> tuple[str, list[str]]:
    """Return (html with each sentence wrapped in <span class="sent">, plain sentence texts).

    Each span carries data-i (its order) and data-text (the plain text to speak) and
    data-audio (the URL of its recording, or "" when none exists yet) and
    data-ar (its Arabic translation, or "").
    """
    sentences: list[str] = []

    def wrap_para(m: re.Match) -> str:
        parts = []
        for frag in _split_paragraph(m.group(2)):
            text = plain(frag)
            name = audio_name(text)
            url = f"{AUDIO_URL}/{name}" if os.path.exists(os.path.join(AUDIO_DIR, name)) else ""
            parts.append(
                f'<span class="sent" data-i="{len(sentences)}" data-audio="{url}" '
                f'data-text="{htmllib.escape(text, quote=True)}" '
                f'data-ar="{htmllib.escape(translate.ar(text), quote=True)}" role="button" tabindex="0">{frag}</span>'
            )
            sentences.append(text)
        return m.group(1) + " ".join(parts) + m.group(3)

    if not _PARA.search(story_html or ""):
        story_html = f"<p>{story_html or ''}</p>"
    return _PARA.sub(wrap_para, story_html), sentences
