// 本番のアプリ（src/examapp）の画面テスト。一時フォルダのデータで開発用サーバーを起動し、
// 作成 → スキャン取込 → 対応 → 結果 → 答案の修正 → 分析 → 名簿・問題 を画面から通す。
// 一時フォルダ（OS の一時領域の examapp-e2e-*）は残る。OS の掃除に任せる。
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { spawn, execFileSync } = require('node:child_process');
const { chromium, devices } = require('playwright');
const { ROOT, text } = require('./helpers.cjs');

const PY = process.env.PYTHON || 'python3';
const ENV = { ...process.env, PYTHONPATH: [path.join(ROOT, 'src'), path.join(ROOT, 'tests', 'python')].join(path.delimiter) };
let home, server, base, browser, page;
const errors = [];

test.before(async () => {
  home = fs.mkdtempSync(path.join(os.tmpdir(), 'examapp-e2e-'));
  execFileSync(PY, ['-m', 'examapp', '--home', home, '--seed-demo'], { env: ENV, cwd: ROOT });
  server = spawn(PY, ['-m', 'examapp', '--home', home, '--dev', '--port', '0'], { env: ENV, cwd: ROOT });
  base = await new Promise((resolve, reject) => {
    let out = '';
    server.stdout.on('data', d => { out += d; const m = out.match(/http:\/\/127\.0\.0\.1:\d+\//); if (m) resolve(m[0]); });
    server.stderr.on('data', d => { out += d; });
    server.on('exit', c => reject(new Error(`server exited ${c}: ${out}`)));
  });
  browser = await chromium.launch();
  page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
});

test.after(async () => {
  await browser?.close();
  server?.kill();
});

async function go(view, p = page) {
  await p.goto(`${base}#${view}`);
  await p.waitForFunction(h => document.getElementById('view').dataset.rendered === h, `#${view}`);
}
const pick = (sel, scope = '#view') => page.click(`${scope} label:has(${sel})`);  // 見た目を整えたラジオはラベルを押す
/** 操作で開かれた PDF（新しいタブ）の URL と大きさ。 */
async function openedPdf(action) {
  const [req] = await Promise.all([page.context().waitForEvent('request', { predicate: r => /\.pdf$/.test(r.url()), timeout: 60000 }), action()]);
  const res = await page.request.get(req.url());
  assert.equal(res.headers()['content-type'], 'application/pdf');
  const out = { url: req.url(), size: (await res.body()).length };
  for (const p of page.context().pages()) if (p !== page) await p.close();
  return out;
}
const toastText = async () => (await page.textContent('#toast')).trim();
const waitToast = re => page.waitForFunction(s => new RegExp(s).test(document.getElementById('toast').textContent), re.source);

test('最初はテストがない', async () => {
  await go('home');
  assert.match(await text(page, '#view'), /対象 12 名・問題 30 問/);
  assert.match(await text(page, '#view'), /まだテストがありません/);
});

test('テストを作成すると冊子と解答用紙ができる', async () => {
  await go('create');
  await page.click('#view .more summary');
  await pick('input[name=scheme][value=cur]', '#create-form');
  await page.waitForSelector('#create-form input[name=scheme][value=cur]:checked');
  await pick('input[name=n][value="20"]', '#create-form');
  await page.fill('#c-name', '確認テスト');
  await page.waitForFunction(() => /計 20 問/.test(document.getElementById('plan')?.textContent || ''));
  assert.match(await text(page, '#plan'), /ITパスポート 12・基本情報 8・全年度・12 名/);
  await page.click('#create-form button[type=submit]');
  await page.waitForSelector('text=第1回を作成しました');
  const pdf = await openedPdf(() => page.click('[data-act=doc] >> nth=0'));
  assert.match(pdf.url, /\/files\/documents\/TS-0001\/booklet\.pdf$/);
  await go('home');
  assert.match(await text(page, '#view tbody'), /第1回.*確認テスト.*実施前/);
});

test('スキャンを取り込むと採点され、対応が必要なページが残る', async () => {
  const pdf = path.join(home, 'scan.pdf');
  execFileSync(PY, [path.join(ROOT, 'tests', 'python', 'fakescan.py'), home, 'TS-0001', pdf], { env: ENV, cwd: ROOT });
  await go('scan');
  // 日本語のパスは Playwright が渡せない環境があるため、中身と名前を渡す
  await page.setInputFiles('#s-file', { name: '複合機 スキャン.pdf', mimeType: 'application/pdf', buffer: fs.readFileSync(pdf) });
  await page.waitForSelector('text=名分を採点しました', { timeout: 60000 });
  assert.match(await text(page, '.done-line'), /^11 名分を採点しました/);
  await page.waitForSelector('#issues');
  assert.match(await text(page, '#issues h2'), /対応が必要なページ 2/);
  assert.match(await text(page, '#issue-badge'), /2/);
  assert.match(await text(page, '#issues'), /複合機 スキャン\.pdf・12 ページ目/);  // 元のファイル名で記録される
  // 二重スキャンは先のページのままにする
  await page.click('[data-act=discard] >> nth=0');
  await page.waitForFunction(() => /対応が必要なページ 1/.test(document.querySelector('#issues h2')?.textContent || ''));
  // 読めないページは、未回収の人に割り当てる
  const opts = await page.$$eval('#issues select option', os => os.map(o => o.textContent));
  assert.equal(opts.length, 2);
  assert.match(opts[1], /^第1回・/);
  await page.selectOption('#issues select', { index: 1 });
  await page.click('[data-act=assign]');
  await page.waitForURL(/#sheet\/TS-0001-TR-0012$/);
  await page.waitForSelector('#score');
  assert.match(await text(page, '#score'), /^0 \/ 20 問/);
  assert.match(await text(page, '#panel-sheet'), /要確認/);
});

test('答案の読取を数字キーで直すと点数が変わり、履歴が残る', async () => {
  await go('sheet/TS-0001-TR-0012');
  await page.click('.hit[data-q="1"]', { force: true });
  await page.waitForFunction(() => document.querySelector('.qhead h2')?.textContent === '問1');
  const answer = (await text(page, '#panel-sheet')).match(/正解 ([1-4])/)[1];
  await page.keyboard.press(answer);
  await page.waitForFunction(() => /^1 \/ 20/.test(document.getElementById('score').textContent.trim()));
  assert.match(await text(page, '.log'), /問1：無解答 → \d/);
  await page.locator('body').press('ArrowRight');
  await page.waitForFunction(() => document.getElementById('qpos').textContent.startsWith('2 /'));
});

test('結果の一覧: 全員・並べ替え・分野の体系の切り替え', async () => {
  await go('results/TS-0001');
  assert.equal((await page.$$('#view tbody tr')).length, 12);
  assert.equal(await page.$('#absent'), null);
  const heads = async () => page.$$eval('#view thead th', ths => ths.map(t => t.textContent.replace(/[↑↓]/g, '').trim()));
  assert.deepEqual(await heads(), ['氏名', '総合', 'ストラテジ', 'マネジメント', 'テクノロジ']);
  await page.click('[data-act=sort][data-k=total]');
  await page.waitForSelector('th[aria-sort] [data-k=total]');
  const totals = await page.$$eval('#view tbody tr td:nth-child(2) b', bs => bs.map(b => parseInt(b.textContent, 10)));
  assert.deepEqual(totals, [...totals].sort((a, b) => b - a));
  await pick('input[name=scheme][value=new]');
  await page.waitForFunction(() => document.querySelector('#view thead').textContent.includes('ビジネス'));
  assert.deepEqual(await heads(), ['氏名', '総合', 'ビジネス', 'テクノロジ', 'セキュリティ・倫理']);
  const pdf = await openedPdf(() => page.click('[data-act=print-all]'));
  assert.match(pdf.url, /\/files\/.+\.pdf$/);
  assert.ok(pdf.size > 10000);
});

test('分析', async () => {
  await go('analysis/TS-0001');
  assert.match(await text(page, '.kpis'), /平均正答率.*60% 以上.*30% 未満の分野あり/);
  assert.ok(await page.$('#trend svg polyline'));
  await page.click('#tab-ana-questions');
  await page.waitForSelector('#tab-ana-questions[aria-selected=true]');
  assert.equal((await page.$$('#panel-ana tbody tr')).length, 10);
});

test('名簿: 1 名追加して無効にする・社員番号の重複はエラー', async () => {
  await go('data/roster');
  await page.click('[data-act=r-new]');
  await page.fill('#e-name', '追加 花子');
  await page.fill('#e-no', '2026100');
  await page.click('[data-act=r-save]');
  await page.waitForFunction(() => document.querySelector('#view tbody')?.textContent.includes('追加 花子'));
  await page.click('tr[data-act=side-t]:has-text("追加 花子")');
  await page.click('[data-act=r-toggle]');
  await waitToast(/無効にしました/);
  await page.click('#side [data-act=close]');
  await page.waitForFunction(() => /無効/.test([...document.querySelectorAll('#view tbody tr')].find(r => r.textContent.includes('追加 花子'))?.textContent || ''));
  await page.click('[data-act=r-new]');
  await page.fill('#e-name', '別の人');
  await page.fill('#e-no', '2026100');
  await page.click('[data-act=r-save]');
  await page.waitForFunction(() => document.getElementById('toast').classList.contains('err'));
  assert.match(await toastText(), /社員番号/);
  await page.click('#side [data-act=close]');
});

test('問題: 絞り込みと正解の訂正', async () => {
  await go('data/questions');
  await page.selectOption('#qf-exam', 'FE');
  await page.waitForFunction(() => document.getElementById('qcount')?.textContent === '10 問');
  await page.click('tr[data-act=side-q] >> nth=0');
  await page.waitForSelector('#e-ans');
  await page.fill('#e-ans', '全員正解');
  await page.click('[data-act=q-ans]');
  await waitToast(/正解を 全員正解 にしました/);
  await page.fill('#e-ans', '5');
  await page.click('[data-act=q-ans]');
  await page.waitForFunction(() => document.getElementById('toast').classList.contains('err'));
  await page.click('#side [data-act=close]');
});

test('過去問: IPA の PDF を取り込み、確かめが必要な問題を直し、取り込み直すと差を確認してから反映する', async () => {
  const dir = path.join(home, 'ipa');
  const make = change => {
    execFileSync(PY, [path.join(ROOT, 'tests', 'python', 'ipafake.py'), dir, String(change)], { env: ENV, cwd: ROOT });
    return ['2024r06_ip_qs.pdf', '2024r06_ip_ans.pdf'].map(name => ({ name, mimeType: 'application/pdf', buffer: fs.readFileSync(path.join(dir, name)) }));
  };
  await go('data/questions');
  await page.setInputFiles('#c-pdf', make(0));
  await page.waitForSelector('#md-main .done-line', { timeout: 60000 });
  assert.match(await text(page, '#md-main'), /令和6年度 ITパスポート試験 公開問題 14 問/);
  assert.match(await text(page, '#md-main'), /確かめが必要 1・出題の対象外 1/);
  // 確かめが必要な問題（問6: 解答例に正解がない）を開いて、正解を入れて出題の対象に戻す
  await page.click('[data-act=c-issues]');
  await page.waitForFunction(() => document.querySelectorAll('#q-table tbody tr').length === 1);
  assert.match(await text(page, '#q-table tbody'), /公開問題 問6/);
  await page.click('tr[data-act=side-q]');
  await page.waitForSelector('#q-img img');
  assert.match(await text(page, '#sd-body .alert'), /正解が見つかりません/);
  assert.ok(await page.$eval('#q-img img', i => i.naturalWidth > 300));
  await page.fill('#e-ans', 'ウ');
  await page.click('[data-act=q-ans]');
  await waitToast(/正解を 3 にしました/);
  await page.click('[data-act=q-active]');
  await waitToast(/出題の対象に戻しました/);
  await page.click('#side [data-act=close]');
  await page.selectOption('#qf-status', '');
  await page.waitForFunction(() => /\d+ 問/.test(document.getElementById('qcount')?.textContent || ''));
  await page.click('#view details.more summary');
  assert.match(await text(page, '#view details.more'), /取り込んだ回 1.*令和6年度 ITパスポート試験 公開問題\s*14\/14/);
  // 正解を 1 問変えた解答例で取り込み直す → 差を示し、「反映する」で反映
  await page.setInputFiles('#c-pdf', make(2));
  await page.waitForSelector('[data-act=c-confirm]', { timeout: 60000 });
  assert.match(await text(page, '#md-main'), /取り込み済みの回です.*問2\s*正解 \d → \d/);
  await page.click('[data-act=c-confirm]');
  await page.waitForSelector('#md-main .done-line');
  await page.click('#modal [data-act=close]');
});

test('過去問を更新: IPA のサイトにつながらないときは、そのことと手元の PDF での取込を案内する', async () => {
  fs.writeFileSync(path.join(home, 'ipa_sources.json'), JSON.stringify({ sources: [{ name: 'IT パスポート 公開問題', page: 'http://127.0.0.1:9/none.html' }], publish_months: { IP: [4] } }));
  await go('data/questions');
  await page.click('[data-act=c-update]');
  await page.waitForFunction(() => /取得できない/.test(document.getElementById('md-main')?.textContent || ''), null, { timeout: 60000 });
  assert.match(await text(page, '#md-main'), /IT パスポート 公開問題：取得できない.*PDF を取り込む/);
  await page.click('#modal [data-act=close]');
  await page.reload();
  await page.waitForFunction(() => document.getElementById('view').dataset.rendered === '#data/questions');
  assert.match(await text(page, '#view details.more summary'), /最後の確認 \d{4}-\d\d-\d\d \d\d:\d\d/);
});

test('設定を保存できる', async () => {
  await go('data/settings');
  await page.fill('#st-keep', '7');
  await page.click('#settings-form button[type=submit]');
  await waitToast(/保存しました/);
  await page.reload();
  await page.waitForFunction(() => document.getElementById('view').dataset.rendered === '#data/settings');
  assert.equal(await page.inputValue('#st-keep'), '7');
});

test('スマホ幅でも横にはみ出さない', async () => {
  const ctx = await browser.newContext({ ...devices['iPhone 13'] });
  const p = await ctx.newPage();
  p.on('pageerror', e => errors.push(e.message));
  for (const v of ['home', 'results/TS-0001', 'sheet/TS-0001-TR-0001', 'scan', 'data/questions', 'analysis/TS-0001']) {
    await go(v, p);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(over <= 1, `${v}: ${over}px`);
  }
  await ctx.close();
});

test('画面のエラーがない', () => {
  assert.deepEqual(errors, []);
});
