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
const newForm = () => ({ name: "", nameEdited: false, date: "2027-01-14", scope: "mix", ratio: "6:4", ymode: "all", years: [2025], n: 20,
  cmode: "trend", cw: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 } });
const state = {
  tid: null, q: null, sort: { key: "name", dir: 1 }, scan: "done", scanCase: "ok", dupReplace: false, assigned: "",
  created: null, newSess: [], dataTab: "questions", qf: { exam: "", year: "", cat: "" }, qimport: false,
  editing: null, rosterOpen: null, ana: "第3回", order: "roster", f: newForm(),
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
const cwOk = f => f.cmode !== "custom" || CATS.reduce((s, c) => s + (+f.cw[c] || 0), 0) === 100;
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
const scopeLabel = f => `${f.scope === "mix" ? `混合（${EX.IP} ${f.ratio.split(":")[0]}：${EX.FE} ${f.ratio.split(":")[1]}）` : `${EX[f.scope]}のみ`}・${yearText(f)}`;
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
  { name: "第2回", date: "2026-11-26", status: "graded", scope: "混合 6:4・2024年度のみ", n: 20, got: NT, avg: cohortPast("第2回").total },
  { name: "第1回", date: "2026-11-12", status: "graded", scope: "混合 6:4・全年度", n: 20, got: NT, avg: cohortPast("第1回").total },
];

// 分野別の棒。分野には下限の目安（30%）の線だけを引く
function catBars(vals) {
  return `<div class="bars">${CATS.map(c => {
    const r = vals[c], warn = r < FLOOR;
    return `<div class="bar"><span>${c}</span><div class="track"><div class="fill" style="width:${pc(r)}%;background:${CV[c]}"></div>
      <div class="ref" style="left:30%"></div></div>
      <span class="val ${warn ? "flag" : ""}">${warn ? "▲ " : ""}${pc(r)}%</span></div>`;
  }).join("")}</div><p class="note">点線は分野別の下限の目安（30%）。▲ は目安未満。</p>`;
}
const pctCell = (r, warn, sub) => `<span class="${warn ? "flag" : ""}">${warn ? "▲" : ""}${pc(r)}%</span>${sub ? `<span class="cell-sub">${sub}</span>` : ""}`;
const methodChip = m => (m === "low_confidence" ? `<span class="chip">AI で判定</span>` : m === "manual" ? `<span class="chip mint">修正済み</span>` : `<span class="chip">自動で確定</span>`);

/* ---------- 答案（丸つけ）: 印刷物と同じ描き方を SVG で ---------- */
function paperSVG(s, opts = {}) {
  const g = grade(s), H = 297;
  const marks = g.rows.map(a => {
    const b = BOX[a.q], x = b.x, y = H - b.y - b.h, w = b.w, h = b.h, cx = x + w / 2, cy = y + h / 2;
    const gap = ((b.cell_h || h + 5) - h) / 2, xo = Math.min(2.2, gap + 0.3);
    const mark = a.ok
      ? `<circle class="mark" cx="${cx}" cy="${cy}" r="${Math.min(w * 0.64, h / 2 + gap - 0.3)}" stroke-width=".56"/>`
      : `<path class="mark" stroke-width=".64" stroke-linecap="round" d="${[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => `M${sx < 0 ? x - xo : x + w + xo} ${sy < 0 ? y - xo : y + h + xo}L${sx < 0 ? x + w * XI : x + w * (1 - XI)} ${sy < 0 ? y + h * XI : y + h * (1 - XI)}`).join("")}"/>`;
    // 枠の右隣に「読取」（灰色の文字）と「正解」（赤い札）。印刷物と同じ
    const tx = x + w + xo + 0.6;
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
function thumb(s, q, size = 64) {
  const b = BOX[q], k = size / (b.w + 4);
  return `<span class="thumb${size > 100 ? " big" : ""}" aria-hidden="true"><img src="${esc(s.image)}" alt="" style="width:${210 * k}px;left:${-(b.x - 2) * k}px;top:${-(297 - b.y - b.h - 2) * k}px"></span>`;
}

/* ---------- 画面 ---------- */
const V = {}, TITLE = {};

TITLE.home = "テスト";
V.home = () => {
  const ss = SESS(), now = cohortNow(), gs = sheets.map(grade);
  const below = gs.filter(g => flagged(g).length).length, reach = gs.filter(g => g.score / g.n >= TARGET).length;
  return `<div class="head"><div><h1>テスト</h1><p class="lead">回収した解答用紙をスキャンするだけで、丸つけ済みの答案と個人成績表ができます。</p></div>
    <div class="row"><a class="btn" href="#create">テストを作成</a><a class="btn primary" href="#scan">スキャンを取り込む</a></div></div>
  <section class="card">
    <div class="head" style="margin-bottom:18px"><div><h2 style="margin:0">第3回の結果　<span class="muted" style="font-weight:400">${esc(D.testSession.date)}</span></h2>
      <span class="muted">${esc(EX.IP)} ${D.questions.filter(q => q.exam === "IP").length} 問＋${esc(EX.FE)} ${D.questions.filter(q => q.exam === "FE").length} 問（全年度から）</span></div>
      <div class="row"><button class="btn small" data-act="pv-all">全員分を印刷</button><a class="btn small" href="#results">結果一覧</a></div></div>
    <div class="split">
      <div class="figs two">
        <div class="fig-n"><b>${pc(now.total)}%</b><span>平均正答率</span></div>
        <div class="fig-n"><b>${reach}<small> / ${gs.length} 名</small></b><span>総合の目安 60% に到達</span></div>
        <div class="fig-n ${below ? "alert" : ""}"><b>${below}<small> 名</small></b><span>下限の目安を下回る分野がある</span></div>
        <div class="fig-n ${D.scanBatch.absent.length ? "alert" : ""}"><b>${D.scanBatch.absent.length}<small> 名</small></b><span>未回収（${esc(D.scanBatch.absent.map(id => TR[id].name).join("、"))}）</span></div>
      </div>
      <div>${catBars(now)}</div>
    </div>
  </section>
  <section class="sec"><h2>すべてのテスト</h2>
  <div class="scroll"><table><thead><tr><th>回</th><th>出題範囲</th><th>状態</th><th class="num">平均正答率</th><th></th></tr></thead><tbody>
  ${ss.map(s => `<tr><td class="nowrap"><b>${esc(s.name)}</b>　<span class="muted">${esc(s.date)}</span></td><td>${esc(s.scope)}<span class="cell-sub">${s.n} 問</span></td>
    <td>${s.status === "new" ? `<span class="chip mint">作成済み</span><span class="cell-sub">印刷はこれから</span>` : s.status === "ready" ? `<span class="chip mint">実施前</span><span class="cell-sub">印刷済み・${NT} 名分</span>` : `<span class="chip ok">採点済み</span><span class="cell-sub">${s.got}/${NT} 名</span>`}</td>
    <td class="num">${s.avg != null ? pc(s.avg) + "%" : "―"}</td>
    <td style="text-align:right">${s.status !== "graded" ? `<a class="btn small" href="#scan">スキャンを取り込む</a>` : s.cur ? `<a class="btn small" href="#results">結果</a>` : `<button class="btn small" data-act="ana-open" data-s="${s.name}">分析</button>`}</td></tr>`).join("")}
  </tbody></table></div>
  <p class="note">第2回だけは 2024年度の問題から出題しました（出題範囲が違うため、ほかの回との比較は参考）。</p></section>
  <p class="note">見本データです（オリジナル問題・架空の受講者。試験区分・年度は仮の値）。</p>`;
};

TITLE.results = "第3回の結果";
V.results = () => {
  const gs = Object.fromEntries(sheets.map(s => [s.traineeId, grade(s)]));
  const rows = D.trainees.map(t => ({ t, g: gs[t.id] || null }));
  const { key, dir } = state.sort;
  const val = r => key === "name" ? r.t.employee_no : !r.g ? -1 : key === "total" ? r.g.score / r.g.n : EX[key] ? rate(r.g.byEx[key]) : rate(r.g.byCat[key]);
  rows.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir);
  const th = (k, label, num) => `<th class="${num ? "num" : ""}" ${key === k ? `aria-sort="${dir > 0 ? "ascending" : "descending"}"` : ""}><button data-act="sort" data-k="${k}">${label}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</button></th>`;
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>第3回の結果</h1><p class="lead">${esc(D.testSession.date)}・混合（${esc(EX.IP)} 12 問＋${esc(EX.FE)} 8 問）・20 問。行を押すと答案を表示し、読取を修正できます。</p></div>
    <button class="btn primary" data-act="pv-all">全員分を印刷（${D.printPages.length} ページ・両面）</button></div>
  <div class="scroll"><table><thead><tr>${th("name", "氏名")}${th("total", "総合", 1)}${EXAMS.map(e => th(e, EX[e], 1)).join("")}${CATS.map(c => th(c, c, 1)).join("")}<th><span class="sr">操作</span></th></tr></thead><tbody>
  ${rows.map(({ t, g }) => g ? `<tr class="rowlink" data-act="open-row" data-t="${t.id}"><td><b class="nowrap">${esc(t.name)}</b> <small class="muted">${esc(t.employee_no)}</small>${aiCount(SH[t.id]) ? ` <span class="chip">AI で判定 ${aiCount(SH[t.id])}</span>` : ""}</td>
      <td class="num"><span class="big">${g.score}</span><small class="muted">/${g.n}</small> ${pctCell(g.score / g.n, g.score / g.n < TARGET)}</td>
      ${EXAMS.map(e => `<td class="num">${pctCell(rate(g.byEx[e]), false, `${g.byEx[e].c}/${g.byEx[e].t}`)}</td>`).join("")}
      ${CATS.map(c => `<td class="num">${pctCell(rate(g.byCat[c]), rate(g.byCat[c]) < FLOOR, `${g.byCat[c].c}/${g.byCat[c].t}`)}</td>`).join("")}
      <td style="text-align:right"><a class="btn small" href="#sheet" data-act="open" data-t="${t.id}">答案を見る</a></td></tr>`
    : `<tr><td><b class="nowrap">${esc(t.name)}</b> <small class="muted">${esc(t.employee_no)}</small> <span class="chip warn">未回収</span></td><td class="muted" colspan="6">解答用紙がスキャンに含まれていません（欠席など）。</td>
      <td style="text-align:right"><button class="btn small" data-act="pv-blank-one" data-t="${t.id}">解答用紙を再出力</button></td></tr>`).join("")}
  </tbody></table></div>
  <p class="note">▲ は目安未満（総合 60%・分野別 30%）。目安は合格基準を正答率に置き換えた参考値です（本番は IRT 方式）。分野ごとの問題数は 4〜9 問と少ないため、1 問の差で大きく変わります。</p>
  <p class="note">「AI で判定」は、読取の信頼度が低かったため AI が判定し直して確定した欄です。答案を開いて確認できます（作業は不要）。</p>
  <p class="note"><button class="btn small" data-act="pv-100">100 問の丸つけ見本を見る</button></p>`;
};

TITLE.sheet = "答案の確認・修正";
V.sheet = () => {
  if (!state.tid || !SH[state.tid]) state.tid = sheets[0].traineeId;
  const s = SH[state.tid], g = grade(s);
  if (state.q == null) state.q = (g.rows.find(r => r.method === "low_confidence") || g.rows[0]).q;
  const cur = g.rows.find(r => r.q === state.q);
  const mine = corrections.filter(c => c.tid === s.traineeId);
  const hist = [...(D.history[s.traineeId] || []), { session: "第3回", ...Object.fromEntries(CATS.map(c => [c, rate(g.byCat[c])])) }];
  return `<a class="back" href="#results">← 第3回の結果</a>
  <div class="head"><div><h1>${esc(TR[s.traineeId].name)} さん</h1><p class="lead">答案の枠か右の番号を押すと、その欄の読取を確認・修正できます。修正するとすぐに採点し直します。</p></div>
    <div class="row"><select id="f-tid" aria-label="受講者を切り替える" style="width:auto">${sheets.map(x => `<option value="${x.traineeId}" ${x.traineeId === s.traineeId ? "selected" : ""}>${esc(TR[x.traineeId].name)}</option>`).join("")}</select>
    <button class="btn primary" data-act="pv-one" data-t="${s.traineeId}">この人の分を印刷</button></div></div>
  <div class="split paper-left">
    <div>${paperSVG(s, { interactive: true, sel: state.q })}</div>
    <div class="sticky">
      <section class="card" aria-labelledby="q-head">
        <div class="row" style="justify-content:space-between"><h2 id="q-head" style="margin:0">問${cur.q}</h2>${methodChip(cur.method)}</div>
        <p class="hint" style="margin-top:2px">${esc(EX[cur.exam])}・${cur.year}年度・${esc(cur.cat)}／${esc(cur.sub)}</p>
        <div class="row" style="align-items:center;margin-top:12px;gap:16px">${thumb(s, cur.q, 120)}
          <div><p style="margin:0">読取 <b class="big" style="font-size:26px">${esc(lab(cur.value))}</b>${cur.value !== cur.original ? ` <span class="muted">（元 ${esc(lab(cur.original))}）</span>` : ""}</p>
            <p class="muted" style="margin:2px 0 6px">正解 ${cur.answer}（${KANA[cur.answer]}）</p>
            ${cur.ok ? `<span class="chip ok">○ 正解</span>` : `<span class="chip warn">× 不正解</span>`}</div></div>
        <div class="keypad" role="group" aria-label="読取を修正">${["1", "2", "3", "4"].map(v => `<button class="btn ${cur.value === v ? "on" : ""}" data-act="set" data-v="${v}" aria-pressed="${cur.value === v}" aria-label="${v} に修正">${v}</button>`).join("")}</div>
        <div class="row"><button class="btn small ${cur.value === "" ? "on" : ""}" data-act="set" data-v="" aria-pressed="${cur.value === ""}">無解答</button><button class="btn small ${cur.value === "複数" ? "on" : ""}" data-act="set" data-v="複数" aria-pressed="${cur.value === "複数"}">複数記入（無効）</button></div>
        <h3 style="margin-top:18px">ほかの問題</h3>
        <div class="qpick">${g.rows.map(r => `<button class="btn small ${r.q === state.q ? "on" : ""} ${r.method === "low_confidence" ? "ai" : ""}" data-act="pick" data-q="${r.q}" aria-label="問${r.q} ${r.ok ? "正解" : "不正解"}${r.method === "low_confidence" ? "・AI で判定" : ""}">${r.q}<span class="${r.ok ? "o" : "x"}">${r.ok ? "○" : "×"}</span></button>`).join("")}</div>
        <p class="hint">破線の枠は AI で判定した欄です。</p>
        ${mine.length ? `<ul class="log">${mine.map(c => `<li>${esc(c.time)}　問${c.q}：${esc(lab(c.from))} → ${esc(lab(c.to))}（${esc(c.by)}）</li>`).join("")}</ul>` : ""}
      </section>
      <section class="card">
        <div class="row" style="justify-content:space-between;align-items:baseline"><p style="margin:0"><span class="big" style="font-size:30px">${g.score}</span> <span class="muted">/ ${g.n} 問</span>　<b>${pc(g.score / g.n)}%</b></p>
          ${g.score / g.n >= TARGET ? `<span class="chip ok">総合の目安に到達</span>` : `<span class="chip">目安まで あと ${Math.ceil(TARGET * g.n) - g.score} 問</span>`}</div>
        <div class="scroll" style="margin-top:10px"><table><thead><tr><th>分野・試験</th><th class="num">正答数</th><th class="num">今回</th>${hist.slice(0, -1).map(h => `<th class="num">${esc(h.session)}</th>`).join("")}</tr></thead><tbody>
          ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td><td class="num">${g.byCat[c].c}/${g.byCat[c].t}</td><td class="num">${pctCell(rate(g.byCat[c]), rate(g.byCat[c]) < FLOOR)}</td>${hist.slice(0, -1).map(h => `<td class="num muted">${pc(h[c])}%</td>`).join("")}</tr>`).join("")}
          ${EXAMS.map(e => `<tr><td class="muted">${EX[e]}の問題</td><td class="num muted">${g.byEx[e].c}/${g.byEx[e].t}</td><td class="num muted">${pc(rate(g.byEx[e]))}%</td>${hist.slice(0, -1).map(() => `<td></td>`).join("")}</tr>`).join("")}
        </tbody></table></div>
        <p class="note">右の列は分野別の正答率の推移です（第1回・第2回は見本用の値。第2回は 2024年度のみから出題）。</p>
      </section>
    </div>
  </div>`;
};

TITLE.create = "テスト作成";
V.create = () => (state.created ? createdView() : createForm());
function createForm() {
  const f = state.f, act = activeTrainees();
  const radio = (name, v, label, cur, dis) => `<label><input type="radio" name="${name}" value="${v}" ${cur === v ? "checked" : ""} ${dis ? "disabled" : ""}>${label}</label>`;
  return `<div class="head"><div><h1>テストを作成</h1><p class="lead">対象者全員がまだ解いていない問題だけを選びます。問題冊子（全員共通）と解答用紙（1 人 1 枚・氏名と QR 入り）を別々に印刷します。</p></div></div>
  <div class="split">
    <form class="card" id="create-form">
      <div class="fields2">
        <div class="field"><label class="lab" for="c-name">名称</label><input id="c-name" type="text" value="${esc(formName(f))}"><p class="hint">出題する試験に合わせて自動で付けます。変更もできます。</p></div>
        <div class="field"><label class="lab" for="c-date">実施日</label><input id="c-date" type="date" value="${esc(f.date)}"></div>
      </div>
      <fieldset class="field"><legend class="lab">出題する試験</legend>
        <div class="seg">${radio("scope", "mix", "混合（両方）", f.scope)}${radio("scope", "IP", `${EX.IP}のみ`, f.scope)}${radio("scope", "FE", `${EX.FE}のみ`, f.scope)}</div>
        <div class="sub-opts" id="ratio-opts" ${f.scope === "mix" ? "" : "hidden"}><span class="hint" style="display:block;margin:0 0 6px">配分（${EX.IP}：${EX.FE}）</span>
          <div class="seg">${["7:3", "6:4", "5:5"].map(r => radio("ratio", r, r, f.ratio)).join("")}</div></div>
      </fieldset>
      <fieldset class="field"><legend class="lab">年度</legend>
        <div class="seg">${radio("ymode", "all", "すべての年度", f.ymode)}${radio("ymode", "pick", "年度を指定", f.ymode)}</div>
        <div class="sub-opts" id="year-opts" ${f.ymode === "pick" ? "" : "hidden"}>
          <div class="seg">${YEARS.map(y => `<label><input type="checkbox" name="year" value="${y}" ${f.years.includes(y) ? "checked" : ""}>${y}年度</label>`).join("")}</div>
          <p class="hint">1 つの年度だけを選ぶと、その年度の問題で 1 回分を作れます。</p></div>
      </fieldset>
      <fieldset class="field"><legend class="lab">問題数</legend>
        <div class="seg" id="n-opts">${nOpts(f)}</div>
        <p class="hint" id="n-hint" ${f.scope === "FE" ? "" : "hidden"}>${EX.FE}のみの場合は 60 問まで（科目A の本番は 60 問）。</p>
      </fieldset>
      <fieldset class="field"><legend class="lab">分野の比率</legend>
        <div class="seg">${radio("cmode", "trend", "試験ごとの出題傾向（既定）", f.cmode)}${radio("cmode", "custom", "指定する", f.cmode)}</div>
        <div class="sub-opts" id="cw-opts" ${f.cmode === "custom" ? "" : "hidden"}>
          <div class="weights">${CATS.map(c => `<label>${c}<input type="number" name="cw" data-c="${c}" min="0" max="100" step="5" value="${f.cw[c]}" aria-label="${c}の比率（%）"></label>`).join("")}</div>
          <p class="hint">合計 100% にしてください。両方の試験に同じ比率を使います。</p></div>
      </fieldset>
      <div class="field"><span class="lab">対象者</span>
        <details><summary>2026年度入社 ${act.length} 名${act.length < NT ? `（無効の ${NT - act.length} 名を除く）` : "（全員）"}</summary>
          <div class="seg" style="margin-top:10px">${act.map(t => `<label style="font-weight:400"><input type="checkbox" checked> ${esc(t.name)}</label>`).join("")}</div></details></div>
      <button class="btn primary" type="submit" id="c-submit">問題冊子と解答用紙を作成</button>
    </form>
    <div class="sticky"><section class="panel" id="plan" aria-live="polite">${planHTML()}</section></div>
  </div>`;
}
const nOpts = f => [20, 40, 60, 100].map(n => `<label><input type="radio" name="n" value="${n}" ${f.n === n ? "checked" : ""} ${f.scope === "FE" && n > 60 ? "disabled" : ""}>${n} 問</label>`).join("");
function planHTML() {
  const f = state.f;
  if (f.ymode === "pick" && !f.years.length) return `<h2>出題の内訳</h2><p class="flag">年度を 1 つ以上選んでください。</p>`;
  if (!cwOk(f)) return `<h2>出題の内訳</h2><p class="flag">分野の比率の合計が ${CATS.reduce((s, c) => s + (+f.cw[c] || 0), 0)}% です。100% にしてください。</p>`;
  const p = plan(f);
  const cell = x => `<span class="big">${x.n}</span><span class="cell-sub ${x.n > x.avail ? "flag" : ""}">残り ${x.avail}</span>`;
  const tot = c => p.rows.reduce((s, r) => s + r.cats[c].n, 0), multi = p.rows.length > 1;
  return `<h2>出題の内訳</h2><p class="hint" style="margin:-6px 0 10px">${esc(scopeLabel(f))}・${f.n} 問</p>
    <div class="scroll"><table><thead><tr><th>分野</th>${p.rows.map(r => `<th class="num">${EX[r.e]}</th>`).join("")}${multi ? `<th class="num">計</th>` : ""}</tr></thead><tbody>
    ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td>${p.rows.map(r => `<td class="num">${cell(r.cats[c])}</td>`).join("")}${multi ? `<td class="num">${tot(c)}</td>` : ""}</tr>`).join("")}
    <tr class="total"><td>計</td>${p.rows.map(r => `<td class="num">${r.n}</td>`).join("")}${multi ? `<td class="num">${f.n}</td>` : ""}</tr>
    </tbody></table></div>
    ${p.short ? `<p style="margin:14px 0 6px"><span class="flag">▲ 未出題の問題が ${f.n - p.can} 問足りません。</span></p>
      <p class="hint" style="margin:0 0 10px">年度を増やす・問題数を減らすなど条件を変えるか、出題できる数で作ってください。</p>
      <button class="btn" type="button" data-act="create-can">出題できる ${p.can} 問で作る</button>`
    : `<p style="margin:14px 0 0"><span class="chip ok">全員が未出題の問題だけで作れます</span></p>`}
    <p class="note">「残り」は、選んだ年度のうち対象者全員にとって未出題で、作成済みのほかのテスト（第4回・実施前）にも予約されていない問題の数です（登録数は見本の値）。作成すると、選んだ問題はこのテストに予約されます。</p>`;
}
function createdView() {
  const c = state.created;
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>第${c.no}回を作成しました</h1><p class="lead">${esc(c.name)}・実施日 ${esc(c.date)}・${esc(c.scope)}・${c.n} 問・対象 ${c.people} 名</p></div></div>
  <section class="card" style="max-width:760px">
    <ol class="steps">
      <li><div><b>問題冊子を印刷</b><span class="cell-sub">全員共通・${D.bookletPages.length} ページ（個人情報なし）</span></div><button class="btn" data-act="pv-booklet">問題冊子を開く</button></li>
      <li><div><b>解答用紙を印刷</b><span class="cell-sub">1 人 1 枚・氏名と QR 入り（${c.people} 名分）</span></div><button class="btn" data-act="pv-blank">解答用紙を開く</button></li>
      <li><div><b>実施後、回収した解答用紙をスキャンして取り込む</b><span class="cell-sub">順番や向きはそろえなくてかまいません</span></div><a class="btn" href="#scan">スキャン取込へ</a></li>
    </ol>
    ${c.short ? `<p class="note">未出題の問題が足りなかったため、${c.n} 問で作成しました（条件では ${c.asked} 問）。</p>` : ""}
    <p class="note">見本の画像は第3回のものです。選んだ問題は、採点が確定するまでこのテストに予約され、ほかのテストでは選ばれません。</p>
  </section>
  <div class="row" style="margin-top:18px"><a class="btn" href="#home">テスト一覧へ</a><button class="btn" data-act="create-again">続けて別のテストを作成</button></div>`;
}

TITLE.scan = "スキャン取込";
const CASES = { ok: "通常", unreadable: "QR を読めないページがある", other: "別のテスト回の用紙が混ざっている", lowres: "解像度が低い", badfile: "取り込めないファイル", empty: "解答用紙が見つからない" };
function scanModel() {
  const B = D.scanBatch, c = state.scanCase;
  const log = B.log.map(e => ({ ...e }));
  let recognized = B.recognized, absent = [...B.absent], unread = [], other = [];
  if (c === "unreadable") {
    const i = log.findIndex(e => e.status === "ok");
    const tid = log[i].trainee_id;
    unread = [{ idx: i, truth: tid }];
    if (state.assigned) log[i].assignedTo = state.assigned;
    else { log[i] = { ...log[i], status: "unreadable", trainee_id: null }; recognized--; absent = [...absent, tid]; }
  }
  if (c === "other") {  // 見本では 3 枚目の用紙を「第4回の用紙」として扱う
    const i = log.map((e, k) => (e.status === "ok" ? k : -1)).filter(k => k >= 0)[2];
    other = [{ idx: i, tid: log[i].trainee_id }]; log[i] = { ...log[i], status: "other" }; recognized--; absent = [...absent, other[0].tid];
  }
  if (state.dupReplace) log.forEach(e => { if (e.status === "duplicate") e.replaced = true; });
  return { B, log, recognized, absent, unread, other };
}
V.scan = () => {
  const done = state.scan === "done", c = state.scanCase, m = scanModel(), B = m.B;
  const low = D.sheets.flatMap(s => s.answers.filter(a => a.method === "low_confidence").map(a => `${TR[s.traineeId].name} 問${a.q}`));
  const dups = m.log.map((e, i) => ({ e, i })).filter(x => x.e.status === "duplicate");
  const failed = c === "badfile" || c === "empty";
  const demo = `<label class="demo">モックの表示例 <select id="s-case">${Object.entries(CASES).map(([k, v]) => `<option value="${k}" ${k === c ? "selected" : ""}>${v}</option>`).join("")}</select></label>`;
  const result = failed ? `<section class="card err" ${done ? "" : "hidden"}>
        <h2>取り込めませんでした</h2>
        ${c === "badfile" ? `<p>「受講者名簿.xlsx」は取り込めない形式です。複合機でスキャンした PDF・JPEG・PNG・TIFF を選んでください。</p>`
          : `<p>${B.pages} ページすべてで解答用紙の QR が見つかりませんでした。問題冊子をスキャンしていないか、別の書類ではないかを確認してください。</p>`}
        <div class="row" style="margin-top:12px"><label class="btn primary" for="s-file" style="margin:0">ファイルを選び直す</label></div>
      </section>`
    : `<section class="card" ${done ? "" : "hidden"}>
        <h2>第3回（${esc(D.testSession.date)}）として取り込みました</h2>
        <p class="hint" style="margin:-6px 0 8px">用紙の QR からテスト回と受講者を判別しました。採点は確定済みです（修正すると採点し直します）。</p>
        <ul class="issues">
          <li><b>${m.recognized}</b><span>名分を採点し、印刷用 PDF を作りました。</span></li>
          <li class="${m.absent.length ? "alert" : ""}"><b>${m.absent.length}</b><span>未回収：${esc(m.absent.map(id => TR[id].name).join("、") || "なし")}${m.absent.length ? `　<a href="#results">解答用紙の再出力</a>` : ""}</span></li>
          <li class="${m.unread.length && !state.assigned ? "alert" : ""}"><b>${state.assigned ? 0 : m.unread.length}</b><span>QR を読めないページ${m.unread.length ? (state.assigned ? `：${m.unread[0].idx + 1} ページ目を ${esc(TR[state.assigned].name)} さんに割り当てて採点しました` : `：${m.unread[0].idx + 1} ページ目。答案を見て受講者を選んでください`) : "：なし"}</span>
            ${m.unread.length && !state.assigned ? `<div class="assign"><img src="${esc(B.thumbs[m.unread[0].idx])}" alt="${m.unread[0].idx + 1} ページ目"><label class="sr" for="s-assign">受講者</label><select id="s-assign"><option value="">受講者を選ぶ</option>${m.absent.map(id => `<option value="${id}">${esc(TR[id].name)}（未回収）</option>`).join("")}</select><button class="btn small" data-act="assign">割り当てて採点</button></div>` : ""}</li>
          ${m.other.length ? `<li class="alert"><b>${m.other.length}</b><span>別のテスト回の用紙：${m.other[0].idx + 1} ページ目は第4回（2026-12-24）の ${esc(TR[m.other[0].tid].name)} さんの用紙です。第3回の解答用紙は見つかっていません。</span>
            <div class="acts"><button class="btn small" data-act="toast" data-msg="第4回として取り込みました（モック）">第4回として取り込む</button><button class="btn small" data-act="toast" data-msg="このページを除外しました（モック）">除外する</button></div></li>` : ""}
          ${c === "lowres" ? `<li class="alert"><b>${B.pages}</b><span>解像度が低いページ（150dpi）。読取の精度が下がるおそれがあります。複合機を 300dpi・グレーに設定して、スキャンし直すことをおすすめします。</span>
            <div class="acts"><label class="btn small" for="s-file" style="margin:0">スキャンし直したファイルを選ぶ</label><button class="btn small" data-act="toast" data-msg="このまま採点を確定しました（モック）">このまま使う</button></div></li>` : ""}
          <li><b>${dups.length}</b><span>同じ用紙の二重スキャン：${dups.map(({ e, i }) => `${i + 1} ページ目（${esc(TR[e.trainee_id].name)}）`).join("、")}　${state.dupReplace ? "後のページに差し替えて採点し直しました。" : "先に読んだページで採点し、後のページは除外しました。"}</span>
            ${dups.length ? `<div class="acts"><button class="btn small" data-act="dup">${state.dupReplace ? "元に戻す（先のページを使う）" : "後のページに差し替える（再スキャンした場合）"}</button></div>` : ""}</li>
          <li><b>${B.rotated180}</b><span>上下逆のページを自動で補正</span></li>
          <li><b>${low.length}</b><span>AI で判定した欄（${esc(low.join("、"))}）。読取の信頼度が低かったため、AI が判定し直して確定しました。作業は不要です。</span></li>
          <li><b>30</b><span>抜き取り確認（任意）：無作為に選んだ 30 欄を答案と見比べ、読取の誤りがないかを確かめます（数分）。</span>
            <div class="acts"><button class="btn small" data-act="toast" data-msg="モックでは抜き取り確認の画面は省略しています">抜き取り確認を始める</button></div></li>
        </ul>
        <div class="row" style="margin-top:14px"><button class="btn primary" data-act="pv-all">印刷用 PDF を開く（${D.printPages.length} ページ）</button><a class="btn" href="#results">結果一覧</a></div>
      </section>`;
  return `<div class="head"><div><h1>スキャン取込</h1><p class="lead">回収した解答用紙を束のまま複合機でスキャンし、PDF をここに置いてください。どのテスト回の用紙かは QR で自動的に判別します。順番や上下の向きはそろえなくてかまいません。</p></div>${demo}</div>
  <div class="split">
    <div>
      <div class="drop" id="drop"><p style="margin:0 0 12px"><b>スキャンした PDF をドロップ</b><br><span class="muted">複数人分を 1 ファイルにまとめてかまいません（PDF・JPEG・PNG・TIFF。推奨は 300dpi・グレー）</span></p>
        <div class="row" style="justify-content:center"><label class="btn" for="s-file" style="margin:0">ファイルを選ぶ</label><input id="s-file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff" hidden>
        <button class="btn" data-act="scan-run">見本の PDF（${B.pages} ページ）で試す</button></div></div>
      <div class="progress"><i id="prog" style="width:${done ? 100 : 0}%"></i></div>
      <p class="hint" id="scan-status" role="status" aria-live="polite" style="margin:0 0 18px">${done ? (failed ? "取り込めませんでした。" : "2026-12-10 15:42 に取り込みました。") : "処理中…"}</p>
      ${result}
    </div>
    <section class="card"><h2>スキャンしたページ <span class="muted" style="font-weight:400;font-size:14px">${c === "badfile" ? 0 : B.pages} ページ</span></h2>${c === "badfile" ? `<p class="muted">ページがありません。</p>` : `<div class="pages" id="scan-pages">${m.log.map((e, i) => pageHTML(e, i, done)).join("")}</div>`}</section>
  </div>`;
};
function pageHTML(e, i, done) {
  const c = state.scanCase;
  if (c === "empty") return `<div class="pg ${done ? "bad" : ""}"><img src="${esc(D.bookletPages[i % D.bookletPages.length])}" alt="${i + 1} ページ目"><span class="st">${done ? "QR なし" : `<small>${i + 1} ページ</small>`}</span></div>`;
  const tid = e.assignedTo || e.trainee_id;
  const name = tid ? TR[tid].name : "読取不能";
  const st = e.status === "duplicate" ? (e.replaced ? "差し替え後" : "二重・除外") : e.status === "other" ? "第4回の用紙" : e.assignedTo ? "割り当て済み" : e.rotated180 ? "上下逆を補正" : c === "lowres" ? "150dpi" : "";
  const cls = !done ? "" : e.status === "unreadable" || e.status === "other" || c === "lowres" ? "bad" : e.status === "duplicate" && !e.replaced ? "dup" : "done";
  return `<div class="pg ${cls}"><img src="${esc(D.scanBatch.thumbs[i])}" alt="${i + 1} ページ目"><span class="st">${done ? `${esc(name)}${st ? `<br><small>${st}</small>` : ""}` : `<small>${i + 1} ページ</small>`}</span></div>`;
}

TITLE.analysis = "分析";
V.analysis = () => {
  const sel = state.ana, full = sel === "第3回";
  const pick = `<label class="demo" for="a-sess">テスト回 <select id="a-sess">${["第3回", "第2回", "第1回"].map(n => `<option ${n === sel ? "selected" : ""}>${n}</option>`).join("")}</select></label>`;
  const td = trendData().slice(0, ["第1回", "第2回", "第3回"].indexOf(sel) + 1);
  const now = full ? cohortNow() : td[td.length - 1];
  const weak = CATS.reduce((a, c) => (now[c] < now[a] ? c : a), CATS[0]);
  const trendCard = `<section class="card"><h2>分野別の平均正答率の推移</h2>
      <div class="legend">${CATS.map(c => `<span><i style="background:${CV[c]}"></i>${c}</span>`).join("")}</div>
      <div class="fig" id="trend" role="img" aria-label="分野別の平均正答率の推移（${td.map(r => r.name).join("・")}）"></div>
      <p class="note">第1回・第2回は見本用に作成した値です。第2回は 2024年度の問題だけから出題しました（出題範囲が違うため比較は参考）。点に触れると値を表示します。</p>
      <details class="note"><summary>表で見る</summary><div class="scroll"><table><thead><tr><th>回</th>${CATS.map(c => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>
      ${td.map(r => `<tr><td>${r.name}</td>${CATS.map(c => `<td class="num">${pc(r[c])}%</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>
    </section>`;
  if (!full) {
    return `<div class="head"><div><h1>${weak}が最も低く、<span class="nowrap">平均 ${pc(now[weak])}%</span></h1><p class="lead">2026年度入社・${sel}（${NT} 名）。</p></div>${pick}</div>
    <div class="figs" style="margin-bottom:26px"><div class="fig-n"><b>${pc(now.total)}%</b><span>平均正答率</span></div>${CATS.map(c => `<div class="fig-n ${now[c] < FLOOR ? "alert" : ""}"><b>${pc(now[c])}%</b><span>${c}</span></div>`).join("")}</div>
    <div class="split" style="align-items:stretch">${trendCard}<section class="card"><h2>この回の詳しい結果</h2><p>見本データでは、受講者別・問題別の結果は第3回だけを用意しています。実際のアプリでは、どの回も第3回と同じ内容を表示します。</p><a class="btn" href="#analysis" data-act="ana-open" data-s="第3回">第3回を表示</a></section></div>`;
  }
  const gs = sheets.map(s => ({ s, g: grade(s) }));
  const reach = gs.filter(x => x.g.score / x.g.n >= TARGET).length;
  const flaggedPeople = gs.filter(x => flagged(x.g).length);
  const exCat = {};
  EXAMS.forEach(e => CATS.forEach(c => {
    let k = 0, t = 0;
    gs.forEach(({ g }) => g.rows.forEach(r => { if (r.exam === e && r.cat === c) { t++; k += r.ok; } }));
    exCat[e + c] = { r: t ? k / t : null, n: D.questions.filter(q => q.exam === e && q.category === c).length };
  }));
  const qrate = D.questions.map(q => ({ q, r: gs.filter(x => x.g.rows.find(r => r.q === q.no).ok).length / gs.length })).sort((a, b) => a.r - b.r || a.q.no - b.q.no);
  const qRow = ({ q, r }) => `<tr><td class="nowrap"><b>問${q.no}</b></td><td><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.subcategory)}　<span class="muted">${esc(EX[q.exam])}・${q.year}年度</span><span class="cell-sub">${esc(q.text.split("\n")[0].slice(0, 40))}${q.text.length > 40 ? "…" : ""}</span></td><td class="num"><b>${pc(r)}%</b><span class="cell-sub">${Math.round(r * gs.length)}/${gs.length} 名</span></td></tr>`;
  return `<div class="head"><div><h1>${weak}が最も低く、<span class="nowrap">平均 ${pc(now[weak])}%</span></h1><p class="lead">2026年度入社・第3回（${gs.length} 名）。同期全体の傾向と、フォローが必要な受講者です。</p></div>${pick}</div>
  <div class="figs" style="margin-bottom:26px">
    <div class="fig-n"><b>${pc(now.total)}%</b><span>平均正答率</span></div>
    <div class="fig-n"><b>${pc(now.IP)}%<small> / ${pc(now.FE)}%</small></b><span>${EX.IP} / ${EX.FE}の問題</span></div>
    <div class="fig-n"><b>${reach}<small> / ${gs.length} 名</small></b><span>総合の目安 60% に到達</span></div>
    <div class="fig-n alert"><b>${flaggedPeople.length}<small> 名</small></b><span>下限の目安を下回る分野がある</span></div>
  </div>
  <div class="split" style="align-items:stretch">
    ${trendCard}
    <section class="card"><h2>試験別・分野別の正答率</h2>
      <div class="legend"><span><i style="background:var(--sub)"></i>${EX.IP}</span><span><i style="background:repeating-linear-gradient(90deg,var(--sub) 0 3px,transparent 3px 5px)"></i>${EX.FE}（斜線）</span></div>
      ${CATS.map(c => `<h3 style="margin-top:6px"><i class="dot" style="background:${CV[c]}"></i>${c}</h3><div class="bars">${EXAMS.map(e => { const x = exCat[e + c]; return `<div class="bar"><span class="muted">${EX[e]}<span class="cell-sub">${x.n} 問</span></span><div class="track">${x.r == null ? "" : `<div class="fill ${e === "FE" ? "fe" : ""}" style="width:${pc(x.r)}%;background-color:${CV[c]}"></div>`}</div><span class="val">${x.r == null ? "―" : pc(x.r) + "%"}</span></div>`; }).join("")}</div>`).join("")}
      <p class="note">同期平均。1 回あたりの問題数が少ない（1〜6 問）ため、差は参考値です。目安（60%・30%）は ${EX.IP}の合格基準をもとにしています。</p>
    </section>
  </div>
  <div class="split sec">
    <section><h2>下限の目安（30%）を下回る分野がある受講者</h2>
      ${flaggedPeople.length ? `<div class="scroll"><table><thead><tr><th>氏名</th><th>分野</th><th class="num">総合</th></tr></thead><tbody>${flaggedPeople.map(({ s, g }) => `<tr class="rowlink" data-act="open-row" data-t="${s.traineeId}"><td><a href="#sheet" data-act="open" data-t="${s.traineeId}">${esc(TR[s.traineeId].name)}</a></td><td>${flagged(g).map(c => `<span class="flag">▲ ${c} ${pc(rate(g.byCat[c]))}%</span> <span class="muted">（${g.byCat[c].c}/${g.byCat[c].t} 問）</span>`).join("<br>")}</td><td class="num">${pc(g.score / g.n)}%</td></tr>`).join("")}</tbody></table></div>` : `<p>該当者はいません。</p>`}
    </section>
    <section><h2>正答率の低い問題</h2>
      <div class="scroll"><table><thead><tr><th>問</th><th>中分類・試験・問題</th><th class="num">正答率</th></tr></thead><tbody>${qrate.slice(0, 5).map(qRow).join("")}</tbody></table></div>
      <details class="note"><summary>全 ${qrate.length} 問を見る</summary><div class="scroll"><table><tbody>${qrate.slice(5).map(qRow).join("")}</tbody></table></div></details>
    </section>
  </div>`;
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
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(FLOOR)}" y2="${y(FLOOR)}" stroke="var(--ink)" stroke-dasharray="4 3"/><text x="${m.l + 4}" y="${y(FLOOR) - 5}">下限の目安 30%</text>`;
    s += data.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${d.name}${d.name === "第2回" ? "*" : ""}</text>`).join("");
    const ends = [];
    CATS.forEach(c => {
      s += `<polyline fill="none" stroke="${CV[c]}" stroke-width="2" stroke-dasharray="${DASH[c]}" points="${data.map((d, i) => `${x(i)},${y(d[c])}`).join(" ")}"/>`;
      s += data.map((d, i) => `<circle cx="${x(i)}" cy="${y(d[c])}" r="5" fill="${CV[c]}" stroke="var(--bg)" stroke-width="2"/><circle class="pt" cx="${x(i)}" cy="${y(d[c])}" r="14" fill="transparent" data-tip="${d.name}・${c} ${pc(d[c])}%"/>`).join("");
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

TITLE.data = "名簿・問題";
// 見本の 30 問のうち、第4回（実施前）に予約されている問題（見本用）
const RESERVED_IDS = new Set(D.bank.filter(q => !D.questions.some(x => x.id === q.id)).slice(0, 4).map(q => q.id));
const IMPORT = [
  { id: "IP-2025-61", exam: "IP", year: 2025, cat: "テクノロジ", sub: "基礎理論", ans: "3", st: "ok" },
  { id: "IP-2025-62", exam: "IP", year: 2025, cat: "テクノロジ", sub: "アルゴリズムとプログラミング", ans: "1", st: "ok" },
  { id: "IP-2025-63", exam: "IP", year: 2025, cat: "マネジメント", sub: "サービスマネジメント", ans: "", st: "err", msg: "正解が空欄です" },
  { id: "IP-2025-64", exam: "IP", year: 2025, cat: "ストラテジ", sub: "企業活動", ans: "2,4", st: "ok", msg: "複数正解（2 と 4）" },
  { id: "IP-2025-65", exam: "IP", year: 2025, cat: "ストラテジ", sub: "法務", ans: "4", st: "warn", msg: "FE-2023-12 と本文が同じです。同一問題として扱います" },
  { id: "IP-2025-66", exam: "IP", year: 2025, cat: "", sub: "", ans: "1", st: "err", msg: "大分類（3 分野）が空欄です" },
];
V.data = () => {
  const tab = state.dataTab, qf = state.qf;
  const list = D.bank.filter(q => (!qf.exam || q.exam === qf.exam) && (!qf.year || q.year === +qf.year) && (!qf.cat || q.category === qf.cat));
  const sel = (id, label, cur, opts) => `<div><label class="lab" for="${id}" style="font-size:13px">${label}</label><select id="${id}">${opts.map(([v, t]) => `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${t}</option>`).join("")}</select></div>`;
  const taken = sheets.length;
  const status = q => D.questions.some(x => x.id === q.id) ? `<span class="chip">${taken}/${NT} 名に出題済み</span><span class="cell-sub">第3回（欠席者は対象外）</span>`
    : RESERVED_IDS.has(q.id) ? `<span class="chip mint">第4回に予約</span><span class="cell-sub">${NT} 名・実施前</span>` : `<span class="chip ok">未出題</span><span class="cell-sub">0/${NT} 名</span>`;
  const tabs = `<div class="tabs" role="tablist" aria-label="名簿・問題">${[["questions", `問題（${D.bank.length} 問）`], ["roster", `受講者（${NT} 名）`]].map(([k, t]) => `<button role="tab" id="tab-${k}" aria-controls="panel-${k}" aria-selected="${tab === k}" tabindex="${tab === k ? 0 : -1}" data-act="tab" data-v="${k}">${t}</button>`).join("")}</div>`;
  const importCard = state.qimport ? `<section class="card" style="margin-bottom:16px"><h2>CSV の取込内容を確認</h2>
      <p class="hint" style="margin:-6px 0 10px">IP_2025_questions.csv・${IMPORT.length} 行。エラーの行は取り込みません。</p>
      <div class="scroll"><table><thead><tr><th>ID</th><th>試験・年度</th><th>大分類／中分類</th><th>正解</th><th>確認結果</th></tr></thead><tbody>
      ${IMPORT.map(r => `<tr><td class="nowrap">${r.id}</td><td class="nowrap">${EX[r.exam]}・${r.year}</td><td>${esc(r.cat || "（空欄）")}${r.sub ? `／${esc(r.sub)}` : ""}</td><td>${esc(r.ans || "（空欄）")}</td><td>${r.st === "err" ? `<span class="flag">▲ ${esc(r.msg)}</span>` : r.st === "warn" ? `<span class="chip">${esc(r.msg)}</span>` : `<span class="chip ok">OK</span>${r.msg ? `<span class="cell-sub">${esc(r.msg)}</span>` : ""}`}</td></tr>`).join("")}
      </tbody></table></div>
      <div class="row" style="margin-top:14px"><button class="btn primary" data-act="q-import-do">${IMPORT.filter(r => r.st !== "err").length} 問を取り込む</button><button class="btn" data-act="q-import">取り消す</button></div></section>` : "";
  const remain = t => { const k = SH[t.id] ? 3 : 2; return { IP: BANK_TOTAL.IP - 12 * k - 12, FE: BANK_TOTAL.FE - 8 * k - 8, k }; };
  const rosterRow = t => {
    const r = remain(t), tr = TR[t.id];
    if (state.editing === t.id) return `<tr><td><label class="sr" for="e-name">氏名</label><input id="e-name" type="text" value="${esc(tr.name)}"></td><td><label class="sr" for="e-no">社員番号</label><input id="e-no" type="text" value="${esc(tr.employee_no)}"></td><td colspan="3"></td>
      <td style="text-align:right" class="nowrap"><button class="btn small primary" data-act="r-save" data-t="${t.id}">保存</button> <button class="btn small" data-act="r-cancel">取消</button></td></tr>`;
    return `<tr${tr.active ? "" : ` class="muted"`}><td><b class="nowrap">${esc(tr.name)}</b>${tr.active ? "" : ` <span class="chip">無効</span>`}</td><td>${esc(tr.employee_no)}</td><td class="num">${r.k} 回</td>
      <td class="num">${r.IP}<small class="muted"> / ${BANK_TOTAL.IP}</small></td><td class="num">${r.FE}<small class="muted"> / ${BANK_TOTAL.FE}</small></td>
      <td style="text-align:right" class="nowrap"><button class="btn small" data-act="r-open" data-t="${t.id}" aria-expanded="${state.rosterOpen === t.id}">内訳</button> <button class="btn small" data-act="r-edit" data-t="${t.id}">編集</button> <button class="btn small" data-act="r-toggle" data-t="${t.id}">${tr.active ? "無効にする" : "有効に戻す"}</button></td></tr>
      ${state.rosterOpen === t.id ? `<tr class="subrow"><td colspan="6"><div class="scroll"><table><thead><tr><th>試験</th>${CATS.map(c => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>${EXAMS.map(e => `<tr><td>${EX[e]}</td>${CATS.map(c => { const tot = BANKN[e][c] * YEARS.length, used = YEARS.reduce((s, y) => s + USED[e][y][c] + RES[e][y][c], 0) - (SH[t.id] ? 0 : D.questions.filter(q => q.exam === e && q.category === c).length); return `<td class="num">${tot - used}<small class="muted"> / ${tot}</small></td>`; }).join("")}</tr>`).join("")}</tbody></table></div><p class="note">未出題の残り／全問題数（全年度の合計。第4回の予約分を除く）。年度別の内訳は実際のアプリで表示します。</p></td></tr>` : ""}`;
  };
  return `<div class="head"><div><h1>名簿・問題</h1><p class="lead">受講者はアプリを使いません。名簿は解答用紙への氏名・QR の印字と、出題済みの管理に使います。</p></div></div>
  ${tabs}
  <div role="tabpanel" id="panel-${tab}" aria-labelledby="tab-${tab}">
  ${tab === "roster" ? `<div class="row" style="margin-bottom:12px"><button class="btn small" data-act="toast" data-msg="モックのため取り込みません">CSV で一括登録</button></div>
    <div class="scroll"><table><thead><tr><th>氏名</th><th>社員番号</th><th class="num">受けた回数</th><th class="num">残り ${EX.IP}</th><th class="num">残り ${EX.FE}</th><th><span class="sr">操作</span></th></tr></thead><tbody>
    ${D.trainees.map(rosterRow).join("")}</tbody></table></div>
    <p class="note">「残り」はその受講者にとって未出題で、実施前のテスト（第4回）にも予約されていない問題の数／登録済みの全問題数（見本の値）。無効にした受講者は、テストの作成で対象者に入りません（成績は残ります）。</p>`
  : `${importCard}<div class="row" style="justify-content:space-between;align-items:flex-end;margin-bottom:12px"><div class="filters" style="margin:0">${sel("qf-exam", "試験", qf.exam, [["", "すべて"], ["IP", EX.IP], ["FE", EX.FE]])}${sel("qf-year", "年度", qf.year, [["", "すべて"], ...[...new Set(D.bank.map(q => q.year))].sort().map(y => [y, `${y}年度`])])}${sel("qf-cat", "分野", qf.cat, [["", "すべて"], ...CATS.map(c => [c, c])])}</div>
      ${state.qimport ? "" : `<button class="btn small" data-act="q-import">CSV で取り込む</button>`}</div>
    <p class="hint" style="margin:0 0 8px">${list.length} 問を表示</p>
    <div class="scroll"><table><thead><tr><th>ID</th><th>試験・年度</th><th>問題</th><th>出題状況</th></tr></thead><tbody>
    ${list.map(q => `<tr><td class="nowrap">${esc(q.id)}</td><td class="nowrap">${esc(EX[q.exam])}<span class="cell-sub">${q.year}年度</span></td><td>${esc(q.text.split("\n")[0])}<span class="cell-sub"><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.category)}／${esc(q.subcategory)}・正解 ${q.answer}（${KANA[q.answer]}）</span></td><td class="nowrap">${status(q)}</td></tr>`).join("") || `<tr><td colspan="4">条件に合う問題はありません。</td></tr>`}</tbody></table></div>
    <p class="note">見本用のオリジナル問題 ${D.bank.length} 問だけを表示しています（IPA の過去問ではありません。年度は仮の値）。第1回・第2回で出した問題はこの一覧に含まれません。実際には過去問を試験・年度ごとに取り込みます。</p>`}
  </div>`;
};

/* ---------- プレビュー ---------- */
const dlg = document.getElementById("preview");
let pvRender = null;
function openPreview(title, sub, note, pages, ctrl = "") {
  document.getElementById("pv-title").textContent = title;
  document.getElementById("pv-sub").textContent = sub;
  document.getElementById("pv-note").textContent = note;
  document.getElementById("pv-msg").textContent = "";
  document.getElementById("pv-ctrl").innerHTML = ctrl;
  document.getElementById("pv-pages").innerHTML = pages.map((p, i) => `<figure>${p.html || `<img src="${esc(p.img)}" alt="${esc(p.cap || `${i + 1} ページ目`)}" loading="lazy">`}<figcaption>${esc(p.cap || `${i + 1} ページ`)}</figcaption></figure>`).join("");
  if (!dlg.open) dlg.showModal();
}
document.getElementById("pv-close").addEventListener("click", () => dlg.close());
document.getElementById("pv-print").addEventListener("click", () => toast("モックのため印刷はしません。実際のアプリでは、この PDF を複合機で印刷します。"));
dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
dlg.addEventListener("change", e => { if (e.target.id === "pv-order") { state.order = e.target.value; pvRender?.(); } });
const printed = () => D.trainees.filter(t => SH[t.id]);
const pageIndex = tid => printed().map(t => t.id).indexOf(tid) * 2;
function previewAll() {
  const ord = state.order === "scan" ? [...printed()].sort((a, b) => SH[a.id].scanPage - SH[b.id].scanPage) : printed();
  const pages = ord.flatMap(t => [0, 1].map(k => ({ img: D.printPages[pageIndex(t.id) + k], cap: `${TR[t.id].name}・${k ? "個人成績表" : "答案"}` })));
  const ctrl = `<label for="pv-order">並び順</label><select id="pv-order"><option value="roster" ${state.order === "roster" ? "selected" : ""}>名簿順</option><option value="scan" ${state.order === "scan" ? "selected" : ""}>スキャンした順</option></select>`;
  openPreview("丸つけ済み答案・個人成績表", `全員分 ${D.printPages.length} ページ（1 人 2 ページ）`, "両面印刷で、表が丸つけ済み答案、裏が個人成績表になります。", pages, ctrl);
}

let toastTimer;
function toast(msg) {
  if (dlg.open) { document.getElementById("pv-msg").textContent = msg; return; }  // ダイアログの後ろに隠れないように、ダイアログの中に出す
  toastEl.textContent = msg;
  toastEl.style.opacity = 1;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.style.opacity = 0; }, 3200);
}

/* ---------- 操作 ---------- */
function runScan() {
  state.scan = "run"; state.assigned = ""; state.dupReplace = false;
  render();
  const pgs = [...document.querySelectorAll("#scan-pages .pg")], m = scanModel();
  const prog = document.getElementById("prog"), st = document.getElementById("scan-status");
  const total = pgs.length + 3;
  let i = 0;
  const tick = () => {
    if (location.hash !== "#scan") return;
    if (i < pgs.length) {
      pgs[i].outerHTML = pageHTML(m.log[i], i, true);
      st.textContent = `${i + 1} / ${pgs.length} ページを処理しました`;
    } else st.textContent = ["採点しています…", "丸つけ済み答案と成績表を作っています…", "完了しました。"][i - pgs.length];
    i++;
    prog.style.width = `${Math.min(100, (i / total) * 100)}%`;
    if (i < total) setTimeout(tick, 220);
    else { state.scan = "done"; setTimeout(render, 350); }
  };
  setTimeout(tick, 200);
}
function doCreate(n) {
  const f = state.f, no = nextNo();
  state.created = { no, name: formName(f), date: f.date, scope: scopeLabel(f), n, asked: f.n, short: n < f.n, people: activeTrainees().length };
  state.newSess.push({ no, date: f.date, scope: scopeShort(f), n });
  // 選んだ問題を予約する（次に作るテストの「残り」から除く）
  const p = plan(f);
  p.rows.forEach(r => { const per = Object.fromEntries(CATS.map(c => [c, Math.min(r.cats[c].n, r.cats[c].avail)])); spread(RES, r.e, per, yearsOf(f), no); });
  render(); view.focus();
}

view.addEventListener("click", e => {
  const hit = e.target.closest(".hit");
  if (hit) { state.q = +hit.dataset.q; render(); document.getElementById("q-head")?.scrollIntoView({ block: "nearest" }); return; }
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const act = el.dataset.act;
  if (act === "open-row" && e.target.closest("a,button")) return;  // 行の中のボタンはそれぞれの動作を優先
  if (act === "toast") toast(el.dataset.msg);
  if (act === "scan-run") runScan();
  if (act === "sort") { const k = el.dataset.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; render(); document.querySelector(`[data-act=sort][data-k="${k}"]`)?.focus(); }
  if (act === "open") { state.tid = el.dataset.t; state.q = null; }
  if (act === "open-row") { state.tid = el.dataset.t; state.q = null; location.hash = "#sheet"; }
  if (act === "pick") { state.q = +el.dataset.q; render(); document.querySelector(`[data-act=pick][data-q="${state.q}"]`)?.focus(); }
  if (act === "tab") { state.dataTab = el.dataset.v; render(); document.getElementById(`tab-${state.dataTab}`)?.focus(); }
  if (act === "set") {
    const s = SH[state.tid], a = s.answers.find(x => x.q === state.q), v = el.dataset.v;
    if (a.value !== v) {
      const d = new Date();
      corrections.push({ tid: s.traineeId, q: a.q, from: a.value, to: v, by: "研修担当者", time: `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` });
      a.value = v; a.method = "manual"; a.confidence = 1;
      toast(`問${a.q} を「${lab(v)}」に修正し、採点し直しました。`);
    }
    render();
    document.querySelector(`[data-act=set][data-v="${v}"]`)?.focus();  // 修正後もキーボードの位置を保つ
  }
  if (act === "dup") { state.dupReplace = !state.dupReplace; toast(state.dupReplace ? "後のページに差し替えて採点し直しました。" : "先に読んだページに戻しました。"); render(); }
  if (act === "assign") { const v = document.getElementById("s-assign").value; if (!v) { toast("受講者を選んでください。"); return; } state.assigned = v; toast(`${TR[v].name} さんに割り当てて採点しました。`); render(); }
  if (act === "create-can") { if (!cwOk(state.f)) return; doCreate(plan(state.f).can); toast("出題できる数でテストを作成しました。"); }
  if (act === "create-again") { state.created = null; state.f = newForm(); render(); view.focus(); }
  if (act === "ana-open") { state.ana = el.dataset.s; if (location.hash !== "#analysis") location.hash = "#analysis"; else render(); }
  if (act === "q-import") { state.qimport = !state.qimport; render(); }
  if (act === "q-import-do") { state.qimport = false; toast(`${IMPORT.filter(r => r.st !== "err").length} 問を取り込みました（モックのため一覧には追加しません）。`); render(); }
  if (act === "r-open") { state.rosterOpen = state.rosterOpen === el.dataset.t ? null : el.dataset.t; render(); document.querySelector(`[data-act=r-open][data-t="${el.dataset.t}"]`)?.focus(); }
  if (act === "r-edit") { state.editing = el.dataset.t; render(); document.getElementById("e-name")?.focus(); }
  if (act === "r-cancel") { const t = state.editing; state.editing = null; render(); document.querySelector(`[data-act=r-edit][data-t="${t}"]`)?.focus(); }
  if (act === "r-save") {
    const t = TR[el.dataset.t], nm = document.getElementById("e-name").value.trim(), no = document.getElementById("e-no").value.trim();
    if (!nm || !no) { toast("氏名と社員番号を入れてください。"); return; }
    t.name = nm; t.employee_no = no; state.editing = null; toast("保存しました。次に印刷する解答用紙から反映されます。"); render();
    document.querySelector(`[data-act=r-edit][data-t="${el.dataset.t}"]`)?.focus();
  }
  if (act === "r-toggle") { const t = TR[el.dataset.t]; t.active = !t.active; toast(`${t.name} さんを${t.active ? "有効に戻しました" : "無効にしました（成績は残ります）"}。`); render(); document.querySelector(`[data-act=r-toggle][data-t="${el.dataset.t}"]`)?.focus(); }
  if (act === "pv-all") previewAll();
  if (act === "pv-one") {
    const tid = el.dataset.t, k = pageIndex(tid), edited = corrections.some(c => c.tid === tid);
    openPreview(`${TR[tid].name} さんの分`, "2 ページ（答案・個人成績表）", edited ? "修正を反映した答案です。成績表の画像は見本のため修正前のままです（実際のアプリでは作り直します）。" : "1 人分だけを印刷します。", [{ html: paperSVG(SH[tid]), cap: "丸つけ済み答案" }, { img: D.printPages[k + 1], cap: "個人成績表" }]);
  }
  if (act === "pv-100") openPreview("100 問の丸つけ見本", "2 ページ（答案・個人成績表）", "100 問用の解答用紙（枠 6.7mm）でも、○×・読取・正解が隣の欄と重ならないことを確かめる見本です。問題は見本の問題を繰り返しています。", D.sample100.map((img, i) => ({ img, cap: i ? "個人成績表" : "丸つけ済み答案" })));
  if (act === "pv-booklet") openPreview("問題冊子", `${D.bookletPages.length} ページ・全員共通（個人情報なし）`, "見本の画像は第3回のものです。", D.bookletPages.map(img => ({ img })));
  if (act === "pv-blank") openPreview("解答用紙", `${activeTrainees().length} 名分・1 人 1 枚`, "氏名と QR は受講者ごとに印字されます。見本の画像は第3回のものです。", D.blankSheets.map((img, i) => ({ img, cap: TR[D.trainees[i].id].name })).filter((p, i) => TR[D.trainees[i].id].active));
  if (act === "pv-blank-one") { const i = D.trainees.findIndex(t => t.id === el.dataset.t); openPreview("解答用紙の再出力", `${TR[D.trainees[i].id].name} さん・1 枚`, "欠席者の追試などに使います。新しい用紙 ID で発行し、前に印刷した用紙は使えなくなります。", [{ img: D.blankSheets[i] }]); }
});
view.addEventListener("keydown", e => {
  // タブは左右の矢印キーで切り替える
  const t = e.target.closest("[role=tab]");
  if (t && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
    const tabs = [...document.querySelectorAll("[role=tab]")], i = tabs.indexOf(t);
    tabs[(i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length].click();
    e.preventDefault();
  }
  if (e.key === "Enter" && e.target.matches("tr.rowlink")) e.target.click();
});
view.addEventListener("change", e => {
  const t = e.target, f = state.f;
  if (t.id === "f-tid") { state.tid = t.value; state.q = null; render(); document.getElementById("f-tid")?.focus(); return; }
  if (t.id === "s-case") { state.scanCase = t.value; state.scan = "done"; state.assigned = ""; state.dupReplace = false; render(); document.getElementById("s-case")?.focus(); return; }
  if (t.id === "a-sess") { state.ana = t.value; render(); document.getElementById("a-sess")?.focus(); return; }
  if (t.id === "s-file" && t.files.length) { toast(`「${t.files[0].name}」を受け付けました。モックでは見本のスキャンで処理します。`); runScan(); return; }
  if (t.id.startsWith("qf-")) { state.qf[t.id.slice(3)] = t.value; render(); document.getElementById(t.id)?.focus(); return; }
  if (t.closest("#create-form")) {
    if (t.name === "scope") { f.scope = t.value; if (f.scope === "FE" && f.n > 60) f.n = 60; }
    if (t.name === "ratio") f.ratio = t.value;
    if (t.name === "ymode") f.ymode = t.value;
    if (t.name === "n") f.n = +t.value;
    if (t.name === "cmode") f.cmode = t.value;
    if (t.name === "year") f.years = [...document.querySelectorAll("input[name=year]:checked")].map(x => +x.value);
    document.getElementById("ratio-opts").hidden = f.scope !== "mix";
    document.getElementById("year-opts").hidden = f.ymode !== "pick";
    document.getElementById("cw-opts").hidden = f.cmode !== "custom";
    document.getElementById("n-hint").hidden = f.scope !== "FE";
    if (t.name === "scope") document.getElementById("n-opts").innerHTML = nOpts(f);
    if (!f.nameEdited) document.getElementById("c-name").value = formName(f);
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
view.addEventListener("pointermove", e => {
  const p = e.target.closest(".pt");
  if (!p) { if (tip.dataset.on) { tip.style.opacity = 0; delete tip.dataset.on; } return; }
  tip.textContent = p.dataset.tip; tip.dataset.on = 1;
  tip.style.left = `${Math.min(e.clientX + 14, innerWidth - 200)}px`; tip.style.top = `${e.clientY - 34}px`; tip.style.opacity = 1;
});

function render() {
  const h = location.hash.slice(1);
  const name = V[h] ? h : "home";
  document.querySelectorAll("#nav a").forEach(a => {
    if (a.dataset.for.split(" ").includes(name)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  view.innerHTML = V[name]();
  const page = name === "sheet" && SH[state.tid] ? `${TR[state.tid].name} さんの答案` : name === "create" && state.created ? `第${state.created.no}回を作成しました` : TITLE[name];
  document.title = `${page} — ${APP}`;
  const t = document.getElementById("trend");
  if (t) drawTrend(t);
}
window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); view.focus({ preventScroll: true }); });
render();
}
