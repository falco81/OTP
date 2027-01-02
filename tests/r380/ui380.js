const { chromium } = require('playwright');
for (const k of ['HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy']) delete process.env[k];
const fs = require('fs');
let R = []; function ok(w, c, m) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || m === undefined ? '' : ' (' + String(m).slice(0, 300) + ')')); }
(async () => {
  const b = await chromium.launch({ args: ['--no-proxy-server'] });
  const p = await (await b.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1500, height: 1200 } })).newPage();
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('https://127.0.0.1/admin/');
  await p.fill('input[autocomplete=username]', 'admin');
  await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
  await p.goto('https://127.0.0.1/admin/#settings/isemon'); await p.waitForTimeout(2500);
  const kinds = await p.evaluate(() => ['isemon_ca', 'siem_ca', 'acme_ca_pem'].map(k => { const i = document.querySelector('.set-item[data-key="' + k + '"]'); const f = i && i.querySelector('textarea, input'); return k + ':' + (f ? f.tagName : 'none'); }));
  ok('the certificate settings are boxes of many lines: ' + kinds.join(' '), kinds.every(k => /TEXTAREA|none/.test(k)) && kinds.some(k => /TEXTAREA/.test(k)), kinds);
  const ta = await p.$('.set-item[data-key="isemon_ca"] textarea');
  ok('isemon_ca shown with its lines', ta && (await ta.evaluate(e => e.value.split('\n').length)) > 5, ta && await ta.evaluate(e => e.value.slice(0, 80)));
  ok('no script errors', !errs.length, errs);
  console.log('ALL ' + R.filter(x => x).length + ' / ' + R.length); await b.close();
})();
