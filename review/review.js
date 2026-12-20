// Blind review of a stage 2 sample: one product at a time, the entry beside its label photo.
// Verdicts stay in this browser (localStorage) and leave it only through "Download verdicts".
{
  const $ = (id) => document.getElementById(id);
  const ROWS = [
    ['energy', 'Energy'],
    ['fat', 'Fat'],
    ['saturated_fat', 'of which saturates', 'sub'],
    ['carbohydrates', 'Carbohydrate'],
    ['sugars', 'of which sugars', 'sub'],
    ['fiber', 'Fibre (optional on labels)', 'opt'],
    ['proteins', 'Protein'],
    ['salt', 'Salt'],
  ];
  const VERDICTS = ['error', 'match', 'unsure'];

  const review = window.REVIEW;
  if (!review || !Array.isArray(review.items) || review.items.length === 0) {
    $('progress').textContent = '';
    $('error').textContent = 'The sample did not load. Open index.html from the review folder, next to stage2-sample.js.';
    $('error').hidden = false;
    throw new Error('no sample');
  }

  const key = `label-truth-review/${review.id}`;
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(key) || '{}'); } catch { saved = {}; }
  const store = () => {
    try { localStorage.setItem(key, JSON.stringify(saved)); } catch { /* the download still has them */ }
  };

  const items = review.items;
  let cur = Math.max(0, items.findIndex((it) => !saved[it.code]));
  let differs = new Set();

  const num = (v) => (v === null || v === undefined ? null : Number(v));
  const fmt = (v) => v.toLocaleString('en-GB', { maximumFractionDigits: 3 });
  function shown(values, name) {
    if (name === 'energy') {
      const kcal = num(values.energy_kcal);
      const kj = num(values.energy_kj);
      // Energy is judged in kcal. Some kJ values in the export are computed by Open Food
      // Facts rather than entered, and no method looks at kJ.
      if (kcal !== null) return `${fmt(kcal)} kcal`;
      if (kj !== null) return `${fmt(kj)} kJ, no kcal entered`;
      return null;
    }
    const v = num(values[name]);
    return v === null ? null : `${fmt(v)} g`;
  }

  function render() {
    const done = Object.keys(saved).length;
    $('progress').textContent = `${done} of ${items.length} reviewed. Product ${cur + 1}.`;
    const it = items[cur];
    const mine = saved[it.code];
    differs = new Set(mine ? mine.differs : []);

    $('p-name').textContent = it.name || 'Product without a name';
    $('p-brand').textContent = [it.brands, it.code].filter(Boolean).join(', ');
    $('p-link').href = it.product_url;

    const body = $('rows');
    body.replaceChildren(...ROWS.map(([name, label, kind]) => {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.name = name;
      if (kind) b.classList.add(kind);
      b.setAttribute('aria-pressed', String(differs.has(name)));
      const l = document.createElement('span');
      l.textContent = label;
      const v = document.createElement('b');
      const text = shown(it.values, name);
      v.textContent = text ?? 'not entered';
      if (text === null) v.classList.add('none');
      b.append(l, v);
      b.addEventListener('click', () => {
        differs.has(name) ? differs.delete(name) : differs.add(name);
        b.setAttribute('aria-pressed', String(differs.has(name)));
      });
      td.append(b);
      tr.append(td);
      return tr;
    }));

    for (const b of document.querySelectorAll('[data-verdict]')) {
      b.setAttribute('aria-pressed', String(mine?.verdict === b.dataset.verdict));
    }

    const img = $('photo');
    $('frame').querySelector('.missing')?.remove();
    img.hidden = false;
    img.src = it.photo_url;
    for (const step of [1, 2]) new Image().src = items[(cur + step) % items.length].photo_url;
    $('hint').hidden = true;
  }

  $('photo').addEventListener('error', () => {
    $('photo').hidden = true;
    const p = document.createElement('p');
    p.className = 'missing';
    p.textContent = "The photo did not load. Check the Open Food Facts page, or choose Can't tell.";
    $('frame').append(p);
  });

  function decide(verdict) {
    const it = items[cur];
    if (verdict === 'error' && differs.size === 0) {
      $('hint').hidden = false;
      return;
    }
    if (verdict !== 'error') differs.clear();
    saved[it.code] = { verdict, differs: [...differs], at: new Date().toISOString() };
    store();
    const after = items.findIndex((x, i) => i > cur && !saved[x.code]);
    const before = items.findIndex((x) => !saved[x.code]);
    const nextIndex = after >= 0 ? after : before;
    if (nextIndex < 0) return finish();
    cur = nextIndex;
    render();
  }

  function finish() {
    $('work').hidden = true;
    $('done').hidden = false;
    const counts = Object.fromEntries(VERDICTS.map((v) => [v, 0]));
    for (const s of Object.values(saved)) counts[s.verdict] += 1;
    $('progress').textContent = `${items.length} of ${items.length} reviewed.`;
    $('done-text').textContent = `${counts.error} with an error, ${counts.match} matching the label, ${counts.unsure} that could not be judged. Download the verdicts and add the file to the review folder.`;
  }

  function download() {
    const out = {
      review_id: review.id,
      snapshot_date: review.snapshot_date,
      exported_at: new Date().toISOString(),
      verdicts: items.filter((it) => saved[it.code]).map((it) => ({ code: it.code, ...saved[it.code] })),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], { type: 'application/json' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: `${review.id}-verdicts.json` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function back() {
    if (!$('done').hidden) {
      $('done').hidden = true;
      $('work').hidden = false;
      cur = items.length - 1;
    } else if (cur > 0) {
      cur -= 1;
    }
    render();
  }

  function zoom() {
    const full = $('frame').classList.toggle('full');
    $('zoom').setAttribute('aria-pressed', String(full));
    $('zoom').lastChild.textContent = full ? 'Fit to screen' : 'Full size';
  }

  for (const b of document.querySelectorAll('[data-verdict]')) {
    b.addEventListener('click', () => decide(b.dataset.verdict));
  }
  $('back').addEventListener('click', back);
  $('zoom').addEventListener('click', zoom);
  $('download').addEventListener('click', download);
  $('download2').addEventListener('click', download);

  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (e.key === 'Backspace') { e.preventDefault(); back(); return; }
    if ($('work').hidden) return;
    const i = ['1', '2', '3'].indexOf(e.key);
    if (i >= 0) { e.preventDefault(); decide(VERDICTS[i]); }
    else if (e.key === 'z' || e.key === 'Z') { e.preventDefault(); zoom(); }
  });

  $('work').hidden = false;
  if (Object.keys(saved).length === items.length) finish(); else render();
}
