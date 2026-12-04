// 主な操作の流れ（パソコンの画面幅）。
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { launch, text, results } = require('./helpers.cjs');

let app, p;
before(async () => { app = await launch(); p = await app.open('home'); });
after(async () => {
  await app.close();
  assert.deepEqual(app.errors, [], 'ページのエラーがないこと');
});

test('テスト一覧 → 結果 → 答案', async () => {
  await app.go(p, 'home');
  await p.click('tr.rowlink >> nth=0');
  await p.waitForSelector('h1:has-text("第3回")');
  assert.ok(p.url().endsWith('#results'));
  await p.focus('tr.rowlink >> nth=2');
  await p.keyboard.press('Enter');
  await p.waitForSelector('.qhead');
  assert.ok(p.url().endsWith('#sheet'));
});

test('結果の点数は見本ツールの取込結果と同じ', async () => {
  await app.go(p, 'results');
  const want = Object.fromEntries(results().sheets.map(s => [s.trainee_id, `${s.score}/${s.n} 問`]));
  const got = await p.$$eval('tr.rowlink', rows => rows.map(r => [r.dataset.t, r.querySelector('td.num').dataset.tip]));
  assert.equal(got.length, Object.keys(want).length);
  for (const [t, tip] of got) assert.equal(tip, want[t], t);
});

test('答案: 問の移動・修正・成績表タブ・印刷プレビュー', async () => {
  await app.go(p, 'sheet');
  const q1 = await text(p, '.qhead h2');
  await p.locator('body').press('ArrowRight');
  assert.notEqual(await text(p, '.qhead h2'), q1);
  await p.click('.hit[data-q="15"]');
  assert.equal(await text(p, '.qhead h2'), '問15');
  await p.click('[data-act=set][data-v="4"]');
  assert.ok(await p.isVisible('.log'), '修正の記録が出る');
  await p.click('#tab-sheet-score');
  assert.ok(await p.isVisible('#panel-sheet table'));
  await p.click('[data-act=pv-one]');
  assert.ok(await p.isVisible('#preview'));
  await p.click('#pv-print');
  assert.ok(await p.evaluate(() => document.getElementById('toast').parentElement.id === 'preview'), '通知はダイアログの中');
  await p.click('#pv-close');
});

test('結果: メニュー・並べ替え・ツールチップ', async () => {
  await app.go(p, 'results');
  await p.click('.menu summary');
  await p.click('[data-act=pv-100]');
  assert.ok(await p.isVisible('#preview'));
  await p.click('#pv-close');
  await p.click('[data-act=sort][data-k="total"]');
  assert.equal(await p.getAttribute('th[aria-sort]', 'aria-sort'), 'descending');
  await p.hover('td[data-tip] >> nth=0');
  await p.waitForFunction(() => getComputedStyle(document.getElementById('tip')).opacity === '1');
});

test('取込: 正常・異常の各場合', async () => {
  await app.go(p, 'scan');
  await p.click('[data-act=scan-run]');
  await p.waitForSelector('.done-line:has-text("採点しました")', { timeout: 10000 });
  assert.equal(await p.locator('#view .alert').count(), 1, '正常時は未回収の通知だけ');
  for (const c of ['unreadable', 'other', 'lowres', 'badfile', 'empty']) {
    await p.selectOption('#s-case', c);
    assert.ok(await p.locator('#view .alert').count() >= 1, c);
  }
  await p.selectOption('#s-case', 'unreadable');
  await p.selectOption('#s-assign', { index: 1 });
  await p.click('[data-act=assign]');
  assert.ok(!(await text(p, '#view')).includes('QR を読めないページが'), '割り当てると通知が消える');
  await p.selectOption('#s-case', 'ok');
  await p.click('#view details.more summary');
  await p.click('[data-act=dup]');
  assert.equal(await text(p, '[data-act=dup]'), '元に戻す');
});

test('作成: 範囲の制約と作成', async () => {
  await app.go(p, 'create');
  assert.ok((await text(p, '#plan')).includes('計 50 問'), '既定は 50 問');
  await p.click('.seg label:has-text("基本情報のみ")');
  assert.ok(await p.isDisabled('input[name=n][value="100"]'), '基本情報のみは 100 問を選べない');
  await p.click('.seg label:has-text("50 問")');
  await p.click('details.more summary');
  await p.click('.seg label:has-text("指定する") >> nth=0');
  await p.uncheck('input[name=year][value="2025"]');
  assert.ok((await text(p, '#plan')).includes('年度を選んで'));
  await p.check('input[name=year][value="2025"]');
  if (await p.isVisible('[data-act=create-can]')) await p.click('[data-act=create-can]');
  else await p.click('#create-form [type=submit]');
  await p.waitForSelector('h1:has-text("作成しました")');
  await app.go(p, 'home');
  assert.ok((await text(p, 'tbody')).includes('第5回'), '作った回が一覧に出る');
});

test('データ: 受講者の無効化と名前の変更', async () => {
  await app.go(p, 'data');
  await p.click('#tab-data-roster');
  await p.click('tr.rowlink >> nth=1');
  assert.ok(await p.isVisible('#side'));
  await p.click('[data-act=r-toggle]');
  assert.equal(await text(p, '[data-act=r-toggle]'), '有効に戻す');
  await p.fill('#e-name', '見本 花子２');
  await p.click('[data-act=r-save]');
  assert.ok((await text(p, '#view')).includes('見本 花子２'));
  await p.click('tr.rowlink >> nth=1');
  await p.keyboard.press('Escape');
  assert.ok(!(await p.isVisible('#side')), 'Esc で閉じる');
});

test('分析: 問題別タブと過去の回', async () => {
  await app.go(p, 'analysis');
  await p.click('#tab-ana-questions');
  assert.ok(await p.isVisible('#panel-ana table'));
  await p.selectOption('#a-sess', '第1回');
  assert.ok((await text(p, '.meta')).includes('第1回'));
});
