# -*- coding: utf-8 -*-
"""
토스 수급 받기 (집 PC 전용, 조회만, 주문 기능 없음).

토스 Open API는 등록한 IP(집 PC)에서만 열려서 클라우드(GitHub)에서는 못 받는다.
그래서 이 파일만 따로 돌려 data/flows.json 에 쓴다. 클라우드는 이 파일을 건드리지 않는다.

  python flows.py        관심종목·섹터 종목 중 국내 종목의 외국인·기관·개인 매매, 보유율, 공매도
"""

import sys
import time

import numpy as np

import toss
from collect import DATA, load, now, r1, save, universe


def _streak(vals):
    """최근부터 같은 방향(+/−)이 며칠 이어졌나. 양수=연속 순매수 일수, 음수=연속 순매도."""
    n, sign = 0, 0
    for x in vals:
        if x is None or x == 0:
            break
        s = 1 if x > 0 else -1
        if sign and s != sign:
            break
        sign, n = s, n + 1
    return n * sign


def flow_signals(code):
    out = {"signals": [], "notes": []}
    try:
        it = toss.investor_trading(code, 20)          # 최근이 앞
        out["date"] = it[0]["date"] if it else None
        out["days"] = [{k: r[k] for k in ("date", "외국인", "기관", "개인")} for r in it[:10]]
        for who in ("외국인", "기관", "개인"):
            vals = [r[who] for r in it]
            today = vals[0]
            base = np.mean([abs(x) for x in vals[1:] if x is not None]) if len(vals) > 1 else None
            info = {"today": today, "streak": _streak(vals),
                    "ratio": r1(abs(today) / base, 1) if today is not None and base else None,
                    "sum5": int(sum(x for x in vals[:5] if x is not None))}
            out[who] = info
            if who == "개인":
                continue
            word = "순매수" if (today or 0) > 0 else "순매도"
            if abs(info["streak"]) >= 3:
                out["signals"].append({"who": who, "dir": "up" if info["streak"] > 0 else "dn", "kind": "streak",
                                       "strong": abs(info["streak"]) >= 7,
                                       "text": f"{who} {abs(info['streak'])}일 연속 {'순매수' if info['streak'] > 0 else '순매도'}"})
            if info["ratio"] and info["ratio"] >= 2.5:
                out["signals"].append({"who": who, "dir": "up" if today > 0 else "dn", "kind": "spike",
                                       "strong": info["ratio"] >= 4,
                                       "text": f"{who} 오늘 {word}, 평소의 {info['ratio']:.1f}배"})
        f, g, p = out["외국인"]["today"], out["기관"]["today"], out["개인"]["today"]
        if f and g and f > 0 and g > 0:
            big = (out["외국인"]["ratio"] or 0) >= 1 and (out["기관"]["ratio"] or 0) >= 1   # 둘 다 평소보다 많이
            out["signals"].append({"who": "외국인·기관", "dir": "up", "kind": "both", "strong": big,
                                   "text": "외국인·기관 함께 순매수"})
        elif f and g and p and f < 0 and g < 0 and p > 0:
            out["signals"].append({"who": "개인", "dir": "dn", "kind": "retail", "strong": False,
                                   "text": "개인만 순매수 (외국인·기관은 순매도)"})
        hold = [r["보유율"] for r in it if r["보유율"] is not None]
        if len(hold) >= 2:
            out["보유율"] = {"now": r1(hold[0]), "chg20": r1(hold[0] - hold[-1])}
            if abs(hold[0] - hold[-1]) >= 0.3:
                out["signals"].append({"who": "외국인", "dir": "up" if hold[0] > hold[-1] else "dn", "kind": "hold",
                                       "strong": abs(hold[0] - hold[-1]) >= 2.5,
                                       "text": f"외국인 보유율 {len(hold)}일간 {hold[0] - hold[-1]:+.2f}%p"})
    except toss.TossError as e:
        out["notes"].append(f"투자자별 매매 못 받음: {e}")
    try:
        ss = toss.short_selling(code, 20)
        rates = [r["비중"] for r in ss if r["비중"] is not None]
        if rates:
            base = np.mean(rates[1:]) if len(rates) > 1 else None
            out["공매도"] = {"today": r1(rates[0]), "avg": r1(base),
                          "ratio": r1(rates[0] / base, 1) if base else None,
                          "days": [{"date": r["date"], "비중": r1(r["비중"])} for r in ss[:10]]}
            if base and rates[0] >= 3 and rates[0] / base >= 2:
                out["signals"].append({"who": "공매도", "dir": "dn", "kind": "short", "strong": True,
                                       "text": f"공매도 비중 {rates[0]:.1f}%, 평소의 {rates[0] / base:.1f}배"})
    except toss.TossError as e:
        out["notes"].append(f"공매도 못 받음: {e}")
    out["watch"] = any(s["strong"] for s in out["signals"])   # 화면에서 '수급 확인' 표시
    return out


def main():
    ok, msg = toss.key_status()
    if not ok:
        print(f"토스 키가 없어서 수급을 받지 않았어요: {msg}")
        return 1
    old = (load(DATA / "flows.json", {}) or {}).get("stocks", {})
    stocks, failed = {}, []
    for w in universe():
        if w["market"] != "KR":
            continue
        f = flow_signals(w["ticker"])
        if "days" not in f and any("한도" in n for n in f["notes"]):   # 조회 한도면 잠깐 쉬고 한 번 더
            time.sleep(3)
            f = flow_signals(w["ticker"])
        if "days" in f:
            stocks[w["ticker"]] = f
        else:
            failed.append(f"{w['name']}({' / '.join(f['notes'])})")
            if w["ticker"] in old:              # 못 받으면 예전 자료를 그대로 두고 '예전 자료' 표시
                stocks[w["ticker"]] = {**old[w["ticker"]], "stale": True}
        time.sleep(0.15)
    good = len(stocks) - sum(1 for f in stocks.values() if f.get("stale"))
    if not good:
        print("한 종목도 못 받아서 data/flows.json 은 그대로 두었어요 (가짜 값 안 넣음).")
        for x in failed[:5]:
            print("  ", x)
        return 1
    save(DATA / "flows.json", {"collected_at": now().isoformat(timespec="minutes"),
                               "source": "토스증권 Open API (조회 전용)", "stocks": stocks})
    print(f"수급 {good}종목 새로 받음, 못 받음 {len(failed)}종목 → data/flows.json")
    for x in failed[:10]:
        print("  못 받음:", x)
    print("수급 확인 종목:", [w["name"] for w in universe() if stocks.get(w["ticker"], {}).get("watch")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
