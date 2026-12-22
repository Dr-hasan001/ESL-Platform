// Word pronunciation buttons: <button class="say-btn" data-say="/static/tts/w….mp3" data-text="word">
// First tap plays the recording; tapping the same word again within 4 seconds plays it slower.
// No recording -> the phone's own English voice. Works for buttons added later (event delegation).
(function () {
  const audio = new Audio();
  if ('preservesPitch' in audio) audio.preservesPitch = true;
  let last = { text: null, t: 0, slow: false };
  let voice = null;

  function pickVoice() {
    if (!window.speechSynthesis) return;
    const vs = speechSynthesis.getVoices().filter(v => /^en[-_]/i.test(v.lang));
    for (const p of [/natural/i, /google us english/i, /samantha/i, /aria|jenny|ava/i, /en[-_]us/i, /en[-_]gb/i]) {
      voice = vs.find(v => p.test(v.name) || p.test(v.lang));
      if (voice) break;
    }
    voice = voice || vs[0] || null;
  }
  if (window.speechSynthesis) { pickVoice(); speechSynthesis.onvoiceschanged = pickVoice; }

  function speak(text, slow) {
    if (!window.speechSynthesis) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'en-US'; if (voice) u.voice = voice;
    u.rate = slow ? 0.55 : 0.85;
    speechSynthesis.speak(u);
  }

  function play(btn) {
    const text = btn.dataset.text || '';
    const now = Date.now();
    const slow = last.text === text && now - last.t < 4000 ? !last.slow : false;
    last = { text, t: now, slow };
    document.querySelectorAll('.say-btn.playing').forEach(b => b.classList.remove('playing', 'slow'));
    btn.classList.add('playing');
    btn.classList.toggle('slow', slow);
    const done = () => btn.classList.remove('playing', 'slow');
    const url = btn.dataset.say;
    if (!url) { speak(text, slow); setTimeout(done, 1200); return; }
    if (!audio.src.endsWith(url)) audio.src = url;
    audio.currentTime = 0;
    audio.playbackRate = slow ? 0.7 : 1.0;
    audio.onended = done;
    audio.onerror = () => { speak(text, slow); setTimeout(done, 1200); };
    audio.play().catch(() => { speak(text, slow); setTimeout(done, 1200); });
  }

  // capture phase: the tap must not also flip the card underneath
  document.addEventListener('click', e => {
    const btn = e.target.closest && e.target.closest('.say-btn');
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    play(btn);
  }, true);

  // label: optional text shown beside the speaker ("Listen") so the button cannot be missed
  window.sayButton = function (word, url, extraClass, label) {
    const esc = s => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
    return `<button type="button" class="say-btn ${label ? 'labeled ' : ''}${extraClass || ''}" data-say="${esc(url)}" data-text="${esc(word)}"` +
      ` aria-label="Hear ${esc(word)}" title="Hear it (tap again: slower)">` +
      `<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true"><path d="M3 9v6h4l5 5V4L7 9H3z"/>` +
      `<path class="say-wave" d="M16.5 12A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/>` +
      `<path class="say-wave2" d="M14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z"/></svg>` +
      (label ? `<span class="say-label">${esc(label)}</span>` : '') + `</button>`;
  };

  // ── Translate buttons ─────────────────────────────────────────
  // <button class="tr-btn" data-ar="…"> inside a .tr-host: tap shows / hides the Arabic line
  // right after the host's .tr-anchor (or at the end of the host).
  window.trButton = function (ar) {
    if (!ar) return '';
    const esc = s => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
    return `<button type="button" class="tr-btn" data-ar="${esc(ar)}" aria-expanded="false" title="Arabic translation">` +
      `<span class="tr-ain" aria-hidden="true">ع</span><span class="tr-word">ترجمة</span></button>`;
  };
  document.addEventListener('click', e => {
    const btn = e.target.closest && e.target.closest('.tr-btn');
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    const host = btn.closest('.tr-host') || btn.parentElement;
    let line = host.querySelector(':scope .tr-line');
    if (!line) {
      line = document.createElement('div');
      line.className = 'tr-line';
      line.dir = 'rtl';
      line.lang = 'ar';
      line.textContent = btn.dataset.ar;
      const anchor = host.querySelector('.tr-anchor');
      if (anchor) anchor.insertAdjacentElement('afterend', line); else host.appendChild(line);
      line.hidden = true;
    }
    line.hidden = !line.hidden;
    btn.classList.toggle('on', !line.hidden);
    btn.setAttribute('aria-expanded', String(!line.hidden));
  }, true);

  // ── Full-screen photo (word cards) ─────────────────────────────
  // window.zoomImage(src, caption): tap anywhere, × or Esc closes it.
  let zoomBox = null;
  function closeZoom() { if (zoomBox) { zoomBox.classList.remove('show'); document.body.style.overflow = ''; } }
  window.zoomImage = function (src, caption) {
    if (!zoomBox) {
      zoomBox = document.createElement('div');
      zoomBox.className = 'zoom-box';
      zoomBox.setAttribute('role', 'dialog');
      zoomBox.setAttribute('aria-modal', 'true');
      zoomBox.innerHTML = '<button type="button" class="zoom-x" aria-label="Close picture">×</button>' +
        '<figure><img alt=""><figcaption></figcaption></figure>';
      zoomBox.addEventListener('click', closeZoom);
      document.addEventListener('keydown', e => { if (e.key === 'Escape') closeZoom(); });
      document.body.appendChild(zoomBox);
    }
    zoomBox.querySelector('img').src = src;
    zoomBox.querySelector('img').alt = caption || '';
    zoomBox.querySelector('figcaption').textContent = caption || '';
    zoomBox.classList.add('show');
    document.body.style.overflow = 'hidden';
    zoomBox.querySelector('.zoom-x').focus();
  };
})();
