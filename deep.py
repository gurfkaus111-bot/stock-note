# -*- coding: utf-8 -*-
"""
종목 깊게 보기 자료 모으기 (집 PC 전용, 조회만, 주문 기능 없음).

단타 분석 에이전트가 읽을 숫자를 미리 계산해 data/deep/<종목코드>.json 에 쓴다.
에이전트는 여기 있는 숫자만 쓰고 숫자를 지어내지 않는다.

  python deep.py 126340 010170      종목코드 여러 개

모으는 것
- 토스: 최근 250거래일(약 1년) 투자자별 순매수(기관을 연기금·사모·투신·금융투자·보험·은행·기타금융으로 나눔, 기타법인), 공매도 수량·금액·비율
- 시세: FinanceDataReader 일봉
- 뉴스: 구글 뉴스 (최근 7일)
- 공시: DART (.env 에 DART_API_KEY 가 있을 때만)
계산하는 것 (비나텍 인수인계 문서의 방법을 그대로 씀)
- 주체별 순매수 금액(억원) = 순매수 주식 수 × 그날 대표가격((고가+저가+종가)/3)
- 주체별 '당일 수급 ↔ 당일 등락률' 상관계수, '다음 날 등락률' 상관계수
- 2일 연속 순매수·큰 순매수 뒤 '3일 안에' 성적 (다음날 종가, 3일 내 최고·최저, 익절선·손절선 먼저 닿은 횟수)
- 진입법 성적: 20일선 눌림 반등, 5일선 지지, 거래량 돌파 (+ 주인공 주체 매수) 를 이 종목 과거 1년에 적용
- 주체별 추정 평단가 (평균단가법: 사면 평단에 더하고, 팔면 평단으로 실현손익, 잔량이 0이 되면 새 사이클)
"""

import datetime as dt
import io
import json
import os
import re
import sys
import time
import urllib.parse
import zipfile

import FinanceDataReader as fdr
import numpy as np
import pandas as pd
import requests

import toss
from collect import DATA, ROOT, news, now, r1, save, universe

DEEP = DATA / "deep"
NOTES = ROOT / "notes"           # 사용자가 준 종목 메모 (GitHub에 안 올림)

WHO = {  # 화면 이름: 토스 항목
    "개인": ("individual",), "외국인": ("foreigner",), "기관": ("institution",),
    "연기금": ("institution", "pensionFund"), "사모": ("institution", "privateEquityFund"),
    "투신": ("institution", "trust"), "금융투자": ("institution", "financialInvestment"),
    "보험": ("institution", "insurance"), "은행": ("institution", "bank"),
    "기타금융": ("institution", "otherFinancialInstitution"), "기타법인": ("otherCorporation",),
}
DAYS = 250    # 수급 분석 기간 (거래일, 약 1년). 사용자가 2026-12-06 표본을 늘리려고 120 → 250으로 정함
MAIN = ["사모", "연기금", "투신", "금융투자", "기관", "외국인", "개인", "기타법인"]   # 통계를 낼 주체


# ── 토스 (60일씩 거꾸로 넘겨 받기) ────────────────────────────
def _pages(path, code, days):
    out, until = [], None
    while len(out) < days:
        params = {"count": 60}
        if until:
            params["until"] = until
        res = toss._get(path, params, symbol=code)
        out += res["records"]
        until = res.get("nextUntil")
        if not res["records"] or not until:
            break
        time.sleep(0.15)
    return out[:days]


def investor_rows(code, days=DAYS):
    rows = []
    for r in _pages("/api/v1/stocks/{symbol}/investor-trading", code, days):
        row = {"date": r["date"]}
        for name, keys in WHO.items():
            v = r.get(keys[0]) if len(keys) == 1 else ((r.get("institution") or {}).get("breakdown") or {}).get(keys[1])
            row[name] = None if not v or v.get("netBuyVolume") is None else int(v["netBuyVolume"])
        fh = r.get("foreignerHolding") or {}
        row["외국인보유율"] = None if fh.get("holdingRate") is None else float(fh["holdingRate"]) * 100
        rows.append(row)
    return rows


def short_rows(code, days=120):
    return [{"date": r["date"], "수량": int(r["shortSellingVolume"]),
             "금액억": r1(float(r["shortSellingAmount"]) / 1e8, 1) if r.get("shortSellingAmount") else None,
             "비율": None if r.get("shortSellingVolumeRate") is None else r1(float(r["shortSellingVolumeRate"]) * 100, 2)}
            for r in _pages("/api/v1/stocks/{symbol}/short-selling", code, days)]


# ── DART 공시 (키가 있을 때만) ────────────────────────────────
def _dart_key():
    toss.load_dotenv()
    return os.environ.get("DART_API_KEY", "").strip()


def dart_corp_code(stock_code, key):
    """종목코드 → DART 고유번호. 목록 파일은 한 번 받아 data/deep/_dart_corp.json 에 보관."""
    cache = DEEP / "_dart_corp.json"
    m = {}
    if cache.exists() and time.time() - cache.stat().st_mtime < 30 * 86400:
        m = json.loads(cache.read_text(encoding="utf-8"))
    if not m:
        r = requests.get("https://opendart.fss.or.kr/api/corpCode.xml", params={"crtfc_key": key}, timeout=60)
        z = zipfile.ZipFile(io.BytesIO(r.content))
        xml = z.read(z.namelist()[0]).decode("utf-8")
        for corp, sc in re.findall(r"<corp_code>(\d+)</corp_code>.*?<stock_code>\s*(\d{6})?\s*</stock_code>", xml, re.S):
            if sc:
                m[sc] = corp
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(m), encoding="utf-8")
    return m.get(stock_code)


def disclosures(stock_code, days=60):
    key = _dart_key()
    if not key:
        return None, "DART 키가 없어서 공시는 못 봤어요 (.env 에 DART_API_KEY)"
    try:
        corp = dart_corp_code(stock_code, key)
        if not corp:
            return [], "DART에서 이 종목을 못 찾았어요"
        r = requests.get("https://opendart.fss.or.kr/api/list.json", timeout=20, params={
            "crtfc_key": key, "corp_code": corp, "page_count": 50,
            "bgn_de": (dt.date.today() - dt.timedelta(days=days)).strftime("%Y%m%d"),
            "end_de": dt.date.today().strftime("%Y%m%d")})
        j = r.json()
        if j.get("status") == "013":           # 조회된 공시 없음
            return [], None
        if j.get("status") != "000":
            return None, f"DART 오류 {j.get('status')}: {j.get('message')}"
        return [{"date": f"{x['rcept_dt'][:4]}-{x['rcept_dt'][4:6]}-{x['rcept_dt'][6:]}", "title": x["report_nm"].strip(),
                 "by": x.get("flr_nm", ""),
                 "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={x['rcept_no']}"} for x in j.get("list", [])], None
    except Exception as e:
        return None, f"공시 못 받음: {type(e).__name__}"


# ── 계산 ──────────────────────────────────────────────────────
def avg_cost(df, who):
    """평균단가법 추정 평단. 잔량이 0 이하가 되면 거기서 사이클을 새로 시작."""
    pos = cost = realized = 0.0
    start = None
    for d, r in df.iterrows():
        sh, px = r[who], r["px"]
        if sh != sh or px != px or sh == 0:
            continue
        if sh > 0:
            if pos <= 0:
                pos, cost, realized, start = 0.0, 0.0, 0.0, d
            cost += sh * px
            pos += sh
        elif pos > 0:
            sell = min(-sh, pos)
            avg = cost / pos
            realized += sell * (px - avg)
            cost -= sell * avg
            pos -= sell
    if pos <= 0:
        return {"보유추정": False, "설명": "기간 안에 산 만큼 다 팔았거나 계속 팔기만 했어요"}
    avg = cost / pos
    last = df["Close"].iloc[-1]
    return {"보유추정": True, "사이클시작": start.strftime("%Y-%m-%d"), "평단": int(round(avg)),
            "잔량주": int(pos), "잔량억": r1(pos * last / 1e8, 1), "현재가대비%": r1((last / avg - 1) * 100, 1),
            "실현손익억": r1(realized / 1e8, 1)}


# ── "3일 안에" 성적 세기 ─────────────────────────────────────
# 신호 난 날(t)에 산다고 치고 t+1 ~ t+3 거래일 동안을 본다. 다음날 바로 팔 수도 있으니
# '3일 뒤 하루'가 아니라 '3일 안에' 얼마나 올랐나·빠졌나, 익절선과 손절선 중 어디에 먼저 닿았나를 센다.
# 익절선 = 진입가 + 1.5×ATR, 손절선 = 진입가 − 1×ATR (ATR = 최근 14일 하루 평균 움직임 폭).
# 같은 날 둘 다 닿으면 손절로 친다 (보수적으로). 3일 안에 아무 데도 안 닿으면 3일째 종가에 판다.
HOLD, K_STOP, K_TGT = 3, 1.0, 1.5


def fwd(df, mask, entry="close"):
    """entry='close': 신호날 종가(≈애프터마켓)에 삼 / 'open': 다음날 시가(≈프리마켓·시초가)에 삼"""
    H, L, C, O, A = (df[k].to_numpy() for k in ("High", "Low", "Close", "Open", "atr"))
    d1, hi, lo, res, rule, gaps = [], [], [], [], [], []
    for i in np.flatnonzero(mask.fillna(False).to_numpy()):
        if i + HOLD >= len(df) or A[i] != A[i]:
            continue                                     # 아직 3일이 안 지난 최근 신호는 빼고 셈
        e = C[i] if entry == "close" else O[i + 1]
        if not e > 0:
            continue
        stop, tgt = e - K_STOP * A[i], e + K_TGT * A[i]
        days = range(i + 1, i + 1 + HOLD)
        d1.append(C[i + 1] / e - 1)
        hi.append(max(H[j] for j in days) / e - 1)
        lo.append(min(L[j] for j in days) / e - 1)
        gaps.append(O[i + 1] / C[i] - 1)
        out = None
        for j in days:
            if L[j] <= stop:
                out = ("손절", stop / e - 1); break
            if H[j] >= tgt:
                out = ("익절", tgt / e - 1); break
        out = out or ("시간", C[i + HOLD] / e - 1)
        res.append(out[0]); rule.append(out[1])
    n = len(res)
    if not n:
        return {"횟수": 0}
    m = lambda xs: r1(np.mean(xs) * 100, 1)
    return {"횟수": n, "다음날종가평균%": m(d1), "다음날상승": f"{sum(x > 0 for x in d1)}/{n}",
            "3일내최고평균%": m(hi), "3일내최저평균%": m(lo),
            "익절먼저": f"{res.count('익절')}/{n}", "손절먼저": f"{res.count('손절')}/{n}",
            "규칙수익평균%": m(rule), "다음날시가갭평균%": m(gaps)}


def both(df, mask):
    """애프터(종가) 진입 성적 + 다음날 시가 진입의 핵심 두 숫자"""
    a, o = fwd(df, mask), fwd(df, mask, "open")
    if a["횟수"]:
        a["시가진입"] = {"익절먼저": o.get("익절먼저"), "규칙수익평균%": o.get("규칙수익평균%")}
    m = mask.fillna(False)
    a["오늘신호"] = bool(m.iloc[-1])
    a["최근신호일"] = m[m].index[-1].strftime("%Y-%m-%d") if m.any() else None
    return a


def signal_stats(df, who, thr, big):
    a, ret, nxt = df[who + "억"], df["chg"], df["chg"].shift(-1)
    out = {"당일상관": r1(a.corr(ret), 2), "다음날상관": r1(a.corr(nxt), 2)}
    out["2일연속매수"] = both(df, (a > thr) & (a.shift(1) > thr))
    out["2일연속매도"] = both(df, (a < -thr) & (a.shift(1) < -thr))
    out["큰매수"] = {"기준억": big, **both(df, a > big)}
    s, n = 0, 0                          # 지금 몇 일 연속인지 (+ 매수 / − 매도)
    for v in a.iloc[::-1]:
        if v == 0 or v != v or (s and np.sign(v) != s):
            break
        s, n = np.sign(v), n + 1
    out["지금연속"] = int(n * s)
    return out


def setups(df, best):
    """가격으로 정한 진입법들 — 이 종목에서 과거에 어떤 게 통했나"""
    c, h, l, o, v = df["Close"], df["High"], df["Low"], df["Open"], df["Volume"]
    up20 = df["ma20"] > df["ma20"].shift(5)                   # 20일선이 오르는 중 (큰 흐름 위)
    confirm = (c > h.shift(1)) & (c > o)                       # 어제 고가 위 양봉 마감 = 반등 확인
    pull20 = up20 & (l.rolling(3).min() <= df["ma20"] * 1.02) & (c > df["ma20"]) & confirm
    pull5 = (df["ma5"] > df["ma20"]) & up20 & (l <= df["ma5"] * 1.01) & (c > df["ma5"]) & (c > o)
    brk = (c > df["hh20"]) & (v >= 1.5 * df["v20"])
    flow = df[best + "억"] > 0
    return {
        "눌림반등_20일선": {"설명": "20일선이 오르는 중, 최근 3일 안에 20일선 근처(+2%)까지 눌렸다가 어제 고가 위 양봉으로 마감",
                       **both(df, pull20)},
        "눌림반등_20일선+주인공매수": {"설명": f"위 조건 + 그날 {best}(같이 움직이는 정도가 가장 큰 주체) 순매수", **both(df, pull20 & flow)},
        "5일선지지": {"설명": "5일선이 20일선 위(강한 흐름), 5일선 근처까지 밀렸다가 5일선 위 양봉 마감", **both(df, pull5)},
        "돌파": {"설명": "20일 최고 종가를 넘어 마감 + 거래량이 20일 평균의 1.5배 이상", **both(df, brk)},
        "돌파+주인공매수": {"설명": f"돌파 + 그날 {best} 순매수", **both(df, brk & flow)},
    }


def levels(df):
    c = df["Close"]
    lo_i = c.iloc[-40:].idxmin()
    hi = c.loc[lo_i:].max()
    lo = c.loc[lo_i]
    return {"ma5": r1(c.rolling(5).mean().iloc[-1], 0), "ma20": r1(c.rolling(20).mean().iloc[-1], 0),
            "ma60": r1(c.rolling(60).mean().iloc[-1], 0), "ma120": r1(c.rolling(120).mean().iloc[-1], 0),
            "20일고가": r1(df["High"].iloc[-20:].max(), 0), "20일저가": r1(df["Low"].iloc[-20:].min(), 0),
            "최근저점종가": {"date": lo_i.strftime("%Y-%m-%d"), "price": r1(lo, 0)},
            "그뒤고점종가": r1(hi, 0),
            "되돌림50%": r1(hi - (hi - lo) * 0.5, 0), "되돌림61.8%": r1(hi - (hi - lo) * 0.618, 0)}


def deep(code):
    w = next((x for x in universe() if x["ticker"] == code), None)
    name = w["name"] if w else code
    out = {"ticker": code, "name": name, "made_at": now().isoformat(timespec="minutes"), "notes": []}
    px = fdr.DataReader(code, (dt.date.today() - dt.timedelta(days=DAYS * 2 + 60)).isoformat())[["Open", "High", "Low", "Close", "Volume"]]
    halt = px["Open"] <= 0                            # 거래정지 날은 시가·고가·저가가 0 → 종가로 채움
    px.loc[halt, ["Open", "High", "Low"]] = px.loc[halt, "Close"]
    c = px["Close"]                                  # 이평선·ATR은 더 긴 시세로 미리 계산 (분석 첫날부터 값이 있게)
    px["ma5"], px["ma20"] = c.rolling(5).mean(), c.rolling(20).mean()
    px["hh20"] = c.shift(1).rolling(20).max()
    px["v20"] = px["Volume"].shift(1).rolling(20).mean()
    tr = pd.concat([px["High"] - px["Low"], (px["High"] - c.shift(1)).abs(), (px["Low"] - c.shift(1)).abs()], axis=1).max(axis=1)
    px["atr"] = tr.rolling(14).mean()
    px.index = px.index.strftime("%Y-%m-%d")
    inv = pd.DataFrame(investor_rows(code)).set_index("date").sort_index()
    df = px.join(inv, how="inner")
    df["px"] = (df["High"] + df["Low"] + df["Close"]) / 3
    df["chg"] = px["Close"].pct_change().reindex(df.index) * 100
    df["value억"] = df["Volume"] * df["px"] / 1e8
    for k in WHO:
        df[k + "억"] = df[k] * df["px"] / 1e8
    df.index = pd.to_datetime(df.index)
    avg_val = df["value억"].iloc[-60:].mean()
    thr, big = r1(max(3.0, avg_val * 0.01), 1), r1(max(5.0, avg_val * 0.02), 1)   # 하루 기준 금액 (거래대금에 맞춤)
    last = df.iloc[-1]
    out.update({
        "date": df.index[-1].strftime("%Y-%m-%d"), "price": int(last["Close"]), "chg": r1(last["chg"], 2),
        "기간": f"{df.index[0]:%Y-%m-%d} ~ {df.index[-1]:%Y-%m-%d} ({len(df)}거래일)",
        "기준금액억": {"연속매수": thr, "큰매수": big, "설명": "최근 60일 평균 거래대금의 1%·2% (최소 3억·5억)"},
        "평균거래대금억": r1(avg_val, 0),
        "통계": {k: signal_stats(df, k, thr, big) for k in MAIN},
        "ATR": {"원": int(last["atr"]), "%": r1(last["atr"] / last["Close"] * 100, 1),
                "설명": "최근 14일 하루 평균 움직임 폭. 성적 셀 때 익절선 +1.5×ATR, 손절선 −1×ATR, 최대 3거래일 보유"},
        "진입법성적": None,
        "추정평단": {k: avg_cost(df, k) for k in ("사모", "연기금", "투신", "금융투자", "외국인", "기관")},
        "가격대": levels(df),
        "최근20일": [{"date": d.strftime("%Y-%m-%d"), "고가": int(r["High"]), "저가": int(r["Low"]), "종가": int(r["Close"]), "등락%": r1(r["chg"], 2),
                    "거래대금억": r1(r["value억"], 0), **{k: r1(r[k + "억"], 1) for k in MAIN}}
                   for d, r in df.iloc[-20:].iterrows()],
        "계산법": "금액 = 순매수 주식 수 × 그날 (고가+저가+종가)/3. 성적은 '3일 안에' 기준: 신호날 종가(≈애프터마켓)에 사서 다음 3거래일 동안 최고·최저, 익절선(+1.5×ATR)과 손절선(−1×ATR) 중 먼저 닿은 쪽(같은 날 둘 다면 손절), 안 닿으면 3일째 종가. 시가진입 = 다음날 시가(≈프리마켓·시초가)에 산 경우. 순매수 기준이라 실제 매수·매도 총량과 펀드별 평단은 알 수 없음. 표본이 적으면 통계는 참고만.",
    })
    corr = lambda k: out["통계"][k]["당일상관"]
    best = max(MAIN, key=lambda k: corr(k) if isinstance(corr(k), (int, float)) and corr(k) == corr(k) else -9)
    out["주인공후보"] = best
    out["진입법성적"] = setups(df, best)
    try:
        sh = short_rows(code)
        out["공매도최근10일"] = sh[:10]
        rates = [x["비율"] for x in sh if x["비율"] is not None]
        out["공매도평균비율"] = r1(np.mean(rates), 2) if rates else None
    except toss.TossError as e:
        out["notes"].append(f"공매도 못 받음: {e}")
    try:
        out["뉴스"] = news(f'"{name}"', hours=24 * 7, limit=12)
    except Exception as e:
        out["뉴스"] = []
        out["notes"].append(f"뉴스 못 받음: {type(e).__name__}")
    out["공시"], why = disclosures(code)
    if why:
        out["notes"].append(why)
    note = NOTES / f"{code}.md"
    out["사용자메모"] = str(note.relative_to(ROOT)).replace("\\", "/") if note.exists() else None
    save(DEEP / f"{code}.json", out)
    return out


def main(argv):
    codes = argv[1:]
    if not codes:
        print("사용법: python deep.py 126340 010170")
        return 1
    ok, msg = toss.key_status()
    if not ok:
        print(f"토스 키가 없어서 수급을 받을 수 없어요: {msg}")
        return 1
    bad = 0
    for c in codes:
        try:
            d = deep(c)
            pe = d["추정평단"]["사모"]
            print(f"{d['name']}({c}) {d['date']} 종가 {d['price']:,} · {d['기간']} · 사모 평단 {pe.get('평단', '—')} · 안내 {d['notes']}")
        except toss.TossError as e:
            bad += 1
            print(f"{c}: 토스 자료 못 받음 — {e}")
        except Exception as e:
            bad += 1
            print(f"{c}: 못 만듦 — {type(e).__name__}: {e}")
    return 1 if bad == len(codes) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
