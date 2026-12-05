{
/* 過去問テスト採点（本番の画面）。画面は api.js の関数だけを呼ぶ。モック（mock/app.js）の見た目を引き継ぐ。 */
const EX = { IP: "ITパスポート", FE: "基本情報" };
const KANA = { 1: "ア", 2: "イ", 3: "ウ", 4: "エ" };
const FLOOR = 0.30, TARGET = 0.60, XI = 0.24;
const APP = "過去問テスト採点";
const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s1)"];
const DASHES = ["", "6 3", "2 3", "8 3 2 3"];
const SCOPE = { mix: "混合", IP: "ITパスポートのみ", FE: "基本情報のみ" };
const view = document.getElementById("view"), tip = document.getElementById("tip"), toastEl = document.getElementById("toast");
const modal = document.getElementById("modal"), side = document.getElementById("side");

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pc = r => Math.round((r || 0) * 100);
const rate = o => (o && o.t ? o.c / o.t : 0);
const lab = v => (v === "" ? "無解答" : v);
const info = text => `<button type="button" class="info" data-tip="${esc(text)}" aria-label="説明: ${esc(text)}">i</button>`;
const FLOOR_TIP = "分野別の下限の目安。IT パスポートの合格基準を正答率に置き換えた参考値（本番は IRT 方式）。新制度の基準は未発表のため、同じ値を仮に使っています。";
const SCHEME_TIP = "新制度は 2027 年度からの試験の分け方（IPA の案）。全問題に両方の分野が付いているので、過去の結果もどちらでも集計できます。";
const CHECK_TIP = "読取の信頼度が低い欄・2 つ書かれた欄・数字として読めない字の欄。答案の画面で確かめてください。";
const readerLabel = r => !r ? "" : !r.model ? "字形の照合（読取モデルが見つかりません）" : `${r.custom ? "学習し直したモデル" : "同梱のモデル"}（${r.name}）`;
const secondNote = a => a.agreed ? "二次判定でも同じ読みでした（確定）" : a.second == null ? "二次判定でも決まりませんでした" : `二次判定の読みは「${lab(a.second)}」${a.first != null && a.first !== a.value ? `（自前の読取は「${lab(a.first)}」）` : "（自前の読取と違います）"}`;
const pct1 = r => r == null ? "―" : `${(r * 100).toFixed(r && r < 0.1 ? 1 : 0)}%`;
const spotLine = st => !st || !st.n ? "まだ確かめていません" : `${st.n} 欄を確かめ、誤読 ${st.errors} 欄${st.errors ? `（うち採点が変わるもの ×→○ ${st.favorable}・○→× ${st.unfavorable}）` : ""}。誤読率の 95% の上限 ${pct1(st.upper95)}`;
const SPOT_TIP = "自動で確定した欄（要確認にならなかった欄）から無作為に選び、答案の画像と見比べて、誰も確かめない欄の誤読を測ります。受講者からの申し出は不利な誤読に偏るため、申し出だけでは誤読率を測れません。";
const catHow = (q, k) => q.methods[k] === "manual" ? "（手で修正）" : q.methods[k] === "ai" ? (q.unsure[k] ? "（AI・不確か）" : "（AI）") : q.unsure[k] ? "（推定）" : "";
const KIND_NOTE = { kana: "カタカナで書かれています（設定に従って数字として採点）", other: "数字として読めない字です。表示は仮の値です" };

/* ---------- 状態 ---------- */
const boot = { settings: {}, schemes: [], stats: { years: [], counts: {} }, trainees: 0, native: false };
const state = {
  scheme: "new", sort: { key: "name", dir: 1 }, q: null, sheetTab: "fix", anaTab: "follow", dataTab: "questions",
  qf: { exam: "", year: "", category: "", text: "", status: "" }, cset: [], f: null, created: null, scan: { phase: "idle", results: [] },
};
const schemeOf = k => boot.schemes.find(s => s.key === k) || boot.schemes[0];
const cats = () => schemeOf(state.scheme).categories;
const colorOf = c => COLORS[Math.max(0, cats().indexOf(c))];
const newForm = () => ({ title: "", date: new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10), scope: "mix", ratio: "6:4", ymode: "all",
  years: boot.stats.years.slice(-1), n: 50, cmode: "trend", cw: Object.fromEntries(cats().map((c, i, a) => [c, i ? Math.floor(100 / a.length) : 100 - Math.floor(100 / a.length) * (a.length - 1)])),
  targets: null, time_limit: boot.settings.time_limit || 0 });

/* ---------- 共通の部品 ---------- */
const schemeSeg = () => `<div class="seg" role="radiogroup" aria-label="分野の体系">${boot.schemes.map(s => `<label><input type="radio" name="scheme" value="${s.key}" ${state.scheme === s.key ? "checked" : ""}>${esc(s.name)}</label>`).join("")}</div>`;
const pctTd = (t, warn) => `<td class="num" data-tip="${t.c}/${t.t} 問">${t.t ? `<span class="${warn ? "flag" : ""}">${warn ? "▲ " : ""}${pc(rate(t))}%</span>` : `<span class="sub">―</span>`}<span class="sr">（${t.c}/${t.t} 問）</span></td>`;
const tabsHTML = (name, cur, items) => `<div class="tabs" role="tablist">${items.map(([k, t]) => `<button role="tab" id="tab-${name}-${k}" aria-controls="panel-${name}" aria-selected="${cur === k}" tabindex="${cur === k ? 0 : -1}" data-act="tab" data-g="${name}" data-v="${k}">${t}</button>`).join("")}</div>`;
const sel = (id, label, cur, opts) => `<select id="${id}" aria-label="${label}">${opts.map(([v, t]) => `<option value="${esc(v)}" ${String(cur) === String(v) ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
const wrapTables = root => root.querySelectorAll("table").forEach(t => {
  if (t.parentElement.classList.contains("scroll")) return;
  const w = document.createElement("div"); w.className = "scroll"; t.before(w); w.append(t);
});
let toastTimer;
function toast(msg, err = false) {
  const open = [modal, side].find(d => d.open);
  (open || document.body).append(toastEl);
  toastEl.textContent = msg;
  toastEl.classList.toggle("err", err);
  toastEl.style.opacity = 1;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.style.opacity = 0; }, err ? 6000 : 3200);
}
async function run(fn, btn) {
  if (btn) btn.classList.add("busy");
  try { return await fn(); } catch (e) { toast(e instanceof ApiError ? e.message : `エラー: ${e.message}`, true); return undefined; } finally { if (btn) btn.classList.remove("busy"); }
}
async function openDoc(rel) {
  const r = await api.open_document(rel);
  if (r.url) window.open(r.url, "_blank"); else toast("PDF を開きました");
}
function showTip(el) {
  const open = [modal, side].find(d => d.open);
  (open || document.body).append(tip);
  tip.textContent = el.dataset.tip;
  const r = el.getBoundingClientRect();
  tip.style.opacity = 1;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8))}px`;
  tip.style.top = `${r.top - h - 8 < 8 ? r.bottom + 8 : r.top - h - 8}px`;
}
const hideTip = () => { tip.style.opacity = 0; };
document.addEventListener("pointerover", e => { const el = e.target.closest("[data-tip]"); if (el) showTip(el); else hideTip(); });
document.addEventListener("focusin", e => { const el = e.target.closest("[data-tip]"); if (el) showTip(el); else hideTip(); });
document.addEventListener("scroll", hideTip, true);

/* ---------- ルーティング（#画面/ID） ---------- */
const route = () => { const [name, ...rest] = location.hash.slice(1).split("/"); return { name: name || "home", id: decodeURIComponent(rest.join("/")) }; };
const V = {}, TITLE = { home: "テスト", results: "結果", sheet: "答案", create: "テストを作成", scan: "スキャンを取り込む", analysis: "分析", data: "名簿・問題", spot: "抜き取り確認" };
let renderSeq = 0;
async function render() {
  const { name, id } = route(), v = V[name] ? name : "home", seq = ++renderSeq, hash = location.hash || "#home";
  document.querySelectorAll("#nav a, #top-act a").forEach(a => { if (a.dataset.for.split(" ").includes(v)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  hideTip();
  let html;
  try { html = await V[v](id); } catch (e) { html = `<div class="alert"><p><b>${esc(e instanceof ApiError ? e.message : `エラー: ${e.message}`)}</b></p></div>`; }
  if (seq !== renderSeq) return;  // 後から始めた描画を優先する
  view.innerHTML = html;
  wrapTables(view);
  document.title = `${TITLE[v]} — ${APP}`;
  const t = document.getElementById("trend");
  if (t && t.dataset.series) drawTrend(t, JSON.parse(t.dataset.series), JSON.parse(t.dataset.cats));
  afterRender[v]?.();
  view.dataset.rendered = hash;  // 描画が終わった画面（テストが待つ目印）
}
const afterRender = {};

/* ---------- テスト一覧 ---------- */
V.home = async () => {
  const list = await api.sessions();
  const setup = !boot.trainees ? `<div class="empty"><p>名簿が空です。受講者を登録してください。</p><a class="btn primary" href="#data/roster">名簿を登録</a></div>`
    : !boot.stats.total ? `<div class="empty"><p>問題がありません。過去問を取り込んでください。</p><button class="btn primary" data-act="c-update">過去問を取り込む</button></div>` : "";
  const head = `<div class="head"><div><h1>テスト</h1><p class="meta">対象 ${boot.trainees} 名・問題 ${boot.stats.total} 問</p></div></div>${hintHTML()}`;
  if (!list.length) return head + (setup || `<div class="empty"><p>まだテストがありません。</p><a class="btn primary" href="#create">テストを作成</a></div>`);
  return head + setup + `<table><thead><tr><th>回</th><th class="m-hide">出題範囲</th><th>状態</th><th class="num">平均正答率</th><th><span class="sr">操作</span></th></tr></thead><tbody>
  ${list.map(s => `<tr class="rowlink" tabindex="0" data-act="go" data-go="${s.scanned ? `results/${s.id}` : `session/${s.id}`}">
      <td class="nowrap"><b>${esc(s.label)}</b>　<span class="sub">${esc(s.date)}</span><span class="line2">${esc(s.title)}</span></td>
      <td class="m-hide">${esc(SCOPE[s.scope])}${s.scope === "mix" ? ` ${esc(s.ratio)}` : ""}・${s.years ? esc(s.years.join("・")) + "年度" : "全年度"}・${s.n} 問</td>
      <td>${s.scanned ? `${esc(s.status)} <span class="sub">${s.scanned}/${s.targets} 名</span>` : `<span class="sub">実施前</span>`}</td>
      <td class="num">${s.average != null ? `<b>${pc(s.average)}%</b>` : `<span class="sub">―</span>`}</td>
      <td style="text-align:right">${s.scanned < s.targets ? `<a class="btn small line" href="#scan"><span><span class="d-only">スキャンを</span>取り込む</span></a>` : ""}</td></tr>`).join("")}
  </tbody></table>`;
};

/* ---------- テスト回（実施前）: 冊子・用紙・取り消し ---------- */
TITLE.session = "テスト回";
V.session = async id => {
  const s = await api.session(id);
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>${esc(s.label)}</h1><p class="meta">${esc(s.title)}・${esc(s.date)}・${s.n} 問・${s.targets} 名</p></div>
    ${s.scanned ? "" : `<button class="btn" data-act="cancel-session" data-s="${s.id}">作成を取り消す</button>`}</div>
  ${docSteps(s)}`;
};
const docSteps = s => `<ol class="steps narrow">
    <li><div><b>問題冊子</b><span class="line2">全員共通・${s.n} 問</span></div>${s.documents.booklet ? `<button class="btn line" data-act="doc" data-rel="${esc(s.documents.booklet)}">開く</button>` : ""}</li>
    <li><div><b>解答用紙</b><span class="line2">${s.targets} 名分（氏名・QR 入り）</span></div>${s.documents.sheets ? `<button class="btn line" data-act="doc" data-rel="${esc(s.documents.sheets)}">開く</button>` : ""}</li>
    <li><div><b>実施後に取り込む</b><span class="line2">複合機でまとめてスキャン</span></div><a class="btn line" href="#scan">取り込む</a></li>
  </ol>`;

/* ---------- 結果 ---------- */
V.results = async id => {
  const r = await api.results(id, state.scheme), C = r.categories;
  const { key, dir } = state.sort;
  const val = p => key === "name" ? p.trainee.employee_no : key === "total" ? p.rate : rate(p.by_category[key]);
  const rows = [...r.people].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir);
  const th = (k, label, num) => `<th class="${num ? "num" : ""}" ${key === k ? `aria-sort="${dir > 0 ? "ascending" : "descending"}"` : ""}><button data-act="sort" data-k="${esc(k)}">${esc(label)}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</button></th>`;
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>${esc(r.session.label)}</h1><p class="meta">${esc(r.session.date)}・${r.session.n} 問・${r.people.length} 名${r.people.length ? `・平均 ${pc(r.average.total)}%` : ""}</p></div>
    <div class="acts">${schemeSeg()}<details class="menu"><summary class="btn" aria-label="その他の操作">…</summary><div class="menu-list">
        <a class="btn" href="#analysis/${esc(r.session.id)}">この回の分析</a><a class="btn" href="#session/${esc(r.session.id)}">問題冊子・解答用紙</a>${r.people.length ? `<a class="btn" href="#spot/${esc(r.session.id)}">抜き取り確認</a>` : ""}${boot.secondary?.enabled && r.people.some(p => p.check) ? `<button class="btn" data-act="recheck" data-s="${esc(r.session.id)}">要確認の欄を二次判定で読み直す</button>` : ""}</div></details>
      ${r.people.length ? `<button class="btn primary" data-act="print-all" data-s="${esc(r.session.id)}">全員分を印刷</button>` : ""}</div></div>
  ${r.people.length ? `<table><thead><tr>${th("name", "氏名")}${th("total", "総合", 1)}${C.map(c => th(c, c, 1)).join("")}</tr></thead><tbody>
  ${rows.map(p => `<tr class="rowlink" tabindex="0" data-act="go" data-go="sheet/${esc(p.sheet_id)}" data-t="${esc(p.trainee.id)}">
      <td><b class="nowrap">${esc(p.trainee.name)}</b> <span class="sub m-hide">${esc(p.trainee.employee_no)}</span>${p.check ? ` <span class="chip warn" data-tip="${esc(CHECK_TIP)}">要確認 ${p.check}</span>` : ""}</td>
      <td class="num" data-tip="${p.score}/${p.n} 問"><b>${pc(p.rate)}%</b><span class="sr">（${p.score}/${p.n} 問）</span></td>
      ${C.map(c => pctTd(p.by_category[c], p.by_category[c].t && rate(p.by_category[c]) < FLOOR)).join("")}</tr>`).join("")}
  </tbody></table><p class="foot">▲ 30% 未満${info(FLOOR_TIP)}</p>` : `<div class="empty"><p>まだ答案を取り込んでいません。</p><a class="btn primary" href="#scan">スキャンを取り込む</a></div>`}
  ${r.absent.length ? `<p class="sec" style="margin-top:20px" id="absent">未回収　${r.absent.map(t => `${esc(t.name)} <button class="btn small line" data-act="reprint" data-s="${esc(r.session.id)}" data-t="${esc(t.id)}" data-tip="追試用に解答用紙を出力">用紙</button>`).join("　")}</p>` : ""}`;
};


/* ---------- 抜き取り確認（F-314） ---------- */
const SPOT_VALUES = ["1", "2", "3", "4", "", "複数", "ア", "イ", "ウ", "エ"];
function spotTile(x) {
  const done = x.truth != null, ok = done && x.truth === x.read, open = state.spotOpen === x.id;
  return `<div class="spot ${done ? (ok ? "ok" : "ng") : ""}" id="spot-${x.id}" data-id="${x.id}">
    <div class="spot-img">${x.image ? `<img src="${x.image}" alt="問${x.q} の解答欄">` : `<span class="sub">画像なし</span>`}</div>
    <p class="spot-cap"><span class="sub">問${x.q}・読取</span> <b>${esc(lab(x.read))}</b>${x.stage === 2 ? ` <span class="chip" data-tip="二次判定でも同じ読みで確定した欄">二次</span>` : ""}</p>
    ${done && !open ? `<p class="spot-res">${ok ? "合っている" : `<span class="red">誤読</span>　正しくは <b>${esc(lab(x.truth))}</b>`} <button class="btn small line" data-act="spot-redo" data-id="${x.id}">変える</button></p>`
      : open ? `<div class="spot-keys" role="group" aria-label="正しい値">${SPOT_VALUES.filter(v => v !== x.read).map(v => `<button class="btn small line" data-act="spot-set" data-id="${x.id}" data-v="${esc(v)}">${esc(lab(v))}</button>`).join("")}<button class="btn small" data-act="spot-cancel">戻る</button></div>`
      : `<div class="acts"><button class="btn small primary" data-act="spot-set" data-id="${x.id}" data-v="${esc(x.read)}">合っている</button><button class="btn small line" data-act="spot-ng" data-id="${x.id}">違う</button></div>`}
  </div>`;
}
function spotSummary(d) {
  const left = d.items.filter(x => x.truth == null).length, st = d.stats, all = d.overall;
  return `<div id="spot-sum">${d.round ? `<p class="sub" style="margin:0 0 4px">${left ? `あと ${left} 欄` : `第 ${d.round} 回の抜き取りを確かめ終えました`}</p>` : ""}
    <dl class="kv"><dt>この回</dt><dd>${esc(spotLine(st))}</dd><dt>これまでの累計</dt><dd>${esc(spotLine(all))}</dd></dl>
    ${all.errors ? `<div class="alert" style="margin-top:12px"><p><b>自動で確定した欄に誤読がありました。</b>　誤読した欄は答案を直しました。続くようなら、読取モデルの学習し直し（確かめた欄の書き出し）や、二次判定を使うことを検討してください。</p></div>` : ""}
    ${!left && d.remaining ? `<div class="acts" style="margin-top:12px"><button class="btn ${d.round ? "line" : "primary"}" data-act="spot-start" data-s="${esc(d.session.id)}">${d.round ? "もう一度抜き取る" : "抜き取る"}（${Math.min(d.size, d.remaining)} 欄）</button></div>` : ""}
    ${!d.remaining && !left ? `<p class="sub" style="margin-top:12px">自動で確定した欄は、すべて確かめました。</p>` : ""}</div>`;
}
let spotCache = null;
V.spot = async id => {
  const d = spotCache = await api.spot(id);
  return `<a class="back" href="#results/${esc(d.session.id)}">← ${esc(d.session.label)}</a>
  <div class="head"><div><h1>抜き取り確認</h1><p class="meta">${esc(d.session.label)}・自動で確定した欄から無作為に選んだ欄を、画像と見比べます${info(SPOT_TIP)}</p></div></div>
  ${d.round ? "" : `<div class="empty" style="margin-bottom:16px"><p>自動で確定した欄（${d.remaining} 欄）から ${Math.min(d.size, d.remaining)} 欄を無作為に選びます。数分で終わります。</p></div>`}
  ${d.items.length ? `<div class="spots">${d.items.map(spotTile).join("")}</div>` : ""}
  <div class="sec" style="margin-top:24px">${spotSummary(d)}</div>`;
};
function spotRefresh(id) {
  const x = spotCache.items.find(i => i.id === id), el = document.getElementById(`spot-${id}`);
  if (x && el) el.outerHTML = spotTile(x);
  const sum = document.getElementById("spot-sum");
  if (sum) sum.outerHTML = spotSummary(spotCache);
}

/* ---------- 答案（丸つけ・修正） ---------- */
let sheetCache = null;
function paperSVG(d) {
  const H = d.page.h, box = Object.fromEntries(d.boxes.map(b => [b.question, b]));
  const marks = d.answers.map(a => {
    const b = box[a.q]; if (!b) return "";
    const x = b.x, y = H - b.y - b.h, w = b.w, h = b.h, cx = x + w / 2, cy = y + h / 2;
    const gap = ((b.cell_h || h + 5) - h) / 2, xo = Math.min(2.2, gap + 0.3);
    const mark = a.correct
      ? `<circle class="mark" cx="${cx}" cy="${cy}" r="${Math.min(w * 0.64, h / 2 + gap - 0.3)}" stroke-width=".56"/>`
      : `<path class="mark" stroke-width=".64" stroke-linecap="round" d="${[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => `M${sx < 0 ? x - xo : x + w + xo} ${sy < 0 ? y - xo : y + h + xo}L${sx < 0 ? x + w * XI : x + w * (1 - XI)} ${sy < 0 ? y + h * XI : y + h * (1 - XI)}`).join("")}"/>`;
    const tx = x + w + xo + 0.6, small = w < 9 ? 0.8 : 1;
    const ann = a.correct
      ? `<text class="ann" x="${tx}" y="${cy + 0.9}" style="font-size:${2.6 * small}px">読取 ${esc(lab(a.value))}</text>`
      : `<text class="ann" x="${tx}" y="${cy - 0.5}" style="font-size:${2.6 * small}px">読取 ${esc(lab(a.value))}</text><rect x="${tx - 0.3}" y="${cy + 0.3}" width="${(5 + a.answer.length * 1.8) * small}" height="${3.1 * small}" rx=".45" fill="#d0312d"/><text class="ann tag" x="${tx + 0.15}" y="${cy + 0.3 + 2.4 * small}" style="font-size:${2.6 * small}px">正解 ${esc(a.answer)}</text>`;
    const hit = `<rect class="hit ${state.q === a.q ? "sel" : ""} ${a.check ? "warn" : ""}" data-q="${a.q}" x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${h + 4}" rx="1"><title>問${a.q}</title></rect>`;
    return mark + ann + hit;
  }).join("");
  return `<div class="paper">${d.image ? `<img src="${d.image}" alt="${esc(d.trainee.name)} さんの答案（スキャン補正後）">` : `<div class="empty">画像がありません</div>`}
    <svg viewBox="0 0 210 297" preserveAspectRatio="none">${marks}</svg></div>`;
}
function thumb(d, q, size = 112) {
  const b = d.boxes.find(x => x.question === q); if (!b || !d.image) return "";
  const k = size / (b.w + 4);
  return `<span class="thumb" aria-hidden="true"><img src="${d.image}" alt="" style="width:${210 * k}px;left:${-(b.x - 2) * k}px;top:${-(297 - b.y - b.h - 2) * k}px"></span>`;
}
V.sheet = async id => {
  const d = await api.sheet(id, state.scheme);
  sheetCache = d;
  if (state.q == null || !d.answers.some(a => a.q === state.q)) state.q = (d.answers.find(a => a.check) || d.answers[0]).q;
  const i = d.answers.findIndex(a => a.q === state.q), cur = d.answers[i];
  const nextCheck = d.answers.find(a => a.check && a.q !== cur.q);
  const fix = `<div class="qhead"><h2>問${cur.q}</h2>${cur.check ? `<span class="chip warn" data-tip="${esc(CHECK_TIP)}" tabindex="0">要確認</span>` : cur.corrected ? `<span class="chip">修正済み</span>` : ""}</div>
      <p class="sub" style="margin:2px 0 0;font-size:13px">${esc(cur.source)}・${esc(cur.category)}</p>
      <div class="reading">${thumb(d, cur.q)}
        <div><span class="sub" style="font-size:13px">読取</span><div class="val">${esc(lab(cur.value))}</div>${!cur.corrected && KIND_NOTE[cur.kind] ? `<p class="sub" style="margin:2px 0 0;font-size:12px">${KIND_NOTE[cur.kind]}</p>` : ""}${!cur.corrected && cur.stage === 2 ? `<p class="sub" id="sec-note" style="margin:2px 0 0;font-size:12px">${secondNote(cur)}</p>` : ""}
          <p style="margin:6px 0 0">${cur.correct ? "○ 正解" : `<span class="red">× 不正解</span>`}　<span class="sub">正解 ${esc(cur.answer)}${KANA[cur.answer] ? `（${KANA[cur.answer]}）` : ""}${cur.corrected ? `・元の読取 ${esc(lab(cur.read))}` : ""}</span></p></div></div>
      <div class="keypad" role="group" aria-label="読取を修正">${["1", "2", "3", "4"].map(v => `<button class="btn line ${cur.value === v ? "on" : ""}" data-act="set" data-v="${v}" aria-pressed="${cur.value === v}" aria-label="${v} に修正">${v}</button>`).join("")}</div>
      <div class="acts"><button class="btn small line ${cur.value === "" ? "on" : ""}" data-act="set" data-v="" aria-pressed="${cur.value === ""}">無解答</button><button class="btn small line ${cur.value === "複数" ? "on" : ""}" data-act="set" data-v="複数" aria-pressed="${cur.value === "複数"}" data-tip="複数記入は無効（誤答）">複数</button></div>
      <div class="qnav"><button class="btn" data-act="step" data-d="-1" ${i === 0 ? "disabled" : ""} aria-label="前の問題" title="前の問題（←）">← 前</button><span class="sub" style="font-size:13px" id="qpos">${i + 1} / ${d.n}</span><button class="btn" data-act="step" data-d="1" ${i === d.n - 1 ? "disabled" : ""} aria-label="次の問題" title="次の問題（→）">次 →</button></div>
      ${nextCheck ? `<button class="btn small" data-act="pick" data-q="${nextCheck.q}" style="margin-top:8px">次の要確認（問${nextCheck.q}）へ</button>` : ""}
      ${d.log.length ? `<ul class="log">${d.log.map(c => `<li>${esc(c.at.replace("T", " ").slice(5, 16))}　問${c.q}：${esc(lab(c.before))} → ${esc(lab(c.after))}</li>`).join("")}</ul>` : ""}`;
  const score = `<div style="margin-bottom:12px">${schemeSeg()}</div><table><thead><tr><th></th><th class="num">今回</th></tr></thead><tbody>
      ${d.categories.map(c => `<tr><td><i class="dot" style="background:${colorOf(c)}"></i>${esc(c)}</td>${pctTd(d.by_category[c], d.by_category[c].t && rate(d.by_category[c]) < FLOOR)}</tr>`).join("")}
      ${Object.entries(d.by_exam).map(([e, t]) => `<tr><td>${EX[e] || e}</td>${pctTd(t, false)}</tr>`).join("")}
    </tbody></table>`;
  return `<a class="back" href="#results/${esc(d.session.id)}">← ${esc(d.session.label)}</a>
  <div class="head"><div><h1>${esc(d.trainee.name)}</h1><p class="meta" id="score">${d.score} / ${d.n} 問・${pc(d.rate)}%</p></div>
    <div class="acts">${d.prev ? `<a class="btn" href="#sheet/${esc(d.prev)}" aria-label="前の受講者">←</a>` : ""}${d.next ? `<a class="btn" href="#sheet/${esc(d.next)}" aria-label="次の受講者">→</a>` : ""}
    <button class="btn primary" data-act="print-one" data-s="${esc(d.session.id)}" data-t="${esc(d.trainee.id)}">印刷</button></div></div>
  <div class="split paper-left">
    <div>${paperSVG(d)}</div>
    <div class="sticky">${tabsHTML("sheet", state.sheetTab, [["fix", "読取の確認"], ["score", "成績"]])}
      <div role="tabpanel" id="panel-sheet" aria-labelledby="tab-sheet-${state.sheetTab}">${state.sheetTab === "fix" ? fix : score}</div></div>
  </div>`;
};
function moveQ(d) {
  if (!sheetCache) return;
  const i = sheetCache.answers.findIndex(a => a.q === state.q), j = i + d;
  if (j < 0 || j >= sheetCache.answers.length) return;
  state.q = sheetCache.answers[j].q; state.sheetTab = "fix"; render();
}

/* ---------- テスト作成 ---------- */
let planTimer, planSeq = 0, lastPlan = null;
const formToApi = f => ({ title: f.title, date: f.date, scope: f.scope, ratio: f.ratio, n: f.n, scheme: state.scheme, time_limit: +f.time_limit || 0,
  years: f.ymode === "all" ? null : f.years, weights: f.cmode === "custom" ? f.cw : null, targets: f.targets });
const yearText = f => (f.ymode === "all" ? "全年度" : f.years.length ? f.years.join("・") + "年度" : "年度未選択");
const seg = (name, v, label, cur, dis) => `<label><input type="radio" name="${name}" value="${v}" ${String(cur) === String(v) ? "checked" : ""} ${dis ? "disabled" : ""}>${label}</label>`;
const nOpts = f => [20, 50, 100].map(n => seg("n", n, `${n} 問`, f.n, f.scope === "FE" && n > 60)).join("") + (f.scope === "FE" ? seg("n", 60, "60 問", f.n) : "");
const moreText = (f, people) => `${f.scope === "mix" ? `配分 ${f.ratio}・` : ""}${yearText(f)}・${esc(schemeOf(state.scheme).name)}の分野・${f.cmode === "custom" ? "比率を指定" : "出題傾向どおり"}・${f.targets ? f.targets.length : people} 名`;
V.create = async () => {
  if (state.created) return createdView();
  if (!state.f) state.f = newForm();
  const f = state.f, people = (await api.trainees()).filter(t => t.active), sc = schemeOf(state.scheme);
  return `<div class="head"><div><h1>テストを作成${info("対象者全員がまだ解いていない問題を、選んだ年度から偏りなく選びます。")}</h1></div></div>
  <form class="narrow" id="create-form" novalidate>
    <div class="field"><label class="lab" for="c-name">名称</label><input id="c-name" class="title-input" type="text" value="${esc(f.title)}" placeholder="空欄なら「（出題範囲） 第 N 回」"></div>
    <fieldset class="field"><legend class="lab">出題する試験</legend>
      <div class="seg">${seg("scope", "mix", "混合", f.scope)}${seg("scope", "IP", `${EX.IP}のみ`, f.scope)}${seg("scope", "FE", `${EX.FE}のみ`, f.scope)}</div></fieldset>
    <fieldset class="field"><legend class="lab">問題数${info(`${EX.FE}のみの場合は 60 問まで（科目A の本番は 60 問）。`)}</legend><div class="seg" id="n-opts">${nOpts(f)}</div></fieldset>
    <div class="field"><label class="lab" for="c-date">実施日</label><input id="c-date" type="date" value="${esc(f.date)}"></div>
    <details class="more"><summary>詳細設定<span id="more-sum">${moreText(f, people.length)}</span></summary><div>
      <fieldset class="field" id="ratio-opts" ${f.scope === "mix" ? "" : "hidden"}><legend class="lab">配分（${EX.IP}：${EX.FE}）</legend>
        <div class="seg">${["7:3", "6:4", "5:5"].map(r => seg("ratio", r, r, f.ratio)).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">年度</legend>
        <div class="seg">${seg("ymode", "all", "すべて", f.ymode)}${seg("ymode", "pick", "指定する", f.ymode)}</div>
        <div class="checks" id="year-opts" style="margin-top:10px" ${f.ymode === "pick" ? "" : "hidden"}>${boot.stats.years.map(y => `<label><input type="checkbox" name="year" value="${y}" ${f.years.includes(y) ? "checked" : ""}>${y}年度</label>`).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">分野の体系${info(SCHEME_TIP)}</legend>${schemeSeg()}</fieldset>
      <fieldset class="field"><legend class="lab">分野の比率${info(`既定は試験ごとの出題傾向（IP ${Object.values(sc.weights.IP).join(":")}、FE ${Object.values(sc.weights.FE).join(":")}${state.scheme === "new" ? "。新制度は仮の値" : ""}）。指定すると両方の試験に同じ比率を使います。`)}</legend>
        <div class="seg">${seg("cmode", "trend", "出題傾向どおり", f.cmode)}${seg("cmode", "custom", "指定する", f.cmode)}</div>
        <div class="weights" id="cw-opts" style="margin-top:10px" ${f.cmode === "custom" ? "" : "hidden"}>${sc.categories.map(c => `<label>${esc(c)}（%）<input type="number" name="cw" data-c="${esc(c)}" min="0" max="100" step="1" value="${f.cw[c] ?? 0}"></label>`).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">対象者</legend>
        <div class="checks" id="targets">${people.map(t => `<label><input type="checkbox" name="target" value="${esc(t.id)}" ${!f.targets || f.targets.includes(t.id) ? "checked" : ""}>${esc(t.name)}</label>`).join("") || `<span class="sub">有効な受講者がいません</span>`}</div></fieldset>
      <div class="field"><label class="lab" for="c-limit">制限時間（分）</label><input id="c-limit" type="number" min="0" max="300" value="${f.time_limit}" style="width:120px"></div>
    </div></details>
    <div id="plan" aria-live="polite" style="margin-bottom:24px"><p class="sub">計算しています…</p></div>
    <button class="btn primary" type="submit">作成する</button>
  </form>`;
};
afterRender.create = () => { if (!state.created) refreshPlan(0); };
function refreshPlan(delay = 150) {
  clearTimeout(planTimer);
  planTimer = setTimeout(async () => {
    const el = document.getElementById("plan"); if (!el) return;
    const f = state.f, seq = ++planSeq;
    if (f.ymode === "pick" && !f.years.length) { lastPlan = null; el.innerHTML = `<div class="alert"><p>年度を選んでください</p></div>`; return; }
    if (f.cmode === "custom") { const s = Object.values(f.cw).reduce((a, b) => a + (+b || 0), 0); if (s !== 100) { lastPlan = null; el.innerHTML = `<div class="alert"><p>比率の合計 ${s}%（100% に）</p></div>`; return; } }
    try {
      const p = await api.plan(formToApi(f));
      if (seq !== planSeq) return;
      lastPlan = p;
      el.innerHTML = planHTML(p, f);
      wrapTables(el);
    } catch (e) { if (seq === planSeq) { lastPlan = null; el.innerHTML = `<div class="alert"><p>${esc(e.message)}</p></div>`; } }
  }, delay);
}
function planHTML(p, f) {
  const multi = p.rows.length > 1;
  const cell = x => `<td class="num">${x.n}<span class="line2 ${x.n > x.avail ? "red" : ""}">残り ${x.avail}</span></td>`;
  const table = `<details style="margin-top:4px"><summary class="sub" style="cursor:pointer;font-size:14px">内訳を見る</summary>
    <table style="margin-top:8px"><thead><tr><th>分野${info("「残り」は対象者全員が未出題で、ほかのテストにも予約されていない問題の数です。")}</th>${p.rows.map(r => `<th class="num">${EX[r.exam]}</th>`).join("")}</tr></thead><tbody>
    ${p.categories.map(c => `<tr><td><i class="dot" style="background:${colorOf(c)}"></i>${esc(c)}</td>${p.rows.map(r => cell(r.cats[c])).join("")}</tr>`).join("")}</tbody></table></details>`;
  const sum = `<p style="margin:0"><b>計 ${p.n} 問</b>　<span class="sub">${multi ? p.rows.map(r => `${EX[r.exam]} ${r.n}`).join("・") : EX[p.rows[0].exam]}・${yearText(f)}・${p.targets} 名</span></p>`;
  if (!p.short) return sum + table;
  return `<div class="alert"><p><b>未出題の問題が ${p.n - p.can} 問足りません</b></p>
    ${p.can ? `<div class="acts"><button class="btn small line" type="button" data-act="create-can">出題できる ${p.can} 問で作る</button></div>` : ""}</div>${table}`;
}
function createdView() {
  const c = state.created;
  return `<div class="head"><div><h1>${esc(c.label)}を作成しました</h1><p class="meta">${esc(c.title)}・${esc(c.date)}・${c.n} 問・${c.targets} 名</p></div></div>
  ${docSteps(c)}
  ${c.shortage ? `<p class="foot">足りない ${c.shortage} 問を除いて作成しました</p>` : ""}
  <div class="acts" style="margin-top:24px"><a class="btn" href="#home">一覧へ</a><button class="btn" data-act="create-again">続けて作成</button></div>`;
}
async function doCreate(allowShort, btn) {
  const res = await run(() => api.create_session({ ...formToApi(state.f), allow_short: allowShort }), btn);
  if (!res) return;
  state.created = res; state.f = null;
  toast("作成しました"); render(); view.focus();
}

/* ---------- スキャンの取込 ---------- */
const fileInput = `<input id="s-file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,image/*" multiple hidden>`;
const camInput = `<input id="s-cam" type="file" accept="image/*" capture="environment" hidden>`;
V.scan = async () => {
  const st = state.scan, head = `<div class="head"><div><h1>スキャンを取り込む</h1></div></div>`;
  if (st.phase === "run") return head + `<p class="done-line" id="scan-status" role="status" aria-live="polite">${esc(st.message || "処理しています…")}</p><div class="progress"><i id="prog"></i></div>`;
  const issues = await api.scan_issues();
  const drop = `<div class="drop" id="drop">${fileInput}${camInput}
      <p style="margin:0 0 20px"><b class="d-only">PDF をドロップ</b><b class="m-only">解答用紙を撮影</b>${info("順番・上下の向きはそろえなくてかまいません。テスト回と受講者は QR で判別します。PDF・JPEG・PNG・TIFF。複合機は 200〜300dpi・グレーを推奨。")}</p>
      <div class="acts" style="justify-content:center"><label class="btn primary m-only" for="s-cam">カメラで撮影</label>${boot.native ? `<button class="btn primary d-only" data-act="scan-pick">ファイルを選ぶ</button>` : `<label class="btn primary d-only" for="s-file">ファイルを選ぶ</label>`}<label class="btn line m-only" for="s-file">ファイルを選ぶ</label></div>
      ${boot.settings.watch_folder ? `<p class="sub" style="margin:16px 0 0;font-size:13px">監視フォルダ ${esc(boot.settings.watch_folder)} に置いたファイルも自動で取り込みます</p>` : ""}</div>`;
  const done = st.results.length ? resultHTML(st.results) : "";
  return head + done + (await issuesHTML(issues)) + (st.results.length ? `<div class="acts" style="margin-top:24px"><button class="btn" data-act="scan-new">ほかを取り込む</button></div>` : drop);
};
const secSum = (results, k) => results.reduce((a, r) => a + ((r.secondary || {})[k] || 0), 0);
const secErrors = results => [...new Set(results.map(r => (r.secondary || {}).error).filter(Boolean))];
function resultHTML(results) {
  const sum = k => results.reduce((a, r) => a + (r[k] || 0), 0), sessions = [...new Set(results.flatMap(r => r.sessions))];
  const failed = results.filter(r => r.status === "failed");
  return `<p class="done-line" style="margin-bottom:8px">${sum("ok")} 名分を採点しました${results.some(r => r.already) ? "（取り込み済みのファイルを含む）" : ""}</p>
    <div class="acts" style="margin-bottom:16px">${sessions.map(s => `<a class="btn ${sessions.length === 1 ? "primary" : ""}" href="#results/${esc(s)}">${esc(s)} の結果</a>`).join("")}${sessions.map(s => `<a class="btn line" href="#spot/${esc(s)}" data-tip="${esc(SPOT_TIP)}">${sessions.length > 1 ? `${esc(s)} の` : ""}抜き取り確認</a>`).join("")}</div>
    ${failed.map(r => `<div class="alert"><p><b>取り込めません（${esc(r.file)}）</b>　${esc(r.error)}</p></div>`).join("")}
    <details class="more"><summary>詳細</summary><div><ul class="facts">
      ${results.map(r => `<li><b>${r.pages}</b><span>${esc(r.file)}　ページ${r.already ? "（取り込み済み）" : ""}</span><span></span></li>`).join("")}
      <li><b>${sum("rotated180")}</b><span>上下逆を補正</span><span></span></li>
      <li><b>${sum("duplicate")}</b><span>二重スキャン（先のページを採用）</span><span></span></li>
      <li><b>${sum("unreadable") + sum("unknown")}</b><span>読めないページ・別の用紙</span><span></span></li>
      ${secSum(results, "sent") ? `<li><b>${secSum(results, "sent")}</b><span>二次判定で読み直した欄（うち ${secSum(results, "agreed")} 欄を確定）</span><span></span></li>` : ""}</ul></div></details>
    ${secErrors(results).map(e => `<div class="alert"><p><b>二次判定を使えませんでした</b>　${esc(e)}　確信が持てない欄は要確認のままです。結果の画面から読み直せます。</p></div>`).join("")}`;
}
async function issuesHTML(issues) {
  if (!issues.length) return "";
  const imgs = await Promise.all(issues.map(i => (i.image ? api.image(i.image).catch(() => null) : null)));
  const opts = {};
  for (const i of issues) if (i.session_id && !opts[i.session_id]) opts[i.session_id] = await api.scan_assignable(i.session_id).catch(() => []);
  if (issues.some(i => !i.session_id && i.status !== "duplicate")) opts[""] = await api.scan_assignable_all().catch(() => []);
  return `<section class="sec" id="issues"><h2>対応が必要なページ ${issues.length}</h2>${issues.map((i, k) => `<div class="issue">
      ${imgs[k] ? `<img src="${imgs[k]}" alt="${esc(i.file)} ${i.page} ページ目">` : "<span></span>"}
      <div><p style="margin:0"><b>${i.status === "duplicate" ? "二重スキャン" : i.status === "unknown" ? "このアプリの用紙ではない" : "読めないページ"}</b>　<span class="sub">${esc(i.file)}・${i.page} ページ目${i.sheet_id ? `・${esc(i.sheet_id)}` : ""}</span></p>
        <p class="sub" style="margin:2px 0 0;font-size:13px">${esc(i.reason)}</p>
        <div class="acts">${i.status === "duplicate" ? `<button class="btn small line" data-act="dup-replace" data-p="${i.id}">こちらを採用</button><button class="btn small" data-act="discard" data-p="${i.id}">先のページのまま</button>`
          : `${assignSelect(i, opts)}<button class="btn small line" data-act="assign" data-p="${i.id}">割り当てる</button><button class="btn small" data-act="discard" data-p="${i.id}">破棄</button>`}</div></div></div>`).join("")}</section>`;
}
function assignSelect(i, opts) {
  const list = opts[i.session_id || ""] || [];
  return `<label class="sr" for="as-${i.id}">受講者</label><select id="as-${i.id}"><option value="">受講者を選ぶ</option>${list.map(o => `<option value="${esc(o.sheet_id)}">${o.session ? `${esc(o.session)}・` : ""}${esc(o.name)}</option>`).join("")}</select>`;
}
async function ingestFiles(files) {
  if (!files.length) return;
  state.scan = { phase: "run", results: [], message: "読み込んでいます…" };
  await render();
  const poll = setInterval(async () => {
    const p = await api.scan_progress().catch(() => null), st = document.getElementById("scan-status"), bar = document.getElementById("prog");
    if (p && p.total && st) { st.textContent = `${p.file}　${p.done} / ${p.total} ページを読み取りました`; bar.style.width = `${(p.done / p.total) * 100}%`; }
  }, 400);
  const results = [];
  try {
    for (const f of files) {
      if (typeof f === "string") continue;
      const r = await run(async () => api.scan_upload(f.name, await fileToB64(f)));
      if (r) results.push(...r);
    }
  } finally { clearInterval(poll); }
  state.scan = { phase: "done", results };
  await refreshBoot(); render();
}
async function pickNative() {
  state.scan = { phase: "run", results: [], message: "ファイルを選んでください…" };
  await render();
  const poll = setInterval(async () => {
    const p = await api.scan_progress().catch(() => null), st = document.getElementById("scan-status"), bar = document.getElementById("prog");
    if (p && p.total && st) { st.textContent = `${p.file}　${p.done} / ${p.total} ページを読み取りました`; bar.style.width = `${(p.done / p.total) * 100}%`; }
  }, 400);
  const r = await run(() => api.scan_pick());
  clearInterval(poll);
  state.scan = { phase: r && r.length ? "done" : "idle", results: r || [] };
  await refreshBoot(); render();
}

/* ---------- 分析 ---------- */
V.analysis = async id => {
  const list = (await api.sessions()).filter(s => s.scanned);
  if (!list.length) return `<div class="head"><div><h1>分析</h1></div></div><div class="empty"><p>答案を取り込んだテストがありません。</p></div>`;
  const sid = id && list.some(s => s.id === id) ? id : list[0].id;
  const a = await api.analysis(sid, state.scheme), C = a.categories, avg = a.average;
  const pick = `<div class="acts">${schemeSeg()}<label class="sub" for="a-sess" style="font-size:14px">テスト回</label>${sel("a-sess", "テスト回", sid, list.map(s => [s.id, `${s.label} ${s.date}`]))}</div>`;
  const reach = a.people.filter(p => p.rate >= TARGET).length;
  const exCat = (e, c) => { const qs = a.questions.filter(q => q.exam === e && q.category === c), t = qs.reduce((s, q) => s + q.total, 0); return { r: t ? qs.reduce((s, q) => s + q.correct, 0) / t : null, n: qs.length }; };
  const exams = [...new Set(a.questions.map(q => q.exam))];
  const hard = [...a.questions].sort((x, y) => (x.correct / (x.total || 1)) - (y.correct / (y.total || 1)) || x.q - y.q).slice(0, 10);
  const panel = state.anaTab === "follow"
    ? (a.follow.length ? `<table><thead><tr><th>氏名</th><th>30% 未満の分野</th><th class="num">総合</th></tr></thead><tbody>${a.follow.map(p => `<tr class="rowlink" tabindex="0" data-act="go" data-go="sheet/${esc(p.sheet_id)}"><td><b>${esc(p.trainee.name)}</b></td><td>${p.flagged.map(c => `<span class="flag" data-tip="${p.by_category[c].c}/${p.by_category[c].t} 問">▲ ${esc(c)} ${pc(rate(p.by_category[c]))}%</span>`).join("　") || `<span class="sub">―</span>`}</td><td class="num">${pc(p.rate)}%</td></tr>`).join("")}</tbody></table>` : `<p class="sub">要フォローの受講者はいません</p>`)
    : `<table><thead><tr><th>問</th><th>分野</th><th>出典</th><th class="num">正答率</th><th class="m-hide">選ばれた答え</th></tr></thead><tbody>${hard.map(q => `<tr><td class="nowrap"><b>問${q.q}</b></td><td><i class="dot" style="background:${colorOf(q.category)}"></i>${esc(q.category)}</td><td class="sub">${esc(q.source)}</td><td class="num" data-tip="${q.correct}/${q.total} 名"><b>${pc(q.correct / (q.total || 1))}%</b></td><td class="sub m-hide">${["1", "2", "3", "4"].map(k => `${k}:${q.choices[k]}`).join(" ")}　正解 ${esc(q.answer)}</td></tr>`).join("")}</tbody></table>`;
  const weak = a.weakest;
  return `<div class="head"><div><h1>${weak ? `${esc(weak)}が最も低く、<span class="nowrap">平均 ${pc(avg[weak])}%</span>` : "分析"}</h1><p class="meta">${esc(a.session.label)}・${a.people.length} 名</p></div>${pick}</div>
    <div class="kpis"><div class="kpi"><b>${pc(avg.total)}%</b><span>平均正答率</span></div>
      <div class="kpi"><b>${reach}<small> / ${a.people.length} 名</small></b><span>60% 以上</span></div>
      <div class="kpi ${a.follow.length ? "alert" : ""}"><b>${a.people.filter(p => p.flagged.length).length}<small> 名</small></b><span>30% 未満の分野あり</span></div></div>
    <div class="split"><section><h2>推移</h2>
      <div class="legend">${C.map(c => `<span><i style="background:${colorOf(c)}"></i>${esc(c)}</span>`).join("")}</div>
      <div class="fig" id="trend" data-series="${esc(JSON.stringify(a.trend))}" data-cats="${esc(JSON.stringify(C))}" role="img" aria-label="分野別の平均正答率の推移（${esc(a.trend.map(r => `${r.session} ${C.map(c => `${c} ${pc(r[c])}%`).join("・")}`).join("／"))}）"></div></section>
      <section><h2>試験別${info("同期平均。分野ごとの問題数が少ないため、差は参考値です。")}</h2>
        <table><thead><tr><th>分野</th>${exams.map(e => `<th class="num">${EX[e]}</th>`).join("")}</tr></thead><tbody>
        ${C.map(c => `<tr><td><i class="dot" style="background:${colorOf(c)}"></i>${esc(c)}</td>${exams.map(e => { const x = exCat(e, c); return x.r == null ? `<td class="num sub">―</td>` : `<td class="num" data-tip="${x.n} 問"><span class="${x.r < FLOOR ? "flag" : ""}">${x.r < FLOOR ? "▲ " : ""}${pc(x.r)}%</span><span class="sr">（${x.n} 問）</span></td>`; }).join("")}</tr>`).join("")}</tbody></table></section></div>
    <section class="sec">${tabsHTML("ana", state.anaTab, [["follow", `要フォロー ${a.follow.length}`], ["questions", "正答率の低い問題"]])}
      <div role="tabpanel" id="panel-ana" aria-labelledby="tab-ana-${state.anaTab}">${panel}</div></section>`;
};
function drawTrend(el, data, C) {
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight, m = { l: 40, r: Math.max(112, Math.max(...C.map(c => c.length)) * 12 + 50), t: 14, b: 30 };
    const x = i => m.l + (W - m.l - m.r) * (i + 0.5) / data.length, y = v => m.t + (H - m.t - m.b) * (1 - v);
    let s = [0, .25, .5, .75, 1].map(t => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text>`).join("");
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(FLOOR)}" y2="${y(FLOOR)}" stroke="var(--sub)" stroke-dasharray="4 3"/><text x="${m.l + 4}" y="${y(FLOOR) - 5}">下限の目安 30%</text>`;
    s += data.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(d.session)}</text>`).join("");
    const ends = [];
    C.forEach((c, k) => {
      const pts = data.map((d, i) => [i, d[c]]).filter(([, v]) => v != null);
      if (!pts.length) return;
      s += `<polyline fill="none" stroke="${COLORS[k]}" stroke-width="2" stroke-dasharray="${DASHES[k]}" points="${pts.map(([i, v]) => `${x(i)},${y(v)}`).join(" ")}"/>`;
      s += pts.map(([i, v]) => `<circle cx="${x(i)}" cy="${y(v)}" r="4.5" fill="${COLORS[k]}" stroke="var(--bg)" stroke-width="2"/><circle cx="${x(i)}" cy="${y(v)}" r="14" fill="transparent" data-tip="${esc(data[i].session)}・${esc(c)} ${pc(v)}%"/>`).join("");
      ends.push([y(pts[pts.length - 1][1]), c, pts[pts.length - 1][1]]);
    });
    ends.sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < ends.length; i++) ends[i][0] = Math.max(ends[i][0], ends[i - 1][0] + 16);
    s += ends.map(([yy, c, v]) => `<text x="${x(data.length - 1) + 12}" y="${yy + 4}" style="fill:var(--ink)">${esc(c)} ${pc(v)}%</text>`).join("");
    el.innerHTML = `<svg aria-hidden="true">${s}</svg>`;
  };
  new ResizeObserver(draw).observe(el);
  draw();
}

/* ---------- 名簿・問題・設定 ---------- */
V.data = async id => {
  if (["questions", "roster", "settings"].includes(id)) state.dataTab = id;
  const tab = state.dataTab;
  let body = "", action = "";
  if (tab === "roster") {
    const ts = await api.trainees();
    action = `<label class="btn line" for="r-csv">CSV で登録</label><input id="r-csv" type="file" accept=".csv,text/csv" hidden><button class="btn line" data-act="r-new">1 名追加</button>`;
    body = ts.length ? `<table><thead><tr><th>氏名</th><th>社員番号</th><th class="m-hide">入社年度・所属</th><th>状態</th></tr></thead><tbody>
      ${ts.map(t => `<tr class="rowlink ${t.active ? "" : "off"}" tabindex="0" data-act="side-t" data-t="${esc(t.id)}"><td><b>${esc(t.name)}</b></td><td>${esc(t.employee_no)}</td><td class="m-hide">${esc(t.cohort)}</td><td>${t.active ? "有効" : `<span class="chip">無効</span>`}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty"><p>CSV（見出し: 社員番号・氏名・入社年度）で登録できます。</p></div>`;
  } else if (tab === "questions") {
    const qf = state.qf, [res, sets] = await Promise.all([api.questions({ ...qf, scheme_key: state.scheme }), api.content_sets()]);
    action = `<button class="btn line" data-act="c-update">過去問を更新</button>${boot.native ? `<button class="btn line" data-act="c-pick">PDF を取り込む</button>` : `<label class="btn line" for="c-pdf">PDF を取り込む</label>`}<input id="c-pdf" type="file" accept=".pdf,application/pdf" multiple hidden>`;
    const st = [["", "出題の対象"], ["issues", `確かめが必要 ${boot.stats.issues || 0}`], ["unsure", `分野が不確か ${(boot.stats.unsure || {})[state.scheme] || 0}`], ["inactive", `対象外 ${boot.stats.inactive || 0}`]];
    const cls = boot.classify || {};
    if (cls.enabled && (cls.pending || state.clsRun)) action += `<button class="btn line" data-act="cls-start" data-tip="規則で決まらない分野と中分類を、外部 AI で付けます（問題文と出典を送ります）。手で直した分野は変えません。">${state.clsRun ? "分野を付けています…" : `分野を AI で付ける（${cls.pending} 問）`}</button>`;
    body = hintHTML() + (sets.length ? `<details class="more" style="margin-bottom:16px"><summary>取り込んだ回 ${sets.length}<span>最後の確認 ${esc((boot.settings.last_update_check || "なし").replace("T", " "))}</span></summary><div>
        <table><thead><tr><th>回</th><th class="num">問題</th><th class="num">確かめが必要</th><th class="num m-hide">同一問題</th><th class="m-hide">取込日</th></tr></thead><tbody>
        ${sets.map(e => `<tr><td>${esc(e.label)}${e.note ? `<span class="line2 red">${esc(e.note)}</span>` : ""}</td><td class="num">${e.active}<span class="sub">/${e.n}</span></td><td class="num">${e.issues ? `<span class="flag">${e.issues}</span>` : `<span class="sub">0</span>`}</td><td class="num m-hide">${e.duplicates}</td><td class="m-hide sub">${esc(e.imported_at.replace("T", " "))}</td></tr>`).join("")}</tbody></table></div></details>` : "")
      + `<div class="acts" style="margin-bottom:12px">${sel("qf-status", "状態", qf.status, st)}${sel("qf-exam", "試験", qf.exam, [["", "すべての試験"], ["IP", EX.IP], ["FE", EX.FE]])}${sel("qf-year", "年度", qf.year, [["", "すべての年度"], ...boot.stats.years.map(y => [y, `${y}年度`])])}${sel("qf-category", "分野", qf.category, [["", "すべての分野"], ...cats().map(c => [c, c])])}${schemeSeg()}
        <input id="qf-text" type="search" placeholder="本文・出典で探す" value="${esc(qf.text)}" style="width:180px"><span class="sub" style="font-size:14px" id="qcount">${res.total} 問</span></div>
      <table id="q-table"><thead><tr><th>出典</th><th>問題</th><th class="num">正解</th></tr></thead><tbody>
      ${res.items.map(q => `<tr class="rowlink ${q.active ? "" : "off"}" tabindex="0" data-act="side-q" data-q="${esc(q.id)}"><td class="sub">${esc(q.source.replace(/^出典：/, ""))}</td><td>${q.issue ? `<span class="chip warn" data-tip="${esc(q.issue)}">要確認</span> ` : ""}${q.active ? "" : `<span class="chip">対象外</span> `}${esc((q.text || "（PDF の問題）").replace(/^問\s*\d+\s*/, "").split("\n")[0].slice(0, 60))}<span class="line2"><i class="dot" style="background:${colorOf(q.categories[state.scheme])}"></i>${esc(q.categories[state.scheme] || "未分類")}${q.subcategory ? `／${esc(q.subcategory)}` : ""}${q.unsure[state.scheme] ? ` <span class="chip" data-tip="分野を決めきれていません（規則での推定、または AI が決めきれなかった）。違っていたら直してください。">不確か</span>` : ""}</span></td><td class="num nowrap">${esc(q.answer_label)}</td></tr>`).join("") || `<tr><td colspan="3" class="sub">該当なし</td></tr>`}</tbody></table>
      ${res.total > res.items.length ? `<p class="foot">先頭の ${res.items.length} 問を表示しています。条件で絞り込んでください。</p>` : ""}`;
  } else {
    const s = boot.settings;
    body = `<form class="narrow" id="settings-form">
      <div class="field"><label class="lab" for="st-watch">監視フォルダ${info("複合機の「スキャン to フォルダ」の保存先。置かれた PDF を自動で取り込みます。変更はアプリの再起動後に有効になります。")}</label>
        <div class="acts"><input id="st-watch" type="text" value="${esc(s.watch_folder)}" style="flex:1">${boot.native ? `<button type="button" class="btn line" data-act="pick-folder" data-for="st-watch">選ぶ</button>` : ""}</div></div>
      <div class="field"><label class="lab" for="st-backup">バックアップ先${info("毎日 1 回、データとファイルをまとめて保存します。社内ファイルサーバーなど、この PC 以外の場所を選んでください。")}</label>
        <div class="acts"><input id="st-backup" type="text" value="${esc(s.backup_folder)}" style="flex:1">${boot.native ? `<button type="button" class="btn line" data-act="pick-folder" data-for="st-backup">選ぶ</button>` : ""}</div></div>
      <div class="field"><label class="lab" for="st-keep">バックアップの世代</label><input id="st-keep" type="number" min="1" max="365" value="${esc(s.backup_keep)}" style="width:120px"></div>
      <div class="field"><label class="checks"><label><input id="st-kana" type="checkbox" ${s.accept_kana ? "checked" : ""}>解答欄のカタカナ（ア〜エ）を数字として採点する</label></label></div>
      <fieldset class="field" id="st-second"><legend class="lab">外部 AI（Claude）${info("解答欄の二次判定と、問題の分野の分類に使えます（どちらも既定は使わない）。社外に送ってよいか、社内の規程を確かめてから使ってください。")}</legend>
        <div class="acts"><input id="st-sec-key" type="password" autocomplete="off" placeholder="${boot.secondary?.has_key ? "API キーは保存済み（変えるときだけ入力）" : "API キー（sk-ant-…）"}" style="flex:1" aria-label="API キー"><button type="button" class="btn line" data-act="sec-key">キーを保存</button><button type="button" class="btn line" data-act="sec-test">接続を試す</button></div>
        <div class="field" style="margin:8px 0 12px"><label class="lab" for="st-sec-model">モデル</label><input id="st-sec-model" type="text" value="${esc(s.secondary_model)}" style="width:220px"></div>
        <p class="sub" style="margin:0 0 4px;font-size:13px">解答欄の二次判定${info("自前の読取で確信が持てない欄だけを読み直します。2 回聞いて同じ答えで、しかも自前の読取と同じなら確定し、違えば要確認のまま残します。送るのは解答欄の切り抜きだけで、氏名・QR・社員番号は送りません。")}</p>
        <div class="checks"><label><input type="radio" name="st-sec" value="off" ${s.secondary === "off" ? "checked" : ""}>使わない（確信が持てない欄は要確認にする）</label>
          <label><input type="radio" name="st-sec" value="claude" ${s.secondary === "claude" ? "checked" : ""}>外部 AI（Claude）で読み直す</label></div>
        <p class="sub" style="margin:12px 0 4px;font-size:13px">問題の分野${info("解答例・問番号の範囲で決まらない分野と、現行の中分類を、IPA のシラバスに照らして付けます。過去問を取り込んだときに自動で行い、「名簿・問題」からまとめて付け直すこともできます。送るのは問題文と出典だけです。手で直した分野は変えません。")}</p>
        <div class="checks"><label><input id="st-cls" type="checkbox" ${s.classify_ai === "claude" ? "checked" : ""}>規則で決まらない分野と中分類を、外部 AI で付ける</label></div>
        </fieldset>
      <div class="acts"><button class="btn primary" type="submit">保存</button><button type="button" class="btn line" data-act="backup-now">今すぐバックアップ</button></div>
      <dl class="kv" style="margin-top:32px"><dt>データフォルダ</dt><dd>${esc(boot.home)}</dd><dt>最後のバックアップ</dt><dd>${esc(boot.last_backup || "なし")}</dd><dt>バージョン</dt><dd>${esc(boot.version)}</dd><dt>読取</dt><dd>${esc(readerLabel(boot.reader))}</dd><dt>抜き取り確認${info(SPOT_TIP)}</dt><dd id="spot-total">${esc(spotLine(boot.spot))}${boot.spot?.n ? ` <button type="button" class="btn small line" data-act="spot-export" data-tip="確かめた欄を、読取モデルの学習・評価に使う形（labels.csv と画像）で書き出します。氏名・社員番号は含みません。筆跡を学習に使う同意を取ってから使ってください。">書き出す</button>` : ""}</dd></dl></form>`;
  }
  return `<div class="head"><div><h1>名簿・問題</h1>${tab === "questions" ? `<p class="meta">${boot.stats.total} 問${boot.stats.latest?.length ? `・最新 ${esc(boot.stats.latest[0].label)}` : ""}</p>` : ""}</div><div class="acts">${action}</div></div>
  ${tabsHTML("data", tab, [["questions", `問題 ${boot.stats.total}`], ["roster", `受講者 ${boot.trainees}`], ["settings", "設定"]])}
  <div role="tabpanel" id="panel-data" aria-labelledby="tab-data-${tab}">${body}</div>`;
};
async function openSideTrainee(id) {
  const t = id ? (await api.trainees()).find(x => x.id === id) : { id: "", name: "", employee_no: "", cohort: "", active: true };
  document.getElementById("sd-body").innerHTML = `<div class="dhead"><strong id="sd-title">${id ? esc(t.name) : "受講者を追加"}</strong><button class="btn" data-act="close" data-d="side">閉じる</button></div>
  <div class="dbody">
    <div class="field"><label class="lab" for="e-name">氏名</label><input id="e-name" type="text" value="${esc(t.name)}"></div>
    <div class="field"><label class="lab" for="e-no">社員番号</label><input id="e-no" type="text" value="${esc(t.employee_no)}" ${id ? "readonly" : ""}></div>
    <div class="field"><label class="lab" for="e-cohort">入社年度・所属</label><input id="e-cohort" type="text" value="${esc(t.cohort)}"></div>
    <button class="btn primary" data-act="r-save" data-t="${esc(t.id)}">保存</button>
    ${id ? `<h3 style="margin-top:32px">状態</h3><p style="margin:0 0 8px">${t.active ? "有効" : `無効${info("テストの対象者に入りません。成績は残ります。")}`}</p>
    <button class="btn line" data-act="r-toggle" data-t="${esc(t.id)}" data-v="${t.active ? 0 : 1}">${t.active ? "無効にする" : "有効に戻す"}</button>` : ""}
  </div>`;
  if (!side.open) side.showModal();
}
async function openSideQuestion(id) {
  const q = await api.question(id);
  document.getElementById("sd-body").innerHTML = `<div class="dhead"><strong id="sd-title">${esc(q.source.replace(/^出典：/, ""))}</strong><button class="btn" data-act="close" data-d="side">閉じる</button></div>
  <div class="dbody">
    ${q.issue ? `<div class="alert"><p><b>確かめが必要</b>　${esc(q.issue)}</p></div>` : ""}
    ${q.has_pdf ? `<div class="crop" id="q-img"><p class="sub">切り出した範囲を読み込んでいます…</p></div>`
      : q.text ? `<p style="white-space:pre-wrap;margin:0 0 8px">${esc(q.text)}</p><ol style="margin:0 0 16px;padding-left:1.6em">${(q.choices || []).map((c, i) => `<li>${esc(c)}<span class="sub">（${KANA[i + 1]}）</span></li>`).join("")}</ol>` : ""}
    <div class="field"><label class="lab" for="e-ans">正解${info("1〜4。複数正解はカンマ区切り（例 2,4）。全員を正解にする場合は「全員正解」。変更すると、出題済みの回は自動で採点し直されます。")}</label>
      <div class="acts"><input id="e-ans" type="text" value="${esc(q.answer === "ALL" ? "全員正解" : q.answer)}" style="width:140px"><button class="btn line" data-act="q-ans" data-q="${esc(q.id)}">変更</button></div></div>
    ${boot.schemes.map(s => `<div class="field"><label class="lab" for="e-cat-${s.key}">${esc(s.name)}の分野${catHow(q, s.key)}</label>
      <div class="acts">${sel(`e-cat-${s.key}`, `${s.name}の分野`, q.categories[s.key] || "", [["", "未分類"], ...s.categories.map(c => [c, c])])}<button class="btn line" data-act="q-cat" data-q="${esc(q.id)}" data-s="${s.key}">変更</button></div></div>`).join("")}
    <div class="field"><span class="lab">出題</span><div class="acts"><span>${q.active ? "対象" : "対象外"}</span><button class="btn line" data-act="q-active" data-q="${esc(q.id)}" data-v="${q.active ? 0 : 1}">${q.active ? "対象から外す" : "対象に戻す"}</button></div></div>
    <dl class="kv"><dt>問題 ID</dt><dd>${esc(q.id)}</dd><dt>同一問題グループ</dt><dd>${esc(q.group)}${q.group !== q.id ? "（ほかの回と同じ問題）" : ""}</dd></dl>
  </div>`;
  if (!side.open) side.showModal();
  if (q.has_pdf) {
    const src = await api.question_image(id).catch(e => { document.getElementById("q-img").innerHTML = `<p class="sub">${esc(e.message)}</p>`; return null; });
    const box = document.getElementById("q-img");
    if (src && box) box.innerHTML = `<img src="${src}" alt="${esc(q.source)} の問題（IPA の問題冊子から切り出した範囲）">`;
  }
}

/* ---------- 過去問の取込・年次更新 ---------- */
const hintHTML = () => (boot.update_hint ? `<div class="alert" id="update-hint"><p>${esc(boot.update_hint)}</p><div class="acts"><button class="btn small line" data-act="c-update">確認する</button></div></div>` : "");
function openModal(title, body) {
  document.getElementById("md-body").innerHTML = `<div class="dhead"><strong id="md-title">${esc(title)}</strong><button class="btn" data-act="close" data-d="modal">閉じる</button></div><div class="dbody" id="md-main">${body}</div>`;
  if (!modal.open) modal.showModal();
}
const setModal = html => { const el = document.getElementById("md-main"); if (el) el.innerHTML = html; };
const diffHTML = d => `<ul class="facts">${d.answers.map(a => `<li><b>問${a.no}</b><span>正解 ${esc(a.before)} → ${esc(a.after)}</span><span></span></li>`).join("")}
  ${d.added.length ? `<li><b>${d.added.length}</b><span>増える問題（${d.added.slice(0, 10).map(n => `問${n}`).join("・")}）</span><span></span></li>` : ""}
  ${d.removed.length ? `<li><b>${d.removed.length}</b><span>なくなる問題（出題の対象から外します）</span><span></span></li>` : ""}</ul>`;
const importedHTML = rs => `${rs.map(r => r.error ? `<div class="alert"><p><b>${esc(r.label || r.key)}</b>　${esc(r.error)}</p></div>`
  : r.imported ? `<p class="done-line" style="margin:0 0 4px">${esc(r.label)}　${r.n} 問</p><p class="sub" style="margin:0 0 12px;font-size:13px">確かめが必要 ${r.issues}・出題の対象外 ${r.inactive}・ほかの回と同じ問題 ${r.duplicates}${r.warnings.length ? `<br>${r.warnings.map(esc).join("<br>")}` : ""}${r.classify?.started ? `<br>分野を外部 AI で付けています（${r.classify.pending} 問。終わったら知らせます）` : ""}</p>`
  : `<div class="issue-c"><p style="margin:0"><b>${esc(r.label)}</b>　取り込み済みの回です。次の差があります。</p>${diffHTML(r.diff)}<div class="acts"><button class="btn small primary" data-act="c-confirm" data-k="${esc(r.key)}">反映する</button></div></div>`).join("")}
  ${rs.some(r => r.imported && r.issues) ? `<div class="acts" style="margin-top:12px"><button class="btn line" data-act="c-issues">確かめが必要な問題を見る</button></div>` : ""}`;
async function importAll(staged) {
  const out = [];
  for (const s of staged) {
    if (!s.ready) { out.push(s); continue; }
    setModal(`<p role="status">${esc(s.label)} を取り込んでいます…</p><div class="progress"><i style="width:${(out.length / staged.length) * 100}%"></i></div>`);
    const r = await api.content_import(s.key, false).catch(e => ({ ...s, error: e.message }));
    if (r.classify?.started) state.clsRun = true;
    out.push(r);
  }
  await refreshBoot();
  setModal(importedHTML(out));
  if (route().name === "data") render();
}
async function checkUpdates() {
  openModal("過去問を更新", `<p role="status">IPA のページを確認しています…</p>`);
  const r = await api.content_check().catch(e => { setModal(`<div class="alert"><p>${esc(e.message)}</p></div>`); return null; });
  if (!r) return;
  state.cset = r.sets;
  await refreshBoot();
  const ready = r.sets.filter(s => s.ready);
  setModal(!r.sets.length ? `<p class="done-line">新しい回はありません</p><p class="sub">最後の確認 ${esc(r.checked_at.replace("T", " "))}</p>`
    : `<p style="margin:0 0 12px">${ready.length ? "まだ取り込んでいない回があります。" : "取り込める回はありません。"}</p>
    <div class="checks" style="flex-direction:column;align-items:flex-start">${r.sets.map((s, i) => s.ready
      ? `<label><input type="checkbox" name="cset" value="${i}" checked>${esc(s.label)}</label>`
      : `<p class="sub" style="margin:0">${esc(s.label)}：${esc(s.notes.join("・"))}</p>`).join("")}</div>
    ${ready.length ? `<div class="acts" style="margin-top:16px"><button class="btn primary" data-act="c-dl">取り込む</button></div>` : ""}
    <p class="sub" style="margin-top:16px;font-size:13px">IPA のサイトにつながらない場合は、IPA の PDF（問題冊子と解答例）をダウンロードして「PDF を取り込む」から選んでください。</p>`);
}
async function downloadChecked() {
  const picked = [...document.querySelectorAll("input[name=cset]:checked")].map(x => state.cset[+x.value]);
  const staged = [];
  for (const [k, s] of picked.entries()) {
    setModal(`<p role="status">${esc(s.label)} をダウンロードしています…（${k + 1} / ${picked.length}）</p>`);
    staged.push(await api.content_download(s.key, s.qs, s.ans).catch(e => ({ key: s.key, label: s.label, ready: false, error: e.message })));
  }
  await importAll(staged);
}
async function uploadPdfs(files) {
  openModal("PDF を取り込む", `<p role="status">読み取っています…</p>`);
  const payload = [];
  for (const f of files) payload.push({ name: f.name, b64: await fileToB64(f) });
  const r = await api.content_upload(payload).catch(e => { setModal(`<div class="alert"><p>${esc(e.message)}</p></div>`); return null; });
  if (r) await afterStage(r);
}
async function afterStage(r) {
  if (!r.sets.length) { setModal(`${r.errors.map(e => `<div class="alert"><p>${esc(e)}</p></div>`).join("") || `<p class="sub">ファイルが選ばれていません</p>`}`); return; }
  await importAll(r.sets);
  if (r.errors.length) document.getElementById("md-main")?.insertAdjacentHTML("afterbegin", r.errors.map(e => `<div class="alert"><p>${esc(e)}</p></div>`).join(""));
}

/* ---------- 操作 ---------- */
const go = target => { location.hash = `#${target}`; };
const refocus = s => document.querySelector(s)?.focus();
[modal, side].forEach(d => {
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.addEventListener("close", () => { document.body.append(toastEl, tip); hideTip(); });
});
document.addEventListener("click", async e => {
  const hit = e.target.closest(".hit");
  if (hit) { state.q = +hit.dataset.q; state.sheetTab = "fix"; render(); return; }
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const act = el.dataset.act, d = el.dataset;
  if (el.closest(".menu")) el.closest(".menu").open = false;
  if (act === "go") { e.preventDefault(); if (d.go.startsWith("sheet/")) state.q = null; go(d.go); }
  if (act === "doc") run(() => openDoc(d.rel), el);
  if (act === "sort") { const k = d.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; await render(); refocus(`[data-act=sort][data-k="${k}"]`); }
  if (act === "print-all") run(async () => { const r = await api.print_graded(d.s, state.scheme, null); if (r.url) window.open(r.url, "_blank"); else toast("印刷用 PDF を開きました"); }, el);
  if (act === "print-one") run(async () => { const r = await api.print_graded(d.s, state.scheme, [d.t]); if (r.url) window.open(r.url, "_blank"); else toast("印刷用 PDF を開きました"); }, el);
  if (act === "reprint") run(async () => { const r = await api.reprint_sheet(d.s, d.t); if (r.url) window.open(r.url, "_blank"); else toast("解答用紙を開きました"); }, el);
  if (act === "cancel-session") { if (!confirm("作成を取り消しますか？ 選んだ問題の予約が外れます。")) return; if (await run(() => api.cancel_session(d.s), el)) { toast("取り消しました"); go("home"); } }
  if (act === "pick") { state.q = +d.q; await render(); refocus("[data-act=set]"); }
  if (act === "step") { moveQ(+d.d); }
  if (act === "tab") { const k = { sheet: "sheetTab", ana: "anaTab", data: "dataTab" }[d.g]; state[k] = d.v; if (d.g === "data") { location.hash = `#data/${d.v}`; return; } await render(); refocus(`#tab-${d.g}-${d.v}`); }
  if (act === "set") {
    const r = await run(() => api.correct(sheetCache.sheet_id, state.q, d.v));
    if (r?.changed) toast(`問${state.q} → ${lab(d.v)}`);
    await render(); refocus(`[data-act=set][data-v="${d.v}"]`);
  }
  if (act === "create-can") doCreate(true, el);
  if (act === "create-again") { state.created = null; state.f = null; render(); view.focus(); }
  if (act === "scan-new") { state.scan = { phase: "idle", results: [] }; render(); }
  if (act === "scan-pick") pickNative();
  if (act === "dup-replace") { if (await run(() => api.scan_replace(+d.p), el)) { toast("差し替えました"); render(); } }
  if (act === "discard") { if (await run(() => api.scan_discard(+d.p), el)) { toast("対応済みにしました"); await refreshBoot(); render(); } }
  if (act === "assign") {
    const v = document.getElementById(`as-${d.p}`).value;
    if (!v) { toast("受講者を選んでください"); return; }
    const r = await run(() => api.scan_assign(+d.p, v), el);
    if (r) { toast("割り当てました。答案の画面で解答を入力してください"); await refreshBoot(); go(`sheet/${r.sheet_id}`); }
  }
  if (act === "close") ({ modal, side })[d.d].close();
  if (act === "side-t") openSideTrainee(d.t);
  if (act === "r-new") openSideTrainee("");
  if (act === "side-q") openSideQuestion(d.q);
  if (act === "r-save") {
    const name = document.getElementById("e-name").value, no = document.getElementById("e-no").value, cohort = document.getElementById("e-cohort").value;
    const r = await run(() => (d.t ? api.update_trainee(d.t, { name, cohort }) : api.add_trainee(name, no, cohort)), el);
    if (r) { side.close(); toast("保存しました"); await refreshBoot(); render(); }
  }
  if (act === "r-toggle") { const r = await run(() => api.update_trainee(d.t, { active: d.v === "1" }), el); if (r) { toast(r.active ? "有効にしました" : "無効にしました"); await refreshBoot(); openSideTrainee(d.t); render(); } }
  if (act === "q-ans") { const r = await run(() => api.set_answer(d.q, document.getElementById("e-ans").value), el); if (r) { toast(`正解を ${r.answer_label} にしました`); openSideQuestion(d.q); render(); } }
  if (act === "q-cat") { const v = document.getElementById(`e-cat-${d.s}`).value; if (!v) return; const r = await run(() => api.set_category(d.q, d.s, v), el); if (r) { toast("分野を変更しました"); openSideQuestion(d.q); render(); } }
  if (act === "c-update") checkUpdates();
  if (act === "c-dl") downloadChecked();
  if (act === "c-pick") { openModal("PDF を取り込む", `<p role="status">ファイルを選んでください…</p>`); const r = await run(() => api.content_pick()); if (r) await afterStage(r); else modal.close(); }
  if (act === "c-confirm") { const r = await run(() => api.content_import(d.k, true), el); if (r) { if (r.classify?.started) state.clsRun = true; await refreshBoot(); setModal(importedHTML([r])); if (route().name === "data") render(); } }
  if (act === "c-issues") { modal.close(); state.qf = { ...state.qf, status: "issues", exam: "", year: "", category: "", text: "" }; if (location.hash === "#data/questions") render(); else go("data/questions"); }
  if (act === "q-active") { const r = await run(() => api.set_question_active(d.q, d.v === "1"), el); if (r) { toast(r.active ? "出題の対象に戻しました" : "出題の対象から外しました"); await refreshBoot(); openSideQuestion(d.q); render(); } }
  if (act === "pick-folder") { const p = await run(() => api.pick_folder()); if (p) document.getElementById(d.for).value = p; }
  if (act === "sec-key") {
    const inp = document.getElementById("st-sec-key"), r = await run(() => api.secondary_set_key(inp.value), el);
    if (r) { boot.secondary = r; inp.value = ""; inp.placeholder = r.has_key ? "API キーは保存済み（変えるときだけ入力）" : "API キー（sk-ant-…）"; toast(r.has_key ? "API キーを保存しました" : "API キーを消しました"); }
  }
  if (act === "sec-test") { const r = await run(() => api.secondary_test(), el); if (r) toast(`つながりました（${r.engine}）`); }
  if (act === "spot-start") { const r = await run(() => api.spot_start(d.s), el); if (r) { state.spotOpen = null; render(); } }
  if (act === "spot-ng") { const prev = state.spotOpen; state.spotOpen = +d.id; if (prev) spotRefresh(prev); spotRefresh(+d.id); }
  if (act === "spot-cancel") { const prev = state.spotOpen; state.spotOpen = null; if (prev) spotRefresh(prev); }
  if (act === "spot-redo") { state.spotOpen = +d.id; spotRefresh(+d.id); }
  if (act === "spot-set") {
    const r = await run(() => api.spot_mark(+d.id, d.v), el);
    if (r && spotCache) {
      const x = spotCache.items.find(i => i.id === r.id); x.truth = r.truth; spotCache.stats = r.stats;
      spotCache.overall = r.overall; boot.spot = r.overall;
      if (state.spotOpen === r.id) state.spotOpen = null;
      spotRefresh(r.id);
      if (!r.ok) toast(`誤読でした。答案を「${lab(r.truth)}」に直しました`);
    }
  }
  if (act === "spot-export") { const r = await run(() => api.spot_export(), el); if (r) toast(`書き出しました: ${r.folder}`); }
  if (act === "cls-start") {
    if (state.clsRun) { const p = await api.classify_progress().catch(() => null); if (p) toast(`分野を付けています（${p.done} / ${p.total} 問）`); return; }
    const r = await run(() => api.classify_start({}), el);
    if (r?.started) { state.clsRun = true; toast(`分野を外部 AI で付けています（${r.pending} 問）。終わったら知らせます`); render(); }
    else if (r) toast(r.running ? "分野を付けている途中です" : "AI で付ける分野はありません");
  }
  if (act === "recheck") {
    const r = await run(() => api.recheck(d.s), el);
    if (r) { toast(r.error ? `二次判定を使えませんでした: ${r.error}` : r.sent ? `${r.sent} 欄を読み直し、${r.agreed} 欄を確定しました` : "読み直す欄はありません"); render(); }
  }
  if (act === "backup-now") { const r = await run(() => api.backup_now(), el); if (r) { toast("バックアップしました"); await refreshBoot(); render(); } }
});
document.addEventListener("keydown", e => {
  const t = e.target.closest?.("[role=tab]");
  if (t && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
    const tabs = [...t.parentElement.querySelectorAll("[role=tab]")], i = tabs.indexOf(t);
    tabs[(i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length].click();
    e.preventDefault(); return;
  }
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.("tr.rowlink")) { e.preventDefault(); e.target.click(); return; }
  if (route().name === "sheet" && !e.target.closest?.("input,select,textarea,[role=tab]") && ![modal, side].some(x => x.open)) {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); moveQ(e.key === "ArrowRight" ? 1 : -1); }
    if (/^[1-4]$/.test(e.key)) document.querySelector(`[data-act=set][data-v="${e.key}"]`)?.click();  // 数字キーで修正
  }
});
view.addEventListener("change", async e => {
  const t = e.target, f = state.f;
  if (t.name === "scheme") {
    const inForm = !!t.closest("#create-form");
    state.scheme = t.value;
    if (inForm) state.f.cw = newForm().cw;
    state.qf.category = "";
    if (!cats().includes(state.sort.key) && !["name", "total"].includes(state.sort.key)) state.sort = { key: "name", dir: 1 };
    await render();
    if (inForm) document.querySelector("#view .more")?.setAttribute("open", "");
    refocus(`#view input[name=scheme][value=${t.value}]`); return;
  }
  if (t.id === "a-sess") { location.hash = `#analysis/${t.value}`; return; }
  if (t.id === "s-file" || t.id === "s-cam") { ingestFiles([...t.files]); return; }
  if (t.id === "c-pdf" && t.files.length) { uploadPdfs([...t.files]); return; }
  if (t.id === "r-csv" && t.files.length) {
    const r = await run(async () => api.import_roster(await fileToB64(t.files[0])));
    if (r) { toast(`追加 ${r.added} 名・更新 ${r.updated} 名${r.errors.length ? `・読めない行 ${r.errors.length}` : ""}`, !!r.errors.length); await refreshBoot(); render(); }
    return;
  }
  if (t.id.startsWith("qf-") && t.id !== "qf-text") { state.qf[t.id.slice(3)] = t.value; await render(); refocus(`#${t.id}`); return; }
  if (t.closest("#create-form")) {
    if (t.name === "scope") { f.scope = t.value; if (f.scope === "FE" && f.n > 60) f.n = 60; if (f.scope !== "FE" && f.n === 60) f.n = 50; document.getElementById("n-opts").innerHTML = nOpts(f); }
    if (t.name === "ratio") f.ratio = t.value;
    if (t.name === "ymode") f.ymode = t.value;
    if (t.name === "n") f.n = +t.value;
    if (t.name === "cmode") f.cmode = t.value;
    if (t.name === "year") f.years = [...document.querySelectorAll("input[name=year]:checked")].map(x => +x.value);
    if (t.name === "target") { const all = [...document.querySelectorAll("input[name=target]")]; const on = all.filter(x => x.checked).map(x => x.value); f.targets = on.length === all.length ? null : on; }
    document.getElementById("ratio-opts").hidden = f.scope !== "mix";
    document.getElementById("year-opts").hidden = f.ymode !== "pick";
    document.getElementById("cw-opts").hidden = f.cmode !== "custom";
    document.getElementById("more-sum").innerHTML = moreText(f, document.querySelectorAll("input[name=target]").length);
    refreshPlan();
  }
});
let searchTimer;
view.addEventListener("input", e => {
  const t = e.target;
  if (t.id === "c-name") state.f.title = t.value;
  if (t.id === "c-date") state.f.date = t.value;
  if (t.id === "c-limit") state.f.time_limit = +t.value || 0;
  if (t.name === "cw") { state.f.cw[t.dataset.c] = +t.value || 0; refreshPlan(); }
  if (t.id === "qf-text") { clearTimeout(searchTimer); searchTimer = setTimeout(async () => { state.qf.text = t.value; await render(); const el = document.getElementById("qf-text"); el?.focus(); el?.setSelectionRange(el.value.length, el.value.length); }, 300); }
});
view.addEventListener("submit", async e => {
  e.preventDefault();
  if (e.target.id === "settings-form") {
    const values = { watch_folder: document.getElementById("st-watch").value.trim(), backup_folder: document.getElementById("st-backup").value.trim(),
      backup_keep: +document.getElementById("st-keep").value || 30, accept_kana: document.getElementById("st-kana").checked,
      secondary: (document.querySelector('input[name="st-sec"]:checked') || {}).value || "off",
      secondary_model: document.getElementById("st-sec-model").value.trim() || "claude-opus-5-5",
      classify_ai: document.getElementById("st-cls")?.checked ? "claude" : "off" };
    const r = await run(() => api.update_settings(values), e.submitter);
    if (r) { boot.settings = r; await refreshBoot(); toast("保存しました"); }
    return;
  }
  if (e.target.id === "create-form") {
    if (!lastPlan) { toast("条件を確かめてください"); return; }
    if (lastPlan.short) { toast("未出題の問題が足りません"); return; }
    doCreate(false, e.submitter);
  }
});
view.addEventListener("dragover", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.add("over"); } });
view.addEventListener("dragleave", e => { const d = e.target.closest("#drop"); if (d) d.classList.remove("over"); });
view.addEventListener("drop", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.remove("over"); ingestFiles([...e.dataTransfer.files]); } });

/* ---------- 起動・監視フォルダからの取込の通知 ---------- */
async function refreshBoot() {
  Object.assign(boot, await api.bootstrap());
  const b = document.getElementById("issue-badge");
  if (b) b.innerHTML = boot.issues ? ` <span class="chip warn" data-tip="対応が必要なページ">${boot.issues}</span>` : "";
}
let evSeq = 0;
async function pollEvents() {
  const evs = await api.events(evSeq).catch(() => []);
  for (const ev of evs) {
    evSeq = Math.max(evSeq, ev.seq);
    if (ev.kind === "classify") {
      state.clsRun = false;
      toast(ev.error ? `分野の分類: ${ev.error}${ev.n ? `（${ev.n} 問は付けました）` : ""}` : `分野を付けました（${ev.n} 問・変わった分野 ${ev.changed}${ev.unsure ? `・不確か ${ev.unsure}` : ""}）`, !!ev.error);
      await refreshBoot(); if (route().name === "data") render();
    }
    if (ev.kind === "scan") { toast(`${ev.file} を取り込みました（${ev.ok} 名${ev.issues ? `・要対応 ${ev.issues}` : ""}）`); await refreshBoot(); if (["home", "scan", "results"].includes(route().name) && state.scan.phase !== "run") render(); }
  }
}
window.addEventListener("hashchange", () => {
  if (route().name === "scan" && state.scan.phase !== "run") state.scan = { phase: "idle", results: [] };
  if (route().name === "create" && state.created) state.created = null;
  render(); window.scrollTo(0, 0); view.focus({ preventScroll: true });
});
(async () => {
  try { await refreshBoot(); } catch (e) { view.innerHTML = `<div class="alert"><p><b>起動できません: ${esc(e.message)}</b></p></div>`; return; }
  state.scheme = boot.settings.scheme || "new";
  await render();
  setInterval(pollEvents, 3000);
})();
window.app = { state, render, boot };
}
