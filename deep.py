# -*- coding: utf-8 -*-
"""
종목 깊게 보기 자료 모으기 (집 PC 전용, 조회만, 주문 기능 없음).

단타 분석 에이전트가 읽을 숫자를 미리 계산해 data/deep/<종목코드>.json 에 쓴다.
에이전트는 여기 있는 숫자만 쓰고 숫자를 지어내지 않는다.

  python deep.py 126340 010170      종목코드 여러 개

모으는 것
- 토스: 최근 120거래일 투자자별 순매수(기관을 연기금·사모·투신·금융투자·보험·은행·기타금융으로 나눔, 기타법인), 공매도 수량·금액·비율
- 시세: FinanceDataReader 일봉
- 뉴스: 구글 뉴스 (최근 7일)
- 공시: DART (.env 에 DART_API_KEY 가 있을 때만)
계산하는 것 (비나텍 인수인계 문서의 방법을 그대로 씀)
- 주체별 순매수 금액(억원) = 순매수 주식 수 × 그날 대표가격((고가+저가+종가)/3)
- 주체별 '당일 수급 ↔ 당일 등락률' 상관계수, '다음 날 등락률' 상관계수
- 2일 연속 순매수(하루 기준 금액 초과) 뒤 3거래일 수익률, 큰 순매수 다음 날 상승 비율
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


def investor_rows(code, days=120):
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


def signal_stats(df, who, thr, big):
    a, ret, nxt = df[who + "억"], df["chg"], df["chg"].shift(-1)
    c3 = df["Close"].shift(-3) / df["Close"] - 1
    out = {"당일상관": r1(a.corr(ret), 2), "다음날상관": r1(a.corr(nxt), 2)}
    o1 = df["Open"].shift(-1)                       # 신호 다음날 시가 (프리마켓·시초가에 사는 경우)
    gap = (o1 / df["Close"] - 1) * 100              # 다음날 시가가 신호날 종가보다 몇 % 높게 시작했나
    o3 = (df["Close"].shift(-3) / o1 - 1) * 100     # 다음날 시가에 사서 신호 3거래일 뒤 종가까지

    def buy_at(cond):                               # 매수 신호 뒤 두 가지 진입 방법 비교
        g, r = gap[cond].dropna(), o3[cond].dropna()
        return {"다음날시가갭평균%": r1(g.mean(), 1) if len(g) else None,
                "갭상승": f"{int((g > 0).sum())}/{len(g)}",
                "시가매수3일후평균%": r1(r.mean(), 1) if len(r) else None,
                "시가매수상승": f"{int((r > 0).sum())}/{len(r)}"}

    for name, cond in (("2일연속매수", (a > thr) & (a.shift(1) > thr)), ("2일연속매도", (a < -thr) & (a.shift(1) < -thr))):
        hit = c3[cond].dropna() * 100
        out[name] = {"횟수": int(len(hit)), "3일후평균%": r1(hit.mean(), 1) if len(hit) else None,
                     "상승": f"{int((hit > 0).sum())}/{len(hit)}"}
        if name == "2일연속매수":
            out[name].update(buy_at(cond))
    nb = nxt[a > big].dropna()
    out["큰매수다음날"] = {"기준억": big, "횟수": int(len(nb)), "다음날상승": f"{int((nb > 0).sum())}/{len(nb)}",
                       **buy_at(a > big)}
    s, n = 0, 0                          # 지금 몇 일 연속인지 (+ 매수 / − 매도)
    for v in a.iloc[::-1]:
        if v == 0 or v != v or (s and np.sign(v) != s):
            break
        s, n = np.sign(v), n + 1
    out["지금연속"] = int(n * s)
    return out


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
    px = fdr.DataReader(code, (dt.date.today() - dt.timedelta(days=400)).isoformat())[["Open", "High", "Low", "Close", "Volume"]]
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
        "추정평단": {k: avg_cost(df, k) for k in ("사모", "연기금", "투신", "금융투자", "외국인", "기관")},
        "가격대": levels(df),
        "최근20일": [{"date": d.strftime("%Y-%m-%d"), "종가": int(r["Close"]), "등락%": r1(r["chg"], 2),
                    "거래대금억": r1(r["value억"], 0), **{k: r1(r[k + "억"], 1) for k in MAIN}}
                   for d, r in df.iloc[-20:].iterrows()],
        "계산법": "금액 = 순매수 주식 수 × 그날 (고가+저가+종가)/3. 3일후평균%·상승 = 신호날 종가(애프터마켓 매수와 비슷)에 사서 3거래일 뒤 종가, 시가매수 = 다음날 시가(프리마켓·시초가)에 사서 같은 날 종가까지. 순매수 기준이라 실제 매수·매도 총량과 펀드별 평단은 알 수 없음. 표본이 적으면 통계는 참고만.",
    })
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
