// ui_tune.js (r379) - 1.0.379: Read again asks every node at once - the popup shows it asking,
// who answered, the end by itself, a node that does not answer in 30 s; each card says when its
// node worked its settings out. 1.0.378: the test of 1.0.377, and: right after a run a node's plan from
// before it is read again (no stale count, nothing offered), and wal_buffers written with
// shared_buffers is said. 1.0.377 in a browser: Settings -> The database -> Tune, in a cluster: both nodes in
// one popup, each with its machine and its own plan; the order (the VIP holder last), the confirm,
// what is sent, the steps as the node's helper marks them (settings, out of service, VIP moved,
// restarted, replication, back), the next node chained, the page of a node that goes quiet,
// failed, refused (why not), nothing to change, the machines not alike, the fallback for one node
// with a password, a single server as before, a phone. The answers of /api/dbtune are made here;
// what the buttons send is caught (nothing is changed).
// PV_SHOTS=dir for screenshots, PV_LANG=cs for Czech, PV_LOOK=spectro for the Spectro look.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
const LANG = process.env.PV_LANG || 'en';
const LOOK = process.env.PV_LOOK || '';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
const now = () => Date.now() / 1000;
const SENT = [];
let S = {}, DOWN = false, OLD_ASKED = 0, READ_AT = 0, READS = 0;
const GB = 1073741824;
function rows(ram, done) {
  const sb = Math.round(ram / GB * 1024 / 4.9);
  const r = [
    ['shared_buffers', '737MB', sb + 'MB', 1, 'a quarter of the memory: the server’s own cache'],
    ['effective_cache_size', '2211MB', Math.round(sb * 3) + 'MB', 0, 'how much the planner may assume is cached'],
    ['maintenance_work_mem', '64MB', '256MB', 0, 'for VACUUM and building indexes'],
    ['work_mem', '4MB', '16MB', 0, 'for each sort and hash'],
    ['wal_buffers', '16MB', '16MB', 1, 'the write-ahead log’s buffer'],
    ['random_page_cost', '4', '1.1', 0, 'an SSD reads anywhere as fast'],
    ['effective_io_concurrency', '1', '200', 0, 'reads the disk takes at once'],
    ['max_worker_processes', '8', '10', 1, 'one per processor'],
  ];
  return r.map(x => ({name: x[0], now: done ? x[2] : x[1], want: x[2], restart: !!x[3], why: x[4],
    takes: x[3] ? 'at the next start' : 'at once', change: !done && x[1] !== x[2], pending: false, waiting: false}));
}
function plan(ram, cpus, done) {
  return {at: now() - 20, version: '1.0.377', why_not_here: '', ram: ram, avail: ram * 0.6, cpus: cpus, disk: 'ssd',
    pg: 'PostgreSQL 16.16', size: 52 * 1048576, need_facts: false, rows: rows(ram, done), pending: [], error: ''};
}
function nd(name, me, vip, p, extra) {
  const ch = (p.rows || []).filter(r => r.change);
  return Object.assign({name: name, me: me, alive: true, maint: false, vip: vip, plan: p, unknown: false,
    changes: ch.length, restart: ch.some(r => r.restart), why_not: ''}, extra || {});
}
const LINES = ['[ ok ] the settings put in on otp2: shared_buffers, effective_cache_size, work_mem…',
  '[ ok ] otp2: in maintenance', '  the VIP address 192.168.42.30 moved to the other node (3 s)',
  '  PostgreSQL restarted (2 s)', '[ ok ] every setting is in effect', '  the replication goes both ways again',
  '[ ok ] otp2: back in service'];
function state(k) {
  const two = (a, b, extra) => Object.assign({engine: 'postgres', cluster: true, nodes: [a, b], jobs: {}, order: [], both_why_not: '', vip_node: 'otp1', busy: ''}, extra || {});
  const p1 = plan(3.0 * GB, 2), p2 = plan(3.0 * GB, 2);
  if (k === 'ready') return two(nd('otp1', true, true, p1), nd('otp2', false, false, p2), {order: ['otp2', 'otp1']});
  if (k === 'differ') return two(nd('otp1', true, true, p1), nd('otp2', false, false, plan(1.4 * GB, 2)), {order: ['otp2', 'otp1']});
  if (k === 'asked') {
    const d = two(nd('otp1', true, true, p1, {why_not: 'the database server of otp2 is being tuned - one node at a time'}),
      nd('otp2', false, false, p2, {why_not: 'the database server of otp2 is being tuned - one node at a time'}),
      {order: ['otp2', 'otp1'], both_why_not: 'the database server of otp2 is being tuned - one node at a time', busy: 'otp2'});
    d.jobs.otp2 = {state: 'asked', at: now(), by: 'admin (pages, on otp1)', then: ['otp1']};
    return d;
  }
  if (k.startsWith('run')) {
    const marks = {run1: ['set', 'maint'], run2: ['set', 'maint', 'vip', 'restarted']}[k];
    const why = 'the database server of otp2 is being tuned - one node at a time';
    const d = two(nd('otp1', true, false, p1, {why_not: why}), nd('otp2', false, k === 'run1', p2, {maint: true, why_not: why}),
      {order: ['otp2', 'otp1'], both_why_not: why, busy: 'otp2', vip_node: k === 'run1' ? 'otp2' : 'otp1'});
    d.jobs.otp2 = {state: 'running', by: 'admin (pages, on otp1)', began: now() - (k === 'run1' ? 4 : 11), at: now(), marks: marks,
      restart: true, then: ['otp1'], lines: LINES.slice(0, marks.length + 1)};
    return d;
  }
  if (k === 'done-next') {
    const d = two(nd('otp1', true, true, p1), nd('otp2', false, false, plan(3.0 * GB, 2, true)), {order: ['otp1'], busy: ''});
    d.jobs.otp2 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 40, ended: now() - 8, at: now() - 8,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: ['otp1'], chained: false, lines: LINES};
    return d;
  }
  if (k === 'here-run') {
    const why = 'the database server of otp1 is being tuned - one node at a time';
    const d = two(nd('otp1', true, false, p1, {maint: true, why_not: why}), nd('otp2', false, true, plan(3.0 * GB, 2, true)),
      {order: ['otp1'], both_why_not: why, busy: 'otp1', vip_node: 'otp2'});
    d.jobs.otp2 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 90, ended: now() - 50, at: now() - 50,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: ['otp1'], chained: true, lines: LINES};
    d.jobs.otp1 = {state: 'running', by: 'admin (pages, on otp1)', began: now() - 5, at: now(), marks: ['set', 'maint', 'vip'],
      restart: true, then: [], lines: ['[ ok ] the settings put in on otp1', '[ ok ] otp1: in maintenance', '  the VIP address 192.168.42.30 moved to the other node (2 s)']};
    return d;
  }
  if (k === 'settle') {
    /* both just done; otp2's plan (its health row) still from before its run: wal_buffers */
    const old = plan(3.0 * GB, 2, true);
    old.rows = old.rows.map(r => r.name === 'wal_buffers' ? Object.assign({}, r, {now: '11136kB', change: true}) : r);
    old.at = now() - 40;
    const d = two(nd('otp1', true, true, plan(3.0 * GB, 2, true)), nd('otp2', false, false, old, {stale: true}),
      {order: ['otp2'], both_why_not: ''});
    d.jobs.otp2 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 70, ended: now() - 30, at: now() - 30,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: ['otp1'], chained: true, lines: LINES};
    d.jobs.otp1 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 20, ended: now() - 2, at: now() - 2,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: [], lines: LINES};
    return d;
  }
  if (k === 'follows') {
    const p2 = plan(1.4 * GB, 2);
    p2.rows = p2.rows.map(r => r.name === 'wal_buffers' ? Object.assign({}, r, {change: true, follows: 'shared_buffers'}) : r);
    return two(nd('otp1', true, true, plan(1.4 * GB, 2)), nd('otp2', false, false, p2), {order: ['otp2', 'otp1']});
  }
  if (k === 'all-done') {
    const d = two(nd('otp1', true, true, plan(3.0 * GB, 2, true)), nd('otp2', false, false, plan(3.0 * GB, 2, true)),
      {order: [], both_why_not: 'nothing to change on any node'});
    d.jobs.otp2 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 160, ended: now() - 120, at: now() - 120,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: ['otp1'], chained: true, lines: LINES};
    d.jobs.otp1 = {state: 'done', by: 'admin (pages, on otp1)', began: now() - 95, ended: now() - 60, at: now() - 60,
      marks: ['set', 'maint', 'vip', 'restarted', 'repl', 'back'], restart: true, then: [], lines: LINES};
    return d;
  }
  if (k === 'failed') {
    const d = two(nd('otp1', true, true, p1), nd('otp2', false, false, p2), {order: ['otp2', 'otp1']});
    d.jobs.otp2 = {state: 'failed', by: 'admin (pages, on otp1)', began: now() - 120, ended: now() - 50, at: now() - 50,
      marks: ['set', 'maint'], restart: true, then: ['otp1'],
      said: 'the VIP address 192.168.42.30 did not move to the other node in 60 s - PostgreSQL was not restarted; otp2 is back in service and the settings wait for its next start (shared_buffers, max_worker_processes)',
      lines: ['[ ok ] the settings put in on otp2: shared_buffers, effective_cache_size, work_mem', '[ ok ] otp2: in maintenance',
        '[fail] the VIP address 192.168.42.30 did not move to the other node in 60 s - PostgreSQL was not restarted; otp2 is back in service and the settings wait for its next start (shared_buffers, max_worker_processes)']};
    return d;
  }
  if (k === 'blocked') {
    const why = 'the replication between the nodes is broken - rebuild first';
    return two(nd('otp1', true, true, p1, {why_not: why}), nd('otp2', false, false, p2, {why_not: why}), {order: ['otp2', 'otp1'], both_why_not: why});
  }
  if (k === 'unknown') {
    const d = two(nd('otp1', true, true, p1), nd('otp2', false, false, {}, {unknown: true, changes: 0, restart: false,
      why_not: 'otp2 has not said yet what it would change - it does within a few minutes of 1.0.377 there'}),
      {order: ['otp1'], both_why_not: 'otp2 has not said yet what it would change - it does within a few minutes of 1.0.377 there'});
    d.nodes[1].plan = null;
    return d;
  }
  if (k === 'single') return {engine: 'postgres', cluster: false, nodes: [nd('otp1', true, false, p1)], jobs: {}, order: ['otp1'], both_why_not: '', vip_node: '', busy: ''};
  return two(nd('otp1', true, true, p1), nd('otp2', false, false, p2), {order: ['otp2', 'otp1']});
}
const isApi = (name) => (u) => { try { return new URL(u).searchParams.get('api') === name; } catch (e) { return false; } };
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 1300 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.route(isApi('dbtune'), async route => {
    const req = route.request();
    if (req.method() === 'POST') {
      let body = {}; try { body = JSON.parse(req.postData() || '{}'); } catch (e) { }
      SENT.push(body);
      if (body.action === 'read') {
        READS += 1; READ_AT = now();
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({asked_at: READ_AT, message: 'every node asked to read its settings again'}) });
      }
      S = state('asked');
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({message: 'asked - otp2 first, then otp1', order: ['otp2', 'otp1'], id: 'x'}) });
    }
    if (DOWN) return route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"the daemon does not answer"}' });
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(S) });
  });
  /* the popup of before (this test server is SQLite): its plan made here, counted */
  await p.route(isApi('db'), async route => {
    const req = route.request();
    let body = {}; try { body = JSON.parse(req.postData() || '{}'); } catch (e) { }
    if (body.action !== 'tune_plan') return route.continue();
    OLD_ASKED += 1;
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
      words: 'PostgreSQL', version: 'PostgreSQL 16.16', where: '127.0.0.1:5432/otp', size: 52 * 1048576,
      facts: {ram: 3 * GB, avail: 2 * GB, cpus: 2}, items: rows(3 * GB, false).map(r => Object.assign({}, r)), restart: {may: false}}) });
  });
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async (a) => {
    await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({lang: a[0]}, a[1] ? {look: a[1]} : {}))});
  }, [LANG, LOOK]);
  const L = LANG === 'cs';
  async function open(k) {
    S = state(k);
    await p.keyboard.press('Escape').catch(() => {});
    await p.goto('https://127.0.0.1/admin/#settings/db'); await p.reload();
    await p.waitForSelector('#db-tune', { state: 'attached', timeout: 15000 }).catch(() => {});
    await p.waitForTimeout(700);
    /* the button is hidden on this SQLite test server: what it does, done */
    await p.evaluate(() => openTune()).catch(() => {});
    await p.waitForSelector('#tn-host, #modal table', { timeout: 8000 }).catch(() => {});
    await p.waitForTimeout(700);
  }
  async function shot(name, sel) {
    if (process.env.PV_DUMP) {
      const t = await p.evaluate((s) => { const e = document.querySelector('#modal'); return e ? e.innerText : ''; }, sel || '');
      fs.appendFileSync(process.env.PV_DUMP, '### ' + name + '\n' + t + '\n');
    }
    if (!SHOTS) return;
    const e = sel ? await p.$(sel) : null;
    if (e) await e.screenshot({ path: SHOTS + '/' + name + '.png' });
    else await p.screenshot({ path: SHOTS + '/' + name + '.png' });
  }
  const txt = async (sel) => (await p.$(sel)) ? (await p.textContent(sel)) : '';
  const card = async (n) => {
    for (const c of await p.$$('#tn-host .tn-node')) if ((await c.textContent()).includes(n)) return c;
    return null;
  };
  const M = '#modal .modal-box, #modal > div, #modal';

  // 1. a cluster: both nodes in one popup
  await open('ready');
  ok('a cluster: the popup shows both nodes', (await p.$$('#tn-host .tn-node')).length === 2, await txt('#tn-host'));
  const c1 = await card('otp1'), c2 = await card('otp2');
  ok('...each with its machine', /GB|MB/.test(await c1.textContent()) && /GB|MB/.test(await c2.textContent()));
  ok('...this page and the VIP address said on otp1', /this page|tato stránka/i.test(await c1.textContent()) && /VIP/.test(await c1.textContent()), await c1.textContent());
  ok('...how many changes', /8 changes|změn: 8|changes|změn/.test(await c2.textContent()), await c2.textContent());
  ok('...the order: otp2, then otp1 (VIP) last', /otp2[\s\S]*otp1/.test(await txt('#tn-host .tn-chain')) && /VIP/.test(await txt('#tn-host .tn-chip.vip')), await txt('#tn-host .tn-chain'));
  ok('...one button for both, ready', !!(await p.$('#tn-host .tn-bar.ready button.primary:not([disabled])')));
  ok('...a tab per node and the table of the one looked at', (await p.$$('#tn-host .tn-tab')).length === 2 && (await p.$$('#tn-host table.tune-table tbody tr')).length >= 5);
  ok('...the fallback with a password is still there', /password|heslem/i.test(await txt('#modal')));
  ok('...the commands folded', /otp --pg-tune apply --yes/.test(await txt('#tn-host details.ds-how')));
  ok('...no machines-not-alike note (they are alike)', !(await p.$('#tn-host .tn-diff')));
  const boxes = await p.$$eval('#tn-host .tn-grid .tn-node', es => es.map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.height)]; }));
  ok('...the node cards the same size, side by side', boxes.length === 2 && Math.abs(boxes[0][0] - boxes[1][0]) <= 1 && Math.abs(boxes[0][1] - boxes[1][1]) <= 1, JSON.stringify(boxes));
  await shot('01-both-ready', '#modal .modal');
  // the other tab
  await (await p.$$('#tn-host .tn-tab'))[1].click(); await p.waitForTimeout(300);
  ok('a click on the other tab: its table', /otp2/.test(await txt('#tn-host h4')), await txt('#tn-host h4'));

  // 2. confirm, then send
  await p.click('#tn-host .tn-bar button.primary'); await p.waitForTimeout(400);
  const sure = await txt('#tn-host .tn-sure');
  ok('it asks first: the order and what happens on each', /otp2[\s\S]*otp1/.test(sure) && /VIP/.test(sure) && /restart/i.test(sure), sure);
  ok('...otp1 holds the VIP address and this page goes quiet a moment', /quiet|ztichne/i.test(sure), sure);
  await shot('02-confirm', '#modal .modal');
  await p.click('#tn-host .tn-sure button.primary'); await p.waitForTimeout(1500);
  ok('...it sent apply for both (*)', SENT.some(s => s.action === 'apply' && s.node === '*'), SENT);
  ok('asked: the progress says otp2 takes it up', !!(await p.$('#tn-host .tn-job.asked')), await txt('#tn-host'));
  ok('...no buttons to ask again', !(await p.$('#tn-host .tn-bar')) && await p.$$eval('#tn-host .tn-act button', bs => bs.every(x => x.disabled)).catch(() => true));
  await shot('03-asked', '#modal .modal');

  // 3. running
  await open('run1');
  ok('running: settings and out of service done, the VIP step going', (await p.$$('#tn-host .ds-step.done')).length === 2 && (await p.$$('#tn-host .ds-step.now')).length === 1, await txt('#tn-host .ds-steps'));
  ok('...six steps', (await p.$$('#tn-host .ds-step')).length === 6);
  ok('...it says it waits for the VIP address to move to otp1', /VIP/.test(await txt('#tn-host .ds-job-words')) && /otp1/.test(await txt('#tn-host .ds-job-words')), await txt('#tn-host .ds-job-words'));
  ok('...otp2\'s card says being tuned', /Being tuned|Ladí se/.test(await txt('#tn-host .tn-node.tn-going')), await txt('#tn-host .tn-node.tn-going'));
  await shot('04-running-vip', '#modal .modal');
  await open('run2');
  ok('running later: restarted, the replication step going', (await p.$$('#tn-host .ds-step.done')).length === 4, await txt('#tn-host .ds-steps'));
  await p.click('#tn-host .ds-lines summary').catch(() => {});
  ok('...what it says can be opened', /PostgreSQL restarted/.test(await txt('#tn-host .ds-lines')));
  await shot('05-running-repl', '#modal .modal');

  // 4. done, the next one chained
  await open('done-next');
  ok('done: every step, the next node said', !!(await p.$('#tn-host .tn-job.done')) && /otp1/.test(await txt('#tn-host .tn-next')), await txt('#tn-host .tn-job'));
  ok('...otp2 tuned, green', /Tuned|Vyladěno/.test(await txt('#tn-host .tn-node.tn-ok')), await txt('#tn-host .tn-node.tn-ok'));
  await shot('06-done-next', '#modal .modal');

  // 5. this page's node: its daemon restarts the database - said, then on
  await open('here-run');
  DOWN = true;
  await p.waitForSelector('#tn-quiet', { timeout: 9000 }).catch(() => {});
  ok('this node restarting: the popup says so and goes on', !!(await p.$('#tn-quiet')), await txt('#tn-host'));
  await shot('07-quiet', '#modal .modal');
  DOWN = false;
  S = state('all-done');
  await p.waitForSelector('#tn-host .tn-job.done', { timeout: 9000 }).catch(() => {});
  await p.waitForTimeout(500);
  ok('...and back: it carries on by itself', !!(await p.$('#tn-host .tn-job.done')) && !(await p.$('#tn-quiet')), await txt('#tn-host'));
  ok('...both tuned: nothing to change, no button', /Every node is tuned|Každý uzel je vyladěný/.test(await txt('#tn-host .tn-bar')) && !(await p.$('#tn-host .tn-bar button')), await txt('#tn-host .tn-bar'));
  await shot('08-all-done', '#modal .modal');

  // 1.0.378: right after a run, a plan from before it is read again - nothing offered meanwhile
  await open('settle');
  ok('1.0.378: just after a run, "reading every node again"', !!(await p.$('#tn-host .tn-bar.tn-settling')) && /Reading every node again|Po běhu se znovu čtou/.test(await txt('#tn-host .tn-bar')), await txt('#tn-host .tn-bar'));
  ok('...no button to put anything in meanwhile', !(await p.$('#tn-host .tn-bar button')) && !(await p.$('#tn-host .tn-act button')), await txt('#tn-host'));
  const cs2 = await card('otp2');
  ok('...otp2\'s card says it is read again, not "1 change"', /Reading again|Čte se znovu/.test(await cs2.textContent()) && !/1 change|změn: 1|1 změna/.test(await cs2.textContent()), await cs2.textContent());
  ok('...no count on its tab', !(await p.$('#tn-host .tn-tab .tn-count')));
  ok('...the icon turns (not with reduced motion)', !!(await p.$('#tn-host .tn-settling .tn-spin')));
  await shot('15-reading-again', '#modal .modal');
  S = state('all-done');
  await p.waitForFunction(() => !document.querySelector('#tn-host .tn-settling'), null, { timeout: 9000 }).catch(() => {});
  await p.waitForTimeout(400);
  ok('...read again by itself within seconds: every node tuned', !(await p.$('#tn-host .tn-settling')) && /Every node is tuned|Každý uzel je vyladěný/.test(await txt('#tn-host .tn-bar')), await txt('#tn-host .tn-bar'));
  // wal_buffers written with shared_buffers: said in its row
  await open('follows');
  await (await p.$$('#tn-host .tn-tab'))[1].click(); await p.waitForTimeout(300);
  ok('1.0.378: wal_buffers marked "with shared_buffers" in its row', /with shared_buffers|s shared_buffers/.test(await txt('#tn-host table.tune-table')), await txt('#tn-host table.tune-table'));
  await shot('16-wal-with-shared', '#modal .modal');

  // 1.0.379: Read again asks every node at once
  await open('all-done');
  ok('1.0.379: each card says when its node worked its settings out', (await p.$$('#tn-host .tn-node .tn-read')).length === 2 && /worked out|spočítáno/.test(await txt('#tn-host .tn-node .tn-read')), await txt('#tn-host .tn-grid'));
  const fresh = (d, names) => { d.nodes.forEach(n => { if (names.indexOf(n.name) >= 0) n.plan.at = READ_AT + 0.5; }); d.now = now(); return d; };
  const rdBtn = async () => { for (const x of await p.$$('#modal button')) if (/Read again|Přečíst znovu/.test(await x.textContent())) return x; return null; };
  await (await rdBtn()).click();
  await p.waitForTimeout(300);
  S = fresh(state('all-done'), ['otp1']);
  await p.waitForSelector('#tn-host .tn-reading', { timeout: 5000 }).catch(() => {});
  await p.waitForTimeout(1500);
  ok('...the click asks the server (action read)', READS === 1 && SENT.some(b => b.action === 'read'), SENT);
  ok('...a bar "asking every node", a chip per node', !!(await p.$('#tn-host .tn-reading')) && (await p.$$('#tn-host .tn-reading .tn-ask')).length === 2 && /Asking every node|Ptám se všech uzlů/.test(await txt('#tn-host .tn-reading')), await txt('#tn-host .tn-reading'));
  ok('...otp1 answered, otp2 still asked', (await p.$$('#tn-host .tn-ask.got')).length === 1 && /otp1/.test(await txt('#tn-host .tn-ask.got')), await txt('#tn-host .tn-reading'));
  const ca = await card('otp2');
  ok('...otp2\'s card: reading again, works it out now', /Reading again|Čte se znovu/.test(await ca.textContent()) && /works its settings out now|právě si počítá/.test(await ca.textContent()), await ca.textContent());
  ok('...nothing offered meanwhile', !(await p.$('#tn-host .tn-act button')) && !(await p.$('#tn-host .tn-bar.ready')));
  await shot('17-asking', '#modal .modal');
  S = fresh(state('all-done'), ['otp1', 'otp2']);
  await p.waitForFunction(() => !document.querySelector('#tn-host .tn-reading'), null, { timeout: 8000 }).catch(() => {});
  await p.waitForTimeout(300);
  ok('...both answered: the bar goes by itself, "read again just now"', !(await p.$('#tn-host .tn-reading')) && /read again just now|právě načteny znovu/i.test(await p.evaluate(() => document.body.innerText)), await txt('#tn-host .tn-bar'));
  ok('...the cards say it was just now', /worked out \d+ s ago|spočítáno/.test(await txt('#tn-host .tn-grid')), await txt('#tn-host .tn-grid'));
  await shot('18-read-done', '#modal .modal');
  // a node that does not answer
  await (await rdBtn()).click();
  await p.waitForTimeout(300);
  S = fresh(state('all-done'), ['otp1']);
  await p.waitForTimeout(32000);
  ok('...a node that does not answer in 30 s: said, the popup as usual again', !(await p.$('#tn-host .tn-reading')) && /otp2 did not answer within 30 s|otp2 do 30 s neodpověděl/.test(await txt('#tn-host')), await txt('#tn-host'));
  await shot('19-not-answered', '#modal .modal');

  // 6. failed
  await open('failed');
  ok('failed: red, the VIP address did not move, nothing restarted (not "in maintenance")', !!(await p.$('#tn-host .tn-job.failed')) && /VIP/.test(await txt('#tn-host .ds-job-bad')) && /Nothing was restarted|Nic se nerestartovalo/.test(await txt('#tn-host .ds-job-bad')) && !/may still be in maintenance|může být stále v údržbě/.test(await txt('#tn-host .ds-job-bad')), await txt('#tn-host .ds-job-bad'));
  ok('...the step it stopped at is red', (await p.$$('#tn-host .ds-step.bad')).length === 1 && /VIP/.test(await txt('#tn-host .ds-step.bad')), await txt('#tn-host .ds-steps'));
  await shot('09-failed', '#modal .modal');

  // 7. why not
  await open('blocked');
  ok('blocked: the button grey, why said', await p.$eval('#tn-host .tn-bar button', x => x.disabled) && /broken|poškoz/i.test(await txt('#tn-host .tn-why')), await txt('#tn-host .tn-bar'));
  await shot('10-blocked', '#modal .modal');

  // 8. the machines not alike (the otp2 of the screenshot: less memory)
  await open('differ');
  ok('not alike: said, each tuned for its own', !!(await p.$('#tn-host .tn-diff')), await txt('#tn-host'));
  await shot('11-differ', '#modal .modal');

  // 9. a node on an older version: not known yet
  await open('unknown');
  ok('a node not on 1.0.377: not known yet, said why', /not known yet|zatím neznámo/.test(await txt('#tn-host')) && /1\.0\.377/.test(await txt('#tn-host .tn-why')), await txt('#tn-host .tn-bar'));
  await shot('12-unknown', '#modal .modal');

  // 10. one node only: confirm names it, sends it
  await open('ready');
  const only = await (await card('otp2')).$('.tn-act button');
  await only.click(); await p.waitForTimeout(300);
  ok('only otp2: the confirm names it alone', /otp2/.test(await txt('#tn-host .tn-sure')) && !/otp1/.test(await txt('#tn-host .tn-sure ol')), await txt('#tn-host .tn-sure'));
  await p.click('#tn-host .tn-sure button.primary'); await p.waitForTimeout(800);
  ok('...sent for otp2', SENT.some(s => s.action === 'apply' && s.node === 'otp2'), SENT);

  // 11. the fallback: this node only, with a password (the popup as before)
  await open('ready');
  const fb = await p.$$('#modal button');
  for (const x of fb) if (/password|heslem/i.test(await x.textContent())) { await x.click(); break; }
  await p.waitForTimeout(1500);
  ok('the fallback: the popup of before, its own plan asked', !(await p.$('#tn-host')) && OLD_ASKED >= 1 && /for its machine|pro svůj stroj|pro jeho stroj|pro stroj/.test(await txt('#modal')), await txt('#modal'));

  // 12. a single server: as before
  const before = OLD_ASKED;
  await open('single');
  ok('a single server: the popup of before', !(await p.$('#tn-host')) && OLD_ASKED > before && /for its machine|pro svůj stroj|pro jeho stroj|pro stroj/.test(await txt('#modal')), await txt('#modal'));
  await p.keyboard.press('Escape').catch(() => {});

  // 13. a phone
  await p.setViewportSize({ width: 390, height: 1100 });
  await open('run2');
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok('a phone: nothing sideways', wide <= 2, wide);
  await shot('13-phone-running', '#modal .modal');
  await open('ready');
  await shot('14-phone-ready', '#modal .modal');
  ok('no script errors', !errs.length, errs);
  if (LOOK) await p.evaluate(async () => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({look: ''})}); });
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed: ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); process.exit(1); });
