# -*- coding: utf-8 -*-
"""
장중 실시간 점검 (집 PC 전용, 조회만, 주문 기능 없음).

  python live.py            notes/live.json 에 적힌 종목 점검 (없으면 150900)
  python live.py 150900     이 종목만

- 시세: 네이버 증권 (현재가·시가·고가·저가·거래량)
- 수급: 네이버 일별 동향의 '오늘' 줄 + 토스 투자자별 매매의 '오늘' 줄 (장중엔 잠정치라 없거나 늦을 수 있음)
- 확인선: notes/live.json (GitHub에 안 올라감)
    {"150900": {"levels": [[11740, "20일 최고가"], [10977, "평단"], [10090, "경고선(종가)"]]}}
- 점검할 때마다 notes/live_코드.csv 에 한 줄씩 남겨서 '직전 점검 대비' 변화를 보여 준다
받지 못한 자료는 지어내지 않고 '못 받음'으로 적는다.
"""

import csv
import datetime as dt
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).parent
NOTES = ROOT / "notes"
H = {"User-Agent": "Mozilla/5.0"}
NAVER = "https://m.stock.naver.com/api/stock/{code}/{what}"


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("+", "").replace("%", "").strip()
    for unit in ("억", "주", "원", "배"):
        s = s.replace(unit, "")
    try:
        return float(s)
    except ValueError:
        return None


def naver(code, what):
    r = requests.get(NAVER.format(code=code, what=what), headers=H, timeout=10)
    r.raise_for_status()
    return r.json()


def quote(code):
    b = naver(code, "basic")
    i = naver(code, "integration")
    t = {x.get("code"): x.get("value") for x in i.get("totalInfos", [])}
    return {"name": b.get("stockName"), "price": num(b.get("closePrice")), "chg%": num(b.get("fluctuationsRatio")),
            "status": b.get("marketStatus"), "session": b.get("marketSessionType"), "at": b.get("localTradedAt"),
            "prev": num(t.get("lastClosePrice")), "open": num(t.get("openPrice")), "high": num(t.get("highPrice")),
            "low": num(t.get("lowPrice")), "vol": num(t.get("accumulatedTradingVolume")),
            "value억": num(t.get("accumulatedTradingValue"))}


def naver_flow(code, today):
    rows = naver(code, "trend?pageSize=2")
    for r in rows:
        if r.get("bizdate") == today:
            return {"외국인": num(r.get("foreignerPureBuyQuant")), "기관": num(r.get("organPureBuyQuant")),
                    "개인": num(r.get("individualPureBuyQuant"))}
    return None


def toss_flow(code, today):
    import toss
    for r in toss.investor_trading(code, count=2):
        if str(r["date"]).replace("-", "")[:8] == today:
            return {k: r[k] for k in ("외국인", "기관", "개인")}
    return None


def fmt_q(v):
    if v is None:
        return "?"
    s = "+" if v > 0 else ""
    return f"{s}{v / 10000:,.1f}만주" if abs(v) >= 10000 else f"{s}{int(v):,}주"


def pct(a, b):
    return None if not a or not b else (a / b - 1) * 100


def check(code, cfg):
    now = dt.datetime.now()
    today = now.strftime("%Y%m%d")
    out = [f"━━ {now:%H:%M} 점검 ━━"]
    try:
        q = quote(code)
    except Exception as e:
        print(f"[{code}] 시세 못 받음: {type(e).__name__}")
        return
    p = q["price"]
    out.append(f"{q['name']}({code}) {p:,.0f}원 ({q['chg%']:+.2f}%)  상태 {q['status']}/{q['session']}  시각 {q['at']}")
    if q["open"]:
        f = lambda v, sp=",.0f": "?" if v is None else format(v, sp)
        out.append(f"  시가 {f(q['open'])} ({f(pct(q['open'], q['prev']), '+.1f')}%)  고가 {f(q['high'])}  저가 {f(q['low'])}"
                   f"  시가 대비 {f(pct(p, q['open']), '+.1f')}%  거래량 {f(q['vol'])}주 ({f(q['value억'])}억)")

    # 직전 점검 대비
    log = NOTES / f"live_{code}.csv"
    last = None
    if log.exists():
        rows = [r for r in csv.DictReader(log.open(encoding="utf-8")) if r["time"].startswith(now.strftime("%Y-%m-%d"))]
        last = rows[-1] if rows else None
    if last:
        lp = float(last["price"] or 0)
        dv = (q["vol"] or 0) - float(last["vol"] or 0)
        out.append(f"  직전 점검({last['time'][11:16]}) 대비 {pct(p, lp):+.1f}%, 그 사이 거래량 {dv:,.0f}주")

    # 확인선
    lv = sorted(cfg.get("levels", []), key=lambda x: -x[0])
    if lv:
        out.append("  확인선:")
        placed = False
        for price, label in lv:
            if not placed and p >= price:
                out.append(f"    ▶ 지금 {p:,.0f}")
                placed = True
            out.append(f"      {price:,.0f} {label} ({pct(p, price):+.1f}%)")
        if not placed:
            out.append(f"    ▶ 지금 {p:,.0f}  (모든 확인선 아래)")

    # 수급 (오늘 줄)
    for src, fn in (("네이버", naver_flow), ("토스", toss_flow)):
        try:
            f = fn(code, today)
            out.append(f"  수급({src}) " + ("오늘 자료 아직 없음" if not f else
                                          "  ".join(f"{k} {fmt_q(v)}" for k, v in f.items())))
        except Exception as e:
            out.append(f"  수급({src}) 못 받음: {str(e)[:60] or type(e).__name__}")
    print("\n".join(out))

    NOTES.mkdir(exist_ok=True)
    new = not log.exists()
    with log.open("a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "price", "vol", "high", "low"])
        w.writerow([now.isoformat(timespec="minutes"), p, q["vol"], q["high"], q["low"]])


def main():
    cfgs = {}
    cf = NOTES / "live.json"
    if cf.exists():
        cfgs = json.loads(cf.read_text(encoding="utf-8"))
    codes = sys.argv[1:] or list(cfgs) or ["150900"]
    for c in codes:
        check(c, cfgs.get(c, {}))


if __name__ == "__main__":
    main()
