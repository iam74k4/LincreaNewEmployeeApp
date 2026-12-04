// 分野の体系（現行・新制度）の切り替え、出典の表示、年 1 回の更新。
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { launch, text } = require('./helpers.cjs');

let app, p;
before(async () => { app = await launch(); p = await app.open('results'); });
after(async () => {
  await app.close();
  assert.deepEqual(app.errors, []);
});

const heads = async () => (await p.locator('#view thead th').allTextContents()).map(s => s.trim()).join('|');

test('結果: 既定は新制度、現行に切り替えられる', async () => {
  await app.go(p, 'results');
  assert.match(await heads(), /ビジネス.*セキュリティ・倫理/);
  await p.click('#view .seg label:has-text("現行")');
  assert.match(await heads(), /ストラテジ/);
});

test('分析: 選んだ体系が画面をまたいで保たれる', async () => {
  await app.go(p, 'analysis');
  assert.ok((await text(p, '#view .legend')).includes('ストラテジ'));
  await p.click('#view .seg label:has-text("新制度")');
  assert.ok((await text(p, '#view .legend')).includes('ビジネス'));
  await p.click('#tab-ana-questions');
  assert.ok((await text(p, '#panel-ana')).includes('令和'), '問題別に出典');
});

test('作成: 体系を替えると割り振りの分野も替わる', async () => {
  await app.go(p, 'create');
  assert.ok((await text(p, '#plan')).includes('計 50 問'));
  await p.click('details.more summary');
  await p.click('#create-form .seg label:has-text("現行")');
  assert.ok(await p.evaluate(() => document.querySelector('#view details.more').open), '詳細は開いたまま');
  assert.ok((await text(p, '#plan')).includes('ストラテジ'));
  assert.ok((await text(p, '#more-sum')).includes('現行'));
  // 要件 §7.2.2 の例と同じ割り振り（tests/python/test_allocation.py と同じ期待値）
  const rows = await p.$$eval('#plan tbody tr', trs => trs.map(tr => [...tr.querySelectorAll('td')].map(td => { const c = td.cloneNode(true); c.querySelectorAll('.line2').forEach(e => e.remove()); return c.textContent.trim(); })));
  assert.deepEqual(rows, [['ストラテジ', '11', '4'], ['マネジメント', '6', '3'], ['テクノロジ', '13', '13']]);
});

test('データ: 出典・絞り込み・更新', async () => {
  await app.go(p, 'data');
  assert.ok((await text(p, '#view tbody')).includes('令和'));
  await p.selectOption('#qf-cat', { index: 1 });
  assert.match(await text(p, '#qcount'), /^\d+ 問$/);
  assert.ok((await text(p, '#latest')).includes('令和7年度'));
  await p.click('[data-act=q-import]');
  assert.ok((await text(p, '#modal')).includes('2 回分を取り込む'));
  await p.click('[data-act=q-import-do]');
  assert.equal(await text(p, '#md-title'), '取り込みました');
  assert.ok((await text(p, '#modal')).includes('119 問'));
  assert.ok((await text(p, '#latest')).includes('令和8年度'));
  await p.click('#modal .dbody [data-act=close]');
  assert.ok(!(await p.isVisible('#modal')));
});

test('答案: 問ごとに出典', async () => {
  await app.go(p, 'sheet');
  assert.ok((await text(p, '.qhead + p')).includes('令和'));
});
