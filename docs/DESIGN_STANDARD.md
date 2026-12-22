# ESL Platform — Design Standard

The bar every page must meet before it ships. Read this before you design or restyle any page.
`docs/Front-end.md` is the general aesthetic guide. This file holds the rules specific to this product.

_Researched 2026-12-23 (sources at the end). Owner: Hassan. Change it only with his OK._

---

## 0. Two rules above all

1. **A redesign changes the look, never the behaviour.** Before restyling a page, list everything it does today: every tap, flip, reveal, toggle, saved setting and separate card. Ship all of it. If a draft moves, merges or removes a feature, say so in words next to the draft and get Hassan's OK first. *(Learned 2026-12-23: the translation card was moved into the word card without asking.)*
2. **Show, then build.** For any new look, show Hassan two or three rendered drafts made with real content. Build only the one he picks.

## 1. Who it is for

- Iraqi adult students, A1–B2, with Arabic as their first language. Mostly on **Android phones**, often on slow data. Some use laptops in class.
- Pages are **study tools**. Use is calm, focused and repeated daily. Calm design beats busy design: lower cognitive load is the 2026 SaaS direction, and the brand already leans that way.

## 2. Brand tokens (keep; extend, do not replace)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#FDFAF4` warm paper | page background (with the light grain) |
| `--text` | `#1A1209` | body text |
| `--muted` | `#6B5E4A` | secondary text (check contrast ≥ 4.5:1 on its background) |
| `--ca` red `#C84830` · `--cb` teal `#1E5C72` · `--cc` purple `#4A3580` · `--cd` green `#2A6B3D` | | accents; one accent leads per component |
| tints | `color-mix(in oklch, var(--c) 12%, white)` | soft panels, chips, selected states |

- Fonts: **Playfair Display** for display only (titles, the word on a card). **Nunito** for UI and English body text. **Noto Sans Arabic** for Arabic (IBM Plex Sans Arabic is an acceptable alternative).
- Radius scale: 8 (chips) · 12 (inputs) · 16 (panels) · 22–26 (cards, sheets) · 999 (pills).
- Shadow scale: rest `0 6px 20px rgb(26 18 9 / .08)`, raised `0 14px 40px rgb(26 18 9 / .12)`, overlay `0 20px 60px rgb(0 0 0 / .25)`. Always add a 1px hairline (`0 0 0 1px rgb(26 18 9 / .05)`).
- Spacing: 4-pt grid (4, 8, 12, 16, 24, 32, 48, 64). No cramming. Generous space is part of the brand.

## 3. Reading (stories, long text)

- Column width **60–70 characters** (`max-width: 66ch`). Never full-bleed body text on desktop.
- Body size `clamp(1.125rem, 1rem + .6vw, 1.375rem)`, line-height **1.7–1.8** (this is for language learners: more air than normal).
- Paragraph spacing ≥ 1em. Left-aligned, never justified.
- Interactive sentences are **inline targets**: they are exempt from the 24px target rule, but give them visible hover/focus states and a clear "active" state.
- The active sentence is shown by **one** strong signal (a tinted background with a soft ring). Do not stack borders, boxes and colours on top of it.
- Vocabulary words stay highlighted, but quieter than the active sentence: tinted text plus underline, not heavy blocks.

## 4. Arabic next to English

- Wrap Arabic in `lang="ar" dir="rtl"`. Use the Arabic font. Set it **~10–15% larger** than the English beside it, with line-height ≥ 1.8.
- Arabic is right-aligned inside its own box. Never let a button overlap Arabic text: reserve the space with padding on the **start side in RTL** (`padding-inline-start`). *(Bug 2026-12-23: the × button covered the start of the Arabic hint.)*
- Machine translations are labelled as help, not as the text. Keep the English visible above its Arabic.

## 5. Interaction rules

- **One tap = one result.** A tap on a control inside a card must not also flip or select the card (stop propagation, or give only the visible face `pointer-events`).
- Targets: **≥ 24×24 CSS px** everywhere (WCAG 2.2 SC 2.5.8). Main actions **≥ 44×44**.
- Toggles that switch a mode on and off are **switches** (with role and `aria-checked`), not raw checkboxes. Speed and other one-of-N choices are **segmented controls**.
- Settings a student changes (speed, repeat mode, translation on) are **remembered** (`localStorage`).
- Overlays: on phones a **bottom sheet** (grab handle *and* a visible close button, never covering the content the student is reading, never stacked). On desktop, an **anchored popover** or an inline panel. Escape closes it, and focus returns to the trigger.
- Audio: the sound control always shows what it is doing (idle / loading / playing / slowed), and tapping the same thing again repeats it.

## 6. Motion

- 150–250 ms ease-out for UI, ≤ 650 ms for card flips. Animate opacity and transform only.
- Respect `prefers-reduced-motion: reduce`: no flips (cross-fade instead), no auto-scroll smoothing.

## 7. Modern CSS we use (Baseline, no build step)

Safe to use freely: CSS variables, `clamp()`, `:has()`, container queries, nesting, `color-mix()`/OKLCH, `:focus-visible`, `dvh` units, `env(safe-area-inset-bottom)` for bottom bars on phones.
Use only with a fallback: view transitions, `@starting-style`, anchor positioning, the `popover` attribute.

## 8. Accessibility

- Text contrast ≥ 4.5:1 (≥ 3:1 for large text and UI borders). Never put white text on light photos without a scrim.
- Every icon-only button has `aria-label`. A live region announces things like "Your turn".
- Full keyboard use: Tab order, Enter/Space on sentences, Escape on overlays, a visible focus ring.

## 9. Performance

- Images `loading="lazy"`, with fixed aspect ratios so nothing jumps. Audio is preloaded one sentence ahead, not the whole story.
- CSS and JS links carry `?v={{ asset_v }}` (already wired), so phones never keep stale styles.

## 10. Ship checklist (every page change)

1. List the page's behaviours before the change and confirm each one still works after it.
2. Playwright run at **1440, 820, 390, 360 and 340 px**: no text overflow, no element overlap, no horizontal scroll.
3. No console errors on any changed page.
4. Tap tests: every control does exactly one thing.
5. Screenshots shown to Hassan, then push only with his OK.

---

### Sources
- WCAG 2.2 SC 2.5.8 Target Size (Minimum): https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum
- WCAG SC 1.4.8 Visual Presentation (line length): https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation
- Chrome modern web guidance, typography: https://developer.chrome.com/docs/modern-web-guidance/guides/visual-design/typography
- NN/g, Bottom sheets: https://www.nngroup.com/articles/bottom-sheet/ · Accidental overlay dismissal: https://www.nngroup.com/articles/accidental-overlay-dismissal/
- Spotify Engineering, Right to Left (Arabic sizing, Noto): https://engineering.atspotify.com/2019/04/right-to-left-the-mirror-world/
- W3C Arabic script gap analysis: https://www.w3.org/TR/alreq-gap/
- Chrome, What's new in web UI (2026): https://developer.chrome.com/blog/new-in-web-ui-io26
- 2026 SaaS UI trends (calm design): https://saasui.design/blog/7-saas-ui-design-trends-2026
- LingQ sentence mode (one sentence + "Translate sentence"): https://forum.lingq.com/t/sentence-mode-how-why-to-use-it/8735
- Readlang glossing (translation shown above the text): https://blog.readlang.com/2015/03/08/new-look-translations.html
