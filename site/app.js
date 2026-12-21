// Fills the page from data/latest.json, data/history.json, data/examples.json and data/stage2.json.
// Every value from those files goes in as text (textContent or esc()), never as markup.
{
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const fmt = (n) => Number(n).toLocaleString('en-GB');
  const icon = (id) => `<svg class="i" aria-hidden="true"><use href="#i-${id}"/></svg>`;
  const STALE_HOURS = 36;
  const day = (iso) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  const time = (iso) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'UTC' });
  // A date-only string, such as a snapshot date, read as that calendar day in UTC.
  const dateOnly = (d) => day(`${d}T00:00:00Z`);
  const grams = (v) => `${Number(+v.toFixed(v < 1 ? 4 : 2))} g`;
  const kcal = (v) => `${fmt(Math.round(v))} kcal`;

  const regions = document.querySelectorAll('[data-region]');
  const loadStatus = $('load-status');
  setTimeout(() => { if (regions[0].getAttribute('aria-busy') === 'true') loadStatus.textContent = 'Loading the latest run'; }, 100);
  const doneLoading = () => {
    regions.forEach((r) => { r.removeAttribute('aria-busy'); r.removeAttribute('inert'); r.removeAttribute('aria-hidden'); });
    loadStatus.textContent = '';
  };

  const setChip = (kind, ic, text) => {
    $('chip').className = `chip ${kind}`;
    $('chip').innerHTML = `${icon(ic)}<span>${esc(text)}</span>`;
  };

  // Header: freshness, the run's numbers and what changed since the previous run.
  function renderStatus(latest) {
    const m = latest.metrics;
    const exported = m.source.exported_at || `${m.snapshot_date}T00:00:00Z`;
    const ageHours = (Date.now() - Date.parse(exported)) / 36e5;
    const processed = latest.run.status === 'succeeded' ? `, processed at ${time(m.generated_at)} UTC` : '';
    $('updated').textContent = `Open Food Facts export of ${day(exported)}, ${time(exported)} UTC${processed}.`;
    if (latest.run.status === 'failed') {
      setChip('warn', 'alert', 'Latest run failed');
      $('failtext').textContent = `This page shows the last good data, from the export of ${day(exported)}.`;
      $('failbar').hidden = false;
    } else if (ageHours > STALE_HOURS) {
      setChip('warn', 'clock', 'Out of date');
      $('updated').textContent += ` That is more than ${STALE_HOURS} hours ago.`;
    } else {
      setChip('ok', 'check', 'Fresh');
    }

    const n = m.numbers;
    $('f-checked').textContent = fmt(n.checked);
    $('f-checked-t').textContent = `products checked, of ${fmt(n.products)} sold in the three countries`;
    $('f-flagged').textContent = fmt(n.flagged);
    $('f-flagged-t').textContent = `entries contradict themselves, ${(n.flagged / n.checked * 100).toFixed(1)}%`;
    $('f-tagged').textContent = fmt(n.tagged_by_off);
    $('f-untagged').textContent = fmt(n.flagged - n.tagged_by_off);

    const s = m.since_previous;
    $('since').textContent = !s
      ? 'Change since the previous run appears after the second daily run.'
      : s.new === 0
        ? `No new contradictions since the export of ${dateOnly(s.previous_snapshot_date)}; ${fmt(s.fixed)} fixed in Open Food Facts.`
        : `Since the export of ${dateOnly(s.previous_snapshot_date)}: ${fmt(s.new)} new contradictions, ${fmt(s.fixed)} fixed in Open Food Facts.`;
  }

  // Bars: which checks fail most, how many Open Food Facts already tags, and the countries.
  const SUBJECT = {
    energy: 'Energy that does not add up',
    total_over_105: 'A total over 105 g per 100 g',
    sugars_over_carbohydrates: 'More sugars than carbohydrate',
    saturated_over_fat: 'More saturated fat than fat',
  };
  const SHARE_WORDS = [[0, 'none'], [0.1, 'one in ten'], [0.2, 'one in five'], [0.25, 'one in four'], [1 / 3, 'one in three'],
    [0.4, 'two in five'], [0.5, 'half'], [0.6, 'three in five'], [2 / 3, 'two in three'], [0.75, 'three in four'],
    [0.8, 'four in five'], [0.9, 'nine in ten'], [1, 'all']];
  const shareWords = (x) => SHARE_WORDS.reduce((best, w) => (Math.abs(w[0] - x) < Math.abs(best[0] - x) ? w : best))[1];

  function renderChecks(m) {
    const checks = m.numbers.checks;
    const top = checks.reduce((a, b) => (b.flagged > a.flagged ? b : a));
    $('checks-h').textContent = `${SUBJECT[top.id] || top.title} is the most common contradiction, and Open Food Facts already tags ${shareWords(top.tagged_by_off / Math.max(top.flagged, 1))} of them`;
    const max = Math.max(...checks.map((c) => c.flagged), 1);
    $('bars-checks').innerHTML = checks.map((c) => `<li><span class="lab">${esc(c.title)}</span><div class="row">
      <div class="track" style="width:${Math.max(c.flagged / max * 78, 1.5)}%"><s class="a" style="flex:${c.tagged_by_off}"></s><s class="b" style="flex:${c.flagged - c.tagged_by_off}"></s></div>
      <span class="n"><b>${fmt(c.flagged)}</b>, ${fmt(c.tagged_by_off)} tagged</span></div></li>`).join('');

    const NAMES = { DE: 'Germany', NL: 'Netherlands', PL: 'Poland' };
    const shares = m.numbers.countries.map((c) => ({ ...c, share: c.checked ? c.flagged / c.checked * 100 : 0 }))
      .sort((a, b) => b.share - a.share);
    const smax = Math.max(...shares.map((c) => c.share), 0.1);
    $('bars-country').innerHTML = shares.map((c) => `<li><span class="lab">${esc(NAMES[c.country] || c.country)}</span><div class="row">
      <div class="track" style="width:${c.share / smax * 60}%"><s class="a" style="flex:1"></s></div>
      <span class="n"><b>${c.share.toFixed(1)}%</b>, ${fmt(c.flagged)} of ${fmt(c.checked)}</span></div></li>`).join('');
  }

  // Stage 2: the hand check of a frozen sample of flags, from data/stage2.json.
  const pc = (v) => Math.round(v * 100);
  const signed = (v) => (v < 0 ? `−${-v}` : `${v}`);
  const REVIEW_DIR = 'https://github.com/Pawel-Kaminski-Work/label-truth/tree/main/review';
  function ciCell(m, count, key) {
    const [lo, hi] = m.interval.map(pc);
    const p = pc(m.share);
    const counted = count ? `${count.errors} of ${count.judged}, ` : '';
    return `<td${key ? ' class="key"' : ''}><span class="ci"><b>${p}%</b><span class="r">${counted}<span class="nw">interval ${lo}–${hi}%</span></span>
      <i style="--lo:${lo};--hi:${hi};--p:${p}" aria-hidden="true"></i></span></td>`;
  }
  // "The rules are ahead by 30 points (95% interval 6 to 50)" or "a gap this sample does not settle".
  function gap(c, a, b) {
    const [lo, hi] = c.interval.map(pc);
    if (!c.settled) return `${a} and ${b} are ${Math.abs(pc(c.difference))} points apart, a gap this sample does not settle (95% interval ${signed(lo)} to ${signed(hi)})`;
    return c.difference > 0
      ? `${a} are ahead by ${pc(c.difference)} points (95% interval ${lo} to ${hi})`
      : `${b} are ahead by ${-pc(c.difference)} points (95% interval ${-hi} to ${-lo})`;
  }

  function renderStage2(r) {
    const L = r.lists, n = r.verdicts, total = n.error + n.match + n.unsure;
    const row = (name, label, sub, cls = '') => `<tr${cls ? ` class="${cls}"` : ''}><th scope="row">${label}<small>${sub}</small></th>
      ${ciCell(L[name].value, { errors: L[name].value.errors, judged: L[name].judged })}${ciCell(L[name].product, { errors: L[name].product.errors, judged: L[name].judged })}</tr>`;
    const judged = (name) => `${L[name].judged} judged, ${L[name].unsure} could not be`;
    $('s2-rows').innerHTML = `<tr class="lead-row"><th scope="row">Stage 1 rules<small>both lists, weighted by size</small></th>${ciCell(r.rules.value, null, true)}${ciCell(r.rules.product, null)}</tr>
      ${row('rules_untagged', 'not tagged by Open Food Facts', judged('rules_untagged'), 'sub')}
      ${row('rules_tagged', 'tagged by Open Food Facts', judged('rules_tagged'), 'sub')}
      ${row('model', 'Model', judged('model'))}
      ${row('median', 'Category median', judged('median'))}`;

    $('s2-lead').textContent = `${total} flagged products from the Open Food Facts export of ${dateOnly(r.snapshot_date)}, drawn at random from four lists and judged against the label photo without knowing which list each came from: ${n.error} with a wrong value, ${n.match} matching the label, ${n.unsure} that could not be judged.`;

    const mr = r.comparisons.model_vs_rules, mm = r.comparisons.model_vs_median;
    $('s2-win').textContent = `When a stage 1 rule flags an entry, a value the rule computes with is wrong in ${pc(r.rules.value.share)}% of cases; `
      + `when the model flags one, the value it points at is wrong in ${pc(L.model.value.share)}%. `
      + `${gap(mr.value, 'The model', 'the rules').replace(/^t/, 'T')}.`;
    $('s2-open').textContent = `Counting a wrong value anywhere in the entry, ${gap(mr.product, 'the model', 'the rules')}. `
      + `Against the category-median rule, ${gap(mm.value, 'the model', 'the median rule')}.`;

    const u = L.rules_untagged, t = L.rules_tagged;
    $('s2-untagged').textContent = `${u.product.errors} of ${u.judged} judged had a wrong value somewhere in the entry, ${pc(u.product.share)}% (95% interval ${pc(u.product.interval[0])}–${pc(u.product.interval[1])}%). Of the flags Open Food Facts tags, ${t.product.errors} of ${t.judged}.`;
    $('f-untagged-t').textContent = `of them not tagged. A hand check found a wrong value in ${u.product.errors} of ${u.judged}`;

    const w = r.rules.weights;
    $('s2-note').innerHTML = `Each list is a random draw of ${esc(L.model.drawn)} among its flags with a nutrition photo. `
      + `Products that could not be judged (no readable label, or the label of another version) are left out of every share. `
      + `The rules weigh their two lists by size: ${fmt(w.rules_untagged)} untagged and ${fmt(w.rules_tagged)} tagged flags with a photo. `
      + `Intervals: Wilson for one list, Agresti–Caffo for the weighted rules and the differences. `
      + (r.corrections ? `${r.corrections === 1 ? 'One verdict was' : `${esc(r.corrections)} verdicts were`} corrected by the reviewer after the review; the export and the correction are both kept. ` : '')
      + `<a href="${REVIEW_DIR}">Verdicts, lists and scoring code</a>`;
  }

  // One product at a time: the entry as a nutrition table beside the label photo.
  const ROWS = [['energy_kcal', 'Energy', kcal], ['fat', 'Fat', grams], ['saturated_fat', 'of which saturates', grams, true],
    ['carbohydrates', 'Carbohydrate', grams], ['sugars', 'of which sugars', grams, true], ['fiber', 'Fibre', grams],
    ['proteins', 'Protein', grams], ['salt', 'Salt', grams]];
  const FLAGGED_FIELDS = {
    energy: { energy_kcal: 'contradicts fat, carbohydrate and protein' },
    total_over_105: { fat: 'part of a total over 105 g', carbohydrates: 'part of a total over 105 g', proteins: 'part of a total over 105 g' },
    sugars_over_carbohydrates: { carbohydrates: 'less than its sugars', sugars: 'more than carbohydrate' },
    saturated_over_fat: { fat: 'less than its saturates', saturated_fat: 'more than fat' },
  };
  const COUNTRY_NAMES = { DE: 'Germany', NL: 'the Netherlands', PL: 'Poland' };
  const list = (xs) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs.at(-1)}`);

  function ruleText(f) {
    if (f.check === 'energy') {
      const times = f.value / f.expected;
      const ratio = times >= 1.5 || times <= 0.67 ? `, ${times >= 1 ? `${Number(times.toFixed(1))} times as much` : `${Math.round(times * 100)}% of that`}` : '';
      return `Fat, carbohydrate, fibre and protein give ${kcal(f.expected)}. The entry says ${kcal(f.value)}${ratio}.`;
    }
    if (f.check === 'sugars_over_carbohydrates') return `Sugars are part of carbohydrate, so they cannot be higher. The entry has ${grams(f.value)} of sugars in ${grams(f.expected)} of carbohydrate.`;
    if (f.check === 'saturated_over_fat') return `Saturated fat is part of fat, so it cannot be higher. The entry has ${grams(f.value)} of saturates in ${grams(f.expected)} of fat.`;
    return `The nutrients add up to ${grams(f.value)} in 100 g of product.`;
  }

  let examples = [];
  let cur = 0;
  function showProduct(i) {
    if (!examples.length) return;
    cur = (i + examples.length) % examples.length;
    const p = examples[cur];
    const flagged = Object.assign({}, ...p.findings.map((f) => FLAGGED_FIELDS[f.check] || {}));
    $('p-name').textContent = p.product_name || p.code;
    $('p-meta').textContent = `${p.brands ? `${p.brands}, ` : ''}sold in ${list(p.countries.map((c) => COUNTRY_NAMES[c] || c))}`;
    $('p-rows').innerHTML = ROWS.filter(([key]) => p[key] !== null && p[key] !== undefined).map(([key, name, unit, sub]) => {
      const value = unit(p[key]);
      const label = p.label_values[key];
      const differs = label && label !== value;
      const cell = flagged[key] ? `<mark>${icon('flag')} ${esc(value)}</mark>` : differs ? `<span>${icon('eye')} ${esc(value)}</span>` : esc(value);
      const why = differs ? `label: ${label}` : flagged[key] || '';
      return `<tr class="${flagged[key] ? 'flag' : differs ? 'diff' : ''} ${sub ? 'sub' : ''}"><td>${esc(name)}</td><td class="v">${cell}${why ? `<small class="why">${esc(why)}</small>` : ''}</td></tr>`;
    }).join('');

    const img = $('p-img');
    img.width = p.photo_width; img.height = p.photo_height;
    img.src = p.photo_url;
    img.alt = `Nutrition table on the packaging of ${p.product_name || 'the product'}`;
    $('p-frame').querySelectorAll('i').forEach((e) => e.remove());
    const still = p.findings.length > 0;
    img.insertAdjacentHTML('afterend', p.marks.filter((mk) => still || mk.kind !== 'flag').map((mk) =>
      `<i class="${mk.kind === 'differs' ? 'd' : ''}" style="left:${+mk.x}%;top:${+mk.y}%;width:${+mk.w}%;height:${+mk.h}%"></i>`).join(''));
    $('p-link').href = p.product_url;

    $('v-rule').textContent = still ? p.findings.map(ruleText).join(' ')
      : 'The checks no longer flag this entry: it has been corrected in Open Food Facts since it was picked as an example.';
    $('v-label').textContent = still ? `${p.label} ${p.diagnosis}` : p.label;
    const tagged = p.findings.some((f) => f.tagged_by_off);
    $('v-tag').innerHTML = !still ? `${icon('check')} Fixed in Open Food Facts.`
      : tagged ? `${icon('tag')} Open Food Facts tags this entry too.`
        : `${icon('flag')} Open Food Facts does not tag this entry; only these checks report it.`;
    $('count').textContent = `${cur + 1} of ${examples.length}`;
  }

  // Daily runs: a line once there are seven, and a table of the last seven.
  let history = [];
  const svg = $('spark');
  const tip = $('tip');
  const PAD = { l: 12, r: 64, t: 18, b: 28 };
  function drawSpark() {
    const w = svg.clientWidth, h = 220;
    if (history.length < 7 || !w) { svg.innerHTML = ''; return; }
    const xs = history.map((r) => r.flagged), lo = Math.min(...xs) * 0.98, hi = Math.max(...xs) * 1.02;
    const X = (i) => PAD.l + i / (history.length - 1) * (w - PAD.l - PAD.r);
    const Y = (v) => PAD.t + (1 - (v - lo) / (hi - lo || 1)) * (h - PAD.t - PAD.b);
    const last = history.length - 1;
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    svg.innerHTML = `<path d="${history.map((r, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)},${Y(r.flagged).toFixed(1)}`).join('')}" fill="none" stroke="var(--red)" stroke-width="2"/>
      <circle cx="${X(last)}" cy="${Y(xs[last])}" r="5" fill="var(--red)" stroke="var(--bg)" stroke-width="2"/>
      <text x="${X(last) + 10}" y="${Y(xs[last]) + 5}" fill="var(--ink)" font-size="14" font-weight="700">${fmt(xs[last])}</text>
      <text x="${PAD.l}" y="${h - 8}" fill="var(--mute)" font-size="13">${esc(dateOnly(history[0].snapshot_date))}</text>
      <text x="${X(last)}" y="${h - 8}" fill="var(--mute)" font-size="13" text-anchor="end">${esc(dateOnly(history[last].snapshot_date))}</text>
      <line id="hair" y1="${PAD.t}" y2="${h - PAD.b}" stroke="var(--mute)" stroke-width="1" visibility="hidden"/>`;
  }
  svg.addEventListener('pointermove', (e) => {
    if (history.length < 7) return;
    const r = svg.getBoundingClientRect();
    const span = r.width - PAD.l - PAD.r;
    const i = Math.round(Math.min(Math.max((e.clientX - r.left - PAD.l) / span, 0), 1) * (history.length - 1));
    const x = PAD.l + i / (history.length - 1) * span;
    const hair = svg.querySelector('#hair');
    hair.setAttribute('x1', x); hair.setAttribute('x2', x); hair.setAttribute('visibility', 'visible');
    tip.textContent = `${dateOnly(history[i].snapshot_date)}: ${fmt(history[i].flagged)} contradictions`;
    tip.style.display = 'block';
    tip.style.left = `${Math.min(x + 8, r.width - tip.offsetWidth)}px`;
    tip.style.top = '4px';
  });
  svg.addEventListener('pointerleave', () => { tip.style.display = 'none'; svg.querySelector('#hair')?.setAttribute('visibility', 'hidden'); });
  const sparkObserver = new ResizeObserver(drawSpark);
  sparkObserver.observe(svg);

  function renderRuns() {
    $('chart-empty').hidden = history.length >= 7;
    $('chart-day').textContent = `Day ${history.length} of 7`;
    const cell = (v) => (v === null || v === undefined ? '' : fmt(v));
    $('log').innerHTML = history.slice(-7).reverse().map((r) => `<tr><td>${esc(dateOnly(r.snapshot_date))}</td><td>${cell(r.checked)}</td><td>${cell(r.flagged)}</td><td>${cell(r.new)}</td><td>${cell(r.fixed)}</td></tr>`).join('');
    drawSpark();
  }

  function showError() {
    doneLoading();
    $('errorbar').hidden = false;
    setChip('warn', 'alert', 'No data');
    $('updated').textContent = 'The latest numbers could not be loaded.';
    for (const id of ['f-checked', 'f-flagged', 'f-tagged', 'f-untagged']) $(id).textContent = '–';
    $('f-checked-t').textContent = 'products checked';
    $('f-flagged-t').textContent = 'entries contradict themselves';
    $('since').textContent = '';
    for (const id of ['product', 'checks', 'stage2', 'runs']) $(id).hidden = true;
  }

  async function load(name) {
    const response = await fetch(`data/${name}.json`, { cache: 'no-cache' });
    if (!response.ok) throw new Error(`data/${name}.json: HTTP ${response.status}`);
    return response.json();
  }

  $('prev').addEventListener('click', () => showProduct(cur - 1));
  $('next').addEventListener('click', () => showProduct(cur + 1));
  $('product').addEventListener('keydown', (e) => {
    if (e.target.closest('a')) return;
    if (e.key === 'ArrowLeft') showProduct(cur - 1);
    if (e.key === 'ArrowRight') showProduct(cur + 1);
  });

  // The stage 2 result is optional: without it the page simply leaves that section out.
  Promise.all([load('latest'), load('history'), load('examples'), load('stage2').catch(() => null)])
    .then(([latest, runs, picked, stage2]) => {
      if (!latest.metrics) throw new Error('No run has finished yet');
      doneLoading();
      renderStatus(latest);
      renderChecks(latest.metrics);
      $('stage2').hidden = !stage2;
      if (stage2) renderStage2(stage2);
      history = runs;
      renderRuns();
      examples = picked;
      $('product').hidden = examples.length === 0;
      showProduct(0);
    })
    .catch((error) => { console.error(error); showError(); });
}
