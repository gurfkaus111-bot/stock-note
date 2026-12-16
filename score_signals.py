# -*- coding: utf-8 -*-
"""
단타 분석실 '진입 조건 충족' 신호 채점 (집 PC 전용, 조회만, 주문 기능 없음).

  python score_signals.py                 모든 신호를 다시 채점 → data/agents/score.json
  python score_signals.py note <id> "원인"  틀린 신호에 원인 분석 한 줄 남기기 (반장이 씀)

채점 규칙 (사용자는 애프터·프리·시초·장중 어디서든 사지만, 비교를 위해 하나로 고정):
- 신호날(t) 저녁에 분석이 끝나므로 **다음날(t+1) 시가에 샀다**고 본다
- t+1 ~ t+3 거래일 동안 익절선(시가 + 1.5×ATR)과 손절선(시가 − 1×ATR) 중 먼저 닿은 쪽
  (같은 날 둘 다 닿으면 손절로 — 보수적), 3일 안에 안 닿으면 3일째 종가로 '시간' 마감
- 참고로 다음날 갭(시가/신호날 종가)과 3일 안 최고·최저도 적는다
가격은 FinanceDataReader 일봉. 자료가 없으면 지어내지 않고 '진행중'으로 둔다.
"""

import datetime as dt
import sys

import FinanceDataReader as fdr

from collect import DATA, load, now, r1, save

AG = DATA / "agents"
OUT = AG / "score.json"
HOLD, K_STOP, K_TGT = 3, 1.0, 1.5


def signals():
    """모든 분석 카드에서 '진입 조건 충족' 신호 모으기 (같은 종목·같은 날은 하나로)"""
    seen = {}
    for p in sorted(AG.glob("*/*.json")):
        if p.name == "run.json" or p.name.endswith(".card.json"):
            continue
        r = load(p, None) or {}
        c = r.get("card") or {}
        sg = c.get("signal")
        if c.get("verdict") not in ("진입 조건 충족", "대기 (급등일)") or not sg:
            continue   # '대기 (급등일)'은 규칙으로 뺀 신호 — 규칙이 맞는지 보려고 따로 채점
        sid = f"{sg['date']}-{r['ticker']}"
        seen[sid] = {"id": sid, "run": p.parent.name, "ticker": r["ticker"], "name": r["name"], **sg,
                     "agent_verdict": c.get("agent_verdict"), "cautions": c.get("cautions") or []}
    return list(seen.values())


def grade(s):
    start = dt.date.fromisoformat(s["date"])
    try:
        px = fdr.DataReader(s["ticker"], (start - dt.timedelta(days=3)).isoformat())
    except Exception as e:
        return {"status": "진행중", "why_wait": f"시세 못 받음: {type(e).__name__}"}
    px = px[px.index.date > start]
    if px.empty:
        return {"status": "진행중", "why_wait": "다음 거래일 시세가 아직 없음"}
    e = float(px["Open"].iloc[0])
    if not e > 0:
        return {"status": "진행중", "why_wait": "다음날 시가 없음(거래정지?)"}
    stop, tgt = e - K_STOP * s["atr"], e + K_TGT * s["atr"]
    days = px.iloc[:HOLD]
    out = {"entry": int(e), "gap%": r1((e / s["price"] - 1) * 100, 1), "stop_px": int(stop), "tgt_px": int(tgt),
           "days": len(days), "hi%": r1((days["High"].max() / e - 1) * 100, 1),
           "lo%": r1((days["Low"].min() / e - 1) * 100, 1)}
    for d, row in days.iterrows():
        if row["Low"] <= stop:
            return {**out, "status": "손절", "ret%": r1((stop / e - 1) * 100, 1), "end": d.strftime("%Y-%m-%d")}
        if row["High"] >= tgt:
            return {**out, "status": "익절", "ret%": r1((tgt / e - 1) * 100, 1), "end": d.strftime("%Y-%m-%d")}
    last = float(days["Close"].iloc[-1])
    status = "시간" if len(days) >= HOLD else "진행중"
    return {**out, "status": status, "ret%": r1((last / e - 1) * 100, 1),
            "end": days.index[-1].strftime("%Y-%m-%d") if status == "시간" else None}


def run():
    old = {x["id"]: x for x in (load(OUT, {}) or {}).get("signals", [])}
    rows = []
    for s in signals():
        prev = old.get(s["id"], {})
        g = prev if prev.get("status") in ("익절", "손절", "시간") else grade(s)   # 끝난 건 다시 안 받음
        rows.append({**s, **{k: v for k, v in g.items() if k not in s}, "cause": prev.get("cause")})
    rows.sort(key=lambda x: (x["date"], x["ticker"]), reverse=True)
    def summary(rs):
        done = [x for x in rs if x["status"] in ("익절", "손절", "시간")]
        return {"신호": len(rs), "끝남": len(done), "익절": sum(x["status"] == "익절" for x in done),
                "손절": sum(x["status"] == "손절" for x in done), "시간": sum(x["status"] == "시간" for x in done),
                "평균%": r1(sum(x["ret%"] for x in done) / len(done), 1) if done else None}
    main = [x for x in rows if not x.get("excluded")]
    cut = [x for x in rows if x.get("excluded")]
    summ = summary(main)
    save(OUT, {"updated": now().isoformat(timespec="minutes"), "rule": __doc__.split("채점 규칙")[1].split("가격은")[0].strip(),
               "summary": summ, "summary_excluded": summary(cut), "signals": rows})
    print("성적:", summ)
    if cut:
        print("급등일 규칙으로 뺀 신호 성적:", summary(cut))
    need = [x for x in main if (x["status"] == "손절" or (x["status"] == "시간" and (x.get("ret%") or 0) < 0)) and not x.get("cause")]
    for x in need:
        print(f"원인 분석 필요: {x['id']} {x['name']} {x['setup']} → {x['status']} {x.get('ret%')}%")
    for x in rows:
        if x["status"] == "진행중":
            print(f"진행중: {x['id']} {x['name']} {x['setup']} {x.get('why_wait') or ''}")


def note(sid, text):
    d = load(OUT, None)
    for x in d["signals"]:
        if x["id"] == sid:
            x["cause"] = {"text": text, "at": now().isoformat(timespec="minutes")}
            save(OUT, d)
            print("원인 저장")
            return
    sys.exit(f"없는 신호: {sid}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "note":
        note(a[1], a[2])
    else:
        run()
