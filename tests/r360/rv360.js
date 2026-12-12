// rv360.js - 1.0.360: Settings -> High availability -> Snapshots and disk backups, in a browser. The page's
// /api/ha answer is the real one of this (standalone) server made into a two-node cluster's, with each state of
// the card: all well, this node put back, the other node put back, stepped aside, a node of an older version.
// What the buttons send is caught (nothing is changed on the server). PV_SHOTS=dir for the screenshots.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
let STATE = 'ok';
const SENT = [];
const now = () => Date.now() / 1000;
function revertOf(state) {
  const base = {on: true, node: 'otp1', mode: 'warn', g: '5c1e9a0b7d21', s: 1834, loaded: true, aside: false, self: null,
                forks: {}, watching: {otp2: {s: 1829}}, checking: [], chains: {otp2: true}};
  if (state === 'self' || state === 'aside') {
    base.self = {g: base.g, at: now() - 40, how: 'behind', by: 'otp2', seen_s: 1846, here_s: 1818, behind_s: 420, behind_words: '7 min'};
    base.s = 1818;
    if (state === 'aside') { base.mode = 'aside'; base.aside = true; base.self.how = 'told'; }
  }
  if (state === 'peer') {
    base.forks = {otp2: {g: '9f02c4d1e8a7', at: now() - 50, from_s: 1829, to_s: 1801}};
    base.others = {otp2: {at: now() - 45, by: 'otp1', seen_s: 1829, here_s: 1801, behind_s: 420, behind_words: '7 min', aside: false}};
  }
  if (state === 'checking') base.checking = ['peer:otp2'];
  if (state === 'old') { base.chains = {otp2: false}; base.watching = {}; }
  return base;
}
function fake(d) {
  const v = d.version;
  d.mode = 'replicated'; d.node = 'otp1';
  d.nodes = [{name: 'otp1', me: true, alive: true, at: now() - 3, age: 3, address: '10.0.0.11', version: v, radius: ['0.0.0.0:1812']},
             {name: 'otp2', me: false, alive: true, at: now() - 6, age: 6, address: '10.0.0.12', version: v, radius: ['0.0.0.0:1812']}];
  d.replication = {mode: 'replicated', healthy: true, peer: 'otp2', slot: 1, lost: false,
                   incoming: [{name: 'otp_from_2', enabled: true, running: true, last_msg: now() - 2, apply_errors: 0, sync_errors: 0}],
                   outgoing: [{active: true, wal_status: 'reserved', behind: 0}]};
  d.revert = revertOf(STATE);
  return d;
}
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 1100 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.route(u => { try { return new URL(u).searchParams.get('api') === 'ha'; } catch (e) { return false; } }, async route => {
    const req = route.request();
    if (req.method() === 'POST') {
      let body = {}; try { body = JSON.parse(req.postData() || '{}'); } catch (e) { }
      SENT.push(body);
      if (['revert_set_aside', 'revert_forget', 'revert_mode'].includes(body.action)) {
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({message: 'kept - each node follows it within seconds'}) });
      }
      return route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({error: 'not in this test'}) });
    }
    const r = await route.fetch();
    let d = {}; try { d = await r.json(); } catch (e) { }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(fake(d)) });
  });
  await p.route(u => { try { return new URL(u).searchParams.get('api') === 'status'; } catch (e) { return false; } }, async route => {
    const r = await route.fetch();
    let d = {}; try { d = await r.json(); } catch (e) { return route.continue(); }
    if (STATE === 'self' || STATE === 'aside') d.problems = ['this node was put back to an older copy of its disk (a snapshot or a disk backup): at least 7 min of what was written here is missing and the nodes drift apart - rebuild it from otp2: Settings → High availability' + (STATE === 'aside' ? ' (stepped aside meanwhile)' : '')];
    if (STATE === 'peer') d.problems = ['otp2 went back to an older copy of its disk (a snapshot or a disk backup) - rebuild it from this node: on otp2, Settings → High availability'];
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(d) });
  });
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });

  async function show(state, lang) {
    STATE = state;
    await p.goto('https://127.0.0.1/admin/#settings/ha'); await p.reload();
    await p.waitForSelector('#rv-card:not([hidden])', { timeout: 20000 }).catch(() => {});
    await p.waitForTimeout(1500);
  }
  async function shot(name, sel) {
    if (!SHOTS) return;
    const e = sel ? await p.$(sel) : null;
    if (e) await e.screenshot({ path: SHOTS + '/' + name + '.png' });
    else await p.screenshot({ path: SHOTS + '/' + name + '.png' });
  }
  async function press(words) {
    await p.click('#modal button:has-text("' + words + '")'); await p.waitForTimeout(300);
    const sure = await p.$('#modal .sure-strip button.danger');
    if (sure) { await sure.click(); await p.waitForTimeout(300); }
  }
  const txt = s => p.evaluate(q => { const e = document.querySelector(q); return e ? e.innerText : ''; }, s);

  // ---- all well ----------------------------------------------------------------------------------
  await show('ok');
  ok('1 the card is there for two replicating nodes', await p.isVisible('#rv-card'));
  ok('1 all well: says neither node went back, in green', await p.evaluate(() => { const s = document.getElementById('rv-said'); return s.textContent === 'neither node went back' && s.classList.contains('good'); }));
  ok('1 both nodes\' chains as tiles, checked both ways', await p.evaluate(() => document.querySelectorAll('#rv-body .rv-node').length === 2 && /checked both ways/.test(document.querySelector('.rv-link').textContent) && !document.querySelector('.rv-hero')));
  ok('1 the heartbeat counts shown', /1,834|1 834|1834/.test(await txt('#rv-body')) && /1,829|1 829|1829/.test(await txt('#rv-body')), await txt('#rv-body'));
  ok('1 the mode: Warn chosen (as until now)', await p.evaluate(() => { const on = document.querySelector('.rv-mode.on'); return on && /Warn/.test(on.textContent) && on.getAttribute('aria-pressed') === 'true'; }));
  await shot('01-all-well-card', '#rv-card');
  await shot('01-all-well-page');

  // the mode changed: asks first, sends revert_mode aside
  await p.click('.rv-mode:not(.on)'); await p.waitForTimeout(400);
  const asked = await p.evaluate(() => { const m = document.querySelector('#modal'); return m && !m.hidden ? m.innerText : ''; });
  ok('2 Step aside asks first (never both nodes)', /never both/.test(asked), asked);
  await shot('02-mode-confirm');
  await press('Step aside then'); await p.waitForTimeout(800);
  ok('2 ... then sends revert_mode aside', SENT.some(x => x.action === 'revert_mode' && x.mode === 'aside'), SENT);

  // ---- checking (a finding being held) ------------------------------------------------------------
  await show('checking');
  ok('3 a finding held: says checking…, in amber', await p.evaluate(() => { const s = document.getElementById('rv-said'); return s.textContent === 'checking…' && s.classList.contains('warn'); }));

  // ---- this node put back -------------------------------------------------------------------------
  await show('self');
  ok('4 this node put back: the alarm', await p.evaluate(() => document.getElementById('rv-card').classList.contains('rv-alarm') && !!document.querySelector('.rv-hero.crit')));
  const hero = await txt('.rv-hero.crit');
  ok('4 it says what: went back, the numbers, how much is missing', /This node went back in time/.test(hero) && /1,846|1 846|1846/.test(hero) && /1,818|1 818|1818/.test(hero) && /At least 7 min/.test(hero), hero);
  ok('4 the time line: what is here, what is gone', await p.evaluate(() => !!document.querySelector('.rv-tl .rv-tl-kept') && !!document.querySelector('.rv-tl .rv-tl-gone') && /heartbeats 1,819.1,846/.test(document.querySelector('.rv-tl-key.gone').textContent) && /at least 7 min/.test(document.querySelector('.rv-tl-key.gone').textContent)), await txt('.rv-tl'));
  ok('4 the steps and the two buttons', /Rebuild this node from otp2/.test(hero) && /It was not put back/.test(hero) && /otp --ha-compare/.test(hero));
  ok('4 the tile of this node in red, the link apart', await p.evaluate(() => document.querySelector('.rv-node.bad') && document.querySelector('.rv-link.broken')));
  await p.evaluate(() => api('status').then(paintHeader)); await p.waitForTimeout(800);
  ok('4 the problem on top of every page', /put back to an older copy of its disk/.test(await txt('#problems')), await txt('#problems'));
  await shot('03-this-node-put-back-card', '#rv-card');
  await shot('03-this-node-put-back-page');
  // Rebuild opens the rebuild's own question (and nothing is sent unless answered)
  await p.click('.rv-hero .btn.danger'); await p.waitForTimeout(400);
  const rb = await p.evaluate(() => { const m = document.querySelector('#modal'); return m && !m.hidden ? m.innerText : ''; });
  ok('5 Rebuild… opens the rebuild\'s question', /Rebuild this node from the other/.test(rb), rb);
  await p.click('#modal button:has-text("No, leave it")'); await p.waitForTimeout(300);
  ok('5 ... left: nothing sent', !SENT.some(x => x.action === 'resync'));
  // It was not put back: asked twice
  await p.click('.rv-hero .btn:not(.danger)'); await p.waitForTimeout(400);
  const q1 = await p.evaluate(() => document.querySelector('#modal').innerText);
  await shot('04-set-aside-confirm');
  await press('It was not'); await p.waitForTimeout(400);
  const q2 = await p.evaluate(() => document.querySelector('#modal').innerText);
  ok('6 It was not put back… asks twice', /sure that this node was not put back/.test(q1) && /check each other again/.test(q2), [q1, q2]);
  await press('Set it aside'); await p.waitForTimeout(800);
  ok('6 ... then sends revert_set_aside', SENT.some(x => x.action === 'revert_set_aside'), SENT);

  // ---- stepped aside --------------------------------------------------------------------------------
  await show('aside');
  const h2 = await txt('.rv-hero.crit');
  ok('7 stepped aside: said, with who answers RADIUS', /stepped aside: otp2 answers RADIUS/.test(h2) && /said by otp2/.test(h2), h2);
  await shot('05-stepped-aside-card', '#rv-card');

  // ---- the other node put back ------------------------------------------------------------------------
  await show('peer');
  const hp = await txt('.rv-hero.warnish');
  ok('8 the other node put back: its own panel', /otp2 went back to an older copy of its disk/.test(hp) && /1,801|1 801|1801/.test(hp) && /on otp2: Settings/.test(hp), hp);
  ok('8 the header says who', /otp2 went back/.test(await txt('#rv-said')));
  await shot('06-other-node-put-back-card', '#rv-card');
  await p.click('.rv-hero.warnish .btn'); await p.waitForTimeout(400);
  await press('Set it aside'); await p.waitForTimeout(800);
  ok('8 Set aside… sends revert_forget otp2', SENT.some(x => x.action === 'revert_forget' && x.name === 'otp2'), SENT);

  // ---- a node of an older version ----------------------------------------------------------------------
  await show('old');
  ok('9 the other node of a version before 1.0.360: said, not alarmed', /before 1\.0\.360/.test(await txt('#rv-body')) && !(await p.$('.rv-hero')));

  // ---- a reader: sees, cannot change -------------------------------------------------------------------
  const disabled = await p.evaluate(() => { const was = ADMIN; ADMIN = false; drawRevert(HA, false); const d = [...document.querySelectorAll('.rv-mode')].every(b => b.disabled); ADMIN = was; return d; });
  ok('10 not a full administrator: the modes cannot be changed', disabled);

  // ---- a phone ---------------------------------------------------------------------------------------
  await p.setViewportSize({ width: 390, height: 900 });
  await show('self');
  const over = await p.evaluate(() => { const c = document.getElementById('rv-card'); return c.scrollWidth - c.clientWidth; });
  ok('11 on a phone: nothing sticks out of the card', over <= 1, over);
  await shot('07-phone-this-node-put-back', '#rv-card');
  await p.setViewportSize({ width: 1500, height: 1100 });

  // ---- in Czech --------------------------------------------------------------------------------------
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'cs'})}); });
  await show('self');
  await p.waitForTimeout(1200);
  const cs = await txt('#rv-card');
  ok('12 in Czech: the card and its panel', /Snapshoty a zálohy disku/.test(cs) && /Tento uzel se vrátil v čase/.test(cs) && /Nejméně 7 min/.test(cs) && /Varovat/.test(cs) && /do heartbeatu/.test(cs) && /heartbeaty 1.819/.test(cs), cs.slice(0, 600));
  await shot('08-cs-this-node-put-back-card', '#rv-card');
  await show('ok');
  await p.waitForTimeout(1200);
  ok('12 in Czech: all well', /žádný uzel se nevrátil/.test(await txt('#rv-said')), await txt('#rv-said'));
  await shot('09-cs-all-well-card', '#rv-card');
  await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: 'en'})}); });

  ok('13 no script error on the page', !errs.length, errs);
  await b.close();
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
})().catch(e => { console.log('FAIL crashed: ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); process.exit(1); });
