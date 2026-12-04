{
const D = window.MOCK;
const CATS = ["ストラテジ", "マネジメント", "テクノロジ"];
const CV = { "ストラテジ": "var(--s1)", "マネジメント": "var(--s2)", "テクノロジ": "var(--s3)" };
const DASH = { "ストラテジ": "", "マネジメント": "6 3", "テクノロジ": "2 3" };
const EX = { IP: "ITパスポート", FE: "基本情報" };
const EXAMS = ["IP", "FE"];
const KANA = { 1: "ア", 2: "イ", 3: "ウ", 4: "エ" };
const FLOOR = 0.30, TARGET = 0.60;
const XI = 0.24;  // × は中央を空けて四隅だけに描く（筆跡を隠さない）。印刷物と同じ値
const YEARS = [2021, 2022, 2023, 2024, 2025];
const APP = "過去問テスト採点";
// 登録済み問題数（1 年度あたり・見本の値）と、出題時の分野の比率（既定）
const BANKN = { IP: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 }, FE: { "ストラテジ": 12, "マネジメント": 9, "テクノロジ": 39 } };
const CR = { IP: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 }, FE: { "ストラテジ": 20, "マネジメント": 15, "テクノロジ": 65 } };
const BANK_TOTAL = Object.fromEntries(EXAMS.map(e => [e, CATS.reduce((s, c) => s + BANKN[e][c], 0) * YEARS.length]));
const view = document.getElementById("view");
const tip = document.getElementById("tip");
const toastEl = document.getElementById("toast");

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pc = r => Math.round(r * 100);
const rate = o => (o.t ? o.c / o.t : 0);
const Q = Object.fromEntries(D.questions.map(q => [q.no, q]));
const TR = Object.fromEntries(D.trainees.map(t => [t.id, { ...t, active: true }]));
const NT = D.trainees.length;
const BOX = Object.fromEntries(D.layout.boxes.map(b => [b.question, b]));
const sheets = D.sheets.map(s => ({ ...s, answers: s.answers.map(a => ({ ...a, original: a.value })) }));
const SH = Object.fromEntries(sheets.map(s => [s.traineeId, s]));
const corrections = [];
const lab = v => (v === "" ? "無解答" : v);
// 用語の説明は本文に書かず、ⓘ のツールチップに入れる
const info = text => `<button type="button" class="info" data-tip="${esc(text)}" aria-label="説明: ${esc(text)}">i</button>`;
const newForm = () => ({ name: "", nameEdited: false, date: "2027-01-14", scope: "mix", ratio: "6:4", ymode: "all", years: [2025], n: 20,
  cmode: "trend", cw: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 } });
const state = {
  tid: null, q: null, sheetTab: "fix", sort: { key: "name", dir: 1 },
  scan: "idle", scanCase: "ok", dupReplace: false, assigned: "", shots: [],
  created: null, newSess: [], dataTab: "questions", qf: { exam: "", year: "", cat: "" },
  ana: "第3回", anaTab: "people", order: "roster", f: newForm(),
};

/* ---------- 出題の計画（最大剰余で配分） ---------- */
function alloc(n, weights) {
  const keys = Object.keys(weights), sum = keys.reduce((a, k) => a + weights[k], 0) || 1;
  const raw = keys.map(k => [k, n * weights[k] / sum]);
  const out = Object.fromEntries(raw.map(([k, v]) => [k, Math.floor(v)]));
  let left = n - Object.values(out).reduce((a, b) => a + b, 0);
  raw.sort((a, b) => (b[1] % 1) - (a[1] % 1)).forEach(([k]) => { if (left > 0) { out[k]++; left--; } });
  return out;
}
const zero = () => { const o = {}; EXAMS.forEach(e => { o[e] = {}; YEARS.forEach(y => { o[e][y] = Object.fromEntries(CATS.map(c => [c, 0])); }); }); return o; };
// 年度に順番に割り振って記録する（見本用）
const spread = (m, e, per, ys, k) => { let i = k; CATS.forEach(c => { for (let j = 0; j < per[c]; j++) m[e][ys[i++ % ys.length]][c]++; }); };
const USED = zero(), RES = zero();
D.questions.forEach(q => { USED[q.exam][q.year][q.category]++; });                                        // 第3回
[[YEARS.slice(2), 1], [[2024], 2]].forEach(([ys, k]) => EXAMS.forEach(e => spread(USED, e, alloc(e === "IP" ? 12 : 8, CR[e]), ys, k)));  // 第1回・第2回
EXAMS.forEach(e => spread(RES, e, alloc(e === "IP" ? 12 : 8, CR[e]), YEARS, 3));                           // 第4回（作成済み・未採点 → 予約）
const examsOf = f => (f.scope === "mix" ? EXAMS : [f.scope]);
const yearsOf = f => (f.ymode === "all" ? YEARS : f.years);
const weightsOf = (f, e) => (f.cmode === "custom" ? f.cw : CR[e]);
const cwSum = f => CATS.reduce((s, c) => s + (+f.cw[c] || 0), 0);
const cwOk = f => f.cmode !== "custom" || cwSum(f) === 100;
function plan(f) {
  const ex = examsOf(f), [a, b] = f.ratio.split(":").map(Number);
  const en = f.scope === "mix" ? alloc(f.n, { IP: a, FE: b }) : { [f.scope]: f.n };
  const rows = ex.map(e => {
    const per = alloc(en[e], weightsOf(f, e));
    const cats = Object.fromEntries(CATS.map(c => [c, { n: per[c], avail: yearsOf(f).reduce((s, y) => s + BANKN[e][c] - USED[e][y][c] - RES[e][y][c], 0) }]));
    return { e, cats, n: en[e] };
  });
  const can = rows.reduce((s, r) => s + CATS.reduce((t, c) => t + Math.min(r.cats[c].n, r.cats[c].avail), 0), 0);
  return { rows, short: can < f.n, can };
}
const SCOPE_NAME = { mix: "IT パスポート・基本情報 混合テスト", IP: "IT パスポート テスト", FE: "基本情報 テスト" };
const nextNo = () => 5 + state.newSess.length;
const formName = f => (f.nameEdited ? f.name : `${SCOPE_NAME[f.scope]} 第${nextNo()}回`);
const yearText = f => (f.ymode === "all" ? "全年度" : f.years.length ? f.years.join("・") + "年度" : "年度未選択");
const scopeShort = f => `${f.scope === "mix" ? `混合 ${f.ratio}` : `${EX[f.scope]}のみ`}・${yearText(f)}`;
const activeTrainees = () => D.trainees.filter(t => TR[t.id].active);

/* ---------- 採点 ---------- */
function grade(s) {
  const byCat = Object.fromEntries(CATS.map(c => [c, { c: 0, t: 0 }]));
  const byEx = Object.fromEntries(EXAMS.map(e => [e, { c: 0, t: 0 }]));
  let score = 0;
  const rows = s.answers.map(a => {
    const q = Q[a.q], ok = a.value === String(q.answer);
    byCat[q.category].t++; byEx[q.exam].t++;
    if (ok) { byCat[q.category].c++; byEx[q.exam].c++; score++; }
    return { ...a, ok, q: a.q, answer: q.answer, cat: q.category, sub: q.subcategory, exam: q.exam, year: q.year };
  });
  return { score, n: rows.length, byCat, byEx, rows };
}
const flagged = g => CATS.filter(c => rate(g.byCat[c]) < FLOOR);
const aiCount = s => s.answers.filter(a => a.method === "low_confidence").length;
const cohortNow = () => {
  const g = sheets.map(grade), avg = f => g.reduce((a, x) => a + f(x), 0) / g.length;
  const out = { total: avg(x => x.score / x.n) };
  CATS.forEach(c => { out[c] = avg(x => rate(x.byCat[c])); });
  EXAMS.forEach(e => { out[e] = avg(x => rate(x.byEx[e])); });
  return out;
};
const cohortPast = name => {
  const rows = Object.values(D.history).map(h => h.find(x => x.session === name)).filter(Boolean);
  const out = {};
  CATS.forEach(c => { out[c] = rows.reduce((a, x) => a + x[c], 0) / rows.length; });
  out.total = (out["ストラテジ"] * 7 + out["マネジメント"] * 4 + out["テクノロジ"] * 9) / 20;
  return out;
};
const SESS = () => [
  ...state.newSess.map(s => ({ name: `第${s.no}回`, date: s.date, status: "new", scope: s.scope, n: s.n })).reverse(),
  { name: "第4回", date: "2026-12-24", status: "ready", scope: "混合 6:4・全年度", n: 20 },
  { name: "第3回", date: D.testSession.date, status: "graded", scope: "混合 6:4・全年度", n: 20, cur: true, got: sheets.length, avg: cohortNow().total },
  { name: "第2回", date: "2026-11-26", status: "graded", scope: "混合 6:4・2024年度のみ", n: 20, got: NT, avg: cohortPast("第2回").total, odd: true },
  { name: "第1回", date: "2026-11-12", status: "graded", scope: "混合 6:4・全年度", n: 20, got: NT, avg: cohortPast("第1回").total },
];
// 正答率のセル。問題数はツールチップと読み上げで出す
const pctTd = (r, c, t, warn) => `<td class="num" data-tip="${c}/${t} 問"><span class="${warn ? "flag" : ""}">${warn ? "▲ " : ""}${pc(r)}%</span><span class="sr">（${c}/${t} 問）</span></td>`;
const FLOOR_TIP = "▲ は分野別の下限の目安（30%）未満。目安は IT パスポートの合格基準を正答率に置き換えた参考値です（本番は IRT 方式）。分野ごとの問題数が少ないため、1 問の差で大きく変わります。";
const AI_TIP = "読取の信頼度が低かったため、AI が判定し直して確定した欄です。担当者の作業は不要です。";

/* ---------- 答案（丸つけ）: 印刷物と同じ描き方を SVG で ---------- */
function paperSVG(s, opts = {}) {
  const g = grade(s), H = 297;
  const marks = g.rows.map(a => {
    const b = BOX[a.q], x = b.x, y = H - b.y - b.h, w = b.w, h = b.h, cx = x + w / 2, cy = y + h / 2;
    const gap = ((b.cell_h || h + 5) - h) / 2, xo = Math.min(2.2, gap + 0.3);
    const mark = a.ok
      ? `<circle class="mark" cx="${cx}" cy="${cy}" r="${Math.min(w * 0.64, h / 2 + gap - 0.3)}" stroke-width=".56"/>`
      : `<path class="mark" stroke-width=".64" stroke-linecap="round" d="${[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => `M${sx < 0 ? x - xo : x + w + xo} ${sy < 0 ? y - xo : y + h + xo}L${sx < 0 ? x + w * XI : x + w * (1 - XI)} ${sy < 0 ? y + h * XI : y + h * (1 - XI)}`).join("")}"/>`;
    const tx = x + w + xo + 0.6;  // 枠の右隣に「読取」（灰色の文字）と「正解」（赤い札）
    const ann = a.ok
      ? `<text class="ann" x="${tx}" y="${cy + 0.9}">読取 ${esc(lab(a.value))}</text>`
      : `<text class="ann" x="${tx}" y="${cy - 0.5}">読取 ${esc(lab(a.value))}</text><rect x="${tx - 0.3}" y="${cy + 0.3}" width="8.4" height="3.1" rx=".45" fill="#d0312d"/><text class="ann tag" x="${tx + 0.15}" y="${cy + 2.7}">正解 ${a.answer}</text>`;
    const hit = opts.interactive ? `<rect class="hit ${opts.sel === a.q ? "sel" : ""}" data-q="${a.q}" x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${h + 4}" rx="1"><title>問${a.q}</title></rect>` : "";
    return mark + ann + hit;
  }).join("");
  const t = (x, y, size, txt, fill = "#191919", anchor = "start") => `<text class="ann" style="fill:${fill};font-size:${size}px" x="${x}" y="${y}" text-anchor="${anchor}">${txt}</text>`;
  const panel = `<rect x="20" y="68" width="170" height="30" fill="#fff" stroke="#d0312d" stroke-width=".42"/>
    ${t(24, 74.5, 3.2, "採点結果", "#d0312d")}
    <text x="24" y="88" style="fill:#d0312d;font:9.2px var(--num)">${g.score}</text>
    <text x="${24 + String(g.score).length * 5.4}" y="88" style="fill:#d0312d;font:4.2px var(--jp)">/ ${g.n} 問</text>
    ${t(24, 94, 3.2, `正答率 ${pc(g.score / g.n)}%`, "#d0312d")}
    ${CATS.map((c, i) => t(72, 75 + i * 6.5, 3.2, c) + t(118, 75 + i * 6.5, 3.2, `${g.byCat[c].c} / ${g.byCat[c].t}　${pc(rate(g.byCat[c]))}%`, "#191919", "end")).join("")}
    ${t(72, 94.5, 2.6, EXAMS.map(e => `${EX[e]} ${g.byEx[e].c}/${g.byEx[e].t}`).join("　"), "#5a5a5a")}
    ${t(128, 75, 2.6, "○ 正解　× 不正解（赤い札が正解）", "#555")}${t(128, 79.5, 2.6, "「読取」はアプリが読み取った解答です。", "#555")}
    ${t(128, 86, 2.6, "丸つけが違っていたら", "#555")}${t(128, 90.5, 2.6, "担当者に申し出てください。", "#555")}`;
  return `<div class="paper"><img src="${esc(s.image)}" alt="${esc(TR[s.traineeId].name)} さんの答案（スキャン補正後）">
    <svg viewBox="0 0 210 297" preserveAspectRatio="none">${panel}${marks}</svg></div>`;
}
function thumb(s, q, size = 112) {
  const b = BOX[q], k = size / (b.w + 4);
  return `<span class="thumb" aria-hidden="true"><img src="${esc(s.image)}" alt="" style="width:${210 * k}px;left:${-(b.x - 2) * k}px;top:${-(297 - b.y - b.h - 2) * k}px"></span>`;
}
const tabsHTML = (name, cur, items) => `<div class="tabs" role="tablist">${items.map(([k, t]) => `<button role="tab" id="tab-${name}-${k}" aria-controls="panel-${name}" aria-selected="${cur === k}" tabindex="${cur === k ? 0 : -1}" data-act="tab" data-g="${name}" data-v="${k}">${t}</button>`).join("")}</div>`;

/* ---------- 画面 ---------- */
const V = {}, TITLE = {};

/* テスト一覧: 一覧だけ。行を押すとその回へ */
TITLE.home = "テスト";
V.home = () => `<div class="head"><div><h1>テスト</h1><p class="meta">2026年度入社 ${NT} 名</p></div></div>
  <table><thead><tr><th>回</th><th class="m-hide">出題範囲</th><th>状態</th><th class="num">平均正答率</th><th><span class="sr">操作</span></th></tr></thead><tbody>
  ${SESS().map(s => {
    const go = s.status !== "graded" ? "" : s.cur ? "results" : `ana:${s.name}`;
    return `<tr${go ? ` class="rowlink" tabindex="0" data-act="go" data-go="${go}"` : ""}>
      <td class="nowrap"><b>${esc(s.name)}</b>　<span class="sub">${esc(s.date)}</span><span class="line2 m-only">${esc(s.scope)}</span></td>
      <td class="m-hide">${esc(s.scope)}・${s.n} 問${s.odd ? info("この回だけ出題範囲が違います。ほかの回との比較は参考にしてください。") : ""}</td>
      <td>${s.status === "new" ? `<span class="sub">作成済み</span>` : s.status === "ready" ? `<span class="sub">実施前</span>` : `採点済み <span class="sub">${s.got}/${NT} 名</span>`}</td>
      <td class="num">${s.avg != null ? `<b>${pc(s.avg)}%</b>` : `<span class="sub">―</span>`}</td>
      <td style="text-align:right">${s.status !== "graded" ? `<a class="btn small line" href="#scan"><span class="d-only">スキャンを</span>取り込む</a>` : ""}</td></tr>`;
  }).join("")}
  </tbody></table>
  <p class="foot">見本データです（オリジナル問題・架空の受講者。試験区分・年度は仮の値）。</p>`;

/* 結果一覧: 正答率だけ。問題数はツールチップ。行を押すと答案 */
TITLE.results = "第3回";
V.results = () => {
  const gs = Object.fromEntries(sheets.map(s => [s.traineeId, grade(s)]));
  const rows = D.trainees.filter(t => gs[t.id]).map(t => ({ t, g: gs[t.id] }));
  const absent = D.trainees.filter(t => !gs[t.id]);
  const { key, dir } = state.sort;
  const val = r => key === "name" ? r.t.employee_no : key === "total" ? r.g.score / r.g.n : rate(r.g.byCat[key]);
  rows.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir);
  const th = (k, label, num) => `<th class="${num ? "num" : ""}" ${key === k ? `aria-sort="${dir > 0 ? "ascending" : "descending"}"` : ""}><button data-act="sort" data-k="${k}">${label}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</button></th>`;
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>第3回</h1><p class="meta">${esc(D.testSession.date)}・混合 20 問（${EX.IP} 12・${EX.FE} 8）・平均 ${pc(cohortNow().total)}%・未回収 ${absent.length} 名</p></div>
    <div class="acts"><details class="menu"><summary class="btn" aria-label="その他の操作">…</summary><div class="menu-list">
        <button class="btn" data-act="pv-100">100 問の丸つけ見本</button><a class="btn" href="#analysis" data-act="go" data-go="ana:第3回">この回の分析</a></div></details>
      <button class="btn primary" data-act="pv-all">全員分を印刷</button></div></div>
  <table><thead><tr>${th("name", "氏名")}${th("total", "総合", 1)}${CATS.map(c => th(c, c, 1)).join("")}</tr></thead><tbody>
  ${rows.map(({ t, g }) => `<tr class="rowlink" tabindex="0" data-act="open-row" data-t="${t.id}">
      <td><b class="nowrap">${esc(TR[t.id].name)}</b> <span class="sub m-hide">${esc(TR[t.id].employee_no)}</span>${aiCount(SH[t.id]) ? ` <span class="chip">AI で判定 ${aiCount(SH[t.id])}</span>` : ""}</td>
      <td class="num" data-tip="${g.score}/${g.n} 問"><b>${pc(g.score / g.n)}%</b><span class="sr">（${g.score}/${g.n} 問）</span></td>
      ${CATS.map(c => pctTd(rate(g.byCat[c]), g.byCat[c].c, g.byCat[c].t, rate(g.byCat[c]) < FLOOR)).join("")}</tr>`).join("")}
  </tbody></table>
  <p class="foot">▲ 下限の目安（30%）未満${info(FLOOR_TIP)}　　AI で判定${info(AI_TIP)}　　数値に触れると問題数を表示</p>
  ${absent.length ? `<p class="sec" style="margin-top:20px">未回収：${absent.map(t => `${esc(TR[t.id].name)} <button class="btn small line" data-act="pv-blank-one" data-t="${t.id}">解答用紙を再出力</button>`).join("　")}</p>` : ""}`;
};

/* 答案の確認・修正: 右は 1 列。問番号の一覧は答案の枠と ← → で代える */
TITLE.sheet = "答案";
V.sheet = () => {
  if (!state.tid || !SH[state.tid]) state.tid = sheets[0].traineeId;
  const s = SH[state.tid], g = grade(s);
  if (state.q == null) state.q = (g.rows.find(r => r.method === "low_confidence") || g.rows[0]).q;
  const i = g.rows.findIndex(r => r.q === state.q), cur = g.rows[i];
  const mine = corrections.filter(c => c.tid === s.traineeId);
  const nextAI = g.rows.find(r => r.method === "low_confidence" && r.q !== cur.q);
  const hist = D.history[s.traineeId] || [];
  const fix = `<div class="qhead"><h2>問${cur.q}</h2>${cur.method === "low_confidence" ? `<span class="chip">AI で判定${info(AI_TIP)}</span>` : cur.method === "manual" ? `<span class="chip">修正済み</span>` : ""}</div>
      <p class="sub" style="margin:2px 0 0;font-size:13px">${esc(EX[cur.exam])}・${cur.year}年度・${esc(cur.cat)}／${esc(cur.sub)}</p>
      <div class="reading">${thumb(s, cur.q)}
        <div><span class="sub" style="font-size:13px">読取</span><div class="val">${esc(lab(cur.value))}</div>
          <p style="margin:6px 0 0">${cur.ok ? "○ 正解" : `<span class="red">× 不正解</span>`}　<span class="sub">正解 ${cur.answer}（${KANA[cur.answer]}）${cur.value !== cur.original ? `・元の読取 ${esc(lab(cur.original))}` : ""}</span></p></div></div>
      <div class="keypad" role="group" aria-label="読取を修正">${["1", "2", "3", "4"].map(v => `<button class="btn line ${cur.value === v ? "on" : ""}" data-act="set" data-v="${v}" aria-pressed="${cur.value === v}" aria-label="${v} に修正">${v}</button>`).join("")}</div>
      <div class="acts"><button class="btn small line ${cur.value === "" ? "on" : ""}" data-act="set" data-v="" aria-pressed="${cur.value === ""}">無解答</button><button class="btn small line ${cur.value === "複数" ? "on" : ""}" data-act="set" data-v="複数" aria-pressed="${cur.value === "複数"}">複数記入（無効）</button></div>
      <div class="qnav"><button class="btn" data-act="step" data-d="-1" ${i === 0 ? "disabled" : ""}>← 前<span class="m-hide">の問題</span></button><span class="sub" style="font-size:13px">${i + 1} / ${g.n}<span class="m-hide">　<kbd>←</kbd> <kbd>→</kbd> でも移動</span></span><button class="btn" data-act="step" data-d="1" ${i === g.n - 1 ? "disabled" : ""}>次<span class="m-hide">の問題</span> →</button></div>
      ${nextAI ? `<button class="btn small" data-act="pick" data-q="${nextAI.q}" style="margin-top:8px">次の AI で判定の欄（問${nextAI.q}）へ</button>` : ""}
      ${mine.length ? `<ul class="log">${mine.map(c => `<li>${esc(c.time)}　問${c.q}：${esc(lab(c.from))} → ${esc(lab(c.to))}（${esc(c.by)}）</li>`).join("")}</ul>` : ""}`;
  const score = `<table><thead><tr><th></th><th class="num">今回</th>${hist.map(h => `<th class="num">${esc(h.session)}</th>`).join("")}</tr></thead><tbody>
      ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td>${pctTd(rate(g.byCat[c]), g.byCat[c].c, g.byCat[c].t, rate(g.byCat[c]) < FLOOR)}${hist.map(h => `<td class="num sub">${pc(h[c])}%</td>`).join("")}</tr>`).join("")}
      ${EXAMS.map(e => `<tr><td>${EX[e]}の問題</td>${pctTd(rate(g.byEx[e]), g.byEx[e].c, g.byEx[e].t, false)}${hist.map(() => "<td></td>").join("")}</tr>`).join("")}
    </tbody></table>
    <p class="foot">第1回・第2回は見本用の値${info("第2回は 2024年度の問題だけから出題しました。")}</p>`;
  return `<a class="back" href="#results">← 第3回</a>
  <div class="head"><div><h1>${esc(TR[s.traineeId].name)}</h1><p class="meta">${g.score} / ${g.n} 問・${pc(g.score / g.n)}%${g.score / g.n >= TARGET ? "" : `・目安まであと ${Math.ceil(TARGET * g.n) - g.score} 問`}</p></div>
    <div class="acts"><select id="f-tid" aria-label="受講者を切り替える">${sheets.map(x => `<option value="${x.traineeId}" ${x.traineeId === s.traineeId ? "selected" : ""}>${esc(TR[x.traineeId].name)}</option>`).join("")}</select>
    <button class="btn primary" data-act="pv-one" data-t="${s.traineeId}">この人の分を印刷</button></div></div>
  <div class="split paper-left">
    <div>${paperSVG(s, { interactive: true, sel: state.q })}</div>
    <div class="sticky">${tabsHTML("sheet", state.sheetTab, [["fix", "読取の確認"], ["score", "成績"]])}
      <div role="tabpanel" id="panel-sheet" aria-labelledby="tab-sheet-${state.sheetTab}">${state.sheetTab === "fix" ? fix : score}</div></div>
  </div>`;
};

/* テスト作成: 3 項目＋詳細設定 */
TITLE.create = "テストを作成";
V.create = () => (state.created ? createdView() : createForm());
const seg = (name, v, label, cur, dis) => `<label><input type="radio" name="${name}" value="${v}" ${String(cur) === String(v) ? "checked" : ""} ${dis ? "disabled" : ""}>${label}</label>`;
const nOpts = f => [20, 40, 60, 100].map(n => seg("n", n, `${n} 問`, f.n, f.scope === "FE" && n > 60)).join("");
const moreText = f => `${f.scope === "mix" ? `配分 ${f.ratio}・` : ""}${yearText(f)}・分野は${f.cmode === "custom" ? "指定" : "出題傾向どおり"}・${activeTrainees().length} 名`;
function createForm() {
  const f = state.f;
  return `<div class="head"><div><h1>テストを作成</h1><p class="meta">対象者全員がまだ解いていない問題だけを選びます</p></div></div>
  <form class="narrow" id="create-form">
    <div class="field"><label class="lab" for="c-name">名称</label><input id="c-name" class="title-input" type="text" value="${esc(formName(f))}"></div>
    <fieldset class="field"><legend class="lab">出題する試験</legend>
      <div class="seg">${seg("scope", "mix", "混合", f.scope)}${seg("scope", "IP", `${EX.IP}のみ`, f.scope)}${seg("scope", "FE", `${EX.FE}のみ`, f.scope)}</div></fieldset>
    <fieldset class="field"><legend class="lab">問題数${info(`${EX.FE}のみの場合は 60 問まで（科目A の本番は 60 問）。`)}</legend>
      <div class="seg" id="n-opts">${nOpts(f)}</div></fieldset>
    <div class="field"><label class="lab" for="c-date">実施日</label><input id="c-date" type="date" value="${esc(f.date)}"></div>
    <details class="more"><summary>詳細設定<span id="more-sum">${esc(moreText(f))}</span></summary><div>
      <fieldset class="field" id="ratio-opts" ${f.scope === "mix" ? "" : "hidden"}><legend class="lab">配分（${EX.IP}：${EX.FE}）</legend>
        <div class="seg">${["7:3", "6:4", "5:5"].map(r => seg("ratio", r, r, f.ratio)).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">年度</legend>
        <div class="seg">${seg("ymode", "all", "すべて", f.ymode)}${seg("ymode", "pick", "指定する", f.ymode)}</div>
        <div class="checks" id="year-opts" style="margin-top:10px" ${f.ymode === "pick" ? "" : "hidden"}>${YEARS.map(y => `<label><input type="checkbox" name="year" value="${y}" ${f.years.includes(y) ? "checked" : ""}>${y}年度</label>`).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">分野の比率${info("既定は試験ごとの出題傾向（IP 35:20:45、FE 20:15:65）。指定すると両方の試験に同じ比率を使います。")}</legend>
        <div class="seg">${seg("cmode", "trend", "出題傾向どおり", f.cmode)}${seg("cmode", "custom", "指定する", f.cmode)}</div>
        <div class="weights" id="cw-opts" style="margin-top:10px" ${f.cmode === "custom" ? "" : "hidden"}>${CATS.map(c => `<label>${c}（%）<input type="number" name="cw" data-c="${c}" min="0" max="100" step="5" value="${f.cw[c]}"></label>`).join("")}</div></fieldset>
      <fieldset class="field"><legend class="lab">対象者</legend>
        <div class="checks">${activeTrainees().map(t => `<label><input type="checkbox" checked>${esc(TR[t.id].name)}</label>`).join("")}</div></fieldset>
    </div></details>
    <div id="plan" aria-live="polite" style="margin-bottom:24px">${planHTML()}</div>
    <button class="btn primary" type="submit">作成する</button>
  </form>`;
}
function planHTML() {
  const f = state.f;
  if (f.ymode === "pick" && !f.years.length) return `<div class="alert"><p>年度を 1 つ以上選んでください。</p></div>`;
  if (!cwOk(f)) return `<div class="alert"><p>分野の比率の合計が ${cwSum(f)}% です。100% にしてください。</p></div>`;
  const p = plan(f), multi = p.rows.length > 1;
  const cell = x => `<td class="num">${x.n}<span class="line2 ${x.n > x.avail ? "red" : ""}">残り ${x.avail}</span></td>`;
  const table = `<details style="margin-top:4px"><summary class="sub" style="cursor:pointer;font-size:14px">内訳を見る</summary>
    <table style="margin-top:8px"><thead><tr><th>分野</th>${p.rows.map(r => `<th class="num">${EX[r.e]}</th>`).join("")}</tr></thead><tbody>
    ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td>${p.rows.map(r => cell(r.cats[c])).join("")}</tr>`).join("")}</tbody></table>
    <p class="foot" style="margin-top:8px">「残り」は対象者全員が未出題で、ほかのテスト（第4回・実施前）にも予約されていない問題の数（見本の値）</p></details>`;
  const sum = `<p style="margin:0"><b>計 ${f.n} 問</b>　<span class="sub">${multi ? p.rows.map(r => `${EX[r.e]} ${r.n}`).join("・") : EX[p.rows[0].e]}・${yearText(f)}</span></p>`;
  if (!p.short) return sum + table;
  return `<div class="alert"><p><b>未出題の問題が ${f.n - p.can} 問足りません</b></p><p class="sub">年度を増やすなど条件を変えるか、出題できる数で作ってください。</p>
    <div class="acts"><button class="btn small line" type="button" data-act="create-can">出題できる ${p.can} 問で作る</button></div></div>${table}`;
}
function createdView() {
  const c = state.created;
  return `<div class="head"><div><h1>第${c.no}回を作成しました</h1><p class="meta">${esc(c.name)}・${esc(c.date)}・${esc(c.scope)}・${c.n} 問・${c.people} 名</p></div></div>
  <ol class="steps narrow">
    <li><div><b>問題冊子を印刷</b><span class="line2">全員共通・${D.bookletPages.length} ページ</span></div><button class="btn line" data-act="pv-booklet">開く</button></li>
    <li><div><b>解答用紙を印刷</b><span class="line2">1 人 1 枚・氏名と QR 入り（${c.people} 名分）</span></div><button class="btn line" data-act="pv-blank">開く</button></li>
    <li><div><b>実施後、回収した解答用紙をスキャンして取り込む</b><span class="line2">順番や向きはそろえなくてかまいません</span></div><a class="btn line" href="#scan">取り込む</a></li>
  </ol>
  ${c.short ? `<p class="foot">未出題の問題が足りなかったため、${c.n} 問で作成しました（条件では ${c.asked} 問）。</p>` : ""}
  <p class="foot">選んだ問題は採点が確定するまでこのテストに予約され、ほかのテストでは選ばれません。見本の画像は第3回のものです。</p>
  <div class="acts" style="margin-top:24px"><a class="btn" href="#home">テスト一覧へ</a><button class="btn" data-act="create-again">続けて作成</button></div>`;
}

/* スキャン取込: アップロード前 → 処理中 → 結果。例外だけを帯で出す */
TITLE.scan = "スキャンを取り込む";
const CASES = { ok: "通常", photo: "スマホの写真（撮り直し 2 枚）", unreadable: "QR を読めないページ", other: "別のテスト回の用紙", lowres: "解像度が低い", badfile: "取り込めないファイル", empty: "解答用紙が見つからない" };
function scanModel() {
  const B = D.scanBatch, c = state.scanCase;
  const log = B.log.map(e => ({ ...e }));
  let recognized = B.recognized, absent = [...B.absent], unread = null, other = null;
  if (c === "unreadable") {
    const i = log.findIndex(e => e.status === "ok"), tid = log[i].trainee_id;
    unread = { idx: i };
    if (state.assigned) log[i].assignedTo = state.assigned;
    else { log[i] = { ...log[i], status: "unreadable", trainee_id: null }; recognized--; absent = [...absent, tid]; }
  }
  if (c === "other") {  // 見本では 3 枚目の用紙を「第4回の用紙」として扱う
    const i = log.map((e, k) => (e.status === "ok" ? k : -1)).filter(k => k >= 0)[2];
    other = { idx: i, tid: log[i].trainee_id }; log[i] = { ...log[i], status: "other" }; recognized--; absent = [...absent, other.tid];
  }
  if (state.dupReplace) log.forEach(e => { if (e.status === "duplicate") e.replaced = true; });
  return { B, log, recognized, absent, unread, other };
}
const fileInput = `<input id="s-file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.heic,image/*" hidden>`;
// スマホではカメラを直接開く（capture）。1 枚ずつ撮って、最後にまとめて取り込む
const camInput = `<input id="s-cam" type="file" accept="image/*" capture="environment" hidden>`;
const SHOT_TIP = `<p class="hint"><svg width="36" height="48" viewBox="0 0 36 48" aria-hidden="true"><rect x="1" y="1" width="34" height="46" rx="2" fill="none" stroke="currentColor"/><rect x="3" y="3" width="5" height="5"/><rect x="28" y="3" width="5" height="5"/><rect x="3" y="40" width="5" height="5"/><rect x="28" y="40" width="5" height="5"/></svg>
  <span>四隅の ■ が 4 つとも写るように、明るい場所で真上から撮影してください。少し斜めでも自動で補正します。</span></p>`;
const demoShots = () => D.scanBatch.thumbs.slice(0, 6).map((src, i) => ({ src, bad: i === 2 ? "手ぶれでぼけています" : i === 4 ? "四隅の ■ が写っていません" : "" }));
V.scan = () => {
  const st = state.scan, c = state.scanCase, m = scanModel(), B = m.B;
  const demo = `<label class="demo-fab">モックの表示例 <select id="s-case">${Object.entries(CASES).map(([k, v]) => `<option value="${k}" ${k === c ? "selected" : ""}>${v}</option>`).join("")}</select></label>`;
  const head = `<div class="head"><div><h1>スキャンを取り込む</h1><p class="meta"><span class="d-only">回収した解答用紙を束のままスキャンした PDF。</span><span class="m-only">撮影した写真かスキャンした PDF から。</span>テスト回と受講者は QR で判別します</p></div></div>`;
  if (st === "idle") return head + `<div class="drop" id="drop">${fileInput}${camInput}
      <p style="margin:0 0 4px"><b class="d-only">スキャンした PDF をここにドロップ</b><b class="m-only">解答用紙を取り込む</b></p>
      <p class="sub d-only" style="margin:0 0 20px;font-size:14px">何人分でも 1 ファイルで。順番・上下の向きはそろえなくてかまいません</p>
      <p class="sub m-only" style="margin:0 0 20px;font-size:14px">カメラで 1 枚ずつ撮影するか、複合機でスキャンした PDF を選びます</p>
      <div class="acts" style="justify-content:center"><label class="btn primary m-only" for="s-cam">カメラで撮影</label><label class="btn primary d-only" for="s-file">ファイルを選ぶ</label><label class="btn line m-only" for="s-file">ファイルを選ぶ</label><button class="btn" data-act="scan-run">見本の PDF（${B.pages} ページ）で試す</button></div>
      <p class="sub" style="margin:20px 0 0;font-size:12px">PDF・JPEG・PNG・TIFF・スマホの写真。複合機は 300dpi・グレーを推奨</p></div>` + demo;
  if (st === "shots") {
    const bad = state.shots.filter(x => x.bad).length, good = state.shots.length - bad;
    return head + camInput + `<p class="done-line">撮影した解答用紙 ${state.shots.length} 枚</p>${SHOT_TIP}
      ${bad ? `<div class="alert"><p><b>撮り直しが必要な写真が ${bad} 枚あります</b>。この写真は取り込みません。削除して撮り直してください。</p></div>` : ""}
      <div class="shots">${state.shots.map((x, i) => `<figure class="shot ${x.bad ? "bad" : ""}"><img src="${esc(x.src)}" alt="${i + 1} 枚目"><button class="del" data-act="shot-del" data-i="${i}" aria-label="${i + 1} 枚目を削除">×</button>
        <figcaption>${x.bad ? `<span class="red">${esc(x.bad)}</span>` : `${i + 1} 枚目`}</figcaption></figure>`).join("")}</div>
      <div class="acts"><button class="btn primary" data-act="shots-run" ${good ? "" : "disabled"}>${good} 枚を取り込む</button><label class="btn line" for="s-cam">続けて撮影</label></div>` + demo;
  }
  const pages = c === "badfile" ? "" : `<div class="pages" id="scan-pages">${m.log.map((e, i) => pageHTML(e, i, st === "done")).join("")}</div>`;
  if (st === "run") return head + `<p class="done-line" id="scan-status" role="status" aria-live="polite">処理しています…</p><div class="progress"><i id="prog"></i></div>${pages}` + demo;
  if (c === "badfile" || c === "empty") return head + `${fileInput}<div class="alert"><p><b>取り込めませんでした</b></p>
      <p>${c === "badfile" ? "「受講者名簿.xlsx」は取り込めない形式です。スキャンした PDF・JPEG・PNG・TIFF を選んでください。" : `${B.pages} ページすべてで解答用紙の QR が見つかりませんでした。問題冊子など、別の書類をスキャンしていないか確認してください。`}</p></div>
    <div class="acts" style="margin-top:16px"><label class="btn primary" for="s-file">ファイルを選び直す</label></div>
    ${c === "empty" ? `<details class="more" style="margin-top:24px"><summary>スキャンしたページ<span>${B.pages} ページ</span></summary><div>${pages}</div></details>` : ""}` + demo;
  const low = D.sheets.flatMap(s => s.answers.filter(a => a.method === "low_confidence").map(a => `${TR[s.traineeId].name} 問${a.q}`));
  const dups = m.log.map((e, i) => ({ e, i })).filter(x => x.e.status === "duplicate");
  const alerts = [
    m.unread && !state.assigned ? `<div class="alert"><p><b>QR を読めないページが 1 枚あります</b>（${m.unread.idx + 1} ページ目）。答案を見て受講者を選んでください。</p>
      <div class="assign"><img src="${esc(B.thumbs[m.unread.idx])}" alt="${m.unread.idx + 1} ページ目"><label class="sr" for="s-assign">受講者</label><select id="s-assign"><option value="">受講者を選ぶ</option>${m.absent.map(id => `<option value="${id}">${esc(TR[id].name)}</option>`).join("")}</select><button class="btn small line" data-act="assign">割り当てて採点</button></div></div>` : "",
    m.other ? `<div class="alert"><p><b>別のテスト回の用紙が 1 枚あります</b>（${m.other.idx + 1} ページ目・第4回の ${esc(TR[m.other.tid].name)} さん）</p>
      <div class="acts"><button class="btn small line" data-act="toast" data-msg="第4回として取り込みました（モック）">第4回として取り込む</button><button class="btn small" data-act="toast" data-msg="このページを除外しました（モック）">除外する</button></div></div>` : "",
    c === "lowres" ? `<div class="alert"><p><b>解像度が低いページがあります</b>（${B.pages} ページ・150dpi）。読取の精度が下がるおそれがあります。300dpi・グレーでのスキャンし直しをおすすめします。</p>
      <div class="acts"><label class="btn small line" for="s-file">スキャンし直したファイルを選ぶ</label><button class="btn small" data-act="toast" data-msg="このまま採点を確定しました（モック）">このまま使う</button></div></div>` : "",
    m.absent.length ? `<div class="alert"><p><b>未回収 ${m.absent.length} 名</b>：${m.absent.map(id => esc(TR[id].name)).join("、")}（欠席なら、追試用に解答用紙を再出力できます）</p>
      <div class="acts">${m.absent.map(id => `<button class="btn small line" data-act="pv-blank-one" data-t="${id}">${esc(TR[id].name)} さんの解答用紙</button>`).join("")}</div></div>` : "",
  ].join("");
  return head + fileInput + `<p class="done-line">第3回・${m.recognized} 名を採点しました</p>
    <p class="sub" style="margin:0 0 16px;font-size:14px">${esc(D.testSession.date)} 実施分。採点は確定済みです（読取を修正すると採点し直します）</p>
    <div class="acts" style="margin-bottom:24px"><button class="btn primary" data-act="pv-all">印刷用 PDF を開く</button><a class="btn" href="#results">結果を見る</a><button class="btn" data-act="scan-new">別のファイルを取り込む</button></div>
    ${alerts}
    <details class="more" style="margin-top:24px"><summary>処理の詳細<span>上下逆 ${B.rotated180}・二重スキャン ${dups.length}・AI で判定 ${low.length}${state.assigned ? "・手動の割り当て 1" : ""}</span></summary><div>
      <ul class="facts">
        <li><b>${B.rotated180}</b><span>上下逆のページを自動で補正しました</span><span></span></li>
        ${dups.map(({ e, i }) => `<li><b>1</b><span>二重スキャン：${i + 1} ページ目（${esc(TR[e.trainee_id].name)}）。${state.dupReplace ? "後のページで採点し直しました" : "先に読んだページで採点しました"}</span><button class="btn small line" data-act="dup">${state.dupReplace ? "元に戻す" : "後のページに差し替える"}</button></li>`).join("")}
        ${state.assigned ? `<li><b>1</b><span>${m.unread.idx + 1} ページ目を ${esc(TR[state.assigned].name)} さんに割り当てました</span><span></span></li>` : ""}
        <li><b>${low.length}</b><span>AI で判定した欄：${esc(low.join("、"))}${info(AI_TIP)}</span><span></span></li>
        <li><b>30</b><span>抜き取り確認（任意）${info("無作為に選んだ 30 欄を答案と見比べて、読取の誤りがないかを確かめます。数分で終わります。")}</span><button class="btn small line" data-act="toast" data-msg="モックでは抜き取り確認の画面は省略しています">始める</button></li>
      </ul>${pages}</div></details>` + demo;
};
function pageHTML(e, i, done) {
  const c = state.scanCase;
  if (c === "empty") return `<div class="pg ${done ? "bad" : ""}"><img src="${esc(D.bookletPages[i % D.bookletPages.length])}" alt="${i + 1} ページ目"><span class="st">${done ? "QR なし" : `<small>${i + 1} ページ</small>`}</span></div>`;
  const tid = e.assignedTo || e.trainee_id;
  const name = tid ? TR[tid].name : "読取不能";
  const st = e.status === "duplicate" ? (e.replaced ? "差し替え後" : "二重・除外") : e.status === "other" ? "第4回の用紙" : e.assignedTo ? "割り当て済み" : e.rotated180 ? "上下逆を補正" : c === "lowres" ? "150dpi" : "";
  const cls = !done ? "" : e.status === "unreadable" || e.status === "other" || c === "lowres" ? "bad" : e.status === "duplicate" && !e.replaced ? "dup" : "";
  return `<div class="pg ${cls}"><img src="${esc(D.scanBatch.thumbs[i])}" alt="${i + 1} ページ目"><span class="st">${done ? `${esc(name)}${st ? `<br><small>${st}</small>` : ""}` : `<small>${i + 1} ページ</small>`}</span></div>`;
}

/* 分析: 1 文の結論 → 数値 3 つ → 推移と試験別の表 → タブ */
TITLE.analysis = "分析";
V.analysis = () => {
  const sel = state.ana, full = sel === "第3回";
  const pick = `<div class="acts"><label class="sub" for="a-sess" style="font-size:14px">テスト回</label><select id="a-sess">${["第3回", "第2回", "第1回"].map(n => `<option ${n === sel ? "selected" : ""}>${n}</option>`).join("")}</select></div>`;
  const td = trendData().slice(0, ["第1回", "第2回", "第3回"].indexOf(sel) + 1);
  const now = full ? cohortNow() : td[td.length - 1];
  const weak = CATS.reduce((a, c) => (now[c] < now[a] ? c : a), CATS[0]);
  const head = n => `<div class="head"><div><h1>${weak}が最も低く、<span class="nowrap">平均 ${pc(now[weak])}%</span></h1><p class="meta">2026年度入社・${sel}（${n} 名）</p></div>${pick}</div>`;
  const trend = `<section><h2>分野別の平均正答率の推移</h2>
      <div class="legend">${CATS.map(c => `<span><i style="background:${CV[c]}"></i>${c}</span>`).join("")}</div>
      <div class="fig" id="trend" role="img" aria-label="分野別の平均正答率の推移（${td.map(r => `${r.name} ${CATS.map(c => `${c} ${pc(r[c])}%`).join("・")}`).join("／")}）"></div>
      <p class="foot" style="margin-top:4px">第1回・第2回は見本用の値${info("第2回（*）は 2024年度の問題だけから出題しました。出題範囲が違うため、比較は参考にしてください。")}</p></section>`;
  if (!full) return head(NT) + `<div class="kpis"><div class="kpi"><b>${pc(now.total)}%</b><span>平均正答率</span></div></div>
    <div class="split">${trend}<section><h2>この回の詳しい結果</h2><p class="sub">見本では、受講者別・問題別の結果は第3回だけを用意しています。</p><button class="btn line" data-act="go" data-go="ana:第3回">第3回を表示</button></section></div>`;
  const gs = sheets.map(s => ({ s, g: grade(s) }));
  const reach = gs.filter(x => x.g.score / x.g.n >= TARGET).length;
  const people = gs.filter(x => flagged(x.g).length);
  const exCat = (e, c) => { let k = 0, t = 0; gs.forEach(({ g }) => g.rows.forEach(r => { if (r.exam === e && r.cat === c) { t++; k += r.ok; } })); return { r: t ? k / t : 0, n: D.questions.filter(q => q.exam === e && q.category === c).length }; };
  const qrate = D.questions.map(q => ({ q, r: gs.filter(x => x.g.rows.find(r => r.q === q.no).ok).length / gs.length })).sort((a, b) => a.r - b.r || a.q.no - b.q.no);
  const panel = state.anaTab === "people"
    ? `<table><thead><tr><th>氏名</th><th>下限未満の分野</th><th class="num">総合</th></tr></thead><tbody>${people.map(({ s, g }) => `<tr class="rowlink" tabindex="0" data-act="open-row" data-t="${s.traineeId}"><td><b>${esc(TR[s.traineeId].name)}</b></td><td>${flagged(g).map(c => `<span class="flag" data-tip="${g.byCat[c].c}/${g.byCat[c].t} 問">▲ ${c} ${pc(rate(g.byCat[c]))}%</span>`).join("　")}</td><td class="num">${pc(g.score / g.n)}%</td></tr>`).join("")}</tbody></table>`
    : `<table><thead><tr><th>問</th><th>中分類</th><th>試験・年度</th><th class="num">正答率</th></tr></thead><tbody>${qrate.slice(0, 8).map(({ q, r }) => `<tr><td class="nowrap"><b>問${q.no}</b></td><td><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.subcategory)}<span class="line2">${esc(q.text.split("\n")[0].slice(0, 46))}${q.text.length > 46 ? "…" : ""}</span></td><td class="nowrap sub">${esc(EX[q.exam])}・${q.year}</td><td class="num" data-tip="${Math.round(r * gs.length)}/${gs.length} 名"><b>${pc(r)}%</b></td></tr>`).join("")}</tbody></table>`;
  return head(gs.length) + `<div class="kpis">
      <div class="kpi"><b>${pc(now.total)}%</b><span>平均正答率</span></div>
      <div class="kpi"><b>${reach}<small> / ${gs.length} 名</small></b><span>総合の目安 60% に到達</span></div>
      <div class="kpi alert"><b>${people.length}<small> 名</small></b><span>下限の目安を下回る分野がある</span></div></div>
    <div class="split">${trend}
      <section><h2>試験別の正答率${info("同期平均。1 回あたりの問題数が少ない（1〜6 問）ため、差は参考値です。数値に触れると問題数を表示します。")}</h2>
        <table><thead><tr><th>分野</th>${EXAMS.map(e => `<th class="num">${EX[e]}</th>`).join("")}</tr></thead><tbody>
        ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td>${EXAMS.map(e => { const x = exCat(e, c); return `<td class="num" data-tip="${x.n} 問"><span class="${x.r < FLOOR ? "flag" : ""}">${x.r < FLOOR ? "▲ " : ""}${pc(x.r)}%</span><span class="sr">（${x.n} 問）</span></td>`; }).join("")}</tr>`).join("")}
        <tr><td><b>総合</b></td>${EXAMS.map(e => `<td class="num"><b>${pc(now[e])}%</b></td>`).join("")}</tr></tbody></table></section></div>
    <section class="sec">${tabsHTML("ana", state.anaTab, [["people", `フォローが必要な受講者（${people.length}）`], ["questions", "正答率の低い問題"]])}
      <div role="tabpanel" id="panel-ana" aria-labelledby="tab-ana-${state.anaTab}">${panel}</div></section>`;
};
function trendData() {
  return [{ name: "第1回", ...cohortPast("第1回") }, { name: "第2回", ...cohortPast("第2回") }, { name: "第3回", ...cohortNow() }];
}
function drawTrend(el) {
  const data = trendData().slice(0, ["第1回", "第2回", "第3回"].indexOf(state.ana) + 1);
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight, m = { l: 40, r: 112, t: 14, b: 30 };
    const x = i => m.l + (W - m.l - m.r) * (i + 0.5) / data.length, y = v => m.t + (H - m.t - m.b) * (1 - v);
    let s = [0, .25, .5, .75, 1].map(t => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text>`).join("");
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(FLOOR)}" y2="${y(FLOOR)}" stroke="var(--sub)" stroke-dasharray="4 3"/><text x="${m.l + 4}" y="${y(FLOOR) - 5}">下限の目安 30%</text>`;
    s += data.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${d.name}${d.name === "第2回" ? "*" : ""}</text>`).join("");
    const ends = [];
    CATS.forEach(c => {
      s += `<polyline fill="none" stroke="${CV[c]}" stroke-width="2" stroke-dasharray="${DASH[c]}" points="${data.map((d, i) => `${x(i)},${y(d[c])}`).join(" ")}"/>`;
      s += data.map((d, i) => `<circle cx="${x(i)}" cy="${y(d[c])}" r="4.5" fill="${CV[c]}" stroke="var(--bg)" stroke-width="2"/><circle cx="${x(i)}" cy="${y(d[c])}" r="14" fill="transparent" data-tip="${d.name}・${c} ${pc(d[c])}%"/>`).join("");
      ends.push([y(data[data.length - 1][c]), c]);
    });
    ends.sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < ends.length; i++) ends[i][0] = Math.max(ends[i][0], ends[i - 1][0] + 16);
    s += ends.map(([yy, c]) => `<text x="${x(data.length - 1) + 12}" y="${yy + 4}" style="fill:var(--ink)">${c} ${pc(data[data.length - 1][c])}%</text>`).join("");
    el.innerHTML = `<svg aria-hidden="true">${s}</svg>`;
  };
  new ResizeObserver(draw).observe(el);
  draw();
}

/* 名簿・問題: 行ボタンをなくし、行を押すと右から詳細パネル */
TITLE.data = "名簿・問題";
const RESERVED_IDS = new Set(D.bank.filter(q => !D.questions.some(x => x.id === q.id)).slice(0, 4).map(q => q.id));
const IMPORT = [
  { id: "IP-2025-61", exam: "IP", year: 2025, cat: "テクノロジ", sub: "基礎理論", ans: "3", st: "ok" },
  { id: "IP-2025-62", exam: "IP", year: 2025, cat: "テクノロジ", sub: "アルゴリズムとプログラミング", ans: "1", st: "ok" },
  { id: "IP-2025-63", exam: "IP", year: 2025, cat: "マネジメント", sub: "サービスマネジメント", ans: "", st: "err", msg: "正解が空欄" },
  { id: "IP-2025-64", exam: "IP", year: 2025, cat: "ストラテジ", sub: "企業活動", ans: "2,4", st: "ok", msg: "複数正解" },
  { id: "IP-2025-65", exam: "IP", year: 2025, cat: "ストラテジ", sub: "法務", ans: "4", st: "warn", msg: "FE-2023-12 と同一問題" },
  { id: "IP-2025-66", exam: "IP", year: 2025, cat: "", sub: "", ans: "1", st: "err", msg: "大分類が空欄" },
];
const remain = id => { const k = SH[id] ? 3 : 2; return { IP: BANK_TOTAL.IP - 12 * k - 12, FE: BANK_TOTAL.FE - 8 * k - 8, k }; };
V.data = () => {
  const tab = state.dataTab, qf = state.qf;
  const list = D.bank.filter(q => (!qf.exam || q.exam === qf.exam) && (!qf.year || q.year === +qf.year) && (!qf.cat || q.category === qf.cat));
  const sel = (id, label, cur, opts) => `<select id="${id}" aria-label="${label}">${opts.map(([v, t]) => `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${t}</option>`).join("")}</select>`;
  const status = q => D.questions.some(x => x.id === q.id) ? `${sheets.length}/${NT} 名に出題済み` : RESERVED_IDS.has(q.id) ? `第4回に予約` : `<span class="sub">未出題</span>`;
  const action = tab === "roster" ? `<button class="btn line" data-act="toast" data-msg="モックのため取り込みません">CSV で一括登録</button>` : `<button class="btn line" data-act="q-import">問題を取り込む</button>`;
  return `<div class="head"><div><h1>名簿・問題</h1></div>${action}</div>
  ${tabsHTML("data", tab, [["questions", `問題 ${D.bank.length}`], ["roster", `受講者 ${NT}`]])}
  <div role="tabpanel" id="panel-data" aria-labelledby="tab-data-${tab}">
  ${tab === "roster" ? `<table><thead><tr><th>氏名</th><th class="m-hide">社員番号</th><th class="num m-hide">受けた回数</th><th class="num">残り ${EX.IP}${info("その受講者にとって未出題で、実施前のテスト（第4回）にも予約されていない問題の数／登録済みの全問題数（見本の値）。")}</th><th class="num">残り ${EX.FE}</th></tr></thead><tbody>
    ${D.trainees.map(t => { const r = remain(t.id), tr = TR[t.id]; return `<tr class="rowlink ${tr.active ? "" : "off"}" tabindex="0" data-act="side" data-t="${t.id}"><td><b>${esc(tr.name)}</b>${tr.active ? "" : ` <span class="chip">無効</span>`}</td><td class="m-hide">${esc(tr.employee_no)}</td><td class="num m-hide">${r.k} 回</td><td class="num">${r.IP} <span class="sub">/ ${BANK_TOTAL.IP}</span></td><td class="num">${r.FE} <span class="sub">/ ${BANK_TOTAL.FE}</span></td></tr>`; }).join("")}</tbody></table>`
  : `<div class="acts" style="margin-bottom:12px">${sel("qf-exam", "試験", qf.exam, [["", "すべての試験"], ["IP", EX.IP], ["FE", EX.FE]])}${sel("qf-year", "年度", qf.year, [["", "すべての年度"], ...[...new Set(D.bank.map(q => q.year))].sort().map(y => [y, `${y}年度`])])}${sel("qf-cat", "分野", qf.cat, [["", "すべての分野"], ...CATS.map(c => [c, c])])}<span class="sub" style="font-size:14px">${list.length} 問</span></div>
    <table><thead><tr><th class="m-hide">ID</th><th>試験・年度</th><th>問題</th><th>出題状況</th></tr></thead><tbody>
    ${list.map(q => `<tr><td class="nowrap sub m-hide">${esc(q.id)}</td><td class="nowrap">${esc(EX[q.exam])}・${q.year}</td><td>${esc(q.text.split("\n")[0])}<span class="line2"><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.category)}／${esc(q.subcategory)}・正解 ${q.answer}</span></td><td class="nowrap">${status(q)}</td></tr>`).join("") || `<tr><td colspan="4" class="sub">条件に合う問題はありません。</td></tr>`}</tbody></table>
    <p class="foot">見本用のオリジナル問題だけを表示しています（IPA の過去問ではありません。年度は仮の値）。</p>`}
  </div>`;
};
function sideHTML(id) {
  const tr = TR[id];
  return `<div class="dhead"><strong id="sd-title">${esc(tr.name)}</strong><button class="btn" data-act="close" data-d="side">閉じる</button></div>
  <div class="dbody">
    <div class="field"><label class="lab" for="e-name">氏名</label><input id="e-name" type="text" value="${esc(tr.name)}"></div>
    <div class="field"><label class="lab" for="e-no">社員番号</label><input id="e-no" type="text" value="${esc(tr.employee_no)}"></div>
    <button class="btn primary" data-act="r-save" data-t="${id}">保存</button>
    <h3 class="sec" style="margin-top:32px">未出題の残り</h3>
    <table><thead><tr><th></th>${CATS.map(c => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>${EXAMS.map(e => `<tr><td>${EX[e]}</td>${CATS.map(c => { const tot = BANKN[e][c] * YEARS.length, used = YEARS.reduce((s, y) => s + USED[e][y][c] + RES[e][y][c], 0) - (SH[id] ? 0 : D.questions.filter(q => q.exam === e && q.category === c).length); return `<td class="num">${tot - used} <span class="sub">/ ${tot}</span></td>`; }).join("")}</tr>`).join("")}</tbody></table>
    <p class="foot" style="margin-top:8px">全年度の合計。第4回の予約分を除く</p>
    <h3 style="margin-top:32px">状態</h3>
    <p style="margin:0 0 8px">${tr.active ? "有効（テストの対象者に入ります）" : "無効（テストの対象者に入りません。成績は残ります）"}</p>
    <button class="btn line" data-act="r-toggle" data-t="${id}">${tr.active ? "無効にする" : "有効に戻す"}</button>
  </div>`;
}
function importHTML() {
  return `<div class="dhead"><div><strong id="md-title">問題を取り込む</strong><span class="sub">IP_2025_questions.csv・${IMPORT.length} 行</span></div><button class="btn" data-act="close" data-d="modal">閉じる</button></div>
  <div class="dbody"><table><thead><tr><th>ID</th><th>分類</th><th>正解</th><th>確認</th></tr></thead><tbody>
    ${IMPORT.map(r => `<tr><td class="nowrap">${r.id}</td><td>${esc(r.cat || "―")}${r.sub ? `<span class="line2">${esc(r.sub)}</span>` : ""}</td><td>${esc(r.ans || "―")}</td><td class="nowrap">${r.st === "err" ? `<span class="flag">▲ ${esc(r.msg)}</span>` : r.st === "warn" ? `<span class="chip">${esc(r.msg)}</span>` : `OK${r.msg ? ` <span class="sub">${esc(r.msg)}</span>` : ""}`}</td></tr>`).join("")}
  </tbody></table>
  <p class="foot" style="margin-top:8px">▲ の行は取り込みません。同一問題は同じグループとして扱い、同じ人に二度出題しません。</p>
  <div class="acts" style="margin-top:16px;justify-content:flex-end"><button class="btn" data-act="close" data-d="modal">取り消す</button><button class="btn primary" data-act="q-import-do">${IMPORT.filter(r => r.st !== "err").length} 問を取り込む</button></div></div>`;
}

// 表は横にはみ出したら、その表だけを横にスクロールさせる（スマホ）
const wrapTables = root => root.querySelectorAll("table").forEach(t => {
  if (t.parentElement.classList.contains("scroll")) return;
  const w = document.createElement("div"); w.className = "scroll"; t.before(w); w.append(t);
});

/* ---------- ダイアログ ---------- */
const dlg = document.getElementById("preview"), modal = document.getElementById("modal"), side = document.getElementById("side");
const DLG = { preview: dlg, modal, side };
let pvRender = null;
function openPreview(title, sub, note, pages, ctrl = "") {
  document.getElementById("pv-title").textContent = title;
  document.getElementById("pv-sub").textContent = sub;
  document.getElementById("pv-note").textContent = note;
  document.getElementById("pv-ctrl").innerHTML = ctrl;
  document.getElementById("pv-pages").innerHTML = pages.map((p, i) => `<figure>${p.html || `<img src="${esc(p.img)}" alt="${esc(p.cap || `${i + 1} ページ目`)}" loading="lazy">`}<figcaption>${esc(p.cap || `${i + 1} ページ`)}</figcaption></figure>`).join("");
  if (!dlg.open) dlg.showModal();
}
const openSide = id => { const b = document.getElementById("sd-body"); b.innerHTML = sideHTML(id); wrapTables(b); if (!side.open) side.showModal(); };
document.getElementById("pv-close").addEventListener("click", () => dlg.close());
document.getElementById("pv-print").addEventListener("click", () => toast("モックのため印刷はしません。実際のアプリでは、この PDF を複合機で印刷します。"));
Object.values(DLG).forEach(d => {
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.addEventListener("close", () => { document.body.append(toastEl, tip); hideTip(); });
});
dlg.addEventListener("change", e => { if (e.target.id === "pv-order") { state.order = e.target.value; pvRender?.(); } });
const printed = () => D.trainees.filter(t => SH[t.id]);
const pageIndex = tid => printed().map(t => t.id).indexOf(tid) * 2;
function previewAll() {
  pvRender = previewAll;
  const ord = state.order === "scan" ? [...printed()].sort((a, b) => SH[a.id].scanPage - SH[b.id].scanPage) : printed();
  const pages = ord.flatMap(t => [0, 1].map(k => ({ img: D.printPages[pageIndex(t.id) + k], cap: `${TR[t.id].name}・${k ? "個人成績表" : "答案"}` })));
  const ctrl = `<label class="sr" for="pv-order">並び順</label><select id="pv-order"><option value="roster" ${state.order === "roster" ? "selected" : ""}>名簿順</option><option value="scan" ${state.order === "scan" ? "selected" : ""}>スキャンした順</option></select>`;
  openPreview("丸つけ済み答案・個人成績表", `${D.printPages.length} ページ・両面`, "表が丸つけ済み答案、裏が個人成績表になります。", pages, ctrl);
}

let toastTimer;
function toast(msg) {
  const open = Object.values(DLG).find(d => d.open);
  (open || document.body).append(toastEl);  // ダイアログの後ろに隠れないように、開いているダイアログの中に出す
  toastEl.textContent = msg;
  toastEl.style.opacity = 1;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.style.opacity = 0; }, 3200);
}

/* ツールチップ（ⓘ と data-tip）。マウスとキーボードの両方で出す */
function showTip(el) {
  const open = Object.values(DLG).find(d => d.open);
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

/* ---------- 操作 ---------- */
function runScan() {
  state.scan = "run"; state.assigned = ""; state.dupReplace = false;
  render();
  const m = scanModel(), pgs = [...document.querySelectorAll("#scan-pages .pg")];
  const prog = document.getElementById("prog"), st = document.getElementById("scan-status");
  const total = pgs.length + 2;
  let i = 0;
  const tick = () => {
    if (location.hash !== "#scan" || state.scan !== "run") return;
    if (i < pgs.length) { pgs[i].outerHTML = pageHTML(m.log[i], i, true); st.textContent = `${i + 1} / ${pgs.length} ページを読み取りました`; }
    else st.textContent = ["採点しています…", "印刷用 PDF を作っています…"][i - pgs.length];
    i++;
    prog.style.width = `${Math.min(100, (i / total) * 100)}%`;
    if (i < total) setTimeout(tick, 200);
    else { state.scan = "done"; setTimeout(() => { render(); view.focus(); }, 300); }
  };
  setTimeout(tick, 150);
}
function doCreate(n) {
  const f = state.f, no = nextNo();
  state.created = { no, name: formName(f), date: f.date, scope: scopeShort(f), n, asked: f.n, short: n < f.n, people: activeTrainees().length };
  state.newSess.push({ no, date: f.date, scope: scopeShort(f), n });
  plan(f).rows.forEach(r => spread(RES, r.e, Object.fromEntries(CATS.map(c => [c, Math.min(r.cats[c].n, r.cats[c].avail)])), yearsOf(f), no));  // 選んだ問題を予約
  render(); view.focus();
}
const go = target => {
  if (target.startsWith("ana:")) { state.ana = target.slice(4); state.anaTab = "people"; if (location.hash === "#analysis") render(); else location.hash = "#analysis"; }
  else location.hash = `#${target}`;
};
function moveQ(d) {
  const g = grade(SH[state.tid]), i = g.rows.findIndex(r => r.q === state.q), j = i + d;
  if (j < 0 || j >= g.n) return;
  state.q = g.rows[j].q; state.sheetTab = "fix"; render();
}
const refocus = sel => document.querySelector(sel)?.focus();

document.addEventListener("click", e => {
  const hit = e.target.closest(".hit");
  if (hit) { state.q = +hit.dataset.q; state.sheetTab = "fix"; render(); return; }
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const act = el.dataset.act;
  if (el.closest(".menu")) el.closest(".menu").open = false;
  if (act === "toast") toast(el.dataset.msg);
  if (act === "go") { e.preventDefault(); go(el.dataset.go); }
  if (act === "scan-run") runScan();
  if (act === "scan-new") { state.scan = "idle"; render(); }
  if (act === "shot-del") { const [x] = state.shots.splice(+el.dataset.i, 1); if (x.src.startsWith("blob:")) URL.revokeObjectURL(x.src); state.scan = state.shots.length ? "shots" : "idle"; render(); }
  if (act === "shots-run") { state.shots.forEach(x => { if (x.src.startsWith("blob:")) URL.revokeObjectURL(x.src); }); state.shots = []; toast("モックでは見本のスキャンで処理します。"); runScan(); }
  if (act === "sort") { const k = el.dataset.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; render(); refocus(`[data-act=sort][data-k="${k}"]`); }
  if (act === "open-row") { state.tid = el.dataset.t; state.q = null; state.sheetTab = "fix"; location.hash = "#sheet"; }
  if (act === "pick") { state.q = +el.dataset.q; render(); refocus("[data-act=set]"); }
  if (act === "step") { moveQ(+el.dataset.d); refocus(`[data-act=step][data-d="${el.dataset.d}"]:not([disabled])`); }
  if (act === "tab") { const g = el.dataset.g, k = { sheet: "sheetTab", ana: "anaTab", data: "dataTab" }[g]; state[k] = el.dataset.v; render(); refocus(`#tab-${g}-${el.dataset.v}`); }
  if (act === "set") {
    const s = SH[state.tid], a = s.answers.find(x => x.q === state.q), v = el.dataset.v;
    if (a.value !== v) {
      const d = new Date();
      corrections.push({ tid: s.traineeId, q: a.q, from: a.value, to: v, by: "研修担当者", time: `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` });
      a.value = v; a.method = "manual"; a.confidence = 1;
      toast(`問${a.q} を「${lab(v)}」に修正し、採点し直しました。`);
    }
    render(); refocus(`[data-act=set][data-v="${v}"]`);
  }
  if (act === "dup") { state.dupReplace = !state.dupReplace; toast(state.dupReplace ? "後のページに差し替えて採点し直しました。" : "先に読んだページに戻しました。"); render(); document.querySelector("#view .more")?.setAttribute("open", ""); refocus("[data-act=dup]"); }
  if (act === "assign") { const v = document.getElementById("s-assign").value; if (!v) { toast("受講者を選んでください。"); return; } state.assigned = v; toast(`${TR[v].name} さんに割り当てて採点しました。`); render(); }
  if (act === "create-can") { if (!cwOk(state.f)) return; doCreate(plan(state.f).can); toast("出題できる数でテストを作成しました。"); }
  if (act === "create-again") { state.created = null; state.f = newForm(); render(); view.focus(); }
  if (act === "q-import") { const b = document.getElementById("md-body"); b.innerHTML = importHTML(); wrapTables(b); modal.showModal(); }
  if (act === "q-import-do") { modal.close(); toast(`${IMPORT.filter(r => r.st !== "err").length} 問を取り込みました（モックのため一覧には追加しません）。`); }
  if (act === "close") DLG[el.dataset.d].close();
  if (act === "side") openSide(el.dataset.t);
  if (act === "r-save") {
    const t = TR[el.dataset.t], nm = document.getElementById("e-name").value.trim(), no = document.getElementById("e-no").value.trim();
    if (!nm || !no) { toast("氏名と社員番号を入れてください。"); return; }
    t.name = nm; t.employee_no = no; side.close(); render(); toast("保存しました。次に印刷する解答用紙から反映されます。");
  }
  if (act === "r-toggle") { const t = TR[el.dataset.t]; t.active = !t.active; openSide(el.dataset.t); render(); toast(`${t.name} さんを${t.active ? "有効に戻しました" : "無効にしました（成績は残ります）"}。`); refocus("#sd-body [data-act=r-toggle]"); }
  if (act === "pv-all") previewAll();
  if (act === "pv-one") {
    const tid = el.dataset.t, k = pageIndex(tid), edited = corrections.some(c => c.tid === tid);
    pvRender = null;
    openPreview(`${TR[tid].name} さんの分`, "2 ページ", edited ? "修正を反映した答案です。成績表の画像は見本のため修正前のままです（実際のアプリでは作り直します）。" : "1 人分だけを印刷します。", [{ html: paperSVG(SH[tid]), cap: "丸つけ済み答案" }, { img: D.printPages[k + 1], cap: "個人成績表" }]);
  }
  if (act === "pv-100") openPreview("100 問の丸つけ見本", "2 ページ", "100 問用の解答用紙（枠 6.7mm）でも、○×・読取・正解が隣の欄と重ならないことを確かめる見本です。", D.sample100.map((img, i) => ({ img, cap: i ? "個人成績表" : "丸つけ済み答案" })));
  if (act === "pv-booklet") openPreview("問題冊子", `${D.bookletPages.length} ページ・全員共通`, "見本の画像は第3回のものです。", D.bookletPages.map(img => ({ img })));
  if (act === "pv-blank") openPreview("解答用紙", `${activeTrainees().length} 名分・1 人 1 枚`, "氏名と QR は受講者ごとに印字されます。見本の画像は第3回のものです。", D.blankSheets.map((img, i) => ({ img, cap: TR[D.trainees[i].id].name })).filter((p, i) => TR[D.trainees[i].id].active));
  if (act === "pv-blank-one") { const i = D.trainees.findIndex(t => t.id === el.dataset.t); openPreview("解答用紙の再出力", `${TR[D.trainees[i].id].name} さん・1 枚`, "新しい用紙 ID で発行し、前に印刷した用紙は使えなくなります。", [{ img: D.blankSheets[i] }]); }
});
document.addEventListener("keydown", e => {
  const t = e.target.closest?.("[role=tab]");
  if (t && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
    const tabs = [...t.parentElement.querySelectorAll("[role=tab]")], i = tabs.indexOf(t);
    tabs[(i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length].click();
    e.preventDefault(); return;
  }
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.("tr.rowlink")) { e.preventDefault(); e.target.click(); return; }
  // 答案の画面では ← → で前後の問題へ
  if (location.hash === "#sheet" && (e.key === "ArrowLeft" || e.key === "ArrowRight") && !e.target.closest?.("input,select,textarea,[role=tab]") && !Object.values(DLG).some(d => d.open)) {
    e.preventDefault(); moveQ(e.key === "ArrowRight" ? 1 : -1);
  }
});
view.addEventListener("change", e => {
  const t = e.target, f = state.f;
  if (t.id === "f-tid") { state.tid = t.value; state.q = null; render(); refocus("#f-tid"); return; }
  if (t.id === "s-case" && t.value === "photo") { state.scanCase = "photo"; state.shots = demoShots(); state.scan = "shots"; render(); refocus("#s-case"); return; }  // 取込後の表示は「通常」と同じ
  if (t.id === "s-case") { state.scanCase = t.value; state.scan = "done"; state.assigned = ""; state.dupReplace = false; render(); refocus("#s-case"); return; }
  if (t.id === "a-sess") { state.ana = t.value; render(); refocus("#a-sess"); return; }
  if (t.id === "s-cam" && t.files.length) {  // 実際のアプリでは 1 枚ごとにサーバーで四隅・ぼけを確かめ、撮り直しを促す
    [...t.files].forEach(f => state.shots.push({ src: URL.createObjectURL(f), bad: "" }));
    state.scan = "shots"; render(); toast(`${state.shots.length} 枚目を撮影しました。`); return;
  }
  if (t.id === "s-file" && t.files.length) { toast(`「${t.files[0].name}」を受け付けました。モックでは見本のスキャンで処理します。`); runScan(); return; }
  if (t.id.startsWith("qf-")) { state.qf[t.id.slice(3)] = t.value; render(); refocus(`#${t.id}`); return; }
  if (t.closest("#create-form")) {
    if (t.name === "scope") { f.scope = t.value; if (f.scope === "FE" && f.n > 60) f.n = 60; document.getElementById("n-opts").innerHTML = nOpts(f); }
    if (t.name === "ratio") f.ratio = t.value;
    if (t.name === "ymode") f.ymode = t.value;
    if (t.name === "n") f.n = +t.value;
    if (t.name === "cmode") f.cmode = t.value;
    if (t.name === "year") f.years = [...document.querySelectorAll("input[name=year]:checked")].map(x => +x.value);
    document.getElementById("ratio-opts").hidden = f.scope !== "mix";
    document.getElementById("year-opts").hidden = f.ymode !== "pick";
    document.getElementById("cw-opts").hidden = f.cmode !== "custom";
    if (!f.nameEdited) document.getElementById("c-name").value = formName(f);
    document.getElementById("more-sum").textContent = moreText(f);
    document.getElementById("plan").innerHTML = planHTML();
  }
});
view.addEventListener("input", e => {
  const t = e.target;
  if (t.id === "c-name") { state.f.name = t.value; state.f.nameEdited = true; }
  if (t.id === "c-date") state.f.date = t.value;
  if (t.name === "cw") { state.f.cw[t.dataset.c] = +t.value || 0; document.getElementById("plan").innerHTML = planHTML(); }
});
view.addEventListener("submit", e => {
  e.preventDefault();
  const f = state.f;
  if (!formName(f).trim()) { toast("名称を入れてください。"); return; }
  if (f.ymode === "pick" && !f.years.length) { toast("年度を 1 つ以上選んでください。"); return; }
  if (!cwOk(f)) { toast("分野の比率の合計を 100% にしてください。"); return; }
  if (plan(f).short) { toast("未出題の問題が足りません。条件を変えるか、出題できる数で作ってください。"); return; }
  doCreate(f.n);
});
view.addEventListener("dragover", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.add("over"); } });
view.addEventListener("dragleave", e => { const d = e.target.closest("#drop"); if (d) d.classList.remove("over"); });
view.addEventListener("drop", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.remove("over"); toast("受け付けました。モックでは見本のスキャンで処理します。"); runScan(); } });

function render() {
  const h = location.hash.slice(1);
  const name = V[h] ? h : "home";
  document.querySelectorAll("#nav a, #top-act a").forEach(a => {
    if (a.dataset.for.split(" ").includes(name)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  hideTip();
  view.innerHTML = V[name]();
  wrapTables(view);
  const page = name === "sheet" && SH[state.tid] ? `${TR[state.tid].name} さんの答案` : name === "create" && state.created ? `第${state.created.no}回を作成しました` : TITLE[name];
  document.title = `${page} — ${APP}`;
  const t = document.getElementById("trend");
  if (t) drawTrend(t);
}
window.addEventListener("hashchange", () => { if (location.hash === "#scan") state.scan = state.shots.length ? "shots" : "idle";  // 別の画面から来たら、アップロード前（撮影の途中ならその続き）から
  render(); window.scrollTo(0, 0); view.focus({ preventScroll: true }); });
render();
}
