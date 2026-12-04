{
const D = window.MOCK;
const CATS = ["ストラテジ", "マネジメント", "テクノロジ"];
const CV = { "ストラテジ": "var(--s1)", "マネジメント": "var(--s2)", "テクノロジ": "var(--s3)" };
const DASH = { "ストラテジ": "", "マネジメント": "6 3", "テクノロジ": "2 3" };
const KANA = { 1: "ア", 2: "イ", 3: "ウ", 4: "エ" };
const FLOOR = 0.30, TARGET = 0.60;
const POOL = { "ストラテジ": 210, "マネジメント": 120, "テクノロジ": 270 };  // 登録済み問題数（見本）
const view = document.getElementById("view");
const tip = document.getElementById("tip");

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pc = r => Math.round(r * 100);
const Q = Object.fromEntries(D.questions.map(q => [q.no, q]));
const TR = Object.fromEntries(D.trainees.map(t => [t.id, t]));
const BOX = Object.fromEntries(D.layout.boxes.map(b => [b.question, b]));
const sheets = D.sheets.map(s => ({ ...s, answers: s.answers.map(a => ({ ...a, original: a.value })) }));
const SH = Object.fromEntries(sheets.map(s => [s.traineeId, s]));
const corrections = [];
const state = { fixTid: null, fixQ: null, sort: { key: "name", dir: 1 }, scan: "done", created: false, masterTab: "roster" };

function grade(s) {
  const byCat = Object.fromEntries(CATS.map(c => [c, { c: 0, t: 0 }]));
  const bySub = {};
  let score = 0;
  const rows = s.answers.map(a => {
    const q = Q[a.q], ok = a.value === String(q.answer);
    byCat[q.category].t++;
    const k = q.category + "／" + q.subcategory;
    bySub[k] = bySub[k] || { cat: q.category, sub: q.subcategory, c: 0, t: 0 };
    bySub[k].t++;
    if (ok) { byCat[q.category].c++; bySub[k].c++; score++; }
    return { ...a, ok, answer: q.answer, cat: q.category, sub: q.subcategory };
  });
  return { score, n: rows.length, byCat, bySub: Object.values(bySub), rows };
}
const rate = o => (o.t ? o.c / o.t : 0);
const cohortNow = () => {
  const g = sheets.map(grade);
  const out = { total: g.reduce((a, x) => a + x.score / x.n, 0) / g.length };
  CATS.forEach(c => { out[c] = g.reduce((a, x) => a + rate(x.byCat[c]), 0) / g.length; });
  return out;
};
const cohortPast = name => {
  const rows = Object.values(D.history).map(h => h.find(x => x.session === name)).filter(Boolean);
  const out = {};
  CATS.forEach(c => { out[c] = rows.reduce((a, x) => a + x[c], 0) / rows.length; });
  out.total = (out["ストラテジ"] * 7 + out["マネジメント"] * 4 + out["テクノロジ"] * 9) / 20;
  return out;
};
const sessions = () => [
  { id: "TS-SAMPLE-004", name: "第4回", date: "2026-12-24", status: "ready", members: 12 },
  { id: D.testSession.id, name: "第3回", date: D.testSession.date, status: "graded", members: 12, got: sheets.length, avg: cohortNow() },
  { id: "TS-SAMPLE-002", name: "第2回", date: "2026-11-26", status: "graded", members: 12, got: 12, avg: cohortPast("第2回") },
  { id: "TS-SAMPLE-001", name: "第1回", date: "2026-11-12", status: "graded", members: 12, got: 12, avg: cohortPast("第1回") },
];
const flagged = g => CATS.filter(c => rate(g.byCat[c]) < FLOOR);

function meter(r, color, warn) {
  return `<div class="meter"><span class="${warn ? "flag" : ""}">${warn ? "▲" : ""}${pc(r)}%</span><i style="--w:${pc(r)}%;--c:${color}"></i></div>`;
}
function catBars(vals, opts = {}) {
  return `<div class="bars">${CATS.map(c => {
    const r = vals[c], warn = r < FLOOR;
    return `<div class="bar"><span>${c}</span><div class="track"><div class="fill" style="width:${pc(r)}%;background:${CV[c]}"></div>
      <div class="ref" style="left:30%" title="下限の目安 30%"></div><div class="ref" style="left:60%" title="総合の目安 60%"></div></div>
      <span class="val ${warn ? "flag" : ""}">${warn ? "▲ " : ""}${pc(r)}%${opts.counts ? `<br><small class="muted">${opts.counts[c]}</small>` : ""}</span></div>`;
  }).join("")}<p class="note">点線は目安（分野別の下限 30%・総合 60%）。▲ は下限の目安未満。</p></div>`;
}

/* ---------- 答案（丸つけ）: 印刷物と同じ描き方を SVG で ---------- */
function paperSVG(s, opts = {}) {
  const g = grade(s);
  const H = 297;
  const marks = g.rows.map(a => {
    const b = BOX[a.q], x = b.x, y = H - b.y - b.h, w = b.w, h = b.h, cx = x + w / 2, cy = y + h / 2, e = 1.6;
    const read = a.value === "" ? "無解答" : a.value;
    const mark = a.ok
      ? `<circle class="mark" cx="${cx}" cy="${cy}" r="${w * 0.64}" stroke-width=".56"/>`
      : `<path class="mark" stroke-width=".53" d="M${x - e} ${y - e}L${x + w + e} ${y + h + e}M${x - e} ${y + h + e}L${x + w + e} ${y - e}"/>`;
    const ann = a.ok
      ? `<text class="ann" x="${x - 11}" y="${cy + 1}" text-anchor="end">読取 ${esc(read)}</text>`
      : `<text class="ann" x="${x - 11}" y="${cy - .4}" text-anchor="end">読取 ${esc(read)}</text><text class="ann red" x="${x - 11}" y="${cy + 3.4}" text-anchor="end">正解 ${a.answer}</text>`;
    const hit = opts.interactive ? `<rect class="hit ${opts.sel === a.q ? "sel" : ""}" data-q="${a.q}" x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${h + 4}" rx="1"/>` : "";
    return mark + ann + hit;
  }).join("");
  const panel = `<rect x="20" y="68" width="170" height="30" fill="#fff" stroke="#d0312d" stroke-width=".42"/>
    <text x="24" y="74.5" class="ann" style="fill:#d0312d;font-size:3.2px">採点結果</text>
    <text x="24" y="88" style="fill:#d0312d;font:9.2px 'Space Grotesk',sans-serif">${g.score}</text>
    <text x="${24 + String(g.score).length * 5.4}" y="88" style="fill:#d0312d;font:4.2px 'Noto Sans JP',sans-serif">/ ${g.n} 問</text>
    <text x="24" y="94" class="ann" style="fill:#d0312d;font-size:3.2px">正答率 ${pc(g.score / g.n)}%</text>
    ${CATS.map((c, i) => `<text class="ann" style="fill:#191919;font-size:3.2px" x="72" y="${75 + i * 6.5}">${c}</text><text class="ann" style="fill:#191919;font-size:3.2px" x="118" y="${75 + i * 6.5}" text-anchor="end">${g.byCat[c].c} / ${g.byCat[c].t}　${pc(rate(g.byCat[c]))}%</text>`).join("")}
    <text class="ann" x="128" y="75" style="font-size:2.7px">○ 正解　× 不正解</text>
    <text class="ann" x="128" y="79.5" style="font-size:2.7px">「読取」は読み取った解答です。</text>
    <text class="ann" x="128" y="86" style="font-size:2.7px">丸つけが違っていたら</text>
    <text class="ann" x="128" y="90.5" style="font-size:2.7px">担当者に申し出てください。</text>`;
  return `<div class="paper"><img src="${esc(s.image)}" alt="${esc(TR[s.traineeId].name)} さんの答案（スキャン補正後）">
    <svg viewBox="0 0 210 297" preserveAspectRatio="none" aria-hidden="${opts.interactive ? "false" : "true"}">${panel}${marks}</svg></div>`;
}
function thumb(s, q, size = 64) {
  const b = BOX[q], k = size / (b.w + 4);
  return `<span class="thumb${size > 100 ? " big" : ""}" aria-hidden="true"><img src="${esc(s.image)}" alt="" style="width:${210 * k}px;left:${-(b.x - 2) * k}px;top:${-(297 - b.y - b.h - 2) * k}px"></span>`;
}

/* ---------- 画面 ---------- */
const V = {};

V.home = () => {
  const ss = sessions(), cur = ss[1], gs = sheets.map(grade);
  const below = gs.filter(g => flagged(g).length).length;
  const reach = gs.filter(g => g.score / g.n >= TARGET).length;
  return `<div class="spread"><div><h1>テスト回</h1><p class="lead" style="margin:0">回収した解答用紙をスキャンすると、丸つけ済みの答案と個人成績表が自動でできあがります。</p></div>
    <div class="row"><a class="btn" href="#create">テスト回を作成</a><a class="btn primary" href="#scan">スキャンを取り込む</a></div></div>
  <section class="card" style="margin-bottom:22px">
    <div class="spread" style="margin-bottom:12px"><div><h2 style="margin:0">${esc(cur.name)}（${esc(cur.date)}）の結果</h2><span class="muted">${esc(D.testSession.title)}・20 問</span></div>
      <div class="row"><span class="chip ok">採点済み</span><a class="btn small" href="#results">結果と印刷へ</a></div></div>
    <div class="grid2">
      <div class="grid3">
        <div class="stat"><b>${pc(cur.avg.total)}%</b><span>平均正答率</span></div>
        <div class="stat"><b>${cur.got}<small style="font-size:16px"> / ${cur.members}</small></b><span>取込済み（未回収 ${cur.members - cur.got} 名）</span></div>
        <div class="stat"><b>${reach}</b><span>総合の目安 60% に到達</span></div>
        <div class="stat ${below ? "alert" : ""}"><b>${below}</b><span>下限の目安を下回る分野がある</span></div>
      </div>
      <div><h3>分野別の平均正答率</h3>${catBars(cur.avg)}</div>
    </div>
  </section>
  <h2>テスト回の一覧</h2>
  <div class="sessions">${ss.map(s => `<div class="session">
    <div><h3>${esc(s.name)}　<span class="muted" style="font-weight:400">${esc(s.date)}</span></h3><span class="muted">IT パスポート・20 問・対象 ${s.members} 名</span></div>
    <div>${s.status === "ready" ? `<span class="chip mint">印刷済み・実施前</span>` : `<span class="chip ok">採点済み ${s.got}/${s.members} 名</span> <span class="muted">平均 ${pc(s.avg.total)}%</span>`}</div>
    <div class="row">${s.status === "ready" ? `<a class="btn small" href="#scan">スキャンを取り込む</a>` : s.id === D.testSession.id ? `<a class="btn small" href="#results">結果</a>` : `<button class="btn small" data-act="toast" data-msg="モックでは第3回のみ詳細を表示します">結果</button>`}</div>
  </div>`).join("")}</div>
  <p class="note">見本データです（オリジナル問題・架空の受講者）。</p>`;
};

V.create = () => {
  const n = +(state.qn || 20);
  const ratio = { "ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45 };
  const counts = {};
  let left = n;
  CATS.forEach((c, i) => { counts[c] = i < 2 ? Math.round(n * ratio[c] / 100) : left; left -= counts[c]; });
  const usedPerCat = { "ストラテジ": 21, "マネジメント": 12, "テクノロジ": 27 };  // 第1〜3回で出題済み
  return `<h1>テスト回を作成</h1><p class="lead">対象者<b>全員がまだ解いていない問題</b>から出題します。問題冊子（全員共通）と解答用紙（1 人 1 枚・氏名と QR 入り）は別々の PDF で作成します。</p>
  <div class="grid2">
    <form class="card" id="create-form">
      <div class="field"><label for="c-name">テスト回の名称</label><input id="c-name" type="text" value="IT パスポート 模擬テスト 第4回"></div>
      <div class="grid3" style="grid-template-columns:repeat(auto-fit,minmax(12em,1fr))">
        <div class="field"><label for="c-date">実施日</label><input id="c-date" type="date" value="2026-12-24"></div>
        <div class="field"><label for="c-exam">試験</label><select id="c-exam"><option>IT パスポート</option><option disabled>基本情報 科目A（フェーズ 2）</option></select></div>
        <div class="field"><label for="c-n">問題数</label><select id="c-n">${[20, 40, 60, 100].map(v => `<option ${v === n ? "selected" : ""}>${v}</option>`).join("")}</select></div>
        <div class="field"><label for="c-mix">分野構成</label><select id="c-mix"><option>本番の比率（35:20:45）</option><option disabled>苦手分野を重点（フェーズ 2）</option></select></div>
      </div>
      <fieldset class="field" style="border:0;padding:0;margin:0 0 16px"><legend style="font-weight:500;margin-bottom:6px">対象者（2026年度入社・12 名）</legend>
        <div class="chips">${D.trainees.map(t => `<label class="chip" style="margin:0;font-weight:400"><input type="checkbox" checked> ${esc(t.name)}</label>`).join("")}</div></fieldset>
      <button class="btn primary" type="submit">問題冊子と解答用紙を作成</button>
    </form>
    <div class="panel">
      <h2>出題の内訳</h2>
      <div class="scroll"><table><thead><tr><th>分野</th><th class="num">出題数</th><th class="num">全員が未出題の残り</th></tr></thead><tbody>
      ${CATS.map(c => { const rest = POOL[c] - usedPerCat[c]; return `<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${CV[c]};margin-right:8px"></i>${c}</td><td class="num">${counts[c]}</td><td class="num">${rest} / ${POOL[c]}${rest < counts[c] ? ` <span class="flag">不足</span>` : ""}</td></tr>`; }).join("")}
      </tbody></table></div>
      <p class="note">既に出題した問題は除外します（第1〜3回の 60 問）。登録済みの問題数は見本の値です。</p>
      ${state.created ? `<h2 style="margin-top:20px">作成しました</h2>
        <div class="row" style="margin-bottom:10px"><button class="btn" data-act="pv-booklet">問題冊子（${D.bookletPages.length} ページ・全員共通）</button><button class="btn" data-act="pv-blank">解答用紙（${D.blankSheets.length} 名分）</button></div>
        <div class="pages">${D.bookletPages.slice(0, 2).concat(D.blankSheets.slice(0, 2)).map(p => `<div class="pg"><img src="${esc(p)}" alt=""></div>`).join("")}</div>
        <p class="note">見本の画像は第3回のものです。</p>` : ""}
    </div>
  </div>`;
};

V.scan = () => {
  const B = D.scanBatch;
  const absent = B.absent.map(id => TR[id].name);
  return `<h1>スキャン取込</h1><p class="lead">回収した解答用紙を<b>束のまま</b>複合機でスキャンし、PDF をここに置いてください。順番・上下の向きはそろえなくてかまいません。</p>
  <div class="grid2">
    <div>
      <div class="field"><label for="s-session">テスト回</label><select id="s-session"><option>第3回（2026-12-10）</option><option>第4回（2026-12-24）</option></select></div>
      <div class="drop" id="drop"><p style="margin:0 0 10px"><b>スキャンした PDF をドロップ</b><br><span class="muted">PDF・JPEG・PNG・TIFF（複数ページ・複数人分を 1 ファイルで可）</span></p>
        <div class="row" style="justify-content:center"><label class="btn" for="s-file" style="margin:0">ファイルを選ぶ</label><input id="s-file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff" hidden>
        <button class="btn primary" data-act="scan-run">見本のスキャン PDF（${B.pages} ページ）で試す</button></div></div>
      <div class="steps" id="steps">${["ページ分割", "向き・傾きの補正", "QR で受講者を特定", "解答を読取", "採点・集計", "印刷用 PDF を作成"].map(s => `<span class="${state.scan === "done" ? "done" : ""}">${s}</span>`).join("")}</div>
      <div class="bar-progress"><i id="prog" style="width:${state.scan === "done" ? 100 : 0}%"></i></div>
      <div class="card" style="margin-top:16px" id="scan-sum">
        <h2>取込結果 <span class="muted" style="font-weight:400;font-size:14px">${state.scan === "done" ? "2026-12-10 15:42 取込" : "処理中…"}</span></h2>
        <div class="grid3">
          <div class="stat"><b>${B.recognized}</b><span>名分を採点</span></div>
          <div class="stat ${absent.length ? "alert" : ""}"><b>${absent.length}</b><span>未回収：${esc(absent.join("、") || "なし")}</span></div>
          <div class="stat"><b>${B.duplicates.length}</b><span>二重スキャン（除外）</span></div>
          <div class="stat"><b>${B.unreadable.length}</b><span>読取不能ページ</span></div>
        </div>
        <p class="note">上下逆のページ ${B.rotated180} 枚は自動で補正しました。読取：${D.ocrCheck.cells} 欄中、要確認 ${D.ocrCheck.low_confidence} 欄（AI 再判定で確定済み）。</p>
        <div class="row"><button class="btn primary" data-act="pv-all">印刷用 PDF を開く（${D.printPages.length} ページ）</button><a class="btn" href="#results">結果を見る</a></div>
      </div>
    </div>
    <div class="card"><h2>スキャンしたページ</h2><div class="pages" id="scan-pages">${B.log.map((e, i) => {
      const name = e.trainee_id ? TR[e.trainee_id].name : "読取不能";
      const st = e.status === "duplicate" ? "二重（除外）" : e.rotated180 ? "上下逆を補正" : "取込";
      return `<div class="pg ${state.scan === "done" ? (e.status === "duplicate" ? "dup" : "done") : ""}" data-i="${i}"><img src="${esc(B.thumbs[i])}" alt="${i + 1} ページ目"><span class="st"><b>${i + 1}</b> ${state.scan === "done" ? esc(name) + "<br>" + st : "待機中"}</span></div>`;
    }).join("")}</div></div>
  </div>`;
};

V.results = () => {
  const gs = Object.fromEntries(sheets.map(s => [s.traineeId, grade(s)]));
  const rows = D.trainees.map(t => ({ t, g: gs[t.id] || null }));
  const { key, dir } = state.sort;
  const val = r => key === "name" ? r.t.employee_no : !r.g ? -1 : key === "total" ? r.g.score / r.g.n : rate(r.g.byCat[key]);
  rows.sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * dir);
  const G = Object.values(gs);
  const th = (k, label, num) => `<th class="${num ? "num" : ""}"><button data-act="sort" data-k="${k}">${label}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</button></th>`;
  return `<div class="spread"><div><h1>結果と印刷</h1><p class="lead" style="margin:0">${esc(D.testSession.title)}（${esc(D.testSession.date)}）</p></div>
    <div class="row"><button class="btn primary" data-act="pv-all">全員分を印刷（${D.printPages.length} ページ・両面）</button></div></div>
  <div class="grid3" style="margin-bottom:20px">
    <div class="stat"><b>${pc(G.reduce((a, g) => a + g.score / g.n, 0) / G.length)}%</b><span>平均正答率</span></div>
    <div class="stat"><b>${G.filter(g => g.score / g.n >= TARGET).length}<small style="font-size:16px"> / ${G.length}</small></b><span>総合の目安 60% に到達</span></div>
    <div class="stat alert"><b>${G.filter(g => flagged(g).length).length}</b><span>下限の目安 30% を下回る分野がある</span></div>
    <div class="stat"><b>${corrections.length}</b><span>読取の修正（この画面を開いてから）</span></div>
  </div>
  <div class="scroll"><table class="stack"><thead><tr>${th("name", "氏名")}${th("total", "総合", 1)}${CATS.map(c => th(c, c, 1)).join("")}<th>状態</th><th>操作</th></tr></thead><tbody>
  ${rows.map(({ t, g }) => g ? `<tr><td><b>${esc(t.name)}</b><br><small class="muted">${esc(t.employee_no)}</small></td>
      <td class="num">${g.score}/${g.n}<br>${meter(g.score / g.n, "var(--ink)", false)}</td>
      ${CATS.map(c => `<td class="num">${meter(rate(g.byCat[c]), CV[c], rate(g.byCat[c]) < FLOOR)}</td>`).join("")}
      <td><span class="chip ok">採点済み</span>${SH[t.id].answers.some(a => a.method === "low_confidence") ? ` <span class="chip warn">要確認 1</span>` : ""}</td>
      <td><div class="row" style="gap:6px"><button class="btn small" data-act="pv-one" data-t="${t.id}">答案・成績表</button><button class="btn small" data-act="fix" data-t="${t.id}">修正</button></div></td></tr>`
    : `<tr><td><b>${esc(t.name)}</b><br><small class="muted">${esc(t.employee_no)}</small></td><td class="num muted">―</td>${CATS.map(() => `<td class="num muted">―</td>`).join("")}
      <td><span class="chip warn">未回収</span></td><td><button class="btn small" data-act="pv-blank-one" data-t="${t.id}">解答用紙を再出力</button></td></tr>`).join("")}
  </tbody></table></div>
  <p class="note">▲ は分野別の下限の目安（30%）未満。目安は合格基準を正答率に置き換えた参考値です（本番は IRT 方式）。</p>`;
};

V.fix = () => {
  if (!state.fixTid || !SH[state.fixTid]) state.fixTid = (sheets.find(s => s.answers.some(a => a.method === "low_confidence")) || sheets[0]).traineeId;
  const s = SH[state.fixTid], g = grade(s);
  const order = [...g.rows].sort((a, b) => (a.method === "manual") - (b.method === "manual") || a.confidence - b.confidence);
  if (state.fixQ == null) state.fixQ = order[0].q;
  const cur = g.rows.find(r => r.q === state.fixQ);
  const lab = v => (v === "" ? "無解答" : v);
  const mine = corrections.filter(c => c.tid === s.traineeId);
  return `<div class="spread"><div><h1>読取の修正</h1><p class="lead" style="margin:0">新人から「丸つけが違う」と申し出があったときに使います。修正すると採点し直し、この人の分だけ再印刷できます。</p></div>
    <div class="row"><select id="f-tid" aria-label="受講者">${sheets.map(x => `<option value="${x.traineeId}" ${x.traineeId === s.traineeId ? "selected" : ""}>${esc(TR[x.traineeId].name)}${x.answers.some(a => a.method === "low_confidence") ? "（要確認あり）" : ""}</option>`).join("")}</select></div></div>
  <div class="grid2">
    <div>${paperSVG(s, { interactive: true, sel: state.fixQ })}<p class="note">答案の枠を押すと、その欄を修正できます。赤い ○× は印刷物と同じ表示です。</p></div>
    <div>
      <div class="card" style="margin-bottom:14px">
        <div class="spread" style="margin-bottom:6px"><h2 style="margin:0">問${cur.q}　<span class="muted" style="font-weight:400;font-size:14px">${esc(cur.cat)}／${esc(cur.sub)}</span></h2>
          ${cur.method === "low_confidence" ? `<span class="chip warn">読取の信頼度が低い</span>` : cur.method === "manual" ? `<span class="chip mint">修正済み</span>` : `<span class="chip">自動確定</span>`}</div>
        <div class="row" style="align-items:flex-start">${thumb(s, cur.q, 150)}
          <div><p style="margin:0">読取 <b style="font-family:var(--num);font-size:24px">${esc(lab(cur.value))}</b>${cur.value !== cur.original ? ` <span class="muted">（元の読取 ${esc(lab(cur.original))}）</span>` : ""}</p>
            <p class="muted" style="margin:4px 0">信頼度 ${pc(cur.confidence)}%　正解 ${cur.answer}（${KANA[cur.answer]}）</p>
            <p style="margin:0">${cur.ok ? `<span class="chip ok">○ 正解</span>` : `<span class="chip warn">× 不正解</span>`}</p></div></div>
        <div class="keypad">${["1", "2", "3", "4"].map(v => `<button class="btn ${cur.value === v ? "on" : ""}" data-act="set" data-v="${v}" aria-label="${v} に修正">${v}</button>`).join("")}</div>
        <div class="row"><button class="btn small ${cur.value === "" ? "on" : ""}" data-act="set" data-v="">無解答</button><button class="btn small" data-act="set" data-v="複数">複数記入（無効）</button></div>
      </div>
      <div class="card" style="margin-bottom:14px">
        <div class="spread" style="margin-bottom:8px"><h2 style="margin:0">${esc(TR[s.traineeId].name)}　${g.score}/${g.n} 問</h2><button class="btn small primary" data-act="pv-one" data-t="${s.traineeId}">この人の分を再印刷（2 ページ）</button></div>
        <div class="row" style="gap:16px">${CATS.map(c => `<span>${c} <b class="${rate(g.byCat[c]) < FLOOR ? "flag" : ""}">${pc(rate(g.byCat[c]))}%</b></span>`).join("")}</div>
        ${mine.length ? `<ul class="log">${mine.map(c => `<li>${esc(c.time)}　問${c.q}：${esc(lab(c.from))} → ${esc(lab(c.to))}（${esc(c.by)}）</li>`).join("")}</ul>` : `<p class="note">修正の履歴はまだありません。</p>`}
      </div>
      <h3>欄の一覧（信頼度の低い順）</h3>
      <div class="cells">${order.map(r => `<button class="cellbtn" data-act="pick" data-q="${r.q}" aria-pressed="${r.q === state.fixQ}">${thumb(s, r.q)}
        <span class="who"><b>問${r.q}</b>　読取 ${esc(lab(r.value))}<br><small class="muted">信頼度 ${pc(r.confidence)}%${r.method === "manual" ? "・修正済み" : r.method === "low_confidence" ? "・要確認" : ""}</small></span>
        <span class="${r.ok ? "" : "flag"}" style="font-size:20px;color:${r.ok ? "var(--red)" : ""}">${r.ok ? "○" : "×"}</span></button>`).join("")}</div>
    </div>
  </div>`;
};

V.analysis = () => {
  const now = cohortNow();
  const weak = CATS.reduce((a, c) => (now[c] < now[a] ? c : a), CATS[0]);
  const gs = sheets.map(s => ({ s, g: grade(s) }));
  const qrate = D.questions.map(q => ({ q, r: gs.filter(x => x.g.rows.find(r => r.q === q.no).ok).length / gs.length })).sort((a, b) => a.r - b.r);
  const subs = {};
  gs.forEach(({ g }) => g.bySub.forEach(b => { const k = b.cat + "／" + b.sub; subs[k] = subs[k] || { ...b, c: 0, t: 0 }; subs[k].c += b.c; subs[k].t += b.t; }));
  const subList = Object.values(subs).sort((a, b) => rate(a) - rate(b));
  const flaggedPeople = gs.filter(x => flagged(x.g).length);
  return `<h1>${weak}の正答率が最も低く、平均 ${pc(now[weak])}%</h1>
  <p class="lead">2026年度入社・${gs.length} 名（第3回）。分野別の平均と推移、目安を下回る受講者、問題ごとの正答率です。</p>
  <div class="grid2" style="margin-bottom:24px">
    <section class="card"><h2>分野別の平均正答率の推移</h2>
      <div class="legend">${CATS.map(c => `<span><i style="background:${CV[c]}"></i>${c}</span>`).join("")}</div>
      <div class="fig" id="trend" role="img" aria-label="分野別の平均正答率の推移（第1回〜第3回）"></div><p class="note" style="margin-bottom:0">第1回・第2回は見本用に作成した値です。点にカーソルを合わせると値を表示します。</p>
      <details class="note"><summary>表で見る</summary><div class="scroll"><table><thead><tr><th>回</th>${CATS.map(c => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>
      ${trendData().map(r => `<tr><td>${r.name}</td>${CATS.map(c => `<td class="num">${pc(r[c])}%</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>
    </section>
    <section class="card"><h2>下限の目安（30%）を下回る分野がある受講者</h2>
      ${flaggedPeople.length ? `<div class="scroll"><table><thead><tr><th>氏名</th><th>分野</th><th class="num">総合</th></tr></thead><tbody>${flaggedPeople.map(({ s, g }) => `<tr><td>${esc(TR[s.traineeId].name)}</td><td>${flagged(g).map(c => `<span class="flag">▲ ${c} ${pc(rate(g.byCat[c]))}%</span>`).join("<br>")}</td><td class="num">${pc(g.score / g.n)}%</td></tr>`).join("")}</tbody></table></div>` : `<p>該当者はいません。</p>`}
      <h2 style="margin-top:20px">中分類別（同期全体）</h2>
      <div class="bars">${subList.map(b => `<div class="bar"><span style="font-size:13px">${esc(b.sub)}</span><div class="track"><div class="fill" style="width:${pc(rate(b))}%;background:${CV[b.cat]}"></div></div><span class="val">${pc(rate(b))}%</span></div>`).join("")}</div>
    </section>
  </div>
  <section class="card"><h2>問題ごとの正答率（低い順）</h2><p class="note" style="margin-top:0">全員が間違えやすい問題は、研修で取り上げる候補です。</p>
    <div class="bars">${qrate.map(({ q, r }) => `<div class="bar" style="grid-template-columns:4em minmax(0,1fr) 3.5em"><span><b>問${q.no}</b></span>
      <div><div class="track"><div class="fill" style="width:${pc(r)}%;background:${CV[q.category]}"></div></div><small class="muted">${esc(q.category)}／${esc(q.subcategory)}：${esc(q.text.split("\n")[0].slice(0, 38))}${q.text.length > 38 ? "…" : ""}</small></div>
      <span class="val">${pc(r)}%</span></div>`).join("")}</div>
  </section>`;
};
function trendData() {
  return [{ name: "第1回", ...cohortPast("第1回") }, { name: "第2回", ...cohortPast("第2回") }, { name: "第3回", ...cohortNow() }];
}
function drawTrend(el) {
  const data = trendData();
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight, m = { l: 40, r: W < 420 ? 50 : W < 520 ? 88 : 120, t: 14, b: 30 };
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
    s += ends.map(([yy, c]) => `<text x="${x(data.length - 1) + 12}" y="${yy + 4}" style="fill:var(--ink)">${W < 420 ? "" : c.slice(0, W < 520 ? 3 : 9) + " "}${pc(data[data.length - 1][c])}%</text>`).join("");
    el.innerHTML = `<svg>${s}</svg>`;
  };
  const ro = new ResizeObserver(draw);
  ro.observe(el);
  draw();
}

V.master = () => {
  const tab = state.masterTab;
  const gs = sheets.map(grade);
  return `<h1>名簿と問題</h1><p class="lead">受講者はアプリを使いません。名簿は解答用紙の氏名・QR の印字と、出題済みの管理に使います。</p>
  <div class="tabs" role="tablist"><button role="tab" aria-selected="${tab === "roster"}" data-act="tab" data-v="roster">受講者名簿（${D.trainees.length} 名）</button><button role="tab" aria-selected="${tab === "questions"}" data-act="tab" data-v="questions">今回の問題（${D.questions.length} 問）</button></div>
  ${tab === "roster" ? `<div class="row" style="margin-bottom:12px"><button class="btn small" data-act="toast" data-msg="モックのため取り込みません">CSV で一括登録</button></div>
    <div class="scroll"><table class="stack"><thead><tr><th>氏名</th><th>社員番号</th><th>同期</th><th class="num">受けた回数</th><th class="num">出題済みの問題</th></tr></thead><tbody>
    ${D.trainees.map(t => { const k = SH[t.id] ? 3 : 2; return `<tr><td>${esc(t.name)}</td><td>${esc(t.employee_no)}</td><td>${esc(t.cohort)}</td><td class="num">${k}</td><td class="num">${k * 20} 問</td></tr>`; }).join("")}</tbody></table></div>`
  : `<div class="scroll"><table class="stack"><thead><tr><th>問</th><th>分野</th><th>中分類</th><th class="num">正解</th><th class="num">正答率</th><th>問題文</th></tr></thead><tbody>
    ${D.questions.map(q => { const r = gs.filter(g => g.rows.find(x => x.q === q.no).ok).length / gs.length; return `<tr><td>問${q.no}</td><td><i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${CV[q.category]};margin-right:6px"></i>${esc(q.category)}</td><td>${esc(q.subcategory)}</td><td class="num">${q.answer}（${KANA[q.answer]}）</td><td class="num">${pc(r)}%</td><td style="min-width:16em">${esc(q.text.split("\n")[0])}</td></tr>`; }).join("")}</tbody></table></div>
    <p class="note">見本用のオリジナル問題です（IPA の過去問ではありません）。</p>`}`;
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
const pageIndex = tid => {
  const order = D.trainees.filter(t => SH[t.id]).map(t => t.id);
  return order.indexOf(tid) * 2;
};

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
  const steps = [...document.querySelectorAll("#steps span")], pgs = [...document.querySelectorAll("#scan-pages .pg")];
  const prog = document.getElementById("prog"), B = D.scanBatch;
  let i = 0;
  const total = pgs.length + steps.length;
  const tick = () => {
    if (location.hash !== "#scan") return;
    if (i < pgs.length) {
      const e = B.log[i], el = pgs[i];
      el.classList.add(e.status === "duplicate" ? "dup" : "done");
      el.querySelector(".st").innerHTML = `<b>${i + 1}</b> ${esc(e.trainee_id ? TR[e.trainee_id].name : "読取不能")}<br>${e.status === "duplicate" ? "二重（除外）" : e.rotated180 ? "上下逆を補正" : "取込"}`;
      steps.forEach((s, k) => s.className = k < 4 ? "on" : "");
    } else {
      steps.forEach((s, k) => s.className = k <= i - pgs.length ? "done" : "on");
    }
    i++;
    prog.style.width = `${Math.min(100, (i / total) * 100)}%`;
    if (i < total) setTimeout(tick, 230);
    else { state.scan = "done"; setTimeout(render, 300); }
  };
  setTimeout(tick, 200);
}

view.addEventListener("click", e => {
  const el = e.target.closest("[data-act],.hit");
  if (!el) return;
  if (el.classList.contains("hit")) { state.fixQ = +el.dataset.q; render(); return; }
  const act = el.dataset.act;
  if (act === "toast") toast(el.dataset.msg);
  if (act === "scan-run") runScan();
  if (act === "sort") { const k = el.dataset.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; render(); }
  if (act === "fix") { state.fixTid = el.dataset.t; state.fixQ = null; location.hash = "#fix"; }
  if (act === "pick") { state.fixQ = +el.dataset.q; render(); }
  if (act === "tab") { state.masterTab = el.dataset.v; render(); }
  if (act === "set") {
    const s = SH[state.fixTid], a = s.answers.find(x => x.q === state.fixQ), v = el.dataset.v;
    if (a.value !== v) {
      const d = new Date();
      corrections.push({ tid: s.traineeId, q: a.q, from: a.value, to: v, by: "見本 一郎", time: `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` });
      a.value = v; a.method = "manual"; a.confidence = 1;
      toast(`問${a.q} を「${v === "" ? "無解答" : v}」に修正し、採点し直しました。`);
    }
    render();
  }
  if (act === "pv-all") openPreview("丸つけ済み答案・個人成績表", `全員分 ${D.printPages.length} ページ（1 人 2 ページ・名簿順）`, "両面印刷で、表が丸つけ済み答案、裏が個人成績表になります。", D.printPages.map((img, i) => ({ img, cap: `${D.trainees.filter(t => SH[t.id])[Math.floor(i / 2)].name}・${i % 2 ? "個人成績表" : "答案"}` })));
  if (act === "pv-one") {
    const tid = el.dataset.t, k = pageIndex(tid), edited = corrections.some(c => c.tid === tid);
    openPreview(`${TR[tid].name} さんの分`, "2 ページ（答案・個人成績表）", edited ? "修正を反映した答案です。成績表の画像は見本のため修正前のままです（実際のアプリでは再作成されます）。" : "1 人分だけを印刷します。", [{ html: paperSVG(SH[tid]), cap: "丸つけ済み答案" }, { img: D.printPages[k + 1], cap: "個人成績表" }]);
  }
  if (act === "pv-booklet") openPreview("問題冊子", `${D.bookletPages.length} ページ・全員共通（個人情報なし）`, "見本の画像は第3回のものです。", D.bookletPages.map(img => ({ img })));
  if (act === "pv-blank") openPreview("解答用紙", `${D.blankSheets.length} 名分・1 人 1 枚`, "氏名と QR は受講者ごとに印字されます。見本の画像は第3回のものです。", D.blankSheets.map((img, i) => ({ img, cap: D.trainees[i].name })));
  if (act === "pv-blank-one") { const i = D.trainees.findIndex(t => t.id === el.dataset.t); openPreview("解答用紙の再出力", `${D.trainees[i].name} さん・1 枚`, "欠席者の追試などに使います。", [{ img: D.blankSheets[i] }]); }
});
view.addEventListener("change", e => {
  if (e.target.id === "f-tid") { state.fixTid = e.target.value; state.fixQ = null; render(); }
  if (e.target.id === "c-n") { state.qn = e.target.value; render(); }
  if (e.target.id === "s-file" && e.target.files.length) { toast(`「${e.target.files[0].name}」を受け付けました。モックでは見本のスキャンで処理します。`); runScan(); }
});
view.addEventListener("submit", e => { e.preventDefault(); state.created = true; render(); toast("問題冊子と解答用紙を作成しました。"); });
view.addEventListener("dragover", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.add("over"); } });
view.addEventListener("dragleave", e => { const d = e.target.closest("#drop"); if (d) d.classList.remove("over"); });
view.addEventListener("drop", e => { const d = e.target.closest("#drop"); if (d) { e.preventDefault(); d.classList.remove("over"); toast("受け付けました。モックでは見本のスキャンで処理します。"); runScan(); } });
view.addEventListener("pointermove", e => {
  const p = e.target.closest(".pt");
  if (!p) { if (tip.dataset.on) { tip.style.opacity = 0; delete tip.dataset.on; } return; }
  tip.textContent = p.dataset.tip; tip.dataset.on = 1;
  tip.style.left = `${e.clientX + 14}px`; tip.style.top = `${e.clientY - 34}px`; tip.style.opacity = 1;
});

function render() {
  const h = location.hash.slice(1);
  const name = V[h] ? h : "home";
  document.querySelectorAll("#nav a").forEach(a => a.toggleAttribute("aria-current", a.getAttribute("href") === `#${name}`));
  document.querySelectorAll("#nav a[aria-current]").forEach(a => a.setAttribute("aria-current", "page"));
  view.innerHTML = V[name]();
  const t = document.getElementById("trend");
  if (t) drawTrend(t);
}
window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); });
render();
}
