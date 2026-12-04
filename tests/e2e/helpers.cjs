// モックの画面テスト用の共通部品（node:test と Playwright）。
const path = require('node:path');
const fs = require('node:fs');
const vm = require('node:vm');
const { pathToFileURL } = require('node:url');
const { chromium, devices } = require('playwright');

const ROOT = path.resolve(__dirname, '..', '..');
const BASE = pathToFileURL(path.join(ROOT, 'mock', 'index.html')).href;

/** mock/data.js の window.MOCK をブラウザなしで読む（期待値に使う）。 */
function mockData() {
  const ctx = { window: {} };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(ROOT, 'mock', 'data.js'), 'utf8'), ctx);
  return ctx.window.MOCK;
}

/** 見本ツールの取込結果（samples/output/results.json）。 */
function results() {
  return JSON.parse(fs.readFileSync(path.join(ROOT, 'samples', 'output', 'results.json'), 'utf8'));
}

/** ブラウザを 1 つ起動し、ページを開く関数を返す。ページのエラーは errors に集める。 */
async function launch() {
  const browser = await chromium.launch();
  const errors = [];
  const contexts = [];
  async function open(view = 'home', opt = { viewport: { width: 1280, height: 900 } }) {
    const ctx = await browser.newContext(opt);
    contexts.push(ctx);
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(e.message));
    await page.route(/fonts\.(googleapis|gstatic)/, r => r.abort()); // 外部のフォントは読まない
    await go(page, view);
    return page;
  }
  async function go(page, view) {
    await page.goto(BASE + '#' + view);
    await page.waitForSelector('#view > *');
  }
  async function close() {
    for (const c of contexts) await c.close();
    await browser.close();
  }
  return { browser, open, go, close, errors };
}

const text = async (page, sel) => ((await page.textContent(sel)) || '').replace(/\s+/g, ' ').trim();

module.exports = { ROOT, BASE, devices, mockData, results, launch, text };
