// ui344.js - the tokens' menu, choosing, many at once asked twice, the trash, the filters - in a browser.
// node ui344.js SHOTDIR
const { chromium } = require('playwright');
const fs = require('fs');
const { execFileSync } = require('child_process');
const SHOT = process.argv[2] || '/tmp';
const R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || !more ? '' : ' (' + String(more).slice(0, 300) + ')')); }
const seed = s => execFileSync('python3', [__dirname + '/ui_seed.py', s]).toString();
(async () => {
  const b = await chromium.launch();
  seed('up');
  try {
    for (const [lang, width] of [['en', 1600], ['cs', 1600], ['cs', 390]]) {
      const tag = lang + '@' + width + ': ';
      seed('up');
      const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width, height: 1000 }, deviceScaleFactor: width > 500 ? 1 : 2 });
      await ctx.addCookies([{ name: 'otp_lang', value: lang, domain: '127.0.0.1', path: '/' }]);
      const p = await ctx.newPage();
      const errs = [];
      p.on('pageerror', e => errs.push(String(e)));
      await p.goto('https://127.0.0.1/admin/');
      await p.fill('input[autocomplete=username]', 'admin');
      await p.fill('input[type=password]', fs.readFileSync('/home/claude/run/adminpw', 'utf8').trim());
      await p.keyboard.press('Enter');
      await p.waitForTimeout(2500);
      await p.evaluate(async (l) => { await fetch('?api=prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({lang: l})}); }, lang);
      await p.goto('https://127.0.0.1/admin/#tokens');
      await p.reload();
      await p.waitForTimeout(3000);
      await p.fill('#tk-q', 'ui344');
      await p.waitForTimeout(1500);
      const rows = p.locator('#tk-table tbody tr');
      ok(tag + 'the 12 tokens listed', await rows.count() === 12, await rows.count());
      // the filters folded away since 1.0.347: opened first
      if (await p.locator('#tk-fbtn').count() && !(await p.locator('#tk-fbtn.open').count())) { await p.click('#tk-fbtn'); await p.waitForTimeout(800); }
      ok(tag + 'ready-made filters drawn', await p.locator('#tk-picks .tk-chip').count() === 16, await p.locator('#tk-picks .tk-chip').count());
      ok(tag + 'flags on the rows', await p.locator('#tk-table .tk-flag').count() === 5, await p.locator('#tk-table .tk-flag').count());
      if (width > 500) await p.screenshot({ path: SHOT + '/tokens-' + lang + '.png' });
      // the filter: gone from the directory
      await p.locator('#tk-picks .tk-chip[data-pick=dir_missing]').click();
      await p.waitForTimeout(1200);
      ok(tag + 'filter "gone from the directory": one', await rows.count() === 1, await rows.count());
      await p.locator('#tk-picks .tk-chip[data-pick=dir_any]').click();
      await p.waitForTimeout(1200);
      ok(tag + 'filter "anything wrong": four', await rows.count() === 4, await rows.count());
      await p.locator('#tk-picks .tk-chip[data-pick=dir_any]').click();
      await p.waitForTimeout(1200);
      ok(tag + 'filter off again: twelve', await rows.count() === 12, await rows.count());
      // the right button
      await rows.nth(1).click({ button: 'right' });
      await p.waitForTimeout(300);
      const menu = p.locator('.tk-menu');
      ok(tag + 'the menu on the right button', await menu.count() === 1 && await menu.locator('.tk-mi').count() > 10);
      if (width > 500) await p.screenshot({ path: SHOT + '/menu-' + lang + '.png' });
      const box = await menu.count() ? await menu.boundingBox() : null;
      ok(tag + 'the menu inside the window', box && box.x >= 0 && box.y >= 0 && box.x + box.width <= width + 1, JSON.stringify(box));
      await p.keyboard.press('Escape');
      ok(tag + 'Esc closes it', await menu.count() === 0);
      // choose three with shift
      const cbs = p.locator('#tk-table tbody input.tk-cb');
      await cbs.nth(0).click();
      await cbs.nth(2).click({ modifiers: ['Shift'] });
      await p.waitForTimeout(200);
      ok(tag + 'Shift chooses every row between: 3', await p.locator('#tk-table tbody tr.tk-on').count() === 3);
      ok(tag + 'the bar says 3', (await p.locator('#tk-selbar .tk-sb-count').innerText()).includes('3'));
      if (width > 500) await p.screenshot({ path: SHOT + '/chosen-' + lang + '.png' });
      // switch off, asked twice
      await p.locator('#tk-selbar button', { hasText: lang === 'cs' ? 'Vypnout' : 'Switch off' }).first().click();
      await p.waitForTimeout(400);
      ok(tag + 'asked first: step 1', await p.locator('.modal .tk-step.on').innerText().then(t => t.includes('1')));
      if (width > 500) await p.screenshot({ path: SHOT + '/step1-' + lang + '.png' });
      await p.locator('.modal .btn', { hasText: lang === 'cs' ? 'Pokračovat' : 'Continue' }).click();
      await p.waitForTimeout(300);
      ok(tag + 'then once more: step 2', await p.locator('.modal .tk-sure').count() === 1);
      if (width > 500) await p.screenshot({ path: SHOT + '/step2-' + lang + '.png' });
      await p.locator('.modal-foot .btn.danger, #modal-foot .btn.danger').last().click();
      await p.waitForTimeout(2500);
      ok(tag + 'done: 3', (await p.locator('.modal .tk-tiles').first().innerText()).includes('3'));
      await p.locator('#modal-foot .btn').last().click();
      await p.waitForTimeout(1200);
      const off = await p.evaluate(async () => (await (await fetch('?api=tokens&q=ui344&state=disabled')).json()).total);
      ok(tag + 'three switched off', off === 3, off);
      // all the filter finds, then take away: the number typed
      await p.locator('#tk-table thead input.tk-cb-all').click();
      await p.waitForTimeout(300);
      ok(tag + 'the page chosen: 12', (await p.locator('#tk-selbar .tk-sb-count').innerText()).includes('12'));
      await p.locator('#tk-selbar button.danger').click();
      await p.waitForTimeout(400);
      await p.locator('.modal .btn', { hasText: lang === 'cs' ? 'Pokračovat' : 'Continue' }).click();
      await p.waitForTimeout(300);
      const yes = p.locator('#modal-foot .btn.danger').last();
      ok(tag + 'taking away: not until the number is typed', await yes.isDisabled());
      await p.fill('.modal .tk-typed input', '11');
      ok(tag + 'a wrong number: still not', await yes.isDisabled());
      await p.fill('.modal .tk-typed input', '12');
      ok(tag + 'the right number: now', !(await yes.isDisabled()));
      if (width > 500) await p.screenshot({ path: SHOT + '/typed-' + lang + '.png' });
      await yes.click();
      await p.waitForTimeout(3500);
      if (width > 500) await p.screenshot({ path: SHOT + '/done-' + lang + '.png' });
      await p.locator('#modal-foot .btn').last().click();
      await p.waitForTimeout(1500);
      ok(tag + 'all twelve gone from the list', await p.locator('#tk-table tbody tr:not(.empty-row)').count() === 0);
      // the trash
      await p.locator('#tk-trash').click();
      await p.waitForTimeout(1500);
      await p.fill('.modal .tk-tr-bar input[type=search]', 'ui344');
      await p.waitForTimeout(1200);
      const tr = p.locator('.modal .tk-tr-list tbody tr');
      ok(tag + 'the trash holds them', await tr.count() === 12, await tr.count());
      if (width > 500) await p.screenshot({ path: SHOT + '/trash-' + lang + '.png' });
      await tr.nth(0).locator('button').first().click();
      await p.waitForTimeout(400);
      await p.locator('#modal-foot .btn.primary').last().click();
      await p.waitForTimeout(1800);
      ok(tag + 'one put back, the trash still open', await p.locator('.modal .tk-tr-list tbody tr').count() === 11,
         await p.locator('.modal .tk-tr-list tbody tr').count());
      const back = await p.evaluate(async () => (await (await fetch('?api=tokens&q=ui344')).json()).total);
      ok(tag + 'it is in the list again', back === 1, back);
      const scroll = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      ok(tag + 'no horizontal scroll', !scroll);
      ok(tag + 'no error on the page', errs.length === 0, errs.join(' | '));
      if (lang === 'cs' && width > 500) {
        const t = await p.locator('body').innerText();
        ok(tag + 'in Czech', /Odebrané tokeny/.test(t) || /Koš/.test(t), t.slice(0, 200));
      }
      if (width < 500) await p.screenshot({ path: SHOT + '/trash-phone.png' });
      await ctx.close();
    }
  } finally {
    seed('down');
    await b.close();
  }
  console.log('ALL ' + R.filter(Boolean).length + ' / ' + R.length);
  process.exit(R.every(Boolean) ? 0 : 1);
})();
