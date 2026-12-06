// 내 주식 노트 — data/*.json 을 읽어 그리기만 한다 (주문 기능 없음)
const SLOT_ORDER = [["us", "07:00 미국장"], ["mid", "10:30 한국장"], ["close", "18:00 마감"]];
const state = { latest: null, index: null, briefs: {}, claude: {}, claudeDates: [], flows: null, score: null, date: null, slot: null, mkt: "전체", open: null };

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const $ = id => document.getElementById(id);
async function getJSON(path) {
  try { const r = await fetch(path + "?t=" + Date.now()); return r.ok ? await r.json() : null; } catch { return null; }
}
const cls = v => v == null ? "" : v > 0 ? "up" : v < 0 ? "dn" : "";
const pct = (v, d = 2) => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(d) + "%";
const num = v => v == null ? "—" : Math.round(v).toLocaleString("ko-KR");
function price(s, market) {
  if (!s || s.price == null) return "—";
  return market === "US" ? "$" + s.price.toFixed(2) : Math.round(s.price).toLocaleString("ko-KR") + "원";
}
function timeAgo(iso) {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 60) return `${Math.max(m, 1)}분 전`;
  if (m < 60 * 24) return `${Math.round(m / 60)}시간 전`;
  return `${Math.round(m / 1440)}일 전`;
}
const COLORS = ["#3182f6", "#f04452", "#00a661", "#ff8a00", "#8b5cf6", "#0bb5c9", "#e5487a", "#4e5968"];
function logoHTML(stock, small) {
  const c = COLORS[[...stock.name].reduce((a, ch) => a + ch.charCodeAt(0), 0) % COLORS.length];
  const ini = `<div class="ini ${small ? "logo-s" : ""}" style="background:${c}">${esc(stock.name.slice(0, 1))}</div>`;
  if (!stock.logo) return ini;
  return `<img class="logo ${small ? "logo-s" : ""}" src="../${esc(stock.logo)}" alt="" onerror="this.outerHTML=this.dataset.f" data-f='${ini.replace(/'/g, "&#39;")}'>`;
}
function spark(vals, w = 90, h = 30) {
  const v = (vals || []).filter(x => x != null);
  if (v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = v.map((x, i) => `${(i / (v.length - 1) * w).toFixed(1)},${(h - 3 - (x - lo) / span * (h - 6)).toFixed(1)}`).join(" ");
  const col = v[v.length - 1] >= v[0] ? "var(--up)" : "var(--dn)";
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}

// ── 상단 ───────────────────────────────────────────────
function drawTop() {
  const day = state.briefs[state.date];
  const ix = [];
  for (const [k] of SLOT_ORDER) for (const x of (day?.slots?.[k]?.indices || [])) if (!ix.find(y => y.name === x.name)) ix.push(x);
  $("strip").innerHTML = ix.map(x => `<span class="ix">${esc(x.name)}<b>${x.value == null ? "—" : x.value.toLocaleString("ko-KR")}</b><span class="${cls(x.chg)}">${pct(x.chg)}</span></span>`).join("");
  $("updated").textContent = state.latest ? `자료 ${state.latest.collected_at.replace("T", " ").slice(5, 16)}` : "";
}

// ── 시간대별 뉴스 ──────────────────────────────────────
function drawDates() {
  const ds = (state.index?.briefs || []).slice().reverse();
  $("date-pick").innerHTML = ds.map(d => `<option ${d === state.date ? "selected" : ""}>${d}</option>`).join("");
  $("date-pick").onchange = async e => { state.date = e.target.value; await loadDay(state.date); state.slot = null; drawAll(); };
}
function drawBrief() {
  const day = state.briefs[state.date] || { slots: {} };
  const cl = state.claude[state.date]?.briefs || {};
  if (!state.slot) state.slot = [...SLOT_ORDER].reverse().find(([k]) => day.slots[k])?.[0] || "us";
  $("slot-tabs").innerHTML = SLOT_ORDER.map(([k, label]) => {
    const s = day.slots[k];
    return `<span class="tab ${k === state.slot ? "on" : ""}" data-k="${k}">${label}${s ? "" : "<small>아직</small>"}</span>`;
  }).join("");
  document.querySelectorAll("#slot-tabs .tab").forEach(t => t.onclick = () => { state.slot = t.dataset.k; drawBrief(); });

  const s = day.slots[state.slot];
  if (!s) { $("brief").innerHTML = `<div class="empty">이 시간대 자료가 아직 없어요. 클로드코드에 "${SLOT_ORDER.find(x => x[0] === state.slot)[1]} 정리해줘"라고 하면 모아서 정리해요.</div>`; return; }
  let h = "";
  const c = cl[state.slot];
  if (c) {
    h += `<div class="summary"><div class="lead">${esc(c.headline)}</div><ul>${(c.points || []).map(p => `<li>${esc(p)}</li>`).join("")}</ul>
      <div class="by">Claude 요약 · ${esc((c.written_at || "").replace("T", " ").slice(5))} · 아래 뉴스 제목과 시세를 보고 정리</div></div>`;
  } else {
    h += `<div class="empty">Claude 요약 전이에요. 클로드코드에 "브리핑 정리해줘"라고 하면 아래 자료로 요약을 채워요.</div>`;
  }
  if (s.indices?.length) h += `<div class="ixrow">${s.indices.map(x => `<div class="ixc">${esc(x.name)}<b>${x.value == null ? "—" : x.value.toLocaleString("ko-KR")} <span class="${cls(x.chg)}" style="font-size:13px">${pct(x.chg)}</span></b></div>`).join("")}</div>`;
  if (s.strong_sectors) {
    const sec = arr => arr.map(x => `<div class="mini"><div class="nm">${esc(x.name)} <span class="${cls(x.chg)}">${pct(x.chg)}</span></div><div class="meta">${esc(x.top.join(" · "))} · 거래대금 ${num(x.amt)}억</div></div>`).join("");
    h += `<div class="sec-title">주도 업종 <span class="hint">거래대금 가중 평균 등락률</span></div><div class="grid2">${sec(s.strong_sectors)}</div>`;
    h += `<div class="sec-title">약한 업종</div><div class="grid2">${sec(s.weak_sectors)}</div>`;
    h += `<div class="sec-title">주도 종목 <span class="hint">오른 종목 중 거래대금 순</span></div><div class="chips">${s.leaders.map(x => `<span class="chip">${esc(x.name)} <span class="${cls(x.chg)}">${pct(x.chg, 1)}</span></span>`).join("")}</div>`;
    h += `<div class="sec-title">오늘의 핫종목 <span class="hint">${esc(s.hot_rule)}</span></div>` +
      (s.hot.length ? `<div class="chips">${s.hot.map(x => `<span class="chip" style="background:var(--up-bg)">${esc(x.name)} <span class="up">${pct(x.chg, 1)}</span> · ${num(x.amt)}억</span>`).join("")}</div>` : `<div class="sub">조건에 맞는 종목이 없어요</div>`);
  }
  h += `<div class="sec-title">뉴스 제목 <span class="hint">구글 뉴스 · 누르면 원문</span></div>`;
  h += (s.headlines || []).map(n => `<a class="news" href="${esc(n.link)}" target="_blank" rel="noopener"><div><div class="t">${esc(n.title)}</div><div class="m">${esc(n.source)} · ${timeAgo(n.time)}</div></div></a>`).join("") || `<div class="sub">최근 뉴스가 없어요</div>`;
  if (s.notes?.length) h += `<div class="sub" style="margin-top:10px">${s.notes.map(esc).join(" · ")}</div>`;
  h += `<div class="sub" style="margin-top:10px">자료 모은 시각 ${esc(s.collected_at.replace("T", " ").slice(0, 16))}</div>`;
  $("brief").innerHTML = h;
}

// ── 관심종목 ──────────────────────────────────────────
function latestEval() {
  const ds = state.claudeDates.slice().reverse();
  for (const d of ds) if (state.claude[d]?.evals) return [d, state.claude[d]];
  return [null, null];
}
function drawList() {
  $("mkt-seg").innerHTML = ["전체", "국내", "해외"].map(k => `<span class="${k === state.mkt ? "on" : ""}">${k}</span>`).join("");
  document.querySelectorAll("#mkt-seg span").forEach(e => e.onclick = () => { state.mkt = e.textContent; drawList(); });
  const [evDate, ev] = latestEval();
  $("eval-meta").textContent = ev ? `평가 ${ev.written_at?.replace("T", " ").slice(5) || evDate} · 사서 2~3일 안에 정리하는 단기 추세 관점` : `아직 Claude 평가가 없어요 · 클로드코드에 "오늘 평가 업데이트해줘"라고 하면 채워요`;
  const stocks = (state.latest?.stocks || []).filter(s => state.mkt === "전체" || (state.mkt === "국내") === (s.market === "KR"));
  $("list").innerHTML = stocks.map(s => {
    const e = ev?.evals?.[s.ticker];
    const st = s.stats;
    const one = e?.summary || s.news?.[0]?.title || "";
    let h = `<div class="row ${state.open === s.ticker ? "open" : ""}" data-t="${esc(s.ticker)}">
      ${logoHTML(s)}
      <div style="min-width:0"><div class="nm">${esc(s.name)}</div><div class="one">${esc(one)}</div></div>
      <div class="r hide-m">${spark(st?.spark)}</div>
      <div class="price">${price(st, s.market)}</div>
      <div class="chg ${cls(st?.chg)}">${pct(st?.chg)}</div>
      <div>${e ? `<div class="pill p-${esc(e.rating)}">${esc(e.rating)}</div>` : `<div class="c p-none">평가 전</div>`}</div></div>`;
    if (state.open === s.ticker) h += detailHTML(s, e, evDate);
    return h;
  }).join("");
  document.querySelectorAll("#list .row").forEach(r => r.onclick = () => { state.open = state.open === r.dataset.t ? null : r.dataset.t; drawList(); });
}

function detailHTML(s, e, evDate) {
  const st = s.stats;
  let h = `<div class="detail">`;
  // Claude 평가
  if (e) {
    h += `<div class="box"><h3>Claude 평가 <span class="pill p-${esc(e.rating)}" style="padding:3px 10px">${esc(e.rating)}</span><span class="sub" style="margin:0;font-weight:400">${esc(evDate)} · 기준 ${esc(e.ref_date || "")} 종가</span></h3>
      <ul>${(e.reasons || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
      <div class="cond"><div><b>들어가려면 확인할 것</b>${esc(e.entry || "—")}</div><div><b>이렇게 되면 생각을 바꿈</b>${esc(e.invalid || "—")}</div></div>
      ${e.news_summary ? `<div class="sub" style="margin:10px 0 0">뉴스 요약: ${esc(e.news_summary)}</div>` : ""}</div>`;
  } else {
    h += `<div class="box"><h3>Claude 평가</h3><div class="sub" style="margin:0">아직 평가 전이에요.</div></div>`;
  }
  // 차트 요약
  if (st) {
    const vsMa20 = st.ma20 ? (st.price / st.ma20 - 1) * 100 : null;
    const fromHigh = st.high20 ? (st.price / st.high20 - 1) * 100 : null;
    h += `<div class="box"><h3>차트 요약 <span class="sub" style="margin:0;font-weight:400">${esc(st.date)} 종가 기준</span></h3><div class="kv">
      <div>5일 수익률<b class="${cls(st.chg5)}">${pct(st.chg5, 1)}</b></div>
      <div>20일 수익률<b class="${cls(st.chg20)}">${pct(st.chg20, 1)}</b></div>
      <div>거래량<b>${st.vol_ratio == null ? "—" : "평소의 " + st.vol_ratio.toFixed(1) + "배"}</b></div>
      <div>20일선 대비<b class="${cls(vsMa20)}">${pct(vsMa20, 1)}</b></div>
      <div>20일 고점 대비<b class="${cls(fromHigh)}">${pct(fromHigh, 1)}</b></div>
      <div>RSI(14)<b>${st.rsi == null ? "—" : st.rsi.toFixed(0)}${st.rsi >= 70 ? " · 과열" : st.rsi <= 30 ? " · 침체" : ""}</b></div></div></div>`;
  }
  h += flowHTML(s);
  // 관련 뉴스
  h += `<div class="box"><h3>관련 뉴스</h3>` + ((s.news || []).map(n => `<a class="news" href="${esc(n.link)}" target="_blank" rel="noopener" style="border-top-color:#eceef1">${logoHTML(s, true)}<div><div class="t">${esc(n.title)}</div><div class="m">${esc(n.source)} · ${timeAgo(n.time)}</div></div></a>`).join("") || `<div class="sub" style="margin:0">최근 3일 뉴스가 없어요</div>`) + `</div>`;
  if (s.notes?.length) h += `<div class="sub" style="margin-top:8px">${s.notes.map(esc).join(" · ")}</div>`;
  return h + `</div>`;
}

function flowHTML(s) {
  const f = state.flows?.stocks?.[s.ticker];
  if (s.market !== "KR") return `<div class="box"><h3>수급</h3><div class="sub" style="margin:0">해외 종목은 외국인·기관 매매 자료가 제공되지 않아요.</div></div>`;
  if (!f) return `<div class="box"><h3>수급</h3><div class="sub" style="margin:0">아직 수급 자료가 없어요. 집 PC에서 클로드코드에 "수급 업데이트해줘"라고 하면 채워요.</div></div>`;
  const when = `${f.date ? esc(f.date) + " 기준 · " : ""}받은 시각 ${esc((state.flows.collected_at || "").replace("T", " ").slice(5, 16))}`;
  let h = `<div class="box"><h3>수급 · 평소와 다른 점 <span class="sub" style="margin:0;font-weight:400">${when}</span></h3>`;
  h += f.signals.length ? f.signals.map(x => `<span class="sig ${x.dir}"><span class="${x.dir}">${esc(x.text)}</span></span>`).join("") : `<div class="sub" style="margin:0 0 8px">눈에 띄는 변화는 없어요</div>`;
  const card = (who) => {
    const x = f[who]; if (!x) return "";
    const streak = x.streak ? `${Math.abs(x.streak)}일 연속 ${x.streak > 0 ? "순매수" : "순매도"}` : "";
    return `<div>${who} 오늘<b class="${cls(x.today)}">${x.today == null ? "—" : (x.today > 0 ? "+" : "") + num(x.today) + "주"}</b>${esc(streak)}${streak ? " · " : ""}5일 ${x.sum5 > 0 ? "+" : ""}${num(x.sum5)}주</div>`;
  };
  h += `<div class="kv" style="margin-top:6px">${card("외국인")}${card("기관")}${card("개인")}`;
  if (f.보유율) h += `<div>외국인 보유율<b>${f.보유율.now.toFixed(2)}%</b><span class="${cls(f.보유율.chg20)}">기간 중 ${f.보유율.chg20 > 0 ? "+" : ""}${f.보유율.chg20.toFixed(2)}%p</span></div>`;
  if (f.공매도) h += `<div>공매도 비중<b>${f.공매도.today == null ? "—" : f.공매도.today.toFixed(1) + "%"}</b>평소 ${f.공매도.avg == null ? "—" : f.공매도.avg.toFixed(1) + "%"}</div>`;
  h += `</div>`;
  if (f.days?.length) {
    const d = f.days.slice().reverse();
    const mx = Math.max(1, ...d.flatMap(r => [Math.abs(r.외국인 || 0), Math.abs(r.기관 || 0)]));
    const bar = (v, col) => `<i style="height:${Math.max(2, Math.abs(v || 0) / mx * 50)}px;background:${(v || 0) >= 0 ? "var(--up)" : "var(--dn)"};opacity:${col}"></i>`;
    h += `<div class="sec-title" style="margin-top:12px">최근 10일 순매수 <span class="hint">진한 막대 외국인 · 연한 막대 기관 · 빨강 매수, 파랑 매도</span></div>
      <div class="bars">${d.map(r => bar(r.외국인, 1) + bar(r.기관, .4) + `<span style="width:6px"></span>`).join("")}</div>
      <div class="legend"><span>${esc(d[0].date)}</span><span>${esc(d[d.length - 1].date)}</span></div>`;
  }
  if (f.notes?.length) h += `<div class="sub" style="margin:8px 0 0">${f.notes.map(esc).join(" · ")}</div>`;
  return h + `</div>`;
}

// ── 성적·안내 ─────────────────────────────────────────
function drawScore() {
  const sc = state.score;
  if (!sc || !sc.rows?.length) { $("score").innerHTML = `<div class="sub" style="margin:10px 0 0">아직 채점할 평가가 없어요. 평가하고 3거래일이 지나면 자동으로 채점돼요.</div>`; return; }
  const box = k => { const x = sc.summary[k] || { n: 0, hit: 0 }; return `<div>${k} 적중<b>${x.n ? Math.round(x.hit / x.n * 100) + "%" : "—"}</b>${x.hit}/${x.n}건</div>`; };
  $("score").innerHTML = `<div class="score-big">${box("추천")}${box("비추천")}</div><div class="sub">${esc(sc.rule)}</div>` +
    sc.rows.filter(r => r.rating !== "보류").reverse().slice(0, 12).map(r => `<div class="srow"><span>${esc(r.name)} <span class="sub">${esc(r.rating)}</span></span><span>${r.status === "끝" ? `<span class="${cls(r.ret3)}">${pct(r.ret3, 1)}</span> ${r.hit == null ? "" : r.hit ? "✓" : "✗"}` : `<span class="sub">채점 대기</span>`}</span></div>`).join("");
}
function drawNotes() {
  const ns = [...(state.latest?.notes || [])];
  ns.push("시세: FinanceDataReader · 뉴스: 구글 뉴스 · 수급: 토스증권 Open API(조회 전용)");
  ns.push("시세·뉴스는 GitHub가 자동으로 모아요: 07:00(월~토), 10:30·18:00(월~금). PC를 켜 둘 필요 없어요. GitHub 사정으로 몇 분~수십 분 늦을 수 있어요.");
  ns.push("토스 수급과 Claude 요약·평가는 집 PC에서 클로드코드에 말하면 채워요 (API 요금 없음).");
  $("notes").innerHTML = ns.map(n => `<p>${esc(n)}</p>`).join("");
}

async function loadDay(d) {
  if (d && !state.briefs[d]) state.briefs[d] = await getJSON(`../data/briefs/${d}.json`);
  if (d && !(d in state.claude)) state.claude[d] = await getJSON(`../data/claude/${d}.json`);
}
// 최근 며칠의 한국 날짜 (Claude 평가 파일은 집 PC가 올려서 목록 대신 날짜로 직접 찾는다)
function recentDays(n) {
  const out = [], t = Date.now() + 9 * 3600e3;
  for (let i = n - 1; i >= 0; i--) out.push(new Date(t - i * 86400e3).toISOString().slice(0, 10));
  return out;
}
function drawAll() { drawTop(); drawDates(); drawBrief(); drawList(); drawScore(); drawNotes(); }
(async function init() {
  [state.latest, state.index, state.score, state.flows] = await Promise.all([getJSON("../data/latest.json"), getJSON("../data/index.json"), getJSON("../data/score.json"), getJSON("../data/flows.json")]);
  if (!state.latest) { document.querySelector(".wrap").innerHTML = `<section class="card"><h2>자료가 아직 없어요</h2><p class="sub">클로드코드에 "자료 모아줘"라고 하면 만들어요.</p></section>`; return; }
  state.date = (state.index?.briefs || []).slice(-1)[0] || null;
  const days = recentDays(7);
  await Promise.all([loadDay(state.date), ...days.map(async d => { if (!(d in state.claude)) state.claude[d] = await getJSON(`../data/claude/${d}.json`); })]);
  state.claudeDates = days.filter(d => state.claude[d]);
  drawAll();
})();
