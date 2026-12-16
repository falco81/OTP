// ui_helpdesk.js - 1.0.366: Settings -> Helpdesk (Jira) in Chromium, on the installed server.
// The pane in the settings' list for a full administrator; off as it comes (the hero says so);
// every tab drawn, in English and in Czech (no English left), at 1600 and 390 px (no overflow);
// What is sent: 14 categories, the 7 gravest on; the save bar takes a change and puts it back;
// Try the connection against a Jira of the test's own (https, self-signed; its TLS check off in
// the settings tried - nothing kept); no script error anywhere. Saves nothing that stays: the
// settings are put back as they were. PV_SHOTS=dir for screenshots.
//   node ui_helpdesk.js
const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
const https = require('https');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const SHOTS = process.env.PV_SHOTS || '';
const U = 'https://127.0.0.1';
const TOKEN = 'Ui-Jira-Token-' + Date.now();
let R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 400) + ')')); }

// a Jira of the test's own: what Try the connection asks
function fakeJira() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hdjira-'));
  execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1', '-subj', '/CN=127.0.0.1',
    '-keyout', dir + '/k.pem', '-out', dir + '/c.pem'], { stdio: 'ignore' });
  const seen = [];
  const srv = https.createServer({ key: fs.readFileSync(dir + '/k.pem'), cert: fs.readFileSync(dir + '/c.pem') }, (q, s) => {
    seen.push(q.method + ' ' + q.url + ' ' + (q.headers.authorization ? 'auth' : 'no-auth'));
    const j = (code, o) => { s.writeHead(code, { 'Content-Type': 'application/json' }); s.end(JSON.stringify(o)); };
    const want = 'Basic ' + Buffer.from('jan@firm.test:' + TOKEN).toString('base64');
    if (q.headers.authorization !== want) return j(401, { errorMessages: ['not signed in'] });
    if (q.url.startsWith('/rest/api/2/serverInfo')) return j(200, { deploymentType: 'Cloud', version: '1001.0.0', serverTitle: 'Test Jira' });
    if (q.url.startsWith('/rest/api/2/myself')) return j(200, { accountId: 'a-1', displayName: 'otp robot', emailAddress: 'jan@firm.test' });
    if (q.url.startsWith('/rest/servicedeskapi/servicedesk/10/requesttype')) return j(200, { values: [{ id: '25', name: 'Incident' }, { id: '26', name: 'Outage' }], isLastPage: true });
    if (q.url.startsWith('/rest/servicedeskapi/servicedesk')) return j(200, { values: [{ id: '10', projectKey: 'HD', projectName: 'Helpdesk' }], isLastPage: true });
    return j(404, { errorMessages: ['nothing here'] });
  });
  return new Promise(r => srv.listen(0, '127.0.0.1', () => r({ srv, seen, dir, url: 'https://127.0.0.1:' + srv.address().port })));
}

(async () => {
  const J = await fakeJira();
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const errs = [];
  const open = async (lang, width) => {
    const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width, height: width < 500 ? 844 : 1000 }, deviceScaleFactor: SHOTS ? 2 : 1 });
    const p = await ctx.newPage();
    p.on('pageerror', e => errs.push(lang + width + ': ' + String(e)));
    p.on('console', m => { if (m.type() === 'error' && !/favicon|status of 4\d\d/.test(m.text())) errs.push(lang + width + ' console: ' + m.text()); });
    p.on('dialog', async d => { errs.push('browser dialog: ' + d.message()); await d.dismiss(); });
    await p.goto(U + '/admin/');
    await p.fill('input[autocomplete=username]', 'admin');
    await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
    await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
    await p.evaluate(async l => fetch('?api=prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lang: l }) }), lang);
    await p.goto(U + '/admin/#settings/helpdesk'); await p.reload();
    await p.waitForSelector('#hd-host .hd-hero', { timeout: 30000 }); await p.waitForTimeout(600);
    return p;
  };
  const tab = async (p, name) => {
    await p.click('.hd-tab[data-tab="' + name + '"]');
    await p.waitForSelector('.hd-body[data-tab="' + name + '"]', { timeout: 10000 });
    await p.waitForTimeout(400);
  };
  const shot = async (p, n) => { if (SHOTS) await p.screenshot({ path: SHOTS + '/' + n + '.png', fullPage: true }); };
  const overflow = p => p.evaluate(() => {
    const w = document.documentElement.clientWidth, bad = [];
    if (document.documentElement.scrollWidth > w + 1) bad.push('page ' + document.documentElement.scrollWidth + '>' + w);
    document.querySelectorAll('.hd *').forEach(n => {
      const r = n.getBoundingClientRect();
      if (!r.width || n.closest('.hd-tabs')) return;
      if (r.right > w + 1 && bad.length < 8) bad.push((n.id || n.className || n.tagName) + ' ' + Math.round(r.right));
    });
    return bad;
  });
  const english = p => p.evaluate(() => {
    const EN = /(?<!\p{L})(the|of|and|is|for|with|when|what|ticket|tickets|problem|problems|rule|send|sent|raised|waits|every|hour|day|comment|over|back|address|quiet|storm)(?!\p{L})/iu;
    const got = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walk.nextNode())) {
      const t = n.nodeValue.trim(), e = n.parentElement;
      if (!t || !EN.test(t) || !e || !e.closest('.hd, #pane-helpdesk .ctl-head')) continue;
      if (e.closest('[data-no-i18n], .mono, code, pre, script, style, #toast, [hidden], .hd-ticket, input, textarea')) continue;
      const r = e.getBoundingClientRect();
      if (r.width && r.height) got.push(t.slice(0, 100));
    }
    return [...new Set(got)].slice(0, 60);
  });
  const api = (p, body) => p.evaluate(async bd => { const r = await fetch('?api=helpdesk', bd ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(bd) } : {}); return { st: r.status, j: await r.json().catch(() => null) }; }, body);

  let p;
  try {
    p = await open('en', 1600);
    const was = await api(p);
    ok('1 GET ?api=helpdesk (the relay)', was.st === 200 && was.j && was.j.config, was.st);
    const perHour = was.j.config.per_hour;
    // 1 in the list, off as it comes (on this server: as it is)
    const nav = await p.evaluate(() => { const b = document.querySelector('[data-pane=helpdesk]'); return b ? { text: b.textContent.trim(), shown: !!b.offsetParent } : null; });
    ok('1 Helpdesk (Jira) in the settings\' list', nav && nav.shown && /Helpdesk \(Jira\)/.test(nav.text), nav);
    const mode = await p.$eval('#hd-mode .hd-segb.on', x => x.dataset.v).catch(() => '');
    ok('1 the mode shown as kept (' + mode + ')', mode === (was.j.config.on ? (was.j.config.trial ? 'trial' : 'live') : 'off'), mode);
    await shot(p, 'helpdesk-overview-1600-en');
    // 2 every tab
    for (const t of ['overview', 'connection', 'sent', 'routing', 'floods', 'texts', 'log']) {
      await tab(p, t);
      if (t === 'texts') await p.waitForSelector('.hd-ticket-t', { timeout: 15000 }).catch(() => null);
      const n = await p.locator('.hd-body[data-tab="' + t + '"] *').count();
      ok('2 tab ' + t + ' drawn', n > 5, n);
      await shot(p, 'helpdesk-' + t + '-1600-en');
    }
    // 3 What is sent: the gravest on (as it comes)
    await tab(p, 'sent');
    const cats = await p.locator('.hd-cat').count(), on = await p.locator('.hd-cat.on').count();
    ok('3 14 categories', cats === 14, cats);
    const kept = Object.values(was.j.config.categories || {}).filter(c => c.on).length;
    ok('3 the categories on as kept (' + kept + '; as they come: the 7 gravest)', on === kept, on);
    // 4 the save bar: a change, saved, put back
    await tab(p, 'floods');
    const box = p.locator('.hd-body input.hd-num').first();
    const v0 = await box.inputValue();
    await box.fill(String(Number(v0) === 5 ? 4 : 5)); await box.dispatchEvent('change'); await p.waitForTimeout(300);
    ok('4 a change: the save bar', await p.locator('#save-bar.dirty, #save-bar:not([hidden])').count() > 0);
    await p.click('#set-save'); await p.waitForTimeout(1500);
    const mid = await api(p);
    ok('4 saved', mid.st === 200, mid.st);
    await box.fill(v0); await box.dispatchEvent('change'); await p.waitForTimeout(300);
    await p.click('#set-save'); await p.waitForTimeout(1500);
    const back = await api(p);
    ok('4 put back as it was', back.j && back.j.config.per_hour === perHour && JSON.stringify(back.j.config.storm) === JSON.stringify(was.j.config.storm), back.j && back.j.config.per_hour);
    // 5 Try the connection (nothing kept): the steps and the token's mask
    const tried = await api(p, { action: 'try', config: { variant: 'cloud', url: J.url, auth: 'basic', user: 'jan@firm.test', token: TOKEN, verify_tls: false, how: 'request', servicedesk_id: '10', request_type_id: '25' } });
    ok('5 Try the connection: Jira answered, signed in', tried.st === 200 && tried.j.ok, tried.j);
    ok('5 Jira was asked with the token', J.seen.some(s => /serverInfo.* auth$/.test(s)), J.seen);
    const after = await api(p);
    ok('5 nothing kept by trying', JSON.stringify(after.j.config) === JSON.stringify(back.j.config));
    ok('5 the token nowhere in the answers', !JSON.stringify(tried.j).includes(TOKEN) && !JSON.stringify(after.j).includes(TOKEN));
    await p.context().close();
    // 6 Czech and narrow: every tab, no English, no overflow
    for (const [lang, w] of [['cs', 1600], ['cs', 390], ['en', 390]]) {
      const q = await open(lang, w);
      for (const t of ['overview', 'connection', 'sent', 'routing', 'floods', 'texts', 'log']) {
        await tab(q, t);
        if (t === 'texts') await q.waitForSelector('.hd-ticket-t', { timeout: 15000 }).catch(() => null);
        const of = await overflow(q);
        ok('6 ' + t + ' ' + lang + ' ' + w + ': nothing over the edge', !of.length, of);
        if (lang === 'cs') { const en = await english(q); ok('6 ' + t + ' cs ' + w + ': no English left', !en.length, en); }
        await shot(q, 'helpdesk-' + t + '-' + w + '-' + lang);
      }
      await q.context().close();
    }
    const z = await open('en', 1600);
    await z.context().close();
  } catch (e) {
    ok('no exception', false, String(e && e.stack || e));
  }
  ok('no script error on any page', !errs.length, errs);
  await b.close();
  J.srv.close();
  fs.rmSync(J.dir, { recursive: true, force: true });
  console.log('ALL ' + R.filter(Boolean).length + '/' + R.length);
  process.exit(R.every(Boolean) ? 0 : 1);
})();
