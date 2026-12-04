{
const D = window.MOCK;
const CATS = ["ストラテジ", "マネジメント", "テクノロジ"];
const CV = { "ストラテジ": "var(--s1)", "マネジメント": "var(--s2)", "テクノロジ": "var(--s3)" };
const DASH = { "ストラテジ": "", "マネジメント": "6 3", "テクノロジ": "2 3" };
const EX = { IP: "ITパスポート", FE: "基本情報" };
const EXAMS = ["IP", "FE"];
const KANA = { 1: "ア", 2: "イ", 3: "ウ", 4: "エ" };
const FLOOR = 0.30, TARGET = 0.60;
const XO = 2.2, XI = 0.24;  // × は中央を空けて四隅だけに描く（筆跡を隠さない）。印刷物と同じ値
const YEARS = [2021, 2022, 2023, 2024, 2025];
// 登録済み問題数（1 年度あたり・見本の値）と、出題時の分野の比率
const BANKN = { IP: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 }, FE: { "ストラテジ": 12, "マネジメント": 9, "テクノロジ": 39 } };
const CR = { IP: { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 }, FE: { "ストラテジ": 20, "マネジメント": 15, "テクノロジ": 65 } };
const view = document.getElementById("view");
const tip = document.getElementById("tip");

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pc = r => Math.round(r * 100);
const rate = o => (o.t ? o.c / o.t : 0);
const Q = Object.fromEntries(D.questions.map(q => [q.no, q]));
const TR = Object.fromEntries(D.trainees.map(t => [t.id, t]));
const BOX = Object.fromEntries(D.layout.boxes.map(b => [b.question, b]));
const sheets = D.sheets.map(s => ({ ...s, answers: s.answers.map(a => ({ ...a, original: a.value })) }));
const SH = Object.fromEntries(sheets.map(s => [s.traineeId, s]));
const corrections = [];
const state = {
  tid: null, q: null, sort: { key: "name", dir: 1 }, scan: "done", created: false, dataTab: "questions",
  f: { name: "IT パスポート・基本情報 混合テスト 第5回", date: "2027-01-14", scope: "mix", ratio: "6:4", ymode: "all", years: [2025], n: 20 },
  qf: { exam: "", year: "", cat: "" },
};

/* ---------- 出題の計画（最大剰余で配分） ---------- */
function alloc(n, weights) {
  const keys = Object.keys(weights), sum = keys.reduce((a, k) => a + weights[k], 0);
  const raw = keys.map(k => [k, n * weights[k] / sum]);
  const out = Object.fromEntries(raw.map(([k, v]) => [k, Math.floor(v)]));
  let left = n - Object.values(out).reduce((a, b) => a + b, 0);
  raw.sort((a, b) => (b[1] % 1) - (a[1] % 1)).forEach(([k]) => { if (left > 0) { out[k]++; left--; } });
  return out;
}
const USED = {};
EXAMS.forEach(e => { USED[e] = {}; YEARS.forEach(y => { USED[e][y] = Object.fromEntries(CATS.map(c => [c, 0])); }); });
D.questions.forEach(q => { USED[q.exam][q.year][q.category]++; });           // 第3回
[[YEARS.slice(2), 1], [[2024], 2]].forEach(([ys, k]) => {                    // 第1回（全年度）・第2回（2024年度）
  EXAMS.forEach(e => {
    const per = alloc(e === "IP" ? 12 : 8, CR[e]);
    let i = k;
    CATS.forEach(c => { for (let j = 0; j < per[c]; j++) USED[e][ys[i++ % ys.length]][c]++; });
  });
});
const examsOf = f => (f.scope === "mix" ? EXAMS : [f.scope]);
const yearsOf = f => (f.ymode === "all" ? YEARS : f.years);
function plan(f) {
  const ex = examsOf(f), [a, b] = f.ratio.split(":").map(Number);
  const en = f.scope === "mix" ? alloc(f.n, { IP: a, FE: b }) : { [f.scope]: f.n };
  const rows = ex.map(e => {
    const per = alloc(en[e], CR[e]);
    const cats = Object.fromEntries(CATS.map(c => [c, { n: per[c], avail: yearsOf(f).reduce((s, y) => s + BANKN[e][c] - USED[e][y][c], 0) }]));
    return { e, cats, n: en[e], avail: CATS.reduce((s, c) => s + cats[c].avail, 0) };
  });
  const short = rows.some(r => CATS.some(c => r.cats[c].n > r.cats[c].avail));
  return { rows, short };
}
const scopeLabel = f => `${f.scope === "mix" ? `混合（${EX.IP} ${f.ratio.split(":")[0]}：${EX.FE} ${f.ratio.split(":")[1]}）` : `${EX[f.scope]}のみ`}・${f.ymode === "all" ? "全年度" : f.years.length ? f.years.map(y => `${y}`).join("・") + "年度" : "年度未選択"}`;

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
  { name: "第4回", date: "2026-12-24", status: "ready", scope: "混合 6:4・全年度", n: 20 },
  { name: "第3回", date: D.testSession.date, status: "graded", scope: "混合 6:4・全年度", n: 20, cur: true, got: sheets.length, avg: cohortNow().total },
  { name: "第2回", date: "2026-11-26", status: "graded", scope: "混合 6:4・2024年度", n: 20, got: 12, avg: cohortPast("第2回").total },
  { name: "第1回", date: "2026-11-12", status: "graded", scope: "混合 6:4・全年度", n: 20, got: 12, avg: cohortPast("第1回").total },
];

function catBars(vals) {
  return `<div class="bars">${CATS.map(c => {
    const r = vals[c], warn = r < FLOOR;
    return `<div class="bar"><span>${c}</span><div class="track"><div class="fill" style="width:${pc(r)}%;background:${CV[c]}"></div>
      <div class="ref" style="left:30%"></div><div class="ref" style="left:60%"></div></div>
      <span class="val ${warn ? "flag" : ""}">${warn ? "▲ " : ""}${pc(r)}%</span></div>`;
  }).join("")}</div><p class="note">点線は目安（分野別の下限 30%・総合 60%）。▲ は下限の目安未満。</p>`;
}
const pctCell = (r, warn) => `<span class="${warn ? "flag" : ""}">${warn ? "▲" : ""}${pc(r)}%</span>`;

/* ---------- 答案（丸つけ）: 印刷物と同じ描き方を SVG で ---------- */
function paperSVG(s, opts = {}) {
  const g = grade(s), H = 297;
  const marks = g.rows.map(a => {
    const b = BOX[a.q], x = b.x, y = H - b.y - b.h, w = b.w, h = b.h, cx = x + w / 2, cy = y + h / 2, e = 1.6;
    const read = a.value === "" ? "無解答" : a.value;
    const mark = a.ok
      ? `<circle class="mark" cx="${cx}" cy="${cy}" r="${w * 0.64}" stroke-width=".56"/>`
      : `<path class="mark" stroke-width=".64" stroke-linecap="round" d="${[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => `M${sx < 0 ? x - XO : x + w + XO} ${sy < 0 ? y - XO : y + h + XO}L${sx < 0 ? x + w * XI : x + w * (1 - XI)} ${sy < 0 ? y + h * XI : y + h * (1 - XI)}`).join("")}"/>`;
    const ann = a.ok
      ? `<text class="ann" x="${x - 11}" y="${cy + 1}" text-anchor="end">読取 ${esc(read)}</text>`
      : `<text class="ann" x="${x - 11}" y="${cy - .4}" text-anchor="end">読取 ${esc(read)}</text><text class="ann red" x="${x - 11}" y="${cy + 3.4}" text-anchor="end">正解 ${a.answer}</text>`;
    const hit = opts.interactive ? `<rect class="hit ${opts.sel === a.q ? "sel" : ""}" data-q="${a.q}" x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${h + 4}" rx="1"><title>問${a.q}</title></rect>` : "";
    return mark + ann + hit;
  }).join("");
  const t = (x, y, size, txt, fill = "#191919", anchor = "start") => `<text class="ann" style="fill:${fill};font-size:${size}px" x="${x}" y="${y}" text-anchor="${anchor}">${txt}</text>`;
  const panel = `<rect x="20" y="68" width="170" height="30" fill="#fff" stroke="#d0312d" stroke-width=".42"/>
    ${t(24, 74.5, 3.2, "採点結果", "#d0312d")}
    <text x="24" y="88" style="fill:#d0312d;font:9.2px 'Space Grotesk',sans-serif">${g.score}</text>
    <text x="${24 + String(g.score).length * 5.4}" y="88" style="fill:#d0312d;font:4.2px 'Noto Sans JP',sans-serif">/ ${g.n} 問</text>
    ${t(24, 94, 3.2, `正答率 ${pc(g.score / g.n)}%`, "#d0312d")}
    ${CATS.map((c, i) => t(72, 75 + i * 6.5, 3.2, c) + t(118, 75 + i * 6.5, 3.2, `${g.byCat[c].c} / ${g.byCat[c].t}　${pc(rate(g.byCat[c]))}%`, "#191919", "end")).join("")}
    ${t(72, 94.5, 2.6, EXAMS.map(e => `${EX[e]} ${g.byEx[e].c}/${g.byEx[e].t}`).join("　"), "#5a5a5a")}
    ${t(128, 75, 2.7, "○ 正解　× 不正解", "#555")}${t(128, 79.5, 2.7, "「読取」は読み取った解答です。", "#555")}
    ${t(128, 86, 2.7, "丸つけが違っていたら", "#555")}${t(128, 90.5, 2.7, "担当者に申し出てください。", "#555")}`;
  return `<div class="paper"><img src="${esc(s.image)}" alt="${esc(TR[s.traineeId].name)} さんの答案（スキャン補正後）">
    <svg viewBox="0 0 210 297" preserveAspectRatio="none">${panel}${marks}</svg></div>`;
}
function thumb(s, q, size = 64) {
  const b = BOX[q], k = size / (b.w + 4);
  return `<span class="thumb${size > 100 ? " big" : ""}" aria-hidden="true"><img src="${esc(s.image)}" alt="" style="width:${210 * k}px;left:${-(b.x - 2) * k}px;top:${-(297 - b.y - b.h - 2) * k}px"></span>`;
}

/* ---------- 画面 ---------- */
const V = {};

V.home = () => {
  const ss = SESS(), now = cohortNow(), gs = sheets.map(grade);
  const below = gs.filter(g => flagged(g).length).length, reach = gs.filter(g => g.score / g.n >= TARGET).length;
  return `<div class="head"><div><h1>テスト</h1><p class="lead">回収した解答用紙をスキャンするだけで、丸つけ済みの答案と個人成績表ができます。</p></div>
    <div class="row"><a class="btn" href="#create">テストを作成</a><a class="btn primary" href="#scan">スキャンを取り込む</a></div></div>
  <section class="card">
    <div class="head" style="margin-bottom:18px"><div><h2 style="margin:0">第3回の結果　<span class="muted" style="font-weight:400">${esc(D.testSession.date)}</span></h2>
      <span class="muted">${esc(EX.IP)} ${D.questions.filter(q => q.exam === "IP").length} 問＋${esc(EX.FE)} ${D.questions.filter(q => q.exam === "FE").length} 問（全年度から）</span></div>
      <div class="row"><button class="btn small" data-act="pv-all">全員分を印刷</button><a class="btn small primary" href="#results">結果一覧</a></div></div>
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
  <div class="scroll"><table class="stack"><thead><tr><th>回</th><th>出題範囲</th><th>状態</th><th class="num">平均</th><th></th></tr></thead><tbody>
  ${ss.map(s => `<tr><td class="wide"><b>${esc(s.name)}</b>　<span class="muted">${esc(s.date)}</span></td><td>${esc(s.scope)}<span class="cell-sub">${s.n} 問</span></td>
    <td>${s.status === "ready" ? `<span class="chip mint">実施前</span><span class="cell-sub">印刷済み</span>` : `<span class="chip ok">採点済み</span><span class="cell-sub">${s.got}/12 名</span>`}</td>
    <td class="num">${s.avg != null ? pc(s.avg) + "%" : "―"}</td>
    <td class="wide" style="text-align:right">${s.status === "ready" ? `<a class="btn small" href="#scan">スキャンを取り込む</a>` : s.cur ? `<a class="btn small" href="#results">結果</a>` : `<button class="btn small" data-act="toast" data-msg="モックでは第3回の結果だけを表示します">結果</button>`}</td></tr>`).join("")}
  </tbody></table></div></section>
  <p class="note">見本データです（オリジナル問題・架空の受講者。試験区分・年度は仮の値）。</p>`;
};

V.results = () => {
  const gs = Object.fromEntries(sheets.map(s => [s.traineeId, grade(s)]));
  const rows = D.trainees.map(t => ({ t, g: gs[t.id] || null }));
  const { key, dir } = state.sort;
  const val = r => key === "name" ? r.t.employee_no : !r.g ? -1 : key === "total" ? r.g.score / r.g.n : EX[key] ? rate(r.g.byEx[key]) : rate(r.g.byCat[key]);
  rows.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir);
  const th = (k, label, num) => `<th class="${num ? "num" : ""}"><button data-act="sort" data-k="${k}">${label}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</button></th>`;
  return `<a class="back" href="#home">← テスト</a>
  <div class="head"><div><h1>第3回の結果</h1><p class="lead">${esc(D.testSession.date)}・混合（${esc(EX.IP)} 12 問＋${esc(EX.FE)} 8 問）・20 問。行を押すと答案を表示し、読取を修正できます。</p></div>
    <button class="btn primary" data-act="pv-all">全員分を印刷（${D.printPages.length} ページ・両面）</button></div>
  <div class="scroll"><table class="stack"><thead><tr>${th("name", "氏名")}${th("total", "総合", 1)}${EXAMS.map(e => th(e, EX[e], 1)).join("")}${CATS.map(c => th(c, c, 1)).join("")}<th></th></tr></thead><tbody>
  ${rows.map(({ t, g }) => g ? `<tr><td class="wide"><b>${esc(t.name)}</b> <small class="muted">${esc(t.employee_no)}</small>${SH[t.id].answers.some(a => a.method === "low_confidence") ? ` <span class="chip warn">要確認 1</span>` : ""}</td>
      <td class="num"><span class="big">${g.score}</span><small class="muted">/${g.n}</small> ${pctCell(g.score / g.n, false)}</td>
      ${EXAMS.map(e => `<td class="num">${pc(rate(g.byEx[e]))}%</td>`).join("")}
      ${CATS.map(c => `<td class="num">${pctCell(rate(g.byCat[c]), rate(g.byCat[c]) < FLOOR)}</td>`).join("")}
      <td class="wide" style="text-align:right"><a class="btn small" href="#sheet" data-act="open" data-t="${t.id}">答案を見る</a></td></tr>`
    : `<tr><td class="wide"><b>${esc(t.name)}</b> <small class="muted">${esc(t.employee_no)}</small> <span class="chip warn">未回収</span></td><td class="wide muted" colspan="6">解答用紙がスキャンに含まれていません（欠席など）。</td>
      <td class="wide" style="text-align:right"><button class="btn small" data-act="pv-blank-one" data-t="${t.id}">解答用紙を再出力</button></td></tr>`).join("")}
  </tbody></table></div>
  <p class="note">▲ は分野別の下限の目安（30%）未満。目安は合格基準を正答率に置き換えた参考値です（本番は IRT 方式）。</p>`;
};

V.sheet = () => {
  if (!state.tid || !SH[state.tid]) state.tid = sheets[0].traineeId;
  const s = SH[state.tid], g = grade(s);
  if (state.q == null) state.q = (g.rows.find(r => r.method === "low_confidence") || g.rows[0]).q;
  const cur = g.rows.find(r => r.q === state.q), lab = v => (v === "" ? "無解答" : v);
  const mine = corrections.filter(c => c.tid === s.traineeId);
  return `<a class="back" href="#results">← 第3回の結果</a>
  <div class="head"><div><h1>${esc(TR[s.traineeId].name)} さん</h1><p class="lead">答案の枠か下の番号を押すと、その欄の読取を確認・修正できます。</p></div>
    <div class="row"><select id="f-tid" aria-label="受講者を切り替える" style="width:auto">${sheets.map(x => `<option value="${x.traineeId}" ${x.traineeId === s.traineeId ? "selected" : ""}>${esc(TR[x.traineeId].name)}</option>`).join("")}</select>
    <button class="btn primary" data-act="pv-one" data-t="${s.traineeId}">この人の分を印刷</button></div></div>
  <div class="split paper-left">
    <div>${paperSVG(s, { interactive: true, sel: state.q })}</div>
    <div class="sticky">
      <section class="card">
        <div class="row" style="justify-content:space-between;align-items:baseline"><p style="margin:0"><span class="big" style="font-size:30px">${g.score}</span> <span class="muted">/ ${g.n} 問</span>　<b>${pc(g.score / g.n)}%</b></p>
          ${g.score / g.n >= TARGET ? `<span class="chip ok">総合の目安に到達</span>` : `<span class="chip">目安まで あと ${Math.ceil(TARGET * g.n) - g.score} 問</span>`}</div>
        <div class="scroll" style="margin-top:10px"><table><tbody>
          ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td><td class="num">${g.byCat[c].c}/${g.byCat[c].t}</td><td class="num">${pctCell(rate(g.byCat[c]), rate(g.byCat[c]) < FLOOR)}</td></tr>`).join("")}
          ${EXAMS.map(e => `<tr><td class="muted">${EX[e]}の問題</td><td class="num muted">${g.byEx[e].c}/${g.byEx[e].t}</td><td class="num muted">${pc(rate(g.byEx[e]))}%</td></tr>`).join("")}
        </tbody></table></div>
      </section>
      <section class="card">
        <div class="row" style="justify-content:space-between"><h2 style="margin:0">問${cur.q}</h2>
          ${cur.method === "low_confidence" ? `<span class="chip warn">要確認（AI 再判定で確定）</span>` : cur.method === "manual" ? `<span class="chip mint">修正済み</span>` : `<span class="chip">自動で確定</span>`}</div>
        <p class="hint" style="margin-top:2px">${esc(EX[cur.exam])}・${cur.year}年度・${esc(cur.cat)}／${esc(cur.sub)}</p>
        <div class="row" style="align-items:center;margin-top:12px;gap:16px">${thumb(s, cur.q, 120)}
          <div><p style="margin:0">読取 <b class="big" style="font-size:26px">${esc(lab(cur.value))}</b>${cur.value !== cur.original ? ` <span class="muted">（元 ${esc(lab(cur.original))}）</span>` : ""}</p>
            <p class="muted" style="margin:2px 0 6px">正解 ${cur.answer}（${KANA[cur.answer]}）</p>
            ${cur.ok ? `<span class="chip ok">○ 正解</span>` : `<span class="chip warn">× 不正解</span>`}</div></div>
        <div class="keypad">${["1", "2", "3", "4"].map(v => `<button class="btn ${cur.value === v ? "on" : ""}" data-act="set" data-v="${v}" aria-label="${v} に修正">${v}</button>`).join("")}</div>
        <div class="row"><button class="btn small ${cur.value === "" ? "on" : ""}" data-act="set" data-v="">無解答</button><button class="btn small ${cur.value === "複数" ? "on" : ""}" data-act="set" data-v="複数">複数記入（無効）</button></div>
        <h3 style="margin-top:18px">ほかの問題</h3>
        <div class="qpick">${g.rows.map(r => `<button class="btn small ${r.q === state.q ? "on" : ""} ${r.method === "low_confidence" ? "need" : ""}" data-act="pick" data-q="${r.q}" aria-label="問${r.q} ${r.ok ? "正解" : "不正解"}">${r.q}<span class="${r.ok ? "o" : "x"}">${r.ok ? "○" : "×"}</span></button>`).join("")}</div>
        ${mine.length ? `<ul class="log">${mine.map(c => `<li>${esc(c.time)}　問${c.q}：${esc(lab(c.from))} → ${esc(lab(c.to))}（${esc(c.by)}）</li>`).join("")}</ul>` : ""}
      </section>
    </div>
  </div>`;
};

V.create = () => {
  const f = state.f;
  const radio = (name, v, label, cur) => `<label><input type="radio" name="${name}" value="${v}" ${cur === v ? "checked" : ""}>${label}</label>`;
  return `<div class="head"><div><h1>テストを作成</h1><p class="lead">対象者全員がまだ解いていない問題だけを選びます。問題冊子（全員共通）と解答用紙（1 人 1 枚・氏名と QR 入り）を別々に印刷します。</p></div></div>
  <div class="split">
    <form class="card" id="create-form">
      <div class="fields2">
        <div class="field"><label class="lab" for="c-name">名称</label><input id="c-name" type="text" value="${esc(f.name)}"></div>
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
        <div class="seg">${[20, 40, 60, 100].map(n => radio("n", String(n), `${n} 問`, String(f.n))).join("")}</div>
      </fieldset>
      <div class="field"><span class="lab">対象者</span>
        <details><summary>2026年度入社 ${D.trainees.length} 名（全員）</summary>
          <div class="seg" style="margin-top:10px">${D.trainees.map(t => `<label style="font-weight:400"><input type="checkbox" checked> ${esc(t.name)}</label>`).join("")}</div></details></div>
      <button class="btn primary" type="submit" id="c-submit">問題冊子と解答用紙を作成</button>
    </form>
    <div class="sticky"><section class="panel" id="plan">${planHTML()}</section></div>
  </div>`;
};
function planHTML() {
  const f = state.f;
  if (f.ymode === "pick" && !f.years.length) return `<h2>出題の内訳</h2><p class="flag">年度を 1 つ以上選んでください。</p>`;
  const p = plan(f);
  const cell = x => `<span class="big">${x.n}</span><span class="cell-sub ${x.n > x.avail ? "flag" : ""}">残り ${x.avail}</span>`;
  const tot = c => p.rows.reduce((s, r) => s + r.cats[c].n, 0), multi = p.rows.length > 1;
  return `<h2>出題の内訳</h2><p class="hint" style="margin:-6px 0 10px">${esc(scopeLabel(f))}・${f.n} 問</p>
    <div class="scroll"><table><thead><tr><th>分野</th>${p.rows.map(r => `<th class="num">${EX[r.e]}</th>`).join("")}${multi ? `<th class="num">計</th>` : ""}</tr></thead><tbody>
    ${CATS.map(c => `<tr><td><i class="dot" style="background:${CV[c]}"></i>${c}</td>${p.rows.map(r => `<td class="num">${cell(r.cats[c])}</td>`).join("")}${multi ? `<td class="num">${tot(c)}</td>` : ""}</tr>`).join("")}
    <tr class="total"><td>計</td>${p.rows.map(r => `<td class="num">${r.n}</td>`).join("")}${multi ? `<td class="num">${f.n}</td>` : ""}</tr>
    </tbody></table></div>
    <p style="margin:14px 0 0">${p.short ? `<span class="flag">▲ 未出題の問題が足りません。</span> 年度を増やすか、問題数を減らしてください。` : `<span class="chip ok">全員が未出題の問題だけで作れます</span>`}</p>
    <p class="note">「残り」は選んだ年度のうち、まだ誰にも出していない問題の数（登録数は見本の値）。分野の比率は試験ごとの出題傾向に合わせます。</p>
    ${state.created ? `<h2 style="margin-top:22px">作成しました</h2>
      <div class="row"><button class="btn" type="button" data-act="pv-booklet">問題冊子（${D.bookletPages.length} ページ）</button><button class="btn" type="button" data-act="pv-blank">解答用紙（${D.blankSheets.length} 名分）</button></div>
      <p class="note">見本の画像は第3回のものです。</p>` : ""}`;
}

V.scan = () => {
  const B = D.scanBatch, done = state.scan === "done";
  const absent = B.absent.map(id => TR[id].name);
  const low = D.sheets.flatMap(s => s.answers.filter(a => a.method === "low_confidence").map(a => `${TR[s.traineeId].name} 問${a.q}`));
  const dupPages = B.log.map((e, i) => e.status === "duplicate" ? i + 1 : 0).filter(Boolean);
  return `<div class="head"><div><h1>スキャン取込</h1><p class="lead">回収した解答用紙を束のまま複合機でスキャンし、PDF をここに置いてください。順番や上下の向きはそろえなくてかまいません。</p></div></div>
  <div class="split">
    <div>
      <div class="field"><label class="lab" for="s-session">テスト</label><select id="s-session"><option>第3回（2026-12-10）</option><option>第4回（2026-12-24）</option></select></div>
      <div class="drop" id="drop"><p style="margin:0 0 12px"><b>スキャンした PDF をドロップ</b><br><span class="muted">複数人分を 1 ファイルにまとめてかまいません（PDF・JPEG・PNG・TIFF）</span></p>
        <div class="row" style="justify-content:center"><label class="btn" for="s-file" style="margin:0">ファイルを選ぶ</label><input id="s-file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff" hidden>
        <button class="btn primary" data-act="scan-run">見本の PDF（${B.pages} ページ）で試す</button></div></div>
      <div class="progress"><i id="prog" style="width:${done ? 100 : 0}%"></i></div>
      <p class="hint" id="scan-status" style="margin:0 0 18px">${done ? "2026-12-10 15:42 に取り込みました。" : "処理中…"}</p>
      <section class="card" ${done ? "" : "hidden"}>
        <h2>取込結果</h2>
        <ul class="issues">
          <li><b>${B.recognized}</b><span>名分を採点し、印刷用 PDF を作りました。</span></li>
          <li class="${absent.length ? "alert" : ""}"><b>${absent.length}</b><span>未回収：${esc(absent.join("、") || "なし")}　<a href="#results">解答用紙の再出力</a></span></li>
          <li><b>${B.duplicates.length}</b><span>二重スキャンを除外（${dupPages.map(p => `${p} ページ目`).join("、")}）</span></li>
          <li><b>${B.rotated180}</b><span>上下逆のページを自動で補正</span></li>
          <li><b>${low.length}</b><span>読取が不確かな欄（${esc(low.join("、"))}）→ AI が再判定して確定済み</span></li>
        </ul>
        <div class="row" style="margin-top:14px"><button class="btn primary" data-act="pv-all">印刷用 PDF を開く（${D.printPages.length} ページ）</button><a class="btn" href="#results">結果一覧</a></div>
      </section>
    </div>
    <section class="card"><h2>スキャンしたページ <span class="muted" style="font-weight:400;font-size:14px">${B.pages} ページ</span></h2><div class="pages" id="scan-pages">${B.log.map((e, i) => pageHTML(e, i, done)).join("")}</div></section>
  </div>`;
};
function pageHTML(e, i, done) {
  const name = e.trainee_id ? TR[e.trainee_id].name : "読取不能";
  const st = e.status === "duplicate" ? "二重・除外" : e.rotated180 ? "上下逆を補正" : "";
  return `<div class="pg ${done ? (e.status === "duplicate" ? "dup" : "done") : ""}"><img src="${esc(D.scanBatch.thumbs[i])}" alt="${i + 1} ページ目"><span class="st">${done ? `${esc(name)}${st ? `<br><small>${st}</small>` : ""}` : `<small>${i + 1} ページ</small>`}</span></div>`;
}

V.analysis = () => {
  const now = cohortNow(), gs = sheets.map(s => ({ s, g: grade(s) }));
  const weak = CATS.reduce((a, c) => (now[c] < now[a] ? c : a), CATS[0]);
  const reach = gs.filter(x => x.g.score / x.g.n >= TARGET).length;
  const flaggedPeople = gs.filter(x => flagged(x.g).length);
  const exCat = {};
  EXAMS.forEach(e => CATS.forEach(c => {
    let k = 0, t = 0;
    gs.forEach(({ g }) => g.rows.forEach(r => { if (r.exam === e && r.cat === c) { t++; k += r.ok; } }));
    exCat[e + c] = t ? k / t : null;
  }));
  const qrate = D.questions.map(q => ({ q, r: gs.filter(x => x.g.rows.find(r => r.q === q.no).ok).length / gs.length })).sort((a, b) => a.r - b.r || a.q.no - b.q.no);
  const qRow = ({ q, r }) => `<tr><td style="white-space:nowrap"><b>問${q.no}</b></td><td><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.subcategory)}　<span class="muted">${esc(EX[q.exam])}・${q.year}年度</span><span class="cell-sub">${esc(q.text.split("\n")[0].slice(0, 40))}${q.text.length > 40 ? "…" : ""}</span></td><td class="num"><b>${pc(r)}%</b></td></tr>`;
  const diff = pc(now.IP) - pc(now.FE);
  const exTitle = Math.abs(diff) < 5 ? `${EX.IP}と${EX.FE}で大きな差はない` : `${diff > 0 ? EX.FE : EX.IP}の問題が ${Math.abs(diff)} ポイント低い`;
  return `<div class="head"><div><h1>${weak}が最も低く、<span style="white-space:nowrap">平均 ${pc(now[weak])}%</span></h1><p class="lead">2026年度入社・第3回（${gs.length} 名）。同期全体の傾向と、フォローが必要な受講者です。</p></div></div>
  <div class="figs" style="margin-bottom:26px">
    <div class="fig-n"><b>${pc(now.total)}%</b><span>平均正答率</span></div>
    <div class="fig-n"><b>${pc(now.IP)}%<small> / ${pc(now.FE)}%</small></b><span>${EX.IP} / ${EX.FE}の問題</span></div>
    <div class="fig-n"><b>${reach}<small> / ${gs.length} 名</small></b><span>総合の目安 60% に到達</span></div>
    <div class="fig-n alert"><b>${flaggedPeople.length}<small> 名</small></b><span>下限の目安を下回る分野がある</span></div>
  </div>
  <div class="split" style="align-items:stretch">
    <section class="card"><h2>分野別の平均正答率の推移</h2>
      <div class="legend">${CATS.map(c => `<span><i style="background:${CV[c]}"></i>${c}</span>`).join("")}</div>
      <div class="fig" id="trend" role="img" aria-label="分野別の平均正答率の推移（第1回〜第3回）"></div>
      <p class="note">第1回・第2回は見本用に作成した値です。点に触れると値を表示します。</p>
      <details class="note"><summary>表で見る</summary><div class="scroll"><table><thead><tr><th>回</th>${CATS.map(c => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>
      ${trendData().map(r => `<tr><td>${r.name}</td>${CATS.map(c => `<td class="num">${pc(r[c])}%</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>
    </section>
    <section class="card"><h2>${exTitle}</h2>
      ${CATS.map(c => `<h3 style="margin-top:6px"><i class="dot" style="background:${CV[c]}"></i>${c}</h3><div class="bars">${EXAMS.map(e => { const r = exCat[e + c]; return `<div class="bar"><span class="muted">${EX[e]}</span><div class="track">${r == null ? "" : `<div class="fill" style="width:${pc(r)}%;background:${CV[c]};opacity:${e === "IP" ? 1 : .55}"></div>`}</div><span class="val">${r == null ? "―" : pc(r) + "%"}</span></div>`; }).join("")}</div>`).join("")}
      <p class="note">試験ごとの正答率（同期平均）。1 回あたりの問題数が少ないため、差は参考値です。目安（60%・30%）は ${EX.IP}の合格基準をもとにしています。</p>
    </section>
  </div>
  <div class="split sec">
    <section><h2>下限の目安（30%）を下回る分野がある受講者</h2>
      ${flaggedPeople.length ? `<div class="scroll"><table><thead><tr><th>氏名</th><th>分野</th><th class="num">総合</th></tr></thead><tbody>${flaggedPeople.map(({ s, g }) => `<tr><td><a href="#sheet" data-act="open" data-t="${s.traineeId}">${esc(TR[s.traineeId].name)}</a></td><td>${flagged(g).map(c => `<span class="flag">▲ ${c} ${pc(rate(g.byCat[c]))}%</span>`).join("<br>")}</td><td class="num">${pc(g.score / g.n)}%</td></tr>`).join("")}</tbody></table></div>` : `<p>該当者はいません。</p>`}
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
  const data = trendData();
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight, m = { l: 40, r: W < 420 ? 46 : 112, t: 14, b: 30 };
    const x = i => m.l + (W - m.l - m.r) * (i + 0.5) / data.length, y = v => m.t + (H - m.t - m.b) * (1 - v);
    let s = [0, .25, .5, .75, 1].map(t => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text>`).join("");
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(FLOOR)}" y2="${y(FLOOR)}" stroke="var(--ink)" stroke-dasharray="4 3"/><text x="${m.l + 4}" y="${y(FLOOR) - 5}">下限の目安 30%</text>`;
    s += data.map((d, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${d.name}</text>`).join("");
    const ends = [];
    CATS.forEach(c => {
      s += `<polyline fill="none" stroke="${CV[c]}" stroke-width="2" stroke-dasharray="${DASH[c]}" points="${data.map((d, i) => `${x(i)},${y(d[c])}`).join(" ")}"/>`;
      s += data.map((d, i) => `<circle cx="${x(i)}" cy="${y(d[c])}" r="5" fill="${CV[c]}" stroke="var(--bg)" stroke-width="2"/><circle class="pt" cx="${x(i)}" cy="${y(d[c])}" r="14" fill="transparent" data-tip="${d.name}・${c} ${pc(d[c])}%"/>`).join("");
      ends.push([y(data[data.length - 1][c]), c]);
    });
    ends.sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < ends.length; i++) ends[i][0] = Math.max(ends[i][0], ends[i - 1][0] + 16);
    s += ends.map(([yy, c]) => `<text x="${x(data.length - 1) + 12}" y="${yy + 4}" style="fill:var(--ink)">${W < 420 ? "" : c + " "}${pc(data[data.length - 1][c])}%</text>`).join("");
    el.innerHTML = `<svg>${s}</svg>`;
  };
  const trendRO = new ResizeObserver(draw);
  trendRO.observe(el);
  draw();
}

V.data = () => {
  const tab = state.dataTab, qf = state.qf;
  const used = new Set(D.questions.map(q => q.id));
  const list = D.bank.filter(q => (!qf.exam || q.exam === qf.exam) && (!qf.year || q.year === +qf.year) && (!qf.cat || q.category === qf.cat));
  const sel = (id, label, cur, opts) => `<div><label class="lab" for="${id}" style="font-size:13px">${label}</label><select id="${id}">${opts.map(([v, t]) => `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${t}</option>`).join("")}</select></div>`;
  return `<div class="head"><div><h1>名簿・問題</h1><p class="lead">受講者はアプリを使いません。名簿は解答用紙への氏名・QR の印字と、出題済みの管理に使います。</p></div></div>
  <div class="tabs" role="tablist"><button role="tab" aria-selected="${tab === "questions"}" data-act="tab" data-v="questions">問題（${D.bank.length} 問）</button><button role="tab" aria-selected="${tab === "roster"}" data-act="tab" data-v="roster">受講者（${D.trainees.length} 名）</button></div>
  ${tab === "roster" ? `<div class="row" style="margin-bottom:12px"><button class="btn small" data-act="toast" data-msg="モックのため取り込みません">CSV で一括登録</button></div>
    <div class="scroll"><table><thead><tr><th>氏名</th><th>社員番号</th><th class="num">受けた回数</th><th class="num">出題済み</th></tr></thead><tbody>
    ${D.trainees.map(t => { const k = SH[t.id] ? 3 : 2; return `<tr><td>${esc(t.name)}</td><td>${esc(t.employee_no)}</td><td class="num">${k} 回</td><td class="num">${k * 20} 問</td></tr>`; }).join("")}</tbody></table></div>`
  : `<div class="filters">${sel("qf-exam", "試験", qf.exam, [["", "すべて"], ["IP", EX.IP], ["FE", EX.FE]])}${sel("qf-year", "年度", qf.year, [["", "すべて"], ...[...new Set(D.bank.map(q => q.year))].sort().map(y => [y, `${y}年度`])])}${sel("qf-cat", "分野", qf.cat, [["", "すべて"], ...CATS.map(c => [c, c])])}</div>
    <p class="hint" style="margin:0 0 8px">${list.length} 問を表示</p>
    <div class="scroll"><table><thead><tr><th class="hide-sm">ID</th><th class="hide-sm">試験・年度</th><th>問題</th><th>出題</th></tr></thead><tbody>
    ${list.map(q => `<tr><td class="hide-sm">${esc(q.id)}</td><td class="hide-sm" style="white-space:nowrap">${esc(EX[q.exam])}<span class="cell-sub">${q.year}年度</span></td><td><span class="cell-sub sm-only">${esc(q.id)}・${esc(EX[q.exam])}・${q.year}年度</span>${esc(q.text.split("\n")[0])}<span class="cell-sub"><i class="dot" style="background:${CV[q.category]}"></i>${esc(q.category)}／${esc(q.subcategory)}・正解 ${q.answer}（${KANA[q.answer]}）</span></td><td>${used.has(q.id) ? `<span class="chip">第3回</span>` : `<span class="chip ok">未出題</span>`}</td></tr>`).join("") || `<tr><td colspan="4">条件に合う問題はありません。</td></tr>`}</tbody></table></div>
    <p class="note">見本用のオリジナル問題 ${D.bank.length} 問です（IPA の過去問ではありません。年度は仮の値）。実際には過去問を試験・年度ごとに取り込みます。</p>`}`;
};

/* ---------- プレビュー ---------- */
const dlg = document.getElementById("preview");
function openPreview(title, sub, note, pages) {
  document.getElementById("pv-title").textContent = title;
  document.getElementById("pv-sub").textContent = sub;
  document.getElementById("pv-note").textContent = note;
  document.getElementById("pv-pages").innerHTML = pages.map((p, i) => `<figure>${p.html || `<img src="${esc(p.img)}" alt="${i + 1} ページ目" loading="lazy">`}<figcaption>${esc(p.cap || `${i + 1} ページ`)}</figcaption></figure>`).join("");
  dlg.showModal();
}
document.getElementById("pv-close").addEventListener("click", () => dlg.close());
document.getElementById("pv-print").addEventListener("click", () => toast("モックのため印刷はしません。実際のアプリでは、この PDF を複合機で印刷します。"));
dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
const pageIndex = tid => D.trainees.filter(t => SH[t.id]).map(t => t.id).indexOf(tid) * 2;

let toastTimer;
function toast(msg) {
  tip.textContent = msg;
  tip.style.left = "50%"; tip.style.top = "auto"; tip.style.bottom = "24px"; tip.style.transform = "translateX(-50%)";
  tip.style.opacity = 1;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { tip.style.opacity = 0; tip.style.transform = ""; tip.style.bottom = ""; }, 2600);
}

/* ---------- 操作 ---------- */
function runScan() {
  state.scan = "run";
  render();
  const pgs = [...document.querySelectorAll("#scan-pages .pg")], B = D.scanBatch;
  const prog = document.getElementById("prog"), st = document.getElementById("scan-status");
  const total = pgs.length + 3;
  let i = 0;
  const tick = () => {
    if (location.hash !== "#scan") return;
    if (i < pgs.length) {
      pgs[i].outerHTML = pageHTML(B.log[i], i, true);
      st.textContent = `${i + 1} / ${pgs.length} ページ：向きを補正し、QR で受講者を特定して読み取っています…`;
    } else st.textContent = ["採点しています…", "丸つけ済み答案と成績表を作っています…", "完了しました。"][i - pgs.length];
    i++;
    prog.style.width = `${Math.min(100, (i / total) * 100)}%`;
    if (i < total) setTimeout(tick, 220);
    else { state.scan = "done"; setTimeout(render, 350); }
  };
  setTimeout(tick, 200);
}

view.addEventListener("click", e => {
  const hit = e.target.closest(".hit");
  if (hit) { state.q = +hit.dataset.q; render(); return; }
  const el = e.target.closest("[data-act]");
  if (!el) return;
  const act = el.dataset.act;
  if (act === "toast") toast(el.dataset.msg);
  if (act === "scan-run") runScan();
  if (act === "sort") { const k = el.dataset.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; render(); }
  if (act === "open") { state.tid = el.dataset.t; state.q = null; }
  if (act === "pick") { state.q = +el.dataset.q; render(); document.querySelector(`[data-act=pick][data-q="${state.q}"]`)?.focus(); }
  if (act === "tab") { state.dataTab = el.dataset.v; render(); }
  if (act === "set") {
    const s = SH[state.tid], a = s.answers.find(x => x.q === state.q), v = el.dataset.v;
    if (a.value !== v) {
      const d = new Date();
      corrections.push({ tid: s.traineeId, q: a.q, from: a.value, to: v, by: "研修担当者", time: `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` });
      a.value = v; a.method = "manual"; a.confidence = 1;
      toast(`問${a.q} を「${v === "" ? "無解答" : v}」に修正し、採点し直しました。`);
    }
    render();
  }
  if (act === "pv-all") openPreview("丸つけ済み答案・個人成績表", `全員分 ${D.printPages.length} ページ（1 人 2 ページ・名簿順）`, "両面印刷で、表が丸つけ済み答案、裏が個人成績表になります。", D.printPages.map((img, i) => ({ img, cap: `${D.trainees.filter(t => SH[t.id])[Math.floor(i / 2)].name}・${i % 2 ? "個人成績表" : "答案"}` })));
  if (act === "pv-one") {
    const tid = el.dataset.t, k = pageIndex(tid), edited = corrections.some(c => c.tid === tid);
    openPreview(`${TR[tid].name} さんの分`, "2 ページ（答案・個人成績表）", edited ? "修正を反映した答案です。成績表の画像は見本のため修正前のままです（実際のアプリでは作り直します）。" : "1 人分だけを印刷します。", [{ html: paperSVG(SH[tid]), cap: "丸つけ済み答案" }, { img: D.printPages[k + 1], cap: "個人成績表" }]);
  }
  if (act === "pv-booklet") openPreview("問題冊子", `${D.bookletPages.length} ページ・全員共通（個人情報なし）`, "見本の画像は第3回のものです。", D.bookletPages.map(img => ({ img })));
  if (act === "pv-blank") openPreview("解答用紙", `${D.blankSheets.length} 名分・1 人 1 枚`, "氏名と QR は受講者ごとに印字されます。見本の画像は第3回のものです。", D.blankSheets.map((img, i) => ({ img, cap: D.trainees[i].name })));
  if (act === "pv-blank-one") { const i = D.trainees.findIndex(t => t.id === el.dataset.t); openPreview("解答用紙の再出力", `${D.trainees[i].name} さん・1 枚`, "欠席者の追試などに使います。", [{ img: D.blankSheets[i] }]); }
});
view.addEventListener("change", e => {
  const t = e.target, f = state.f;
  if (t.id === "f-tid") { state.tid = t.value; state.q = null; render(); return; }
  if (t.id === "s-file" && t.files.length) { toast(`「${t.files[0].name}」を受け付けました。モックでは見本のスキャンで処理します。`); runScan(); return; }
  if (t.id.startsWith("qf-")) { state.qf[t.id.slice(3)] = t.value; render(); document.getElementById(t.id)?.focus(); return; }
  if (t.closest("#create-form")) {
    if (t.name === "scope") f.scope = t.value;
    if (t.name === "ratio") f.ratio = t.value;
    if (t.name === "ymode") f.ymode = t.value;
    if (t.name === "n") f.n = +t.value;
    if (t.name === "year") f.years = [...document.querySelectorAll("input[name=year]:checked")].map(x => +x.value);
    document.getElementById("ratio-opts").hidden = f.scope !== "mix";
    document.getElementById("year-opts").hidden = f.ymode !== "pick";
    document.getElementById("plan").innerHTML = planHTML();
  }
});
view.addEventListener("input", e => {
  if (e.target.id === "c-name") state.f.name = e.target.value;
  if (e.target.id === "c-date") state.f.date = e.target.value;
});
view.addEventListener("submit", e => {
  e.preventDefault();
  const f = state.f;
  if (f.ymode === "pick" && !f.years.length) { toast("年度を 1 つ以上選んでください。"); return; }
  if (plan(f).short) { toast("未出題の問題が足りません。条件を見直してください。"); return; }
  state.created = true;
  document.getElementById("plan").innerHTML = planHTML();
  toast("問題冊子と解答用紙を作成しました。");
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
  const t = document.getElementById("trend");
  if (t) drawTrend(t);
}
window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); });
render();
}
