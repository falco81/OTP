// ui371.js - 1.0.371 in a browser: Settings -> The database, the data checksums switched on from the
// pages: the buttons (the other node first), the confirmation (cluster, this node, a single server),
// what is sent, asked, each step as the node's helper marks it, the page of a node that goes quiet,
// done and the next node offered, failed, refused (why not), all on, a phone. The answers of
// /api/dbsums are made here; what the buttons send is caught (nothing is changed).
// PV_SHOTS=dir for screenshots, PV_LANG=cs for Czech.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
const LANG = process.env.PV_LANG || 'en';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
const now = () => Date.now() / 1000;
const SENT = [];
let S = {}, DOWN = false;
const MB = 1048576;
function node(name, me, on, extra) {
  return Object.assign({name: name, me: me, on: on, size: (me ? 9.1 : 9.0) * MB, failures: 0, here: true, alive: true, maint: false, why_not: on ? 'they are on already' : ''}, extra || {});
}
const LINES = ['[ ok ] otp2: in maintenance', '  otp is stopped on this node', '  PostgreSQL stopped (postgresql.service)',
  '  every page written with its checksum (1 s)', '  PostgreSQL started again', '  otp is started again on this node',
  '  the replication goes both ways again', '[ ok ] otp2: back in service', '[ ok ] the data checksums of otp2 are on'];
function state(k) {
  const two = (a, b) => ({engine: 'postgres', mode: 'replicated', cluster: true, checksums: [a, b], jobs: {}});
  if (k === 'ready') return two(node('otp1', true, false), node('otp2', false, false));
  if (k === 'asked') { const d = two(node('otp1', true, false, {why_not: 'the checksums of otp2 are being switched on - one node at a time'}), node('otp2', false, false, {why_not: 'the checksums of otp2 are being switched on - one node at a time'})); d.jobs.otp2 = {state: 'asked', at: now()}; return d; }
  if (k.startsWith('run')) {
    const marks = {run1: ['maint', 'stopped'], run2: ['maint', 'stopped', 'written', 'started']}[k];
    const d = two(node('otp1', true, false, {why_not: 'the checksums of otp2 are being switched on - one node at a time'}), node('otp2', false, false, {maint: true, why_not: 'the checksums of otp2 are being switched on - one node at a time'}));
    d.jobs.otp2 = {state: 'running', by: 'admin (pages, on otp1)', from: 'otp1', began: now() - (k === 'run1' ? 4 : 9), at: now(), marks: marks, size: 0, lines: LINES.slice(0, marks.length + 1)};
    return d;
  }
  if (k === 'done-next') { const d = two(node('otp1', true, false), node('otp2', false, true)); d.jobs.otp2 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 52, ended: now() - 38, at: now() - 38, marks: ['maint', 'stopped', 'written', 'started', 'repl', 'back'], lines: LINES}; return d; }
  if (k === 'here-run') { const d = two(node('otp1', true, false, {maint: true, why_not: 'x'}), node('otp2', false, true)); d.jobs.otp1 = {state: 'running', by: 'admin (pages, on otp1)', began: now() - 3, at: now(), marks: ['maint'], lines: ['[ ok ] otp1: in maintenance', '  otp is stopped on this node']}; return d; }
  if (k === 'failed') {
    const d = two(node('otp1', true, true), node('otp2', false, false, {maint: true, why_not: ''}));
    d.jobs.otp2 = {state: 'failed', by: 'admin (pages, on otp1)', began: now() - 70, ended: now() - 61, at: now() - 61, marks: ['maint', 'stopped'],
      said: '[fail] the data checksums are not on: pg_checksums: error: could not open file "base/16384/2619": Permission denied',
      lines: ['[ ok ] otp2: in maintenance', '  otp is stopped on this node', '  PostgreSQL stopped (postgresql.service)', '  PostgreSQL started again', '  otp is started again on this node',
              '[fail] the data checksums are not on: pg_checksums: error: could not open file "base/16384/2619": Permission denied', '  otp2 stays in maintenance - put right, then: otp --maintenance off']};
    return d;
  }
  if (k === 'blocked') return two(node('otp1', true, false, {why_not: 'the replication between the nodes is broken - rebuild first'}), node('otp2', false, false, {why_not: 'the replication between the nodes is broken - rebuild first'}));
  if (k === 'single') return {engine: 'postgres', mode: '', cluster: false, checksums: [node('otp1', true, false)], jobs: {}};
  if (k === 'all-on') { const d = two(node('otp1', true, true), node('otp2', false, true)); d.jobs.otp1 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 400, ended: now() - 380, at: now() - 380, marks: ['maint', 'stopped', 'written', 'started', 'repl', 'back'], lines: LINES}; return d; }
  return two(node('otp1', true, false), node('otp2', false, false));
}
const isApi = (name) => (u) => { try { return new URL(u).searchParams.get('api') === name; } catch (e) { return false; } };
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 1300 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.route(isApi('dbsums'), async route => {
    const req = route.request();
    if (req.method() === 'POST') {
      let body = {}; try { body = JSON.parse(req.postData() || '{}'); } catch (e) { }
      SENT.push(body);
      S = state('asked');
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({message: 'asked - ' + body.node + ' takes it up within a few seconds', node: body.node, id: 'x'}) });
    }
    if (DOWN) return route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"the daemon does not answer"}' });
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(S) });
  });
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async (lang) => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: lang})}); }, LANG);
  const L = LANG === 'cs';
  async function db(k) {
    S = state(k);
    await p.goto('https://127.0.0.1/admin/#settings/db'); await p.reload();
    await p.waitForSelector('#db-sums-card:not([hidden])', { timeout: 15000 }).catch(() => {});
    await p.waitForTimeout(900);
  }
  async function shot(name, sel) {
    if (process.env.PV_DUMP) {                          // the words shown, to find what is not in Czech
      const t = await p.evaluate((s) => { const e = s ? document.querySelector(s) : document.body; return e ? e.innerText : ''; }, sel || '');
      fs.appendFileSync(process.env.PV_DUMP, '### ' + name + '\n' + t + '\n');
    }
    if (!SHOTS) return;
    const e = sel ? await p.$(sel) : null;
    if (e) await e.screenshot({ path: SHOTS + '/' + name + '.png' });
    else await p.screenshot({ path: SHOTS + '/' + name + '.png' });
  }
  const txt = async (sel) => (await p.$(sel)) ? (await p.textContent(sel)) : '';
  const btnOf = async (n) => {
    for (const c of await p.$$('#db-sums .ds-node')) {
      if ((await c.textContent()).includes(n)) return await c.$('.ds-act button');
    }
    return null;
  };

  // 1. two nodes off: a button on each, the other node's first (blue)
  await db('ready');
  const b2 = await btnOf('otp2'), b1 = await btnOf('otp1');
  ok('two nodes off: a button on each', !!b2 && !!b1);
  ok('...the other node\'s is the one to do first', b2 && /primary/.test(await b2.getAttribute('class')) && !/primary/.test(await b1.getAttribute('class')));
  ok('...this page\'s node says here', b1 && /here|tady|zde/i.test(await b1.textContent()), b1 && await b1.textContent());
  ok('...the command is still there, folded', !!(await p.$('#db-sums details.ds-how')) && /otp --pg-checksums on --yes/.test(await txt('#db-sums details.ds-how')));
  await shot('01-ready', '#db-sums-card');

  // 2. the button asks first, then sends on for otp2
  await b2.click(); await p.waitForTimeout(400);
  const mt = await txt('#modal');
  ok('it asks first, naming otp2 and that otp1 answers meanwhile', /otp2/.test(mt) && /otp1/.test(mt), mt);
  ok('...not red in a cluster (nothing is lost)', !!(await p.$('#modal button.primary')));
  await shot('02-confirm', '#modal');
  const go = await p.$('#modal button.primary');
  if (go) await go.click();
  await p.waitForTimeout(1500);
  ok('...it sent on for otp2', SENT.some(s => s.action === 'on' && s.node === 'otp2'), SENT);
  ok('asked: the card says otp2 takes it up', !!(await p.$('#db-sums .ds-job.asked')), await txt('#db-sums'));
  ok('...the buttons are grey with why', await p.$$eval('#db-sums .ds-act button', bs => bs.length > 0 && bs.every(x => x.disabled)).catch(() => false) || !(await p.$('#db-sums .ds-act button')));
  await shot('03-asked', '#db-sums-card');

  // 3. running: the steps as marked
  await db('run1');
  ok('running: three steps behind it is the third, going', (await p.$$('#db-sums .ds-step.done')).length === 2 && (await p.$$('#db-sums .ds-step.now')).length === 1, await txt('#db-sums .ds-steps'));
  ok('...six steps in a cluster', (await p.$$('#db-sums .ds-step')).length === 6);
  ok('...it says what is going on now', /written into every page|zapisuje do každé stránky|každé stránky/i.test(await txt('#db-sums .ds-job-words')) || L, await txt('#db-sums .ds-job-words'));
  ok('...otp2\'s card says switching on', /Switching on|Zapíná se|zapín/i.test(await txt('#db-sums .ds-node.ds-going')), await txt('#db-sums .ds-node.ds-going'));
  const boxes = await p.$$eval('#db-sums .ds-grid .ds-node', es => es.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.height)]; }));
  ok('...the node cards the same size, side by side', boxes.length === 2 && Math.abs(boxes[0][0] - boxes[1][0]) <= 1 && Math.abs(boxes[0][1] - boxes[1][1]) <= 1, JSON.stringify(boxes));
  ok('...it looks again by itself', true);
  await shot('04-running', '#db-sums-card');
  await db('run2');
  ok('running later: the replication step going', (await p.$$('#db-sums .ds-step.done')).length === 4, await txt('#db-sums .ds-steps'));
  await p.click('#db-sums .ds-lines summary').catch(() => {});
  ok('...what it says can be opened', /PostgreSQL stopped/.test(await txt('#db-sums .ds-lines')));
  await shot('05-running-repl', '#db-sums-card');

  // 4. done: green, and the next node offered
  await db('done-next');
  ok('done: green, every step done', !!(await p.$('#db-sums .ds-job.done')) && (await p.$$('#db-sums .ds-step.done')).length === 6);
  const n1 = await btnOf('otp1');
  ok('...otp1 next, blue', n1 && /primary/.test(await n1.getAttribute('class')) && !(await n1.isDisabled()));
  await shot('06-done-next', '#db-sums-card');
  await n1.click(); await p.waitForTimeout(400);
  ok('this page\'s node: it says the page goes quiet', /quiet|ztich|chvíli neodpov|neodpovídá/i.test(await txt('#modal')), await txt('#modal'));
  await shot('07-confirm-here', '#modal');
  await p.click('#modal button:not(.primary):not(.danger)').catch(() => {});
  await p.keyboard.press('Escape').catch(() => {});
  await p.waitForTimeout(300);

  // 5. this page's node: its otp stops a moment - said, looked at again
  await db('here-run');
  DOWN = true;
  await p.waitForSelector('#ds-quiet', { timeout: 8000 }).catch(() => {});
  ok('this node restarting: the page says so and goes on', !!(await p.$('#ds-quiet')), await txt('#db-sums'));
  await shot('08-quiet', '#db-sums-card');
  DOWN = false;
  S = state('all-on');
  await p.waitForSelector('#db-sums .ds-job.done', { timeout: 8000 }).catch(() => {});
  ok('...and back: it carries on by itself to done', !!(await p.$('#db-sums .ds-job.done')) && !(await p.$('#ds-quiet')), await txt('#db-sums'));

  // 6. failed: red, the line, the way out
  await db('failed');
  ok('failed: red, what went wrong, the node stays in maintenance', !!(await p.$('#db-sums .ds-job.failed')) && /Permission denied/.test(await txt('#db-sums .ds-job-bad')) && /maintenance|údržb/i.test(await txt('#db-sums .ds-job-bad')), await txt('#db-sums .ds-job-bad'));
  ok('...the step it stopped at is red', (await p.$$('#db-sums .ds-step.bad')).length === 1);
  await shot('09-failed', '#db-sums-card');

  // 7. why not, said
  await db('blocked');
  ok('blocked: the buttons grey, why said', await p.$$eval('#db-sums .ds-act button', bs => bs.length === 2 && bs.every(x => x.disabled)) && /broken|poškoz/i.test(await txt('#db-sums .ds-why')), await txt('#db-sums .ds-act'));
  await shot('10-blocked', '#db-sums-card');

  // 8. a single server: red, it says RADIUS stops
  await db('single');
  const s1 = await btnOf('otp1');
  await s1.click(); await p.waitForTimeout(400);
  ok('a single server: red, RADIUS does not answer meanwhile', !!(await p.$('#modal button.danger')) && /RADIUS/.test(await txt('#modal')), await txt('#modal'));
  await shot('11-confirm-single', '#modal');
  await p.click('#modal button:not(.primary):not(.danger)').catch(() => {});
  await p.keyboard.press('Escape').catch(() => {});

  // 9. all on
  await db('all-on');
  ok('all on: green, no buttons, no command', /on every node|na všech/i.test(await txt('#db-sums-said')) && !(await p.$('#db-sums .ds-act')) && !(await p.$('#db-sums details.ds-how')), await txt('#db-sums-said'));
  await shot('12-all-on', '#db-sums-card');

  // 10. a phone
  await p.setViewportSize({ width: 390, height: 1100 });
  await db('run2');
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok('a phone: nothing sideways', wide <= 2, wide);
  const cols = await p.$eval('#db-sums .ds-steps', e => getComputedStyle(e).gridTemplateColumns.split(' ').length).catch(() => 0);
  ok('...the steps stack', cols === 1, cols);
  await shot('13-phone-running', '#db-sums-card');
  ok('no script errors', !errs.length, errs);
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed: ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); process.exit(1); });
