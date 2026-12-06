# -*- coding: utf-8 -*-
"""
토스증권 Open API - '조회 전용' (주문·정정·취소 기능 없음, 정해진 GET 주소만 부를 수 있음).
키는 프로젝트 폴더의 .env 파일에서 읽는다 (코드·채팅에 쓰지 않음):
    TOSS_CLIENT_ID=...
    TOSS_CLIENT_SECRET=...
토스는 등록한 IP의 컴퓨터에서만 응답한다. 못 받으면 가짜 값 대신 TossError로 이유를 알린다.
"""

import json
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
BASE = "https://openapi.tossinvest.com"
TOKEN_FILE = ROOT / ".toss_token.json"   # 토큰 임시 보관 (키 자체는 저장 안 함)
READ_ONLY_PATHS = (
    "/api/v1/stocks/{symbol}/investor-trading",
    "/api/v1/stocks/{symbol}/short-selling",
)


class TossError(Exception):
    pass


def load_dotenv():
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def key_status():
    load_dotenv()
    ok = bool(os.environ.get("TOSS_CLIENT_ID") and os.environ.get("TOSS_CLIENT_SECRET"))
    return ok, ("토스 키 등록됨" if ok else "토스 키 없음 (.env에 TOSS_CLIENT_ID, TOSS_CLIENT_SECRET)")


def _error_text(resp):
    try:
        body = resp.json()
        e = body.get("error", {})
        if isinstance(e, dict):
            code, msg = e.get("code", ""), e.get("message", "")
        else:  # 토큰 발급 오류는 {"error": "invalid_client", "error_description": "..."} 모양
            code, msg = str(e), str(body.get("error_description", ""))
    except (ValueError, AttributeError):
        code, msg = "", resp.text[:200]
    if resp.status_code == 403 or code == "ip-not-allowed":
        return "이 컴퓨터의 IP가 토스에 등록되지 않았어요 (토스증권 웹 > 설정 > Open API > 허용 IP 관리)"
    if resp.status_code == 401 or code in ("invalid_client", "unauthorized_client"):
        return "토스 키가 맞지 않거나 토큰이 만료됐어요"
    if resp.status_code == 429:
        return "토스 조회 한도를 넘었어요"
    return f"토스 오류 {resp.status_code} {code}: {msg}"


def _token(force=False):
    """토큰 1개를 파일에 보관해 재사용 (새로 받으면 예전 토큰은 무효가 되기 때문)."""
    if not force and TOKEN_FILE.exists():
        try:
            t = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            if t["expires_at"] - time.time() > 300:
                return t["access_token"]
        except (ValueError, KeyError):
            pass
    load_dotenv()
    cid, sec = os.environ.get("TOSS_CLIENT_ID"), os.environ.get("TOSS_CLIENT_SECRET")
    if not (cid and sec):
        raise TossError("토스 키가 등록되지 않았어요")
    try:
        resp = requests.post(f"{BASE}/oauth2/token", timeout=15,
                             data={"grant_type": "client_credentials", "client_id": cid, "client_secret": sec})
    except requests.RequestException:
        raise TossError("인터넷 문제로 토스에 접속하지 못했어요")
    if resp.status_code != 200:
        raise TossError(_error_text(resp))
    body = resp.json()
    TOKEN_FILE.write_text(json.dumps({"access_token": body["access_token"],
                                      "expires_at": time.time() + int(body.get("expires_in", 3600))}),
                          encoding="utf-8")
    return body["access_token"]


def _get(path_template, params=None, **path_vars):
    if path_template not in READ_ONLY_PATHS:
        raise TossError(f"조회 전용 목록에 없는 주소예요: {path_template}")
    url = BASE + path_template.format(**path_vars)
    for attempt in range(3):
        try:
            resp = requests.get(url, params=params, timeout=15,
                                headers={"Authorization": f"Bearer {_token(force=attempt > 0)}"})
        except requests.RequestException:
            raise TossError("인터넷 문제로 토스에 접속하지 못했어요")
        if resp.status_code == 200:
            return resp.json()["result"]
        if resp.status_code == 401 and attempt == 0:
            continue
        if resp.status_code == 429 and attempt < 2:
            time.sleep(min(float(resp.headers.get("Retry-After", 1)), 5))
            continue
        raise TossError(_error_text(resp))
    raise TossError("토스에서 응답을 받지 못했어요")


def investor_trading(code, count=20):
    """투자자별 순매수(주). 최근 날짜가 앞. [{date, 외국인, 기관, 개인, 보유율}]"""
    res = _get("/api/v1/stocks/{symbol}/investor-trading", {"count": count}, symbol=code)
    rows = []
    for r in res["records"]:
        def net(k):
            v = r.get(k)
            return None if v is None else int(v["netBuyVolume"])
        fh = r.get("foreignerHolding") or {}
        rows.append({"date": r["date"], "외국인": net("foreigner"), "기관": net("institution"),
                     "개인": net("individual"),
                     "보유율": None if fh.get("holdingRate") is None else float(fh["holdingRate"]) * 100})
    if not rows:
        raise TossError("투자자별 매매 기록이 비어 있어요")
    return rows


def short_selling(code, count=20):
    """일별 공매도. 최근 날짜가 앞. [{date, 수량, 비중}]"""
    res = _get("/api/v1/stocks/{symbol}/short-selling", {"count": count}, symbol=code)
    rows = [{"date": r["date"], "수량": int(r["shortSellingVolume"]),
             "비중": None if r.get("shortSellingVolumeRate") is None else float(r["shortSellingVolumeRate"]) * 100}
            for r in res["records"]]
    if not rows:
        raise TossError("공매도 기록이 비어 있어요")
    return rows
