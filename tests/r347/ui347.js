// ui347.js - Tokens: the filters folded away behind a Filters button (1.0.347), the boxes to choose rows by
// only with them open or while something is chosen, the filter in use said under the bar while folded,
// the choice kept in the browser - in a browser, English and Czech, wide and on a phone.
// node ui347.js SHOTDIR
const { chromium } = require('playwright');
const fs = require('fs');
const { execFileSync } = require('child_process');
const SHOT = process.argv[2] || '/tmp';
const R = [];
function ok(w, c, more) { R.push(!!c); console.log((c ? 'ok   ' : 'FAIL ') + w + (c || more === undefined ? '' : ' (' + String(more).slice(0, 300) + ')')); }
const seed = s => execFileSync('python3', [__dirname + '/../r344/ui_seed.py', s]).toString();
const shown = async (loc) => (await loc.count()) > 0 && await loc.first().isVisible();
(async () => {
  const b = await chromium.launch();
  seed('up');
  try {
    for (const [lang, width] of [['en', 1600], ['cs', 1600], ['cs', 390]]) {
      const tag = lang + '@' + width + ': ';
      const big = width > 500;
      const ctx = await b.newContext({ ignoreHTTPSErrors: true, viewport: { width, height: 1000 }, deviceScaleFactor: big ? 1 : 2 });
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
      await p.evaluate(() => { try { localStorage.removeItem('otp-tk-filters'); } catch (e) { } });
      await p.reload();
      await p.waitForTimeout(3000);
      await p.fill('#tk-q', 'ui344');
      await p.waitForTimeout(1500);
      const rows = p.locator('#tk-table tbody tr');
      const fbtn = p.locator('#tk-fbtn');
      const cbs = p.locator('#tk-table tbody input.tk-cb');
      ok(tag + 'the 12 tokens listed', await rows.count() === 12, await rows.count());
      // ---- folded as it comes ----
      ok(tag + 'a Filters button in the bar', await shown(fbtn));
      ok(tag + '... in the language of the page', lang === 'cs' ? /Filtry/.test(await fbtn.innerText()) : /Filters/.test(await fbtn.innerText()), await fbtn.innerText());
      ok(tag + '... next to the search box', await p.evaluate(() => (function () { var b = document.getElementById('tk-fbtn'), q = document.getElementById('tk-q'); var at = q; while (at && at.parentNode !== b.parentNode) at = at.parentNode; return !!at && at.nextElementSibling === b; })()));
      ok(tag + '... its funnel drawn', await fbtn.locator('svg').count() === 1);
      ok(tag + 'folded: the ready-made filters not shown', !(await p.locator('#tk-picks').isVisible()));
      ok(tag + 'folded: the boxes on the rows not shown', !(await cbs.first().isVisible()));
      ok(tag + 'folded: the box of the heading not shown', !(await p.locator('#tk-table thead input.tk-cb-all').isVisible()));
      ok(tag + 'folded: no filter said', !(await p.locator('#tk-fsaid').isVisible()));
      ok(tag + 'folded: aria-expanded false', await fbtn.getAttribute('aria-expanded') === 'false');
      ok(tag + 'folded: the filter count empty', !(await p.locator('#tk-fbtn .tk-fbtn-n').isVisible()));
      if (big) await p.screenshot({ path: SHOT + '/folded-' + lang + '.png' });
      // ---- opened ----
      await fbtn.click();
      await p.waitForTimeout(1200);
      ok(tag + 'opened: the ready-made filters shown', await p.locator('#tk-picks').isVisible());
      ok(tag + 'opened: all 16 of them', await p.locator('#tk-picks .tk-chip').count() === 16, await p.locator('#tk-picks .tk-chip').count());
      ok(tag + 'opened: the boxes on the rows shown', await cbs.first().isVisible());
      ok(tag + 'opened: the button marked open', await p.locator('#tk-fbtn.open').count() === 1);
      ok(tag + 'opened: aria-expanded true', await fbtn.getAttribute('aria-expanded') === 'true');
      if (big) await p.screenshot({ path: SHOT + '/open-' + lang + '.png' });
      // a filter picked, then folded: said under the bar, the count on the button
      await p.locator('#tk-picks .tk-chip[data-pick=dir_missing]').click();
      await p.waitForTimeout(1500);
      ok(tag + 'a filter: one token gone from the directory', await rows.count() === 1, await rows.count());
      ok(tag + 'a filter: the count on the button', (await p.locator('#tk-fbtn .tk-fbtn-n').innerText()).trim() === '1');
      ok(tag + 'a filter, open: nothing said under the bar', !(await p.locator('#tk-fsaid').isVisible()));
      await fbtn.click();
      await p.waitForTimeout(600);
      ok(tag + 'folded again: the filters hidden', !(await p.locator('#tk-picks').isVisible()));
      ok(tag + 'folded again: the filter still at work', await rows.count() === 1, await rows.count());
      const said = p.locator('#tk-fsaid .tk-fchip');
      ok(tag + 'folded again: the filter in use said', await shown(said));
      const sw = await said.innerText();
      ok(tag + '... in words', lang === 'cs' ? /Filtr:/.test(sw) && /adresáři|adresáře/.test(sw) : /Filter:/.test(sw) && /Gone from the directory/.test(sw), sw);
      if (big) await p.screenshot({ path: SHOT + '/folded-filter-' + lang + '.png' });
      // the remembered choice: reloaded, still folded, the filter as the page keeps it
      await p.reload();
      await p.waitForTimeout(3000);
      ok(tag + 'reloaded: still folded', !(await p.locator('#tk-picks').isVisible()) && await fbtn.getAttribute('aria-expanded') === 'false');
      await p.fill('#tk-q', 'ui344');
      await p.waitForTimeout(1500);
      // a filter set again, folded, and taken away with its ×
      await fbtn.click();
      await p.waitForTimeout(1000);
      await p.locator('#tk-picks .tk-chip[data-pick=never]').click();
      await p.waitForTimeout(1200);
      const nNever = await rows.count();
      await fbtn.click();
      await p.waitForTimeout(500);
      ok(tag + 'never used: said folded', await shown(p.locator('#tk-fsaid .tk-fchip')));
      await p.locator('#tk-fsaid .tk-fchip-x').click();
      await p.waitForTimeout(1500);
      ok(tag + 'its ×: every token again', await rows.count() === 12, [nNever, await rows.count()]);
      ok(tag + 'its ×: nothing said any more', !(await p.locator('#tk-fsaid').isVisible()));
      ok(tag + 'its ×: no count on the button', !(await p.locator('#tk-fbtn .tk-fbtn-n').isVisible()));
      // folded, a row chosen from its menu: the boxes come, so what is chosen can be seen
      if (big) {
        await rows.nth(0).click({ button: 'right' });
        await p.waitForTimeout(400);
        const choose = p.locator('.tk-menu .tk-mi').filter({ hasText: lang === 'cs' ? /^\s*Vybrat\s*$/ : /^\s*Choose\s*$/ });
        if (await choose.count()) await choose.first().click(); else await p.locator('.tk-menu .tk-mi').filter({ hasText: /Choose|Vybrat/ }).first().click();
        await p.waitForTimeout(500);
        ok(tag + 'chosen from the menu while folded: the boxes shown', await cbs.first().isVisible());
        ok(tag + '... the bar of what is chosen', await p.locator('#tk-selbar').isVisible());
        await p.keyboard.press('Escape');
        await p.waitForTimeout(500);
        ok(tag + 'none chosen again: the boxes hidden again', !(await cbs.first().isVisible()));
      }
      // opened, then reloaded: kept open
      await fbtn.click();
      await p.waitForTimeout(800);
      await p.reload();
      await p.waitForTimeout(3000);
      ok(tag + 'opened, reloaded: kept open in this browser', await p.locator('#tk-picks').isVisible() && await fbtn.getAttribute('aria-expanded') === 'true');
      await fbtn.click();
      await p.waitForTimeout(300);
      if (!big) {
        const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        ok(tag + 'the phone: the bar does not run wider than the screen', over <= 2, over);
      }
      ok(tag + 'no errors on the page', errs.length === 0, errs.join(' | '));
      await ctx.close();
    }
  } catch (e) {
    ok('the run itself: ' + e, false);
  } finally {
    seed('down');
    await b.close();
  }
  console.log('ALL ' + R.filter(Boolean).length + ' / ' + R.length);
})();
