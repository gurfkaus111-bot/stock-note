# -*- coding: utf-8 -*-
"""
단타 분석 에이전트 진행 기록 (집 PC 전용). 작업실 애니메이션 화면이 이 기록을 읽어 그린다.

  python agents.py start 126340 010170          새 분석 시작 → 분석 번호(run) 출력
  python agents.py start --team 보안TFT팀 053800 150900 sector   팀 이름 + 섹터 담당(sector)까지
  python agents.py log <run> <종목|boss> <단계> "<한 줄>"   진행 한 줄 남기기
  python agents.py card <run> <종목> <카드.json 경로>        결과 카드 넣기 (형식 검사)
  python agents.py finish <run> "<반장 정리 한 줄>"         끝내기
  python agents.py rejudge <run>                           이미 넣은 카드들에 기계 판정 다시 적용

판정은 기계적으로 정한다 (에이전트 의견은 agent_verdict·cautions 로 남김):
  - 그 종목 진입법 중 '통한 것'(1년 5번 이상, 익절먼저 > 손절먼저, 규칙수익 +)이 없으면 → 관망
  - 고른 진입법(통한 것 중)이 오늘 신호 → 진입 조건 충족 (signal 칸에 채점용 값 저장)
  - 단, 그 진입법이 '5일선지지'이고 급등일(그날 +15%↑ 또는 종가가 5일선보다 15%↑ 위)이면 → 대기 (급등일)
    (신호는 excluded 표시로 남겨 score_signals.py 가 따로 채점)
  - 아니면 → 대기.   에이전트가 '계획 폐기'라고 하면 그대로 둔다

단계: 대기, 자료, 뉴스, 공시, 수급, 평단, 가격대, 정리, 완료, 오류
파일: data/agents/<run>/run.json, data/agents/<run>/<종목>.json, data/agents/index.json
여러 에이전트가 동시에 써도 섞이지 않게 종목마다 파일을 따로 쓴다.
"""

import json
import sys

from collect import DATA, load, now, save, universe

AG = DATA / "agents"
STEPS = ["대기", "자료", "뉴스", "공시", "수급", "평단", "가격대", "정리", "완료", "오류"]
CARD_KEYS = ["one_liner", "key_points", "ladder", "headline", "verdict", "main_player", "relations", "avg_costs", "news_summary",
             "levels", "plan", "checklist", "risks"]
SECTOR_KEYS = ["one_liner", "key_points", "headline", "drivers", "ranking", "flows", "risks", "scenarios"]
CHARACTERS = ["🦊", "🐻", "🐼", "🐯", "🐰", "🐨", "🐸", "🦁", "🐶", "🐱"]


def ts():
    return now().isoformat(timespec="seconds")


def _name(code, team=None):
    if code == "sector":
        return f"{(team or '').replace('TFT팀', '').replace('팀', '') or '섹터'} 섹터"
    w = next((x for x in universe() if x["ticker"] == code), None)
    deep = load(DATA / "deep" / f"{code}.json", {}) or {}
    return (w or {}).get("name") or deep.get("name") or code


def start(codes):
    team = None
    if codes and codes[0] == "--team":
        team, codes = codes[1], codes[2:]
    run = base = now().strftime("%Y%m%d-%H%M")
    n = 1
    while (AG / run).exists():  # 같은 분에 두 팀을 시작해도 번호가 겹치지 않게
        n += 1
        run = f"{base}-{n}"
    d = AG / run
    save(d / "run.json", {"run": run, "team": team, "started": ts(), "finished": None, "tickers": codes,
                          "boss": {"log": [{"t": ts(), "step": "자료", "msg": f"{len(codes)}종목 분석 시작"}]}, "summary": None})
    for i, c in enumerate(codes):
        save(d / f"{c}.json", {"ticker": c, "name": _name(c, team), "agent": f"{CHARACTERS[i % len(CHARACTERS)]} {i + 1}번",
                               "step": "대기", "log": [{"t": ts(), "step": "대기", "msg": "배정 받음"}], "card": None})
    idx = load(AG / "index.json", {"runs": []}) or {"runs": []}
    idx["runs"] = [r for r in idx["runs"] if r["run"] != run] + [{"run": run, "team": team, "tickers": codes, "names": [_name(c, team) for c in codes]}]
    save(AG / "index.json", idx)
    print(run)


def log(run, who, step, msg):
    if step not in STEPS:
        sys.exit(f"단계는 {STEPS} 중 하나여야 해요")
    if who == "boss":
        p = AG / run / "run.json"
        r = load(p, None)
        r["boss"]["log"].append({"t": ts(), "step": step, "msg": msg})
    else:
        p = AG / run / f"{who}.json"
        r = load(p, None)
        r["step"] = step
        r["log"].append({"t": ts(), "step": step, "msg": msg})
    save(p, r)


def _frac(t):
    try:
        a, b = str(t).split("/")
        return int(a), int(b)
    except Exception:
        return 0, 0


def _works(v):
    """1년 성적으로 '통한 진입법'인가"""
    if not v or (v.get("횟수") or 0) < 5:
        return False
    return _frac(v.get("익절먼저"))[0] > _frac(v.get("손절먼저"))[0] and (v.get("규칙수익평균%") or 0) > 0


def judge(code, c):
    """판정을 신호대로 기계적으로. 에이전트 판정은 agent_verdict 로 남긴다."""
    deep = load(DATA / "deep" / f"{code}.json", None)
    if not deep or code == "sector":
        return c
    stats = deep.get("진입법성적") or {}
    c.setdefault("agent_verdict", c.get("verdict"))
    if c.get("agent_verdict") == "계획 폐기":
        c["verdict"] = "계획 폐기"
        return c
    picked = next((s["name"] for s in c.get("setups") or [] if s.get("pick")), None)
    good = {k: v for k, v in stats.items() if _works(v)}
    if picked not in good:                                   # 고른 게 안 통하면 통한 것 중 규칙수익이 가장 큰 것
        picked = max(good, key=lambda k: good[k]["규칙수익평균%"]) if good else None
    for s in c.get("setups") or []:
        s["pick"] = s["name"] == picked
    c.pop("signal", None)
    if not picked:
        c["verdict"] = "관망"
    elif good[picked].get("오늘신호"):
        c["verdict"] = "진입 조건 충족"
        v, atr = good[picked], deep["ATR"]["원"]
        c["signal"] = {"setup": picked, "date": deep["date"], "price": deep["price"], "atr": atr,
                       "past": f"익절 {v['익절먼저']} · 손절 {v['손절먼저']} · 평균 {v['규칙수익평균%']}%",
                       "rule": "다음날 시가에 산다고 보고 3거래일 동안 +1.5×ATR(익절) / −1×ATR(손절) 먼저 닿는 쪽으로 채점"}
        surge = _surge(deep) if picked == "5일선지지" else None
        if surge:  # 급등일 규칙: 판정만 대기로 바꾸고, 신호는 따로 채점해 규칙이 맞는지 계속 확인한다
            c["verdict"] = "대기 (급등일)"
            c["signal"]["excluded"] = surge
    else:
        c["verdict"] = "대기"
    if c["verdict"] != c.get("agent_verdict"):
        note = f"에이전트 의견은 '{c.get('agent_verdict')}': {c.get('one_liner') or ''}"
        cs = [x for x in (c.get("cautions") or []) if not str(x).startswith("에이전트 의견은")]
        c["cautions"] = [note] + cs
        if c["verdict"] == "진입 조건 충족":
            c["one_liner"] = f"🔔 오늘 '{picked}' 신호 — 다음날 프리·시초가 기준 진입 조건 충족"
    if c["verdict"] == "대기 (급등일)":
        msg = f"급등일 규칙: '{picked}' 신호가 떴지만 {c['signal']['excluded']} → 진입 조건에서 뺌 (2026-12-16 추가, 따로 채점)"
        c["cautions"] = [msg] + [x for x in (c.get("cautions") or []) if not str(x).startswith("급등일 규칙")]
        c["one_liner"] = f"⏸ '{picked}' 신호지만 급등일이라 대기 — {c['signal']['excluded']}"
    return c


SURGE_CHG, SURGE_GAP = 15.0, 15.0


def _surge(deep):
    """5일선지지 신호를 급등일에서 빼는 규칙. 해당하면 이유 문자열, 아니면 None.
    급등일 = 그날 +15% 이상 상승, 또는 종가가 5일선보다 15% 넘게 위.
    (12/14 보안주 +24~+29% 날 켜진 5일선지지 3개가 모두 다음날 손절된 뒤 추가)"""
    chg = deep.get("chg") or 0
    closes = [x["종가"] for x in (deep.get("최근20일") or [])][-5:]
    gap = (deep["price"] / (sum(closes) / len(closes)) - 1) * 100 if len(closes) == 5 else 0
    why = []
    if chg >= SURGE_CHG:
        why.append(f"그날 {chg:+.1f}%")
    if gap >= SURGE_GAP:
        why.append(f"5일선보다 {gap:+.1f}% 위")
    return ", ".join(why) or None


def card(run, code, path):
    c = json.loads(open(path, encoding="utf-8").read())
    miss = [k for k in (SECTOR_KEYS if code == "sector" else CARD_KEYS) if k not in c]
    if miss:
        sys.exit(f"카드에 빠진 칸: {miss}")
    c = judge(code, c)
    p = AG / run / f"{code}.json"
    r = load(p, None)
    r["card"] = c
    save(p, r)
    print(f"카드 저장 · 판정 {c.get('verdict')}" + (f" (에이전트는 {c.get('agent_verdict')})" if c.get("agent_verdict") not in (None, c.get("verdict")) else ""))


def rejudge(run):
    for p in sorted((AG / run).glob("*.json")):
        if p.name == "run.json" or p.name.endswith(".card.json"):
            continue
        r = load(p, None)
        if r and r.get("card") and r["ticker"] != "sector":
            r["card"] = judge(r["ticker"], r["card"])
            save(p, r)
            print(r["name"], r["card"]["verdict"], "(에이전트:", r["card"].get("agent_verdict"), ")")


def finish(run, summary):
    p = AG / run / "run.json"
    r = load(p, None)
    r["finished"] = ts()
    r["summary"] = summary
    r["boss"]["log"].append({"t": ts(), "step": "완료", "msg": "분석 끝"})
    save(p, r)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    {"start": lambda: start(a[1:]), "log": lambda: log(*a[1:5]), "card": lambda: card(*a[1:4]),
     "finish": lambda: finish(a[1], a[2] if len(a) > 2 else ""), "rejudge": lambda: rejudge(a[1])}[a[0]]()
