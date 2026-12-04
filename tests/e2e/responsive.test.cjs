// 画面幅ごとに、はみ出しとエラーがないこと。スマホでの撮影取込。
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { launch, devices, text, ROOT } = require('./helpers.cjs');

const VIEWS = ['home', 'results', 'sheet', 'create', 'scan', 'analysis', 'data'];
const SIZES = {
  360: { viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true },
  390: { ...devices['iPhone 13'] },
  768: { viewport: { width: 768, height: 1024 } },
  1024: { viewport: { width: 1024, height: 800 } },
  1440: { viewport: { width: 1440, height: 900 } },
};

let app;
before(async () => { app = await launch(); });
after(async () => {
  await app.close();
  assert.deepEqual(app.errors, []);
});

for (const [w, opt] of Object.entries(SIZES)) {
  test(`幅 ${w}px で横にはみ出さない`, async () => {
    const p = await app.open('home', opt);
    for (const v of VIEWS) {
      await app.go(p, v);
      const r = await p.evaluate(() => {
        const W = innerWidth;
        const wide = [...document.querySelectorAll('body *')]
          .filter(e => { const b = e.getBoundingClientRect(); return b.width && b.right > W + 1 && !e.closest('.scroll,.thumb,dialog:not([open])'); })
          .slice(0, 3).map(e => e.tagName + '.' + (e.className.baseVal ?? e.className));
        return { over: document.documentElement.scrollWidth - W, wide };
      });
      assert.deepEqual(r, { over: 0, wide: [] }, `${w}px ${v}`);
    }
  });
}

test('スマホ: 撮影して取り込み、答案は修正ボタンが上', async () => {
  const p = await app.open('home', { ...devices['iPhone 13'] });
  await p.tap('.nav a[href="#scan"]');
  await p.waitForSelector('label[for=s-cam]');
  assert.equal(await p.getAttribute('#s-cam', 'capture'), 'environment');
  const img = path.join(ROOT, 'mock', 'assets', 'scan', 'scan-01.jpg');
  await p.setInputFiles('#s-cam', img);
  await p.waitForSelector('.shot');
  await p.setInputFiles('#s-cam', img);
  await p.waitForFunction(() => document.querySelectorAll('.shot').length === 2);
  await app.go(p, 'home');
  await app.go(p, 'scan');
  assert.equal(await p.locator('.shot').count(), 2, '画面を離れても撮影分は残る');
  await p.tap('[data-act=shot-del][data-i="0"]');
  assert.equal(await p.locator('.shot').count(), 1);
  await p.tap('[data-act=shots-run]');
  await p.waitForSelector('.done-line:has-text("採点しました")');
  await app.go(p, 'results');
  await p.tap('tr.rowlink >> nth=0');
  await p.waitForSelector('.qhead');
  const [pad, paper] = await p.evaluate(() => ['.keypad', '.paper'].map(s => document.querySelector(s).getBoundingClientRect().top));
  assert.ok(pad < paper);
  await p.tap('[data-act=step][data-d="1"]');
  assert.notEqual(await text(p, '.qhead h2'), '問1');
});

test('パソコン: カメラのボタンを出さない', async () => {
  const p = await app.open('scan', { viewport: { width: 1280, height: 800 } });
  assert.ok(!(await p.isVisible('label[for=s-cam]')));
  assert.ok(await p.isVisible('label.btn.primary[for=s-file]'));
  assert.ok(!(await p.isVisible('.nav a[href="#scan"]')) && await p.isVisible('.top-act a[href="#scan"]'));
});
