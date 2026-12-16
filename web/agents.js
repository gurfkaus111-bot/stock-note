// 단타 분석실 — data/agents/<run>/ 의 진행 기록을 픽셀 사무실로 그린다 (주문 기능 없음)
const STEPS = ["자료", "뉴스", "공시", "수급", "평단", "가격대", "정리"];
const SCREEN = { 대기: "💤", 자료: "📊", 뉴스: "📰", 공시: "📑", 수급: "💹", 평단: "🧮", 가격대: "📐", 정리: "✍️", 완료: "✅", 오류: "⚠️" };
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const won = v => v == null ? "—" : Math.round(v).toLocaleString("ko-KR") + "원";
const pct = v => v == null ? "—" : (v > 0 ? "+" : "") + Number(v).toFixed(1) + "%";
const cls = v => v == null ? "" : v > 0 ? "up" : v < 0 ? "dn" : "";
const hm = t => t ? t.slice(11, 19) : "";
async function getJSON(p) { try { const r = await fetch(p + "?t=" + Date.now()); return r.ok ? r.json() : null; } catch { return null; } }

// ── 픽셀 캐릭터 (12×13 칸) ─────────────────────────────
const SPRITE = [
  "...hhhhhh...",
  "..hhhhhhhh..",
  "..hssssssh..",
  "..sesssses..",
  "..ssssssss..",
  "...ssmmss...",
  "....ssss....",
  "..cccttccc..",
  ".ccccttcccc.",
  ".ccccttcccc.",
  "sccccttcccs.",
  "s.cccccccc.s",
  "..cccccccc..",
];
const LOOKS = [  // 머리, 옷, 넥타이
  ["#3b2a20", "#3182f6", "#ffffff"], ["#c8702a", "#00a661", "#ffffff"], ["#1f1f24", "#ff8a00", "#fff3d6"],
  ["#7a4b2a", "#8b5cf6", "#ffffff"], ["#e6c35c", "#e5487a", "#ffffff"], ["#2b2b2b", "#0bb5c9", "#ffffff"],
  ["#5a3825", "#4e5968", "#ffd400"], ["#a33b2b", "#2f6b4f", "#ffffff"],
];
const NICK = ["하나", "두리", "세나", "네오", "다온", "여름", "일호", "팔봉"];
function sprite([hair, shirt, tie]) {
  const col = { h: hair, s: "#f6d2ad", e: "#2b2b2b", m: "#c0675a", c: shirt, t: tie };
  let r = "";
  SPRITE.forEach((row, y) => [...row].forEach((ch, x) => { if (col[ch]) r += `<rect x="${x}" y="${y}" width="1" height="1" fill="${col[ch]}"/>`; }));
  return `<svg class="man" viewBox="0 0 12 13" shape-rendering="crispEdges">${r}</svg>`;
}
const BOSS_LOOK = ["#2b2b2b", "#3a4252", "#f04452"];

const st = { run: null, data: null, timer: null, replaying: false, lastStep: {}, tab: "전체", seen: new Set() };
// 종목코드가 숫자처럼 보여 객체 순서가 바뀌므로, 분석 시작 때 정한 순서대로
const listOf = view => (view.order || Object.keys(view.agents)).map(t => view.agents[t]).filter(Boolean);
const verdictClass = v => !v ? "" : v.includes("충족") ? "v-go" : v.includes("대기") ? "v-wait" : "v-no";

function deskHTML({ id, look, name, sub, log, verdict, pm }) {
  const last = log[log.length - 1] || { step: "대기", msg: "대기 중" };
  const step = last.step;
  const state = step === "완료" ? "done" : step === "오류" ? "err" : step === "대기" ? "" : "typing";
  return `<div class="agent ${pm ? "pm" : ""} ${state}" data-id="${esc(id)}">
    <div class="bubble"><span class="stp">${esc(step)}</span><span class="msg">${esc(last.msg)}</span></div>
    <div class="scene">${sprite(look)}<div class="tbl"></div><div class="leg l"></div><div class="leg r"></div>
      <div class="kb"></div><div class="mon"><div class="scr">${SCREEN[step] || "💻"}</div></div><div class="lamp"></div></div>
    <div class="plate">${esc(name)}<small>${esc(sub)}</small></div>
    ${verdict ? `<span class="verdict ${verdictClass(verdict)}">${esc(verdict)}</span><span class="tap">눌러서 결과 보기 ›</span>` : ""}</div>`;
}

function draw(view) {
  st.view = view;
  const agents = listOf(view);
  // 반장
  $("pm").innerHTML = deskHTML({ id: "boss", look: BOSS_LOOK, name: "반장 (PM)", sub: "지금 대화하는 Claude", log: view.boss, pm: true });
  // 종목 담당
  $("desks").innerHTML = agents.map((a, i) => {
    const done = a.log.some(x => x.step === "완료");
    return deskHTML({ id: a.ticker, look: LOOKS[i % LOOKS.length], name: `${a.name} 담당`, sub: `${NICK[i % NICK.length]} · ${a.ticker === "sector" ? "섹터 전체" : a.ticker}`, log: a.log.length ? a.log : [{ step: "대기", msg: "출근 전" }], verdict: done && a.card?.verdict });
  }).join("");
  document.querySelectorAll(".agent[data-id]").forEach(e => e.onclick = () => document.getElementById("card-" + e.dataset.id)?.scrollIntoView({ behavior: "smooth" }));
  // 단계가 바뀌면 서류가 떨어지는 효과
  for (const a of [{ ticker: "boss", log: view.boss }, ...agents]) {
    const step = a.log[a.log.length - 1]?.step;
    if (st.lastStep[a.ticker] && st.lastStep[a.ticker] !== step) {
      const d = document.querySelector(`.agent[data-id="${CSS.escape(a.ticker)}"] .scene`);
      if (d) { const p = document.createElement("div"); p.className = "paper"; p.textContent = step === "완료" ? "⭐" : "📄"; d.appendChild(p); }
    }
    st.lastStep[a.ticker] = step;
  }
  const doneN = agents.filter(a => a.log.some(x => x.step === "완료")).length;
  $("prog").textContent = `진행 ${doneN}/${agents.length}`;
  $("sign").textContent = view.team ? `${view.team} · ${agents.length}명` : `오늘의 분석 · ${agents.map(a => a.name).join(" · ")}`;
  drawFeed(view);
  drawCards(view);
}

const COLORS = ["#3182f6", "#00a661", "#ff8a00", "#8b5cf6", "#e5487a", "#0bb5c9", "#4e5968", "#2f6b4f"];
function drawFeed(view) {
  const agents = listOf(view);
  const tabs = ["전체", ...agents.map(a => a.name)];
  if (!tabs.includes(st.tab)) st.tab = "전체";
  $("con-tabs").innerHTML = tabs.map(t => `<span class="${t === st.tab ? "on" : ""}">${esc(t)}</span>`).join("");
  document.querySelectorAll("#con-tabs span").forEach(e => e.onclick = () => { st.tab = e.textContent; drawFeed(view); });
  const rows = [...view.boss.map(x => ({ ...x, who: "반장", col: "#f04452", name: "전체" })),
    ...agents.flatMap((a, i) => a.log.map(x => ({ ...x, who: `${NICK[i % NICK.length]}·${a.name}`, col: COLORS[i % COLORS.length], name: a.name })))]
    .filter(x => st.tab === "전체" || x.name === st.tab).sort((a, b) => a.t.localeCompare(b.t));
  const body = $("feed"), stick = body.scrollTop + body.clientHeight >= body.scrollHeight - 30;
  const RECENT = 6;
  body.innerHTML = rows.map((x, i) => {
    const k = x.t + x.who + x.msg, isNew = !st.seen.has(k);
    st.seen.add(k);
    return `<div class="msg-row ${isNew ? "new" : ""} ${i < rows.length - RECENT ? "old" : ""}"><span class="t">${hm(x.t)}</span><span class="who" style="background:${x.col}">${esc(x.who)}</span><span class="st">[${esc(x.step)}]</span>${esc(x.msg)}</div>`;
  }).join("");
  if (stick) body.scrollTop = body.scrollHeight;
  const more = $("con-more"), all = $("top-chat").classList.contains("all");
  more.hidden = rows.length <= RECENT || !matchMedia("(max-width:600px)").matches;
  more.textContent = all ? "최근 대화만 보기 ▴" : `대화 전체 보기 (${rows.length}줄) ▾`;
  const ts = rows.map(x => x.t);
  if (ts.length) $("clock").textContent = hm(ts[ts.length - 1]);
}

// ── 결과 카드 (읽기 쉽게: 한눈에 → 가격 사다리 → 점검 → 주체 → 접힌 자세히) ──
const KIND = { stop: ["손절", "k-stop"], entry: ["진입", "k-entry"], target: ["익절", "k-target"], watch: ["참고", "k-watch"] };
const fmt = v => Math.round(v).toLocaleString("ko-KR");
function ladderHTML(c) {
  const now = c.ref_price, rows = (c.ladder || []).map(x => ({ ...x, top: Math.max(x.price, x.price2 ?? x.price) }));
  if (!rows.length || !now) return "";
  rows.push({ now: true, price: now, top: now, label: "지금 (기준 종가)" });
  rows.sort((a, b) => b.top - a.top);
  const dist = (p) => { const d = (p / now - 1) * 100; return `${d > 0 ? "+" : ""}${d.toFixed(0)}%`; };
  return `<div class="ladder">${rows.map(r => {
    if (r.now) return `<div class="lrow now"><span class="lp">▶ ${fmt(r.price)}</span><span class="ll">${esc(r.label)}</span><span class="ld"></span></div>`;
    const [kname, kc] = KIND[r.kind] || KIND.watch;
    const price = r.price2 != null ? `${fmt(Math.max(r.price, r.price2))}~${fmt(Math.min(r.price, r.price2))}` : fmt(r.price);
    const d = r.price2 != null ? `${dist(Math.max(r.price, r.price2))} ~ ${dist(Math.min(r.price, r.price2))}` : dist(r.price);
    return `<div class="lrow ${kc}"><span class="lp">${price}</span><span class="ll"><i>${kname}</i>${esc(r.label)}</span><span class="ld">${d}</span></div>`;
  }).join("")}</div>`;
}
const strength = v => {
  if (v == null) return ["—", ""];
  const a = Math.abs(v), n = a >= 0.45 ? 3 : a >= 0.3 ? 2 : a >= 0.15 ? 1 : 0;
  const word = v < -0.15 ? "반대로 움직임" : ["거의 무관", "약하게 같이", "꽤 같이", "강하게 같이"][n];
  return [`<span class="dots">${"●".repeat(n)}${"○".repeat(3 - n)}</span>`, word];
};
// 이 종목에서 과거 1년 동안 어떤 진입법이 통했나 (3일 안에 익절선·손절선 중 먼저 닿은 횟수)
const SETUP_NAME = { "눌림반등_20일선": "20일선 눌림 반등", "눌림반등_20일선+주인공매수": "20일선 눌림 + 주인공 매수",
  "5일선지지": "5일선 지지", "돌파": "거래량 돌파", "돌파+주인공매수": "돌파 + 주인공 매수" };
function setupsHTML(c) {
  const rows = (c.setups || []).filter(x => x.n);
  if (!rows.length) return "";
  const bar = (t) => { const [a, b] = String(t || "0/0").split("/").map(Number); return b ? a / b : 0; };
  return `<div class="sec">어떤 진입법이 통했나 <small>과거 1년 · 3일 안에 익절선(+1.5×ATR)이 먼저 vs 손절선(−1×ATR)이 먼저</small></div>
    <div class="setups">${rows.map(x => `<div class="su ${x.pick ? "pick" : ""} ${x.today ? "today" : ""}">
      <div class="sn2">${x.pick ? "⭐ " : ""}${esc(SETUP_NAME[x.name] || x.name)}${x.today ? ' <em>오늘 신호!</em>' : ""}</div>
      <div class="sbar"><span class="g" style="width:${bar(x.tgt) * 100}%"></span><span class="r" style="width:${bar(x.stop) * 100}%"></span></div>
      <div class="sv"><b class="up">익절 ${esc(x.tgt)}</b> · <b class="dn">손절 ${esc(x.stop)}</b> · 평균 <b class="${cls(x.avg)}">${pct(x.avg)}</b>${x.n < 5 ? ' · <span class="few">표본 적음</span>' : ""}</div>
      ${x.note ? `<div class="snote">${esc(x.note)}</div>` : ""}</div>`).join("")}</div>`;
}
// 섹터 담당 카드: 재료 → 대장·후발 → 일정 → 시나리오 → 단타 vs 보유
function sectorHTML(a, i) {
  const c = a.card;
  const li = xs => (xs || []).map(x => `<li>${esc(x)}</li>`).join("");
  const drv = (c.drivers || []).map(d => `<div class="drv"><div class="dh"><b>${esc(d.title)}</b><span class="tag ${d.kind === "앞으로" ? "fut" : ""}">${esc(d.kind || "")}</span><span class="tag">${esc(d.sure || "")}</span><span class="dd">${esc(d.date || "")}</span></div><div class="dt">${esc(d.text)}</div></div>`).join("");
  const rank = (c.ranking || []).map(r => `<tr><td><b>${esc(r.name)}</b></td><td><span class="role">${esc(r.role)}</span></td><td class="num ${cls(r.chg20)}">${pct(r.chg20)}</td><td>${esc(r.flow || "")}</td></tr><tr class="sub"><td colspan="4">${esc(r.why || "")}</td></tr>`).join("");
  const cal = (c.calendar || []).map(x => `<tr><td class="num">${esc(x.date)}</td><td>${esc(x.event)}</td></tr>`).join("");
  const sc = (c.scenarios || []).map(x => `<div class="box"><b>${esc(x.name)}</b>${esc(x.cond)} → ${esc(x.what)}${x.watch ? `<div class="how">👀 ${esc(x.watch)}</div>` : ""}</div>`).join("");
  return `<div class="card sector" id="card-sector">
    <h3>${sprite(LOOKS[i % LOOKS.length]).replace('class="man"', 'width="22" height="24"')} ${i + 1}. ${esc(a.name)} <span class="verdict v-wait">섹터</span><span class="ref">${esc(NICK[i % NICK.length])} 작성</span></h3>
    <div class="glance"><div class="one">${esc(c.one_liner || c.headline)}</div><ul>${li(c.key_points)}</ul></div>
    ${drv ? `<div class="sec">왜 움직이나 (재료)</div><div class="drvs">${drv}</div>` : ""}
    ${rank ? `<div class="sec">누가 대장이고 누가 따라가나 <small>최근 20일 등락</small></div><table>${rank}</table>` : ""}
    ${c.flows ? `<div class="sec">섹터 수급</div><div class="why">${esc(c.flows)}</div>` : ""}
    ${c.short_vs_hold ? `<div class="sec">며칠 단타 vs 한두 달 보유</div><div class="box">${esc(c.short_vs_hold)}</div>` : ""}
    <details><summary>시나리오 (${(c.scenarios || []).length})</summary>${sc}</details>
    ${cal ? `<details><summary>앞으로 일정 (${(c.calendar || []).length})</summary><table>${cal}</table></details>` : ""}
    <details><summary>위험</summary><ul class="chg">${li(c.risks)}</ul></details>
  </div>`;
}
function cardHTML(a, i) {
  const c = a.card, p = c.plan || {};
  const chks = c.checklist || [], met = chks.filter(x => x.met === true).length;
  const chk = chks.map(x => `<div class="chk ${x.met === true ? "ok" : x.met === false ? "no" : ""}"><span class="ic">${x.met === true ? "✅" : x.met === false ? "❌" : "❔"}</span><div>${esc(x.cond)}<div class="now">${esc(x.now || "")}</div></div></div>`).join("");
  const rel = (c.relations || []).map(r => { const [d, w] = strength(r.corr); return `<div class="rel"><b>${esc(r.who)}</b>${d}<span class="rw">${esc(w)}</span><div class="rt">${esc(r.text)}</div></div>`; }).join("");
  const avg = (c.avg_costs || []).map(r => `<tr><td>${esc(r.who)}</td><td class="num">${won(r.price)}</td><td class="num ${cls(r.vs_now)}">${r.vs_now == null ? "—" : `지금이 ${pct(r.vs_now)}`}</td></tr><tr class="sub"><td colspan="3">${esc(r.text)}</td></tr>`).join("");
  const changes = Array.isArray(c.changes) ? c.changes : c.changes ? [c.changes] : [];
  return `<div class="card" id="card-${esc(a.ticker)}">
    <h3>${sprite(LOOKS[i % LOOKS.length]).replace('class="man"', 'width="22" height="24"')} ${i + 1}. ${esc(a.name)} <span class="verdict ${verdictClass(c.verdict)}">${esc(c.verdict)}</span>
      <span class="ref">${esc(NICK[i % NICK.length])} 작성 · ${esc(c.ref_date || "")} 종가 ${won(c.ref_price)}</span></h3>
    <div class="glance"><div class="one">${esc(c.one_liner || c.headline)}</div>
      ${(c.key_points || []).length ? `<ul>${c.key_points.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : `<div class="why">${esc(c.verdict_why || "")}</div>`}</div>
    ${holdHTML(a)}
    ${c.signal ? `<div class="sig">🔔 <b>${esc(SETUP_NAME[c.signal.setup] || c.signal.setup)}</b> 신호 (${esc(c.signal.date)} 종가 ${won(c.signal.price)}) · 과거 1년 ${esc(c.signal.past)}<div class="how">${esc(c.signal.rule)}</div></div>` : ""}
    ${(c.cautions || []).length ? `<div class="caut"><b>⚠️ 주의</b><ul>${c.cautions.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    ${ladderHTML(c) ? `<div class="sec">가격 사다리 <small>위에서부터 높은 가격 · 오른쪽은 지금 가격과의 거리</small></div>${ladderHTML(c)}` : ""}
    ${setupsHTML(c)}
    <div class="sec">오늘 점검 <small>${met}/${chks.length} 충족</small></div>${chk || "—"}
    <div class="sec">누가 주가를 움직이나</div>
    <div class="mainp">주인공: <b>${esc(c.main_player?.who)}</b> <span>${esc(c.main_player?.why)}</span></div>
    <div class="rels">${rel}</div>
    <details><summary>들어갈 조건 · 손절 · 익절 (원문)</summary>
      <div class="box"><b>들어갈 자리</b>${esc(p.entry_zone || "—")}${p.entry_how ? `<p class="how">🕘 ${esc(p.entry_how)}</p>` : ""}<ul>${(p.entry_when || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div class="box"><b>손절</b>${esc(p.stop || "—")}</div>
      <div class="box"><b>익절</b><ul>${(p.take_profit || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
      ${p.sell_advice ? `<div class="box"><b>보유 중이라면</b>${esc(p.sell_advice)}</div>` : ""}</details>
    <details><summary>추정 평단가 (${(c.avg_costs || []).length}개 주체)</summary><div class="hint">순매수로 거꾸로 계산한 대략 값이에요. 실제 평단과 다를 수 있어요.</div><table>${avg}</table></details>
    <details><summary>재료 · 위험</summary>
      <div class="box"><b>뉴스</b>${esc(c.news_summary || "—")}</div>
      <div class="box"><b>공시</b>${esc(c.disclosure_summary || "공시 자료 없음")}</div>
      <div class="box"><b>위험</b><ul>${(c.risks || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div></details>
    ${changes.length ? `<details><summary>메모와 달라진 점 (${changes.length})</summary><ul class="chg">${changes.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
  </div>`;
}
function drawCards(view) {
  const agents = listOf(view);
  const done = agents.map((a, i) => [a, i]).filter(([a]) => a.card && a.log.some(x => x.step === "완료"));
  let s = "";
  if (done.length) {
    s = `<div class="card sum"><h3>${sprite(BOSS_LOOK).replace('class="man"', 'width="22" height="24"')} 반장 정리 <span class="ref">누르면 그 종목 카드로</span></h3>
      ${view.summary ? `<div class="total">${esc(view.summary)}</div>` : ""}
      <details class="legend"><summary>판정 뜻</summary><ul>
        <li><b class="v-go">진입 조건 충족</b> 1년간 통한 진입법의 신호가 오늘 켜짐 → 다음날 프리·시초가(또는 장중 눌림) 기준. 성적표로 채점</li>
        <li><b class="v-wait">대기</b> 통한 진입법이 있는데 오늘은 신호가 안 켜짐</li>
        <li><b class="v-wait">대기 (급등일)</b> '5일선지지' 신호가 켜졌지만 그날 +15%↑ 또는 5일선보다 15%↑ 위라 뺌 (따로 채점)</li>
        <li><b class="v-no">관망</b> 1년 성적으로 통한 진입법이 없음</li>
        <li>판정은 신호대로 기계적으로 정해요. 에이전트의 걱정은 카드의 ⚠️ 주의 칸에 있어요</li>
        <li><b class="v-no">계획 폐기</b> 메모에 정한 손절선·박스가 깨짐</li></ul></details>
      <div class="srows">${done.map(([a, i]) => {
        const c = a.card, ch = c.checklist || [];
        if (a.ticker === "sector") return `<a class="srow sec-row" href="#card-sector"><span class="sn">${i + 1}. ${esc(a.name)}</span><span class="verdict v-wait">섹터</span>
          <span class="so">${esc(c.one_liner || c.headline)}</span><span class="sm">대장·재료·일정 보기 ›</span></a>`;
        return `<a class="srow" href="#card-${esc(a.ticker)}"><span class="sn">${i + 1}. ${esc(a.name)}</span><span class="verdict ${verdictClass(c.verdict)}">${esc(c.verdict)}</span>
          <span class="so">${esc(c.one_liner || c.headline)}</span><span class="sm">${won(c.ref_price)} · 점검 ${ch.filter(x => x.met === true).length}/${ch.length}</span></a>`;
      }).join("")}</div></div>`;
  }
  const html = done.map(([a, i]) => a.ticker === "sector" ? sectorHTML(a, i) : cardHTML(a, i)).join("");
  if (s + html === st.cardsHTML) return;          // 바뀐 게 없으면 그대로 (펼친 칸·스크롤 유지)
  const opened = new Set([...document.querySelectorAll("#cards details[open]")].map(d => d.dataset.k));
  st.cardsHTML = s + html;
  $("summary").innerHTML = scoreHTML() + s;
  $("cards").innerHTML = html;
  document.querySelectorAll("#cards .card").forEach(card => card.querySelectorAll("details").forEach((d, j) => {
    d.dataset.k = card.id + ":" + j;
    if (opened.has(d.dataset.k) || st.openAll) d.open = true;
  }));
  $("card-tools").hidden = !done.length;
  $("open-all").textContent = st.openAll ? "자세히 모두 접기" : "자세히 모두 펼치기";
}

async function loadRun(run) {
  const base = `../data/agents/${run}/`;
  const info = await getJSON(base + "run.json");
  if (!info) return null;
  const agents = {};
  for (const t of info.tickers) { const a = await getJSON(base + t + ".json"); if (a) agents[t] = a; }
  return { info, agents };
}
async function refresh() {
  if (st.replaying) return;
  const d = await loadRun(st.run);
  if (!d) return;
  st.data = d;
  const live = !d.info.finished;
  $("mode").textContent = live ? "실시간" : "끝남";
  $("mode").className = "chip mode " + (live ? "live" : "");
  $("replay").style.display = live ? "none" : "";
  draw({ boss: d.info.boss.log, agents: d.agents, order: d.info.tickers, summary: d.info.summary, team: d.info.team });
  clearTimeout(st.timer);
  if (live) st.timer = setTimeout(refresh, 2000);
}
// 다시보기: 기록을 시간 순서대로 한 줄씩 다시 그린다
async function replay() {
  if (!st.data || st.replaying) return;
  st.replaying = true; st.lastStep = {}; st.seen = new Set();
  $("mode").textContent = "다시보기"; $("mode").className = "chip mode live";
  $("replay").style.display = "none";
  $("top-room").scrollIntoView({ behavior: "smooth" });
  const d = st.data;
  const events = [...d.info.boss.log.map(x => ({ ...x, who: "boss" })), ...Object.values(d.agents).flatMap(a => a.log.map(x => ({ ...x, who: a.ticker })))]
    .sort((a, b) => a.t.localeCompare(b.t));
  const view = { boss: [], summary: null, order: d.info.tickers, team: d.info.team, agents: Object.fromEntries(Object.values(d.agents).map(a => [a.ticker, { ...a, log: [] }])) };
  for (const e of events) {
    if (e.who === "boss") view.boss.push(e); else view.agents[e.who].log.push(e);
    if (e.who === "boss" && e.step === "완료") view.summary = d.info.summary;
    draw(view);
    await new Promise(r => setTimeout(r, 900));
  }
  st.replaying = false;
  refresh();
}
async function drawTape(tickers) {
  const lt = await getJSON("../data/latest.json");
  if (!lt) return;
  const want = new Set([...(tickers || []), ...(lt.watchlist || [])]);
  const items = lt.stocks.filter(s => want.has(s.ticker) && s.stats).map(s =>
    `<span>${esc(s.name)} <b>${s.market === "US" ? "$" + s.stats.price.toFixed(2) : Math.round(s.stats.price).toLocaleString("ko-KR")}</b> <b class="${cls(s.stats.chg)}">${pct(s.stats.chg)}</b></span>`).join("");
  $("tape").innerHTML = items + items;
}

(async function init() {
  const idx = await getJSON("../data/agents/index.json");
  const runs = (idx?.runs || []).slice().reverse();
  if (!runs.length) {
    $("desks").innerHTML = `<div class="empty">아직 분석 기록이 없어요. 집 PC 클로드코드에 "비나텍, 대한광통신 단타 분석해줘"처럼 말하면 담당 에이전트들이 여기 출근해서 일해요.</div>`;
    $("replay").style.display = "none"; drawTape([]); setupUI(); return;
  }
  const want = new URLSearchParams(location.search).get("run");
  st.run = runs.find(r => r.run === want)?.run || runs[0].run;
  const label = r => `${r.run.slice(4, 6)}/${r.run.slice(6, 8)} ${r.run.slice(9, 11)}:${r.run.slice(11, 13)} · ${r.team ? `${r.team} (${r.names.length}명)` : r.names.length > 2 ? `${r.names[0]} 외 ${r.names.length - 1}종목` : r.names.join(", ")}`;
  $("run-pick").innerHTML = runs.map(r => `<option value="${esc(r.run)}" ${r.run === st.run ? "selected" : ""}>${esc(label(r))}</option>`).join("");
  $("run-pick").onchange = e => {
    st.run = e.target.value; st.lastStep = {}; st.seen = new Set(); st.cardsHTML = null;
    history.replaceState(null, "", "?run=" + st.run);   // 새로고침해도 같은 분석
    refresh();
  };
  setupUI();
  $("replay").onclick = replay;
  drawTape(runs[0].tickers);
  await refresh();
})();

// ── 편의 기능: 바로가기, 맨 위로, 대화 전체 보기, 자세히 모두 펼치기 ──
function setupUI() {
  document.querySelectorAll(".jump a").forEach(a => a.onclick = e => {
    e.preventDefault();
    const t = document.querySelector(a.getAttribute("href"));
    (t && t.innerHTML.trim() ? t : $("cards"))?.scrollIntoView({ behavior: "smooth" });
  });
  $("to-top").onclick = e => { e.preventDefault(); window.scrollTo({ top: 0, behavior: "smooth" }); };
  $("con-more").onclick = () => { $("top-chat").classList.toggle("all"); if (st.data) drawFeed(st.view); };
  $("open-all").onclick = () => {
    st.openAll = !st.openAll;
    document.querySelectorAll("#cards details").forEach(d => d.open = st.openAll);
    $("open-all").textContent = st.openAll ? "자세히 모두 접기" : "자세히 모두 펼치기";
  };
  const marks = [["room", $("top-room")], ["chat", $("top-chat")], ["res", document.querySelector(".results")]];
  const onScroll = () => {
    $("to-top").classList.toggle("show", scrollY > 500);
    let cur = "room";
    for (const [k, el] of marks) if (el.getBoundingClientRect().top < 160) cur = k;
    document.querySelectorAll(".jump a").forEach(a => a.classList.toggle("on", a.dataset.go === cur));
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();
}

// ── 신호 성적표 (data/agents/score.json, score_signals.py 가 만듦) ──
let SCORE = null;
const ST_CLS = { 익절: "up", 손절: "dn", 시간: "", 진행중: "" };
// 접힌 상태가 기본. 누르면 펼쳐지고, 신호 한 줄을 다시 누르면 그 신호의 가격·주의·원인이 보인다.
// 2초마다 다시 그려도 펼친 칸이 닫히지 않게 열린 칸을 기억한다.
const SCORE_OPEN = new Set();
function scoreToggle(el) { el.open ? SCORE_OPEN.add(el.dataset.k) : SCORE_OPEN.delete(el.dataset.k); }
const won0 = v => v == null ? "—" : Math.round(v).toLocaleString("ko-KR") + "원";
function scoreItem(x) {
  const k = "sig:" + x.id, end = x.status !== "진행중";
  const kv = [
    ["산 값", x.entry != null ? `${won0(x.entry)} <span class="sub2">(갭 ${pct(x["gap%"])})</span>` : `<span class="sub2">${esc(x.why_wait || "다음날 시가 기다리는 중")}</span>`],
    ["익절선", won0(x.tgt_px)], ["손절선", won0(x.stop_px)],
    ["3일 안 최고·최저", x["hi%"] != null ? `<span class="up">${pct(x["hi%"])}</span> / <span class="dn">${pct(x["lo%"])}</span>` : "—"],
    ["지난 1년", esc(x.past || "—")],
  ].map(([a, b]) => `<div><span>${a}</span><b>${b}</b></div>`).join("");
  return `<details class="sig-it" data-k="${esc(k)}" ontoggle="scoreToggle(this)" ${SCORE_OPEN.has(k) ? "open" : ""}>
    <summary><span class="d">${esc(x.date.slice(5).replace("-", "/"))}</span><span class="n"><b>${esc(x.name)}</b> <span class="sub2">${esc(SETUP_NAME[x.setup] || x.setup)}</span></span>
      <span class="st ${ST_CLS[x.status] || ""}">${esc(x.status)}${!end && x.days ? ` ${x.days}일째` : ""}</span><span class="r ${cls(x["ret%"])}">${x["ret%"] == null ? "—" : pct(x["ret%"])}</span></summary>
    <div class="sig-body"><div class="kv">${kv}</div>
      ${x.cause ? `<div class="cause">🔍 <b>원인</b> ${esc(x.cause.text)}</div>` : ""}
      ${(x.cautions || []).length ? `<div class="sub2" style="margin-top:6px">분석 때 적어 둔 걱정</div><ul>${x.cautions.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
    </div></details>`;
}
function scoreHTML() {
  if (!SCORE || !(SCORE.signals || []).length) return "";
  const m = SCORE.summary || {}, all = SCORE.signals;
  const going = all.filter(x => x.status === "진행중"), done = all.filter(x => x.status !== "진행중");
  const group = (t, xs) => xs.length ? `<div class="sig-g">${t} <span class="sub2">${xs.length}개</span></div>${xs.map(scoreItem).join("")}` : "";
  return `<details class="card score" data-k="score" ontoggle="scoreToggle(this)" ${SCORE_OPEN.has("score") ? "open" : ""}>
    <summary><h3>📊 신호 성적표</h3>
      <div class="total">끝난 ${m.끝남 || 0}번 → <b class="up">익절 ${m.익절 || 0}</b> · <b class="dn">손절 ${m.손절 || 0}</b> · 시간 ${m.시간 || 0}${m["평균%"] != null ? ` · 평균 <b class="${cls(m["평균%"])}">${pct(m["평균%"])}</b>` : ""} · 진행 중 ${going.length}</div>
      <span class="more">눌러서 자세히</span></summary>
    <div class="sub2" style="margin:6px 0 2px">다음날 시가에 샀다고 보고 3거래일 동안 익절선(+1.5×ATR)·손절선(−1×ATR) 중 먼저 닿은 쪽으로 채점 · ${esc(SCORE.updated || "")}. 종목을 누르면 가격·걱정·원인이 보여요.</div>
    ${group("⏳ 진행 중", going)}${group("✅ 끝남", done)}</details>`;
}
getJSON("../data/agents/score.json").then(d => { SCORE = d; st.cardsHTML = null; if (st.view) drawCards(st.view); });

// ── 내 보유 (data/holdings.json, 사용자가 공개 허락) ──
let HOLD = null;
function holdHTML(a) {
  const h = HOLD?.stocks?.[a.ticker], c = a.card || {};
  if (!h) return "";
  const now = c.ref_price, r = now ? (now / h.avg - 1) * 100 : null;
  const q = h.qty || 0;  // 수량을 모르면 평단·수익률만 보여 준다
  const pl = now && q ? (now - h.avg) * q : null;
  return `<div class="hold">💼 <b>내 보유</b> 평단 ${won(h.avg)}${q ? ` × ${q.toLocaleString("ko-KR")}주 = ${won(h.avg * q)}` : ""}
    ${now ? `<div class="how">${esc(c.ref_date || "")} 종가 ${won(now)} 기준 <b class="${cls(r)}">${pct(r)}</b>${pl != null ? ` (${pl > 0 ? "+" : ""}${won(pl)})` : ""} · ${esc(h.since)}부터 보유</div>` : ""}</div>`;
}
getJSON("../data/holdings.json").then(d => { HOLD = d; st.cardsHTML = null; if (st.view) drawCards(st.view); });
