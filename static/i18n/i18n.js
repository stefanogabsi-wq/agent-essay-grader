/* Interface language. Loaded in <head> before anything else; en.json is the source of every interface string.

   Pages use   I18N.t('desk.approve', {grade: '4.5'})   and in the HTML  data-i18n="key"  (text)
   or          data-i18n-attr="aria-label:key;title:key"  (attributes).

   Language: <html lang="…">, which the server fills from the UI_LANGUAGE setting. If the setting cannot be saved,
   the choice is kept in localStorage ('uiLang') for this browser. A missing file or key falls back to English.

   For translators (de.json, fr.json, it.json: same keys as en.json, only the values change)
   - Keep {placeholders} and <b>, <a href> tags exactly as they are; they may move inside the sentence.
   - Keys ending in _one and _other are the singular and plural of the same sentence, chosen by {n}.
   - "server.*" values are the messages the Python side writes in English. The page recognises the English sentence by
     its en.json value and shows the translation, so if a message changes in Python, change en.json with it.
   - "doc.*" values are the headings of the Word notes, the report and the debate file (written by documents.py in the
     feedback language of the essay).
   - "agents.*" are name tags and boxes on the audit map: at most 14 characters.
   - Not translated: product and company names, student text, AI feedback, and the words of the marking key. */
(() => {
  const LANGS = {en: 'English', de: 'Deutsch', fr: 'Français', it: 'Italiano'};
  // Synchronous on purpose: two small files from this same computer, and the page never flashes in the wrong language.
  const load = lang => {
    try {
      const x = new XMLHttpRequest();
      x.open('GET', `/static/i18n/${lang}.json`, false);
      x.setRequestHeader('Cache-Control', 'no-cache'); // an update of the app must not show old words
      x.send();
      return x.status === 200 ? JSON.parse(x.responseText) : null;
    } catch (e) { return null; }
  };
  const store = v => { try { v ? localStorage.setItem('uiLang', v) : localStorage.removeItem('uiLang'); } catch (e) {} };
  const stored = () => { try { return localStorage.getItem('uiLang'); } catch (e) { return null; } };

  const EN = load('en') || {};
  let dict = EN, lang = 'en', wanted = 'en', plural = new Intl.PluralRules('en');
  const listeners = [];

  function setLang(want) {
    wanted = /^[a-z]{2}$/.test(want || '') ? want : 'en';
    const d = wanted === 'en' ? EN : load(wanted);
    dict = d || EN;
    lang = d ? wanted : 'en';
    plural = new Intl.PluralRules(lang);
    document.documentElement.lang = lang;
  }

  const has = k => k in dict || k in EN;
  const fill = (s, p) => p ? s.replace(/\{(\w+)\}/g, (m, k) => k in p ? String(p[k] ?? '') : m) : s;
  function t(key, params) {
    let k = key;
    if (params && 'n' in params && has(key + '_other')) {
      k = `${key}_${plural.select(Number(params.n))}`;
      if (!has(k)) k = key + '_other';
    }
    return fill(dict[k] ?? EN[k] ?? key, params);
  }

  // Messages written by the server: find the English sentence in en.json, answer with the translated one.
  let exact = null, patterns = null;
  const INNER = ['provider', 'issue']; // placeholders whose content is itself such a message; part names never are
  function index() {
    exact = {}; patterns = [];
    for (const [k, v] of Object.entries(EN)) {
      if (!k.startsWith('server.')) continue;
      if (!/\{\w+\}/.test(v)) { exact[v] = k; continue; }
      const names = [];
      const re = v.split(/(\{\w+\})/).map(x => {
        const m = /^\{(\w+)\}$/.exec(x);
        if (m) { names.push(m[1]); return '([\\s\\S]*?)'; }
        return x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      }).join('');
      patterns.push({k, names, re: new RegExp(`^${re}$`), words: v.replace(/\{\w+\}/g, '').length});
    }
    patterns.sort((a, b) => b.words - a.words); // the most specific sentence wins
  }
  function server(text) {
    const s = String(text ?? '');
    if (dict === EN || !s) return s;
    if (!exact) index();
    if (exact[s]) return t(exact[s]);
    for (const {k, names, re} of patterns) {
      const m = re.exec(s);
      if (m) return t(k, Object.fromEntries(names.map((n, i) => [n, INNER.includes(n) && exact[m[i + 1]] ? t(exact[m[i + 1]]) : m[i + 1]])));
    }
    return s;
  }
  // Display name of an agent the server sent by its English name ('Round table'); part names of the key stay as they are.
  const agentName = name => { const k = Object.keys(EN).find(k => k.startsWith('agents.') && EN[k] === name); return k ? t(k) : name; };

  function apply() {
    document.querySelectorAll('[data-i18n]').forEach(e => { e.textContent = t(e.dataset.i18n); });
    document.querySelectorAll('[data-i18n-attr]').forEach(e => e.dataset.i18nAttr.split(';').forEach(pair => {
      const [attr, key] = pair.split(':');
      e.setAttribute(attr, t(key));
    }));
    document.querySelectorAll('select[data-lang-select]').forEach(s => {
      if (!s.options.length) {
        for (const [code, name] of Object.entries(LANGS)) { const o = new Option(name, code); o.lang = code; s.add(o); }
        s.addEventListener('change', () => choose(s.value));
      }
      s.value = wanted;
    });
  }

  /** Show the page in another language now, without a reload. */
  function use(code) { store(null); setLang(code); apply(); listeners.forEach(f => f()); }
  /** The same, and save it as the app's setting. */
  async function choose(code) {
    let ok = false;
    try {
      ok = (await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                          body: JSON.stringify({ui_language: code})})).ok;
    } catch (e) {}
    use(code);
    if (!ok) store(code);
  }

  setLang(stored() || document.documentElement.lang);
  window.I18N = {t, server, agentName, apply, use, choose, onchange: f => listeners.push(f),
                 get lang() { return lang; }, get wanted() { return wanted; }};
})();
