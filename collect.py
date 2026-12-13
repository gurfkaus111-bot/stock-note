# -*- coding: utf-8 -*-
"""
자료 모으기 (무료, AI 없음, 주문 기능 없음).

  python collect.py            관심종목(시세·뉴스) + 지금 시간대 브리핑 + 채점
  python collect.py us         07:00 미국장 브리핑 자료만 다시
  python collect.py mid        10:30 한국장 중간 자료만 다시
  python collect.py close      18:00 한국장 마감 자료만 다시
  python collect.py all us     관심종목 + 정해 준 시간대 (GitHub 자동 실행용)

결과 (web 화면이 읽음):
  data/latest.json             관심종목 시세·차트 요약·뉴스
  data/briefs/날짜.json         시간대별 뉴스 제목, 지수, 주도 업종·종목, 핫종목
  data/score.json              Claude 평가 채점 (평가 후 3거래일)
  data/logos/                  회사 마크
GitHub Actions(클라우드)가 정해진 시간에 이 파일을 돌린다.
토스 수급은 집 PC에서만 받을 수 있어서 flows.py가 따로 data/flows.json 에 쓴다.
Claude 평가·요약은 클로드코드가 data/claude/날짜.json 에 쓴다 (CLAUDE.md 참고).
클라우드와 집 PC가 같은 파일을 고치지 않게 나눠 두었다 (올릴 때 충돌 방지).
못 받은 자료는 가짜 값 없이 notes에 이유를 남긴다.
"""

import datetime as dt
import email.utils
import json
import re
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import feedparser
import FinanceDataReader as fdr
import numpy as np
import pandas as pd
import requests

from sectors import ABOUT, SECTORS, US_DOMAINS
from watchlist import WATCHLIST

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
KST = dt.timezone(dt.timedelta(hours=9))
SLOTS = {"us": "07:00 미국장", "mid": "10:30 한국장", "close": "18:00 한국장 마감"}


def now():
    return dt.datetime.now(KST)


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    tmp.replace(path)


def load(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def r1(x, n=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


# ── 시세·차트 요약 ─────────────────────────────────────────
def daily(ticker, days=260):
    df = fdr.DataReader(ticker, (dt.date.today() - dt.timedelta(days=days)).isoformat())
    if df is None or df.empty:
        raise ValueError("시세가 비어 있어요")
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()


def rsi(c, n=14):
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n).mean()
    return 100 - 100 / (1 + up / dn)


def stock_stats(df):
    c, v = df["Close"], df["Volume"]
    last = df.iloc[-1]

    def ret(n):
        return (c.iloc[-1] / c.iloc[-1 - n] - 1) * 100 if len(c) > n else None

    ma = {n: c.rolling(n).mean().iloc[-1] for n in (5, 20, 60)}
    vol_base = v.iloc[-21:-1].mean() if len(v) > 21 else None
    return {
        "date": df.index[-1].strftime("%Y-%m-%d"), "price": r1(last["Close"], 4),
        "chg": r1(ret(1)), "chg5": r1(ret(5)), "chg20": r1(ret(20)),
        "open": r1(last["Open"], 4), "high": r1(last["High"], 4), "low": r1(last["Low"], 4),
        "ma5": r1(ma[5], 4), "ma20": r1(ma[20], 4), "ma60": r1(ma[60], 4),
        "vol_ratio": r1(v.iloc[-1] / vol_base) if vol_base else None,
        "rsi": r1(rsi(c).iloc[-1], 1),
        "high20": r1(df["High"].iloc[-20:].max(), 4), "low20": r1(df["Low"].iloc[-20:].min(), 4),
        "spark": [r1(x, 4) for x in c.iloc[-30:]],
        "box": box_range(df),
        "ma": ma_trend(df),
    }


# ── 이평선(이동평균선) 분석 ─────────────────────────────────
# 전광판에 나오는 순서. 혼조는 전광판에 안 나온다
MA_KINDS = ["돌파", "골든크로스", "눌림목", "정배열", "이탈", "역배열", "혼조"]


def ma_trend(df):
    """5·20·60·120일 이평선으로 지금 상태를 한 가지로 분류한다 (단기 추세매매 관점)."""
    c, v = df["Close"], df["Volume"]
    if len(c) < 70:
        return None
    m = {n: c.rolling(n).mean() for n in (5, 20, 60, 120)}
    val = {n: m[n].iloc[-1] for n in m}
    p = c.iloc[-1]
    has120 = val[120] == val[120]
    gap = {n: (p / val[n] - 1) * 100 if val[n] == val[n] else None for n in m}
    slope20 = (m[20].iloc[-1] / m[20].iloc[-6] - 1) * 100            # 20일선이 5일 동안 오른 정도
    vol_base = v.iloc[-21:-1].mean()
    vr = float(v.iloc[-1] / vol_base) if vol_base else 0.0
    up_align = val[5] > val[20] > val[60] and (not has120 or val[60] > val[120])
    dn_align = val[5] < val[20] < val[60] and (not has120 or val[60] < val[120])
    d = (m[5] - m[20]).iloc[-4:]                                       # 최근 3일 안의 5일선·20일선 교차
    golden = next((3 - i for i in range(1, 4) if d.iloc[i] > 0 >= d.iloc[i - 1]), None)
    dead = next((3 - i for i in range(1, 4) if d.iloc[i] < 0 <= d.iloc[i - 1]), None)
    up_through = [n for n in (20, 60) if c.iloc[-1] > m[n].iloc[-1] and c.iloc[-2] <= m[n].iloc[-2]]
    dn_through = [n for n in (20, 60) if c.iloc[-1] < m[n].iloc[-1] and c.iloc[-2] >= m[n].iloc[-2]]
    was_above = ((c / m[20] - 1) * 100).iloc[-10:-1].max()             # 최근 열흘 중 20일선 위로 가장 떠 있던 정도
    order = "5>20>60" + (">120" if has120 else "")
    when = lambda k: "오늘" if k == 0 else f"{k}일 전"

    if up_through and vr >= 1.5:
        kind, why = "돌파", f"오늘 {'·'.join(map(str, up_through))}일선을 위로 뚫음 · 거래량 평소의 {vr:.1f}배"
    elif golden is not None and p > val[5] and p > val[20]:          # 교차 뒤에도 5일선 위에서 버티는 중
        kind, why = "골든크로스", f"{when(golden)} 5일선이 20일선을 위로 교차 (골든크로스)"
    elif val[20] > val[60] and slope20 > 0 and -3 <= gap[20] <= 2 and was_above >= 4:
        kind, why = "눌림목", f"오르던 20일선 근처로 내려옴 (20일선 대비 {gap[20]:+.1f}%)"
    elif up_align and p > val[20]:
        kind, why = "정배열", f"{order}일선 정배열 · 20일선 위 {gap[20]:+.1f}%" + (" · 많이 떠 있음" if gap[20] > 15 else "")
    elif dn_through or dead is not None:
        kind = "이탈"
        why = f"오늘 {'·'.join(map(str, dn_through))}일선 아래로 내려옴" if dn_through else f"{when(dead)} 5일선이 20일선 아래로 교차 (데드크로스)"
    elif dn_align and p < val[20]:
        kind, why = "역배열", f"{order.replace('>', '<')}일선 역배열 · 20일선 아래 {gap[20]:+.1f}%"
    else:
        kind, why = "혼조", "이평선 방향이 섞여 있음"
    return {"kind": kind, "why": why,
            "align": "정배열" if up_align else "역배열" if dn_align else "섞임",
            **{f"ma{n}": r1(val[n], 4) for n in m}, **{f"gap{n}": r1(gap[n], 1) for n in m},
            "slope20": r1(slope20, 1), "vol_ratio": r1(vr, 1)}


def chart_series(df, n=60):
    """종목 상세의 이평선 그림용 (최근 n거래일 종가와 5·20·60일선). latest.json 이 커지지 않게 따로 저장."""
    c = df["Close"]

    def small(x):   # 1000 넘는 가격은 정수로 (파일 크기 줄이기)
        return None if x != x else int(round(x)) if abs(x) >= 1000 else round(float(x), 2)
    return {"d": [x.strftime("%m-%d") for x in df.index[-n:]],
            "c": [small(x) for x in c.iloc[-n:]],
            **{f"m{k}": [small(x) for x in c.rolling(k).mean().iloc[-n:]] for k in (5, 20, 60)}}


BOX_MIN_DAYS = 10  # 최소 이만큼(거래일) 이어져야 박스로 친다


def _box_width(c):
    """박스로 볼 폭(%). 평소 하루 움직임의 4배, 8~15% 사이 (조용한 종목은 좁게, 출렁이는 종목은 넓게)."""
    daily = (c.pct_change().abs() * 100).iloc[-60:].median()
    return float(min(15.0, max(8.0, 4 * daily))) if daily == daily else 10.0


def _box_days(c, width):
    """끝에서부터 거꾸로, 종가 폭이 width% 안인 가장 긴 기간(거래일)."""
    best = None
    for n in range(BOX_MIN_DAYS, min(len(c), 120) + 1):
        w = c.iloc[-n:]
        if (w.max() / w.min() - 1) * 100 <= width:
            best = n
        else:
            break   # 기간을 늘리면 폭은 줄지 않으니 여기서 끝
    return best


def box_range(df):
    """횡보(박스권) 찾기. 종가 기준 위·아래 가격, 며칠째인지, 오늘 돌파/이탈했는지."""
    c = df["Close"]
    width = _box_width(c)
    state, n, base = "박스 안", _box_days(c, width), c
    if not n:                       # 오늘 박스를 벗어났는지: 어제까지의 박스로 다시 본다
        n, base = _box_days(c.iloc[:-1], width), c.iloc[:-1]
        if not n:
            return None
        state = "위로 돌파" if c.iloc[-1] > base.iloc[-n:].max() else "아래로 이탈"
    w = base.iloc[-n:]
    top, bot = w.max(), w.min()
    return {"state": state, "days": n, "since": w.index[0].strftime("%Y-%m-%d"),
            "top": r1(top, 4), "bottom": r1(bot, 4), "width": r1((top / bot - 1) * 100, 1),
            "pos": r1((c.iloc[-1] - bot) / (top - bot) * 100, 0) if top > bot else None,
            "rule": f"종가가 {width:.0f}% 폭 안에서 {BOX_MIN_DAYS}거래일 이상 (이 종목 평소 움직임 기준)"}


# ── 뉴스 (구글 뉴스 RSS, 무료) ─────────────────────────────
def news(query, hours=72, limit=8):
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(query)
           + "&hl=ko&gl=KR&ceid=KR:ko")
    feed = feedparser.parse(url)
    cutoff = now() - dt.timedelta(hours=hours)
    items, seen = [], set()
    for e in feed.entries:
        try:
            when = email.utils.parsedate_to_datetime(e.published).astimezone(KST)
        except (TypeError, ValueError, AttributeError):
            continue
        if when < cutoff:
            continue
        src = (e.get("source") or {}).get("title", "")
        title = re.sub(r"\s+-\s+" + re.escape(src) + r"$", "", e.title) if src else e.title
        key = re.sub(r"\W", "", title)[:30]
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title, "source": src, "link": e.link, "time": when.isoformat(timespec="minutes")})
    items.sort(key=lambda x: x["time"], reverse=True)
    return items[:limit]


# ── 회사 마크 ─────────────────────────────────────────────
def logo(key, domain):
    p = DATA / "logos" / f"{key}.png"
    if p.exists():
        return f"data/logos/{key}.png"
    if not domain:
        return None
    # 구글 아이콘 → 없으면 덕덕고 아이콘. 둘 다 없으면 화면에서 글자 동그라미로
    bare = domain.removeprefix("www.")
    for url in (f"https://www.google.com/s2/favicons?domain={bare}&sz=64",
                f"https://www.google.com/s2/favicons?domain=www.{bare}&sz=64",
                f"https://icons.duckduckgo.com/ip3/{bare}.ico"):
        try:
            r = requests.get(url, timeout=10)
        except requests.RequestException:
            continue
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image") and len(r.content) > 100:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.content)
            return f"data/logos/{key}.png"
    return None


def _domain(url):
    if not isinstance(url, str) or not url.strip():
        return ""
    u = re.sub(r"^https?:/*", "", url.strip(), flags=re.I)   # 'https:/abc.com' 같은 잘못된 주소도 처리
    return urllib.parse.urlparse("http://" + u).netloc.removeprefix("www.")


# ── 관심종목 + 섹터 종목 전체 ─────────────────────────────
def universe():
    """관심종목과 섹터 종목을 합친 목록 (코드가 같으면 하나만)."""
    out = {w["ticker"]: dict(w) for w in WATCHLIST}
    for _, stocks in SECTORS:
        for name, code, market in stocks:
            out.setdefault(code, {"name": name, "ticker": code, "market": market, "domain": US_DOMAINS.get(code, "")})
    return list(out.values())


def market_caps(notes):
    """시가총액(원). 한국=한국거래소, 미국=나스닥 공개 자료(달러) × 환율."""
    caps, usdkrw = {}, None
    try:
        k = fdr.StockListing("KRX")
        caps.update({c: float(m) for c, m in zip(k["Code"], k["Marcap"]) if m == m})
    except Exception as e:
        notes.append(f"한국 시가총액 못 받음: {type(e).__name__}")
    try:
        usdkrw = float(fdr.DataReader("USD/KRW", (dt.date.today() - dt.timedelta(days=10)).isoformat())["Close"].dropna().iloc[-1])
        r = requests.get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        for x in r.json()["data"]["rows"]:
            try:
                caps.setdefault(x["symbol"], float(x["marketCap"]) * usdkrw)
            except (TypeError, ValueError):
                pass
    except Exception as e:
        notes.append(f"미국 시가총액 못 받음: {type(e).__name__}")
    return caps, usdkrw


def collect_watchlist():
    notes = []
    homepages = {}
    try:
        desc = fdr.StockListing("KRX-DESC")
        homepages = dict(zip(desc["Code"], desc["HomePage"].map(_domain)))
    except Exception as e:
        notes.append(f"회사 홈페이지 목록 못 받음: {type(e).__name__}")
    caps, usdkrw = market_caps(notes)
    charts = {}

    def one(w):
        item = {k: w[k] for k in ("name", "ticker", "market")}
        item["notes"] = []
        item["about"] = ABOUT.get(w["ticker"], "")
        item["marcap"] = caps.get(w["ticker"])
        try:
            df = daily(w["ticker"])
            item["stats"] = stock_stats(df)
            charts[w["ticker"]] = chart_series(df)
        except Exception as e:
            item["stats"] = None
            item["notes"].append(f"시세 못 받음: {type(e).__name__}")
        q = w.get("query") or (f'"{w["name"]}"' if w["market"] == "KR" else f'{w["name"]} 주가')
        try:
            item["news"] = news(q)
        except Exception as e:
            item["news"] = []
            item["notes"].append(f"뉴스 못 받음: {type(e).__name__}")
        item["logo"] = logo(w["ticker"], w.get("domain") or homepages.get(w["ticker"], ""))
        return item

    with ThreadPoolExecutor(max_workers=6) as pool:
        stocks = list(pool.map(one, universe()))
    no_news = sum(1 for s in stocks if not s["news"])
    if no_news > len(stocks) // 2:
        notes.append(f"{no_news}개 종목은 최근 뉴스가 비어 있어요 (구글 뉴스가 막았을 수 있어요)")
    extra = {"watchlist": [w["ticker"] for w in WATCHLIST],
             "sectors": [{"name": n, "tickers": [c for _, c, _ in st]} for n, st in SECTORS],
             "usdkrw": r1(usdkrw), "ma_kinds": MA_KINDS}
    (DATA / "charts.json").write_text(json.dumps({"collected_at": now().isoformat(timespec="minutes"), "stocks": charts},
                                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return stocks, notes, extra


def indices(symbols):
    out = []
    for sym, name in symbols:
        try:
            df = fdr.DataReader(sym, (dt.date.today() - dt.timedelta(days=20)).isoformat())
            c = df["Close"].dropna()
            out.append({"name": name, "value": r1(c.iloc[-1]), "chg": r1((c.iloc[-1] / c.iloc[-2] - 1) * 100),
                        "date": c.index[-1].strftime("%Y-%m-%d")})
        except Exception as e:
            out.append({"name": name, "value": None, "chg": None, "note": f"못 받음 ({type(e).__name__})"})
    return out


NAVER_IDX = {"KS11": "KOSPI", "KQ11": "KOSDAQ"}


def naver_index(sym, name):
    """코스피·코스닥은 네이버 시세로 (FinanceDataReader가 장 마감 뒤에도 오전 값에 멈춘 적이 있어서)."""
    r = requests.get(f"https://m.stock.naver.com/api/index/{NAVER_IDX[sym]}/basic",
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
    j = r.json()
    num = lambda x: float(str(x).replace(",", ""))
    return {"name": name, "value": r1(num(j["closePrice"])), "chg": r1(num(j["fluctuationsRatio"])),
            "date": j["localTradedAt"][:10], "src": "네이버", "status": j.get("marketStatus")}


def kr_indices():
    out = []
    for sym, name in KR_IDX:
        if sym in NAVER_IDX:
            try:
                out.append(naver_index(sym, name))
                continue
            except Exception:
                pass   # 네이버가 안 되면 원래 방식으로
        out += indices([(sym, name)])
    return out


US_IDX = [("IXIC", "나스닥"), ("US500", "S&P 500"), ("DJI", "다우존스"), ("USD/KRW", "달러 환율")]
KR_IDX = [("KS11", "코스피"), ("KQ11", "코스닥"), ("USD/KRW", "달러 환율")]


# ── 시간대 브리핑 ─────────────────────────────────────────
NV = "https://m.stock.naver.com/api"
NV_H = {"User-Agent": "Mozilla/5.0"}


def _nv(path):
    r = requests.get(f"{NV}/{path}", headers=NV_H, timeout=15)
    r.raise_for_status()
    return r.json()


def naver_market():
    """네이버 업종(79개)별 종목 시세 → 표 한 장. FinanceDataReader 업종 칸이 비어서 바꿈."""
    groups = _nv("stocks/industry?page=1&pageSize=100")["groups"]

    def one(g):
        rows, page = [], 1
        while True:
            st = _nv(f"stocks/industry/{g['no']}?page={page}&pageSize=100").get("stocks") or []
            for x in st:
                if x.get("stockEndType") != "stock":   # ETF·ETN 빼기
                    continue
                rows.append({"Code": x["itemCode"], "Name": x["stockName"], "Industry": g["name"],
                             "Market": (x.get("stockExchangeType") or {}).get("code"),
                             "Close": float(x["closePriceRaw"]), "ChagesRatio": float(x["fluctuationsRatio"]),
                             "amt": float(x["accumulatedTradingValueRaw"]) / 1e8})
            if len(st) < 100:
                return rows
            page += 1

    with ThreadPoolExecutor(8) as ex:
        rows = [r for rs in ex.map(one, groups) for r in rs]
    return pd.DataFrame(rows).drop_duplicates("Code")


def _ohlc(code):
    """핫종목 후보만 시가·고가·저가를 따로 받는다 (업종 목록엔 없어서)."""
    info = {x["code"]: x["value"] for x in _nv(f"stock/{code}/integration").get("totalInfos", [])}
    num = lambda k: float(str(info[k]).replace(",", ""))
    return num("openPrice"), num("highPrice"), num("lowPrice")


def kr_leaders():
    """한국장 주도 업종·종목, 핫종목(장대양봉 + 거래대금 쏠림). 네이버 업종별 시세 기준."""
    s = naver_market()
    s = s[s["Market"].isin(["KS", "KQ"]) & s["Code"].str.endswith("0") & ~s["Name"].str.contains("스팩")].copy()
    # 가격제한폭(±30%)을 넘는 종목 = 상장 첫날(공모가 대비). 업종 평균을 왜곡하므로 업종 계산에서만 뺀다
    liquid = s[(s["amt"] >= 50) & (s["ChagesRatio"].abs() <= 30.5)]

    g = liquid.groupby("Industry").apply(
        lambda x: pd.Series({"chg": np.average(x["ChagesRatio"], weights=x["amt"]), "amt": x["amt"].sum(),
                             "n": len(x), "top": x.sort_values("amt", ascending=False)["Name"].head(3).tolist()}),
        include_groups=False)
    g = g[(g["n"] >= 3) & (g["amt"] >= 1500)]
    strong = g.sort_values("chg", ascending=False).head(5)
    weak = g.sort_values("chg").head(3)

    def sec_rows(df):
        return [{"name": k, "chg": r1(r["chg"]), "amt": int(r["amt"]), "top": r["top"]} for k, r in df.iterrows()]

    leaders = s[s["ChagesRatio"] > 0].sort_values("amt", ascending=False).head(10)
    cand = s[(s["ChagesRatio"] >= 5) & (s["amt"] >= 300)].copy()
    hot = []
    for _, r in cand.iterrows():
        try:
            o, h, l = _ohlc(r["Code"])
        except Exception:
            continue
        pos = (r["Close"] - l) / (h - l) if h > l else 0
        if pos >= 0.7 and (r["Close"] / o - 1) * 100 >= 4:
            hot.append(r)
    hot = pd.DataFrame(hot).sort_values("amt", ascending=False).head(8) if hot else s.head(0)

    def st_rows(df):
        return [{"name": r["Name"], "code": r["Code"], "chg": r1(r["ChagesRatio"]), "amt": int(r["amt"]),
                 "industry": r["Industry"]} for _, r in df.iterrows()]

    return {"strong_sectors": sec_rows(strong), "weak_sectors": sec_rows(weak),
            "leaders": st_rows(leaders), "hot": st_rows(hot), "src": "네이버 업종별 시세 (장 마감 뒤엔 넥스트레이드 시간외 가격이 섞일 수 있음)",
            "hot_rule": "등락률 +5%↑ · 거래대금 300억↑ · 몸통 +4%↑ 양봉 · 고가 근처 마감(하루 범위 상위 30%)"}


QUERIES = {"us": ["뉴욕증시 마감", "미국 증시", "나스닥 반도체"],
           "mid": ["코스피 오전", "특징주 오전", "외국인 순매수"],
           "close": ["코스피 마감", "특징주", "외국인 기관 순매수 마감"]}


def collect_slot(slot):
    rec = {"slot": slot, "label": SLOTS[slot], "collected_at": now().isoformat(timespec="minutes"), "notes": []}
    rec["indices"] = indices(US_IDX) if slot == "us" else kr_indices()
    heads, seen = [], set()
    for q in QUERIES[slot]:
        try:
            for n in news(q, hours=18, limit=10):
                k = re.sub(r"\W", "", n["title"])[:30]
                if k not in seen:
                    seen.add(k)
                    heads.append(n)
        except Exception as e:
            rec["notes"].append(f"뉴스 '{q}' 못 받음: {type(e).__name__}")
    rec["headlines"] = sorted(heads, key=lambda x: x["time"], reverse=True)[:15]
    if slot in ("mid", "close"):
        try:
            rec.update(kr_leaders())
        except Exception as e:
            rec["notes"].append(f"주도 업종·종목 못 받음: {type(e).__name__}: {e}")
    p = DATA / "briefs" / f"{now():%Y-%m-%d}.json"
    day = load(p, {"date": f"{now():%Y-%m-%d}", "slots": {}})
    mid = day["slots"].get("mid", {})
    if slot == "close" and rec.get("leaders") and rec.get("leaders") == mid.get("leaders"):
        # 장중(mid)과 종목·등락률이 한 글자도 안 다르면 멈춘 자료 → 틀린 표를 보여주지 않게 뺀다
        for k in ("strong_sectors", "weak_sectors", "leaders", "hot"):
            rec.pop(k, None)
        rec["notes"].append("주도 업종·종목 표가 장중 자료와 똑같아서(자료 멈춤) 뺐음")
    day["slots"][slot] = rec
    save(p, day)
    return rec


def current_slot(t=None):
    t = t or now()
    hm = t.hour * 100 + t.minute
    if hm < 1000:
        return "us"
    if hm < 1600:
        return "mid"
    return "close"


# ── Claude 평가 채점 ──────────────────────────────────────
def score_evals():
    """클로드코드가 쓴 평가를 3거래일 뒤 종가로 채점. 추천은 오르면, 비추천은 내리면 적중. 보류는 기록만."""
    rows, cache = [], {}
    for p in sorted((DATA / "claude").glob("*.json")):
        rec = load(p, {})
        for code, ev in (rec.get("evals") or {}).items():
            if ev.get("rating") not in ("추천", "비추천", "보류"):
                continue
            ref_date = ev.get("ref_date")
            if not ref_date:
                continue
            if code not in cache:
                try:
                    cache[code] = daily(code, days=120)
                except Exception:
                    cache[code] = None
            df = cache[code]
            row = {"date": rec.get("date"), "ticker": code, "name": ev.get("name", code), "rating": ev["rating"],
                   "ref_date": ref_date, "status": "대기", "ret3": None, "max3": None, "hit": None}
            if df is not None:
                idx = df.index.strftime("%Y-%m-%d")
                pos = np.where(idx == ref_date)[0]
                if len(pos):
                    i = pos[0]
                    after = df.iloc[i + 1:i + 4]
                    base = df["Close"].iloc[i]
                    if len(after):
                        row["max3"] = r1((after["High"].max() / base - 1) * 100)
                    if len(after) >= 3:
                        row["ret3"] = r1((after["Close"].iloc[2] / base - 1) * 100)
                        row["status"] = "끝"
                        if ev["rating"] != "보류":
                            row["hit"] = row["ret3"] > 0 if ev["rating"] == "추천" else row["ret3"] < 0
            rows.append(row)
    done = [r for r in rows if r["hit"] is not None]
    summary = {k: {"n": len(v), "hit": sum(r["hit"] for r in v)}
               for k, v in (("추천", [r for r in done if r["rating"] == "추천"]),
                            ("비추천", [r for r in done if r["rating"] == "비추천"]))}
    save(DATA / "score.json", {"updated": now().isoformat(timespec="minutes"), "summary": summary,
                               "rows": rows[-200:],
                               "rule": "평가 직전 종가 → 3거래일 뒤 종가. 추천은 +면 적중, 비추천은 −면 적중. 보류는 채점 안 함."})


def write_index():
    def dates(sub):
        return sorted(p.stem for p in (DATA / sub).glob("*.json")) if (DATA / sub).exists() else []
    save(DATA / "index.json", {"briefs": dates("briefs"), "claude": dates("claude")})


def main(argv):
    args = argv[1:]
    full = not args or args[0] == "all"          # all = 관심종목까지 (GitHub 자동 실행이 씀)
    if args and args[0] == "all":
        args = args[1:]
    slot = args[0] if args else None
    if slot and slot not in SLOTS:
        print("사용법: python collect.py [us|mid|close]   또는   python collect.py all [us|mid|close]")
        return 1
    if full:
        stocks, notes, extra = collect_watchlist()
        save(DATA / "latest.json", {"collected_at": now().isoformat(timespec="minutes"),
                                     "stocks": stocks, "notes": notes, **extra})
        print(f"종목 {len(stocks)}개 저장 · 시세 {sum(1 for s in stocks if s['stats'])} · "
              f"뉴스 있는 종목 {sum(1 for s in stocks if s['news'])} · 안내 {notes}")
    s = slot or current_slot()
    rec = collect_slot(s)
    print(f"{rec['label']} 자료 저장 · 뉴스 {len(rec['headlines'])}건 · 안내 {rec['notes']}")
    score_evals()
    write_index()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
