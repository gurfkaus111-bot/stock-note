// 에이전트 작업실 — data/agents/<run>/ 의 진행 기록을 그림으로 (주문 기능 없음)
const STEPS = ["자료", "뉴스", "공시", "수급", "평단", "가격대", "정리"];
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const won = v => v == null ? "—" : Math.round(v).toLocaleString("ko-KR") + "원";
const pct = v => v == null ? "—" : (v > 0 ? "+" : "") + Number(v).toFixed(1) + "%";
const cls = v => v == null ? "" : v > 0 ? "up" : v < 0 ? "dn" : "";
const hm = t => t ? t.slice(11, 19) : "";
async function getJSON(p) { try { const r = await fetch(p + "?t=" + Date.now()); return r.ok ? r.json() : null; } catch { return null; } }

const st = { run: null, runInfo: null, agents: {}, timer: null, replaying: false, lastStep: {} };

function verdictClass(v) { return !v ? "" : v.includes("충족") ? "v-go" : v.includes("대기") ? "v-wait" : "v-no"; }

function drawDesks(view) {
  const { boss, agents } = view;
  const lastBoss = boss[boss.length - 1];
  $("boss-msg").textContent = lastBoss ? lastBoss.msg : "…";
  $("boss-char").parentElement.classList.toggle("working", !view.finished);
  $("floor").innerHTML = Object.values(agents).map(a => {
    const last = a.log[a.log.length - 1] || { step: "대기", msg: "" };
    const step = last.step, done = step === "완료", err = step === "오류";
    const idx = STEPS.indexOf(step);
    const state = done ? "done" : err ? "err" : step === "대기" ? "" : "working";
    const steps = STEPS.map((s, i) => `<span class="${done ? "" : i === idx ? "on" : i < idx ? "past" : ""}">${s}</span>`).join("");
    const v = done && a.card?.verdict;
    return `<div class="desk ${state}" data-t="${esc(a.ticker)}">
      ${v ? `<span class="verdict ${verdictClass(v)}">${esc(v)}</span>` : ""}
      <div class="desk-top"><div class="char">${esc(a.agent.split(" ")[0])}</div><div><div class="nm">${esc(a.name)}</div><div class="ag">${esc(a.agent)} 에이전트 · ${esc(a.ticker)}</div></div></div>
      <div class="bubble ${state === "working" ? "typing" : ""}">${done ? "✅ " : err ? "⚠️ " : ""}${esc(last.msg || "대기 중")}</div>
      <div class="steps">${steps}</div></div>`;
  }).join("");
  // 단계가 바뀐 책상에 종이 떨어뜨리기
  for (const a of Object.values(agents)) {
    const step = a.log[a.log.length - 1]?.step;
    if (st.lastStep[a.ticker] && st.lastStep[a.ticker] !== step) {
      const d = document.querySelector(`.desk[data-t="${CSS.escape(a.ticker)}"]`);
      if (d) { const p = document.createElement("div"); p.className = "paper"; p.textContent = step === "완료" ? "⭐" : "📄"; d.appendChild(p); }
    }
    st.lastStep[a.ticker] = step;
  }
  const all = [...boss.map(x => ({ ...x, who: "👔 반장" })), ...Object.values(agents).flatMap(a => a.log.map(x => ({ ...x, who: `${a.agent.split(" ")[0]} ${a.name}` })))]
    .sort((a, b) => b.t.localeCompare(a.t));
  $("feed").innerHTML = all.map(x => `<div>${hm(x.t)} <b>${esc(x.who)}</b> [${esc(x.step)}] ${esc(x.msg)}</div>`).join("");
  const ts = all.map(x => x.t);
  $("clock").textContent = ts.length ? hm(ts[0]) : "";
}

function cardHTML(a) {
  const c = a.card;
  if (!c) return "";
  const chk = (c.checklist || []).map(x => `<div class="chk"><span>${x.met === true ? "✅" : x.met === false ? "❌" : "❔"}</span><div>${esc(x.cond)}<div class="now">${esc(x.now || "")}</div></div></div>`).join("");
  const lv = (arr) => (arr || []).map(x => `<div><span class="num">${won(x.price)}</span> ${esc(x.why)}</div>`).join("") || "—";
  const p = c.plan || {};
  return `<div class="card"><h3>${esc(a.agent.split(" ")[0])} ${esc(a.name)} <span class="verdict ${verdictClass(c.verdict)}" style="font-size:12px;padding:3px 8px;border-radius:7px;background:#1e2840">${esc(c.verdict)}</span>
      <span style="font-size:12px;color:var(--muted);font-weight:400">${esc(c.ref_date || "")} 종가 ${won(c.ref_price)} 기준</span></h3>
    <div class="hl">${esc(c.headline)}</div><div class="why">${esc(c.verdict_why || "")}</div>
    <div class="sec">주가를 움직이는 주체</div>
    <div class="why"><b style="color:var(--text)">${esc(c.main_player?.who)}</b> — ${esc(c.main_player?.why)}</div>
    <table><tr><th>주체</th><th>당일 상관</th><th>근거</th></tr>${(c.relations || []).map(r => `<tr><td>${esc(r.who)}</td><td class="num">${r.corr == null ? "—" : Number(r.corr).toFixed(2)}</td><td>${esc(r.text)}</td></tr>`).join("")}</table>
    <div class="sec">추정 평단가 <span style="font-weight:400;color:var(--muted)">(순매수로 거꾸로 계산한 대략 값)</span></div>
    <table><tr><th>주체</th><th>추정 평단</th><th>지금 가격</th><th>뜻</th></tr>${(c.avg_costs || []).map(r => `<tr><td>${esc(r.who)}</td><td class="num">${won(r.price)}</td><td class="num ${cls(r.vs_now)}">${pct(r.vs_now)}</td><td>${esc(r.text)}</td></tr>`).join("")}</table>
    <div class="sec">가격대</div>
    <div class="grid2"><div class="box"><b>받쳐 줄 자리 (지지)</b>${lv(c.levels?.support)}</div><div class="box"><b>막힐 자리 (저항)</b>${lv(c.levels?.resistance)}</div></div>
    <div class="sec">매매 계획 (조건)</div>
    <div class="grid2">
      <div class="box"><b>들어갈 자리</b>${esc(p.entry_zone || "—")}<ul>${(p.entry_when || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div class="box"><b>손절 · 익절</b>손절: ${esc(p.stop || "—")}<ul>${(p.take_profit || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    </div>
    ${p.sell_advice ? `<div class="box" style="margin-top:10px"><b>보유 중이라면 (매도 판단)</b>${esc(p.sell_advice)}</div>` : ""}
    <div class="sec">오늘 점검</div>${chk || "—"}
    <div class="sec">재료</div><div class="why">뉴스: ${esc(c.news_summary || "—")}<br>공시: ${esc(c.disclosure_summary || "공시 자료 없음")}</div>
    ${c.changes ? `<div class="sec">메모와 달라진 점</div><div class="why">${esc(c.changes)}</div>` : ""}
    <div class="sec">위험</div><ul>${(c.risks || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
}
function drawCards(view) {
  const done = Object.values(view.agents).filter(a => a.card && a.log.some(x => x.step === "완료"));
  $("cards").innerHTML = (view.summary ? `<div class="card"><h3>👔 반장 정리</h3><div class="why" style="margin-top:6px">${esc(view.summary)}</div></div>` : "") + done.map(cardHTML).join("");
}

async function loadRun(run) {
  const base = `../data/agents/${run}/`;
  const info = await getJSON(base + "run.json");
  if (!info) return null;
  const agents = {};
  await Promise.all(info.tickers.map(async t => { const a = await getJSON(base + t + ".json"); if (a) agents[t] = a; }));
  return { info, agents };
}
function fullView(d) { return { boss: d.info.boss.log, agents: d.agents, finished: !!d.info.finished, summary: d.info.summary }; }

async function refresh() {
  if (st.replaying) return;
  const d = await loadRun(st.run);
  if (!d) return;
  st.data = d;
  const live = !d.info.finished;
  $("mode").textContent = live ? "실시간" : "끝남";
  $("mode").className = "mode " + (live ? "live" : "");
  $("replay").style.display = live ? "none" : "";
  const v = fullView(d);
  drawDesks(v); drawCards(v);
  clearTimeout(st.timer);
  if (live) st.timer = setTimeout(refresh, 2000);
}

// 다시보기: 기록을 시간 순서로 한 줄씩 다시 그린다
async function replay() {
  if (!st.data || st.replaying) return;
  st.replaying = true; st.lastStep = {};
  $("mode").textContent = "다시보기"; $("mode").className = "mode live";
  const d = st.data;
  const events = [...d.info.boss.log.map(x => ({ ...x, who: "boss" })), ...Object.values(d.agents).flatMap(a => a.log.map(x => ({ ...x, who: a.ticker })))]
    .sort((a, b) => a.t.localeCompare(b.t));
  const view = { boss: [], finished: false, summary: null, agents: Object.fromEntries(Object.values(d.agents).map(a => [a.ticker, { ...a, log: [] }])) };
  for (const e of events) {
    if (e.who === "boss") view.boss.push(e); else view.agents[e.who].log.push(e);
    drawDesks(view); drawCards(view);
    await new Promise(r => setTimeout(r, 650));
  }
  st.replaying = false;
  refresh();
}

(async function init() {
  const idx = await getJSON("../data/agents/index.json");
  const runs = (idx?.runs || []).slice().reverse();
  if (!runs.length) {
    $("floor").innerHTML = `<div class="empty">아직 분석 기록이 없어요. 집 PC 클로드코드에 "비나텍, 대한광통신 단타 분석해줘"처럼 말하면 에이전트들이 여기서 일해요.</div>`;
    $("replay").style.display = "none"; return;
  }
  const want = new URLSearchParams(location.search).get("run");
  st.run = runs.find(r => r.run === want)?.run || runs[0].run;
  const label = r => `${r.run.slice(4, 6)}/${r.run.slice(6, 8)} ${r.run.slice(9, 11)}:${r.run.slice(11, 13)} · ${r.names.join(", ")}`;
  $("run-pick").innerHTML = runs.map(r => `<option value="${esc(r.run)}" ${r.run === st.run ? "selected" : ""}>${esc(label(r))}</option>`).join("");
  $("run-pick").onchange = e => { st.run = e.target.value; st.lastStep = {}; refresh(); };
  $("replay").onclick = replay;
  await refresh();
})();
