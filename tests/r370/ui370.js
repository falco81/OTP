// ui370.js - 1.0.370 in a browser: Settings -> High availability with a replication that is broken
// (this node's slot, and the other's), one that waits, the other node rebuilt from here (asked, going,
// done, refused); the upgrade band and plan with a node that never began; Settings -> The database with
// the data checksums. The page's answers are this standalone server's made into a cluster's; what the
// buttons send is caught (nothing is changed). PV_SHOTS=dir for screenshots, PV_LANG=cs for Czech.
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const SHOTS = process.env.PV_SHOTS || '';
const LANG = process.env.PV_LANG || 'en';
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }
let STATE = 'ok', NODE = 'otp1', UPST = '', SUMS = 'two-off';
const SENT = [];
const now = () => Date.now() / 1000;
const WHY = 'could not find record for logical decoding: invalid record length at 2/338B54F8: expected at least 24, got 0';
function repOf() {
  const peer = NODE === 'otp1' ? 'otp2' : 'otp1';
  const me = NODE === 'otp1' ? 1 : 2, other = 3 - me;
  const r = {mode: 'replicated', healthy: true, peer: NODE === 'otp1' ? '192.168.42.33' : '192.168.42.32', peer_name: peer, slot: me, lost: false,
             incoming: [{name: 'otp_from_' + other, enabled: true, running: true, last_msg: now() - 2, apply_errors: 0, sync_errors: 0}],
             outgoing: [{name: 'otp_from_' + me, active: true, wal_status: 'reserved', behind: 0, idle_s: 0}], stalled: [], broken: []};
  const b = {slot: 'otp_from_1', at: now() - 27 * 3600, seen: now() - 20, why: WHY, publisher: 'otp1', subscriber: 'otp2'};
  if (STATE === 'broken' || STATE === 'rebuilding' || STATE === 'refused') {
    if (NODE === 'otp1') {
      r.outgoing[0] = {name: 'otp_from_1', active: false, wal_status: 'reserved', behind: 170.9 * 1048576, idle_s: 27 * 3600, broken: b};
      r.stalled = [{dir: 'out', name: 'otp_from_1', broken: true, words: 'what this node writes cannot be read for otp2: ' + WHY}];
    } else {
      r.incoming[0] = {name: 'otp_from_1', enabled: true, running: false, last_msg: null, apply_errors: 16515, sync_errors: 0, broken: b};
      r.stalled = [{dir: 'in', name: 'otp_from_1', broken: true, words: 'what otp1 writes does not come here: ' + WHY}];
    }
    r.broken = r.stalled.slice(); r.healthy = false;
  }
  if (STATE === 'stalled') {
    r.outgoing[0] = {name: 'otp_from_1', active: false, wal_status: 'reserved', behind: 4.2 * 1048576, idle_s: 12 * 60};
    r.stalled = [{dir: 'out', name: 'otp_from_1', words: 'otp2 has not taken what this node writes for 12 min'}];
    r.healthy = false;
  }
  return r;
}
function fake(d) {
  const v = d.version;
  d.mode = 'replicated'; d.node = NODE;
  d.nodes = [{name: 'otp1', me: NODE === 'otp1', alive: true, at: now() - 3, age: 3, address: '192.168.42.32', version: v, radius: ['0.0.0.0:1812']},
             {name: 'otp2', me: NODE === 'otp2', alive: true, at: now() - 6, age: 6, address: '192.168.42.33', version: v, radius: ['0.0.0.0:1812']}];
  d.replication = repOf();
  d.revert = {on: false};
  d.peer_rebuild = STATE === 'rebuilding' ? {ident: 'x', node: 'otp2', state: 'running', at: now() - 4, asked_at: now() - 20, by: 'admin', done: 5, whole: 8, words: 'every row copied from the other node'}
    : STATE === 'done' ? {ident: 'x', node: 'otp2', state: 'done', at: now() - 30, by: 'admin', done: 8, whole: 8, words: 'rebuilt from 192.168.42.32: 23454 row(s)'}
    : STATE === 'refused' ? {ident: 'x', node: 'otp2', state: 'refused', at: now() - 10, by: 'admin', words: 'otp2 takes the rows of otp1 as it should - not rebuilt on a word from there. If it is meant, rebuild it on its own pages.'}
    : null;
  return d;
}
function plan() {
  return {id: 'p1', version: '1.0.370', from: '1.0.369', by: 'admin', at: now() - 1900, state: 'running', downgrade: false, drain_s: 20, ended: 0,
          steps: [{name: 'otp2', state: 'waiting', said: 'the upgrade has not reached otp2: the replication from otp1 to otp2 is broken - stop the upgrade, rebuild otp2 (Settings → High availability), then start it again'},
                  {name: 'otp1', state: 'waiting'}],
          stuck: {node: 'otp2', why: 'the upgrade has not reached otp2: the replication from otp1 to otp2 is broken - stop the upgrade, rebuild otp2 (Settings → High availability), then start it again', for_s: 1900}};
}
function sums() {
  if (SUMS === 'one-off') return {engine: 'postgres', mode: '', checksums: [{name: 'otp1', me: true, on: false, size: 9.1 * 1048576, failures: 0, here: true}]};
  if (SUMS === 'one-on') return {engine: 'postgres', mode: 'replicated', checksums: [{name: 'otp1', me: true, on: true, size: 9.1 * 1048576, failures: 0}, {name: 'otp2', me: false, on: false, size: 9.0 * 1048576, failures: 0}]};
  if (SUMS === 'bad') return {engine: 'postgres', mode: 'replicated', checksums: [{name: 'otp1', me: true, on: true, size: 9.1 * 1048576, failures: 2}, {name: 'otp2', me: false, on: true, size: 9.0 * 1048576, failures: 0}]};
  if (SUMS === 'all-on') return {engine: 'postgres', mode: 'replicated', checksums: [{name: 'otp1', me: true, on: true, size: 9.1 * 1048576, failures: 0}, {name: 'otp2', me: false, on: true, size: 9.0 * 1048576, failures: 0}]};
  return {engine: 'postgres', mode: 'replicated', checksums: [{name: 'otp1', me: true, on: false, size: 9.1 * 1048576, failures: 0}, {name: 'otp2', me: false, on: false, size: 9.0 * 1048576, failures: 0}]};
}
const isApi = (name) => (u) => { try { return new URL(u).searchParams.get('api') === name; } catch (e) { return false; } };
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 1900 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: 'https://127.0.0.1' });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(String(e)));
  await p.route(isApi('ha'), async route => {
    const req = route.request();
    if (req.method() === 'POST') {
      let body = {}; try { body = JSON.parse(req.postData() || '{}'); } catch (e) { }
      SENT.push(body);
      if (body.action === 'rebuild_peer') { STATE = 'rebuilding'; return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({rebuild: {state: 'asked', node: 'otp2', at: now()}}) }); }
      return route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({error: 'not in this test'}) });
    }
    const r = await route.fetch();
    let d = {}; try { d = await r.json(); } catch (e) { }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(fake(d)) });
  });
  await p.route(isApi('status'), async route => {
    const r = await route.fetch();
    let d = {}; try { d = await r.json(); } catch (e) { return route.continue(); }
    if (UPST) d.upgrading = plan();
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(d) });
  });
  await p.route(isApi('upgrade'), async route => {
    if (route.request().method() === 'POST') { SENT.push(JSON.parse(route.request().postData() || '{}')); return route.fulfill({ status: 200, contentType: 'application/json', body: '{"message":"caught"}' }); }
    const r = await route.fetch();
    let d = {}; try { d = await r.json(); } catch (e) { return route.continue(); }
    if (UPST) { d.plan = Object.assign(plan(), {at: now() - 1900}); d.plan.steps.forEach(s => { s.at = s.at || 0; }); }
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(d) });
  });
  await p.route(isApi('dbsums'), route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(sums()) }));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.evaluate(async (lang) => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: lang})}); }, LANG);
  const L = LANG === 'cs';
  async function ha(state, node) {
    STATE = state; NODE = node || 'otp1';
    await p.goto('https://127.0.0.1/admin/#settings/ha'); await p.reload();
    await p.waitForSelector('#ha-rep-card:not([hidden])', { timeout: 20000 }).catch(() => {});
    await p.waitForTimeout(1500);
  }
  async function shot(name, sel) {
    if (!SHOTS) return;
    const e = sel ? await p.$(sel) : null;
    if (e) await e.screenshot({ path: SHOTS + '/' + name + '.png' });
    else await p.screenshot({ path: SHOTS + '/' + name + '.png' });
  }
  const txt = async (sel) => (await p.$(sel)) ? (await p.textContent(sel)) : '';

  // 1. all well: no hero, rows green, the dots move
  await ha('ok');
  ok('healthy: no broken or waiting card', !(await p.$('#ha-rep .rp-hero')));
  ok('healthy: the rows say taken and running', /taken|převzato|přebírá|přijato/i.test(await txt('#ha-rep')), await txt('#ha-rep'));
  await shot('01-healthy', '#ha-rep-card');

  // 2. broken, on the node whose log cannot be read (otp1): its hero, the flow, the button
  await ha('broken', 'otp1');
  const hero = await p.$('#ha-rep .rp-hero.crit');
  ok('broken on otp1: the red card is there', !!hero);
  const ht = await txt('#ha-rep .rp-hero');
  ok('...it names both nodes, by name', /otp1/.test(ht) && /otp2/.test(ht) && !/192\.168\.42\.33 from/.test(ht), ht.slice(0, 300));
  ok('...the flow shows the broken direction red and the other green',
     !!(await p.$('#ha-rep .rp-lane.out.bad')) && !!(await p.$('#ha-rep .rp-lane.in.ok')));
  ok('...it says the other way goes', /otp1 has everything otp2 wrote|otp1 má vše/.test(ht) || L, ht.slice(0, 600));
  ok('...the row says broken', /broken - rebuild the other node|poškozen/i.test(await txt('#ha-rep table')), await txt('#ha-rep table'));
  const btn = await p.$('#rp-rebuild');
  ok('...the button rebuilds otp2 from otp1', btn && /otp2/.test(await btn.textContent()) && /otp1/.test(await btn.textContent()), btn && await btn.textContent());
  ok('...the command to copy is there', /otp --ha-resync --yes/.test(ht));
  await p.click('#ha-rep .rp-said summary').catch(() => {});
  ok('...what PostgreSQL said can be opened', /invalid record length at 2\/338B54F8/.test(await txt('#ha-rep .rp-said')));
  ok('the header says it needs a look', /needs a look|potřeb|pozornost/i.test(await txt('#ha-rep-said')), await txt('#ha-rep-said'));
  await shot('02-broken-here', '#ha-rep-card');
  // the button: asks first, then sends rebuild_peer
  await btn.click(); await p.waitForTimeout(400);
  ok('Rebuild asks first, naming otp2', /otp2/.test(await txt('#modal')), await txt('#modal'));
  await shot('03-rebuild-ask', '#modal');
  const go = await p.$('#modal button.danger:not(.sure-strip button)') || await p.$('#modal .btnrow button.danger');
  if (go) await go.click();
  await p.waitForTimeout(300);
  const sure = await p.$('#modal .sure-strip button.danger');
  if (sure) { await sure.click(); }
  await p.waitForTimeout(2500);
  ok('...it sent action rebuild_peer', SENT.some(s => s.action === 'rebuild_peer'), SENT);
  await p.waitForSelector('#ha-rep .rp-prog.running', { timeout: 8000 }).catch(() => {});
  ok('the progress of the rebuild of otp2 shows', !!(await p.$('#ha-rep .rp-prog.running')), await txt('#ha-rep'));
  ok('...the button is grey while it goes', await p.$eval('#rp-rebuild', e => e.disabled).catch(() => false));
  await shot('04-rebuilding', '#ha-rep-card');
  await ha('done', 'otp1');
  ok('done: no red card, a green note of the rebuild', !(await p.$('#ha-rep .rp-hero')) && !!(await p.$('#ha-rep .rp-prog.done')));
  await shot('05-rebuilt', '#ha-rep-card');
  await ha('refused', 'otp1');
  ok('refused: said plainly', !!(await p.$('#ha-rep .rp-prog.refused')) && /not rebuilt on a word|nepřestaví/i.test(await txt('#ha-rep .rp-prog')) || L, await txt('#ha-rep .rp-prog'));
  await shot('06-refused', '#ha-rep .rp-hero');

  // 3. broken, seen from the node that reads (otp2): "Rebuild this node from otp1"
  await ha('broken', 'otp2');
  const b2 = await p.$('#rp-rebuild');
  ok('broken on otp2: the button rebuilds this node from otp1', b2 && /this node|tento uzel|tohoto/i.test(await b2.textContent()) && /otp1/.test(await b2.textContent()), b2 && await b2.textContent());
  ok('...the incoming lane is the broken one', !!(await p.$('#ha-rep .rp-lane.in.bad')) && !!(await p.$('#ha-rep .rp-lane.out.ok')));
  ok('...the row says broken', /broken - rebuild this node|poškozen/i.test(await txt('#ha-rep table')));
  await shot('07-broken-there', '#ha-rep-card');

  // 4. waiting: amber, no rebuild button
  await ha('stalled', 'otp1');
  ok('waiting: the amber card, no rebuild button', !!(await p.$('#ha-rep .rp-hero.warnish')) && !(await p.$('#rp-rebuild')));
  ok('...the row says for how long', /not taken for 12 min|12 min/.test(await txt('#ha-rep table')), await txt('#ha-rep table'));
  await shot('08-waiting', '#ha-rep-card');

  // 5. the errors' meaning: broken is not "nothing to do"
  const why = await p.evaluate((w) => haErrorWhy('could not receive data from WAL stream: ERROR: could not find record while sending logically-decoded data: invalid record length at 2/338B54F8: expected at least 24, got 0'), WHY);
  ok('Errors - what?: the user\'s error is said BROKEN, not "nothing to do"', /BROKEN|POŠKOZ/i.test(why) && !/Nothing to do/.test(why), why);
  const why2 = await p.evaluate(() => haErrorWhy('could not receive data from WAL stream: server closed the connection unexpectedly'));
  ok('...a passing cut is still "nothing to do"', /Nothing to do|Nic/.test(why2), why2);

  // 6. the upgrade that waits on a node
  UPST = 'stuck'; STATE = 'broken';
  await p.goto('https://127.0.0.1/admin/#settings/upgrade'); await p.reload();
  await p.waitForSelector('#upband:not([hidden]) .upband-stuck', { timeout: 40000 }).catch(() => {}); await p.waitForTimeout(800);
  ok('the band says why otp2 never began', /has not reached otp2|nedostal/.test(await txt('#upband')), await txt('#upband'));
  ok('...with a way to High availability', !!(await p.$('#upband .upband-stuck a[href="#settings/ha"]')));
  ok('the plan card says it too, and that nothing was changed', /otp2/.test(await txt('#up-plan .up-stuck')) && /Nothing was changed|nic nezměnilo/.test(await txt('#up-plan .up-stuck')), await txt('#up-plan'));
  ok('...and Stop it is there', await p.$eval('#up-cancel', e => !e.hidden).catch(() => false));
  await shot('09-upgrade-band', '#upband');
  await shot('10-upgrade-plan', '#up-plan-card');
  UPST = '';

  // 7. the data checksums
  async function db(state) {
    SUMS = state;
    await p.goto('https://127.0.0.1/admin/#settings/db'); await p.reload();
    await p.waitForSelector('#db-sums-card:not([hidden])', { timeout: 15000 }).catch(() => {});
    await p.waitForTimeout(800);
  }
  await db('two-off');
  ok('checksums: the card, two nodes, off', (await p.$$('#db-sums .ds-node.off')).length === 2, await txt('#db-sums'));
  ok('...the steps, one node at a time, and the command', /otp --pg-checksums on --yes/.test(await txt('#db-sums')) && (await p.$$('#db-sums .rv-steps li')).length === 2);
  await p.evaluate(() => { const d = document.querySelector('#db-sums details.ds-how'); if (d) d.open = true; });   // folded since 1.0.371
  const cp = await p.$('#db-sums .after-copy');
  if (cp) { await cp.click(); await p.waitForTimeout(300); }
  const clip = await p.evaluate(() => navigator.clipboard.readText()).catch(() => '');
  ok('...Copy puts the command on the clipboard', clip === 'otp --pg-checksums on --yes', clip);
  await shot('11-checksums-off', '#db-sums-card');
  await db('one-on');
  ok('one on, one off', (await p.$$('#db-sums .ds-node.on')).length === 1 && (await p.$$('#db-sums .ds-node.off')).length === 1);
  await shot('12-checksums-half', '#db-sums-card');
  await db('all-on');
  ok('all on: green, no steps', /on every node|na všech/.test(await txt('#db-sums-said')) && !(await p.$('#db-sums .ds-how')), await txt('#db-sums-said'));
  await shot('13-checksums-on', '#db-sums-card');
  await db('bad');
  ok('a page the storage changed: said red', !!(await p.$('#db-sums .ds-node.bad')) && /damaged|poškoz/i.test(await txt('#db-sums-said')), await txt('#db-sums-said'));
  await shot('14-checksums-damaged', '#db-sums-card');
  await db('one-off');
  ok('a single server: one card, one step', (await p.$$('#db-sums .ds-node')).length === 1 && (await p.$$('#db-sums .rv-steps li')).length === 1);
  await shot('15-checksums-single', '#db-sums-card');

  // 8. a phone
  await p.setViewportSize({ width: 390, height: 900 });
  await ha('broken', 'otp1');
  const wide = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok('a phone: the broken card fits, nothing sideways', wide <= 2, wide);
  const lanes = await p.$eval('#ha-rep .rp-flow', e => getComputedStyle(e).gridTemplateColumns.split(' ').length).catch(() => 0);
  ok('...the flow stacks', lanes === 1, lanes);
  await shot('16-phone-broken', '#ha-rep .rp-hero');
  ok('no script errors', !errs.length, errs);
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length);
  await b.close();
})().catch(e => { console.log('FAIL crashed: ' + e); console.log('ALL ' + R.filter(x => x).length + ' / ' + (R.length + 1)); process.exit(1); });
