# -*- coding: utf-8 -*-
"""
단타 분석 에이전트 진행 기록 (집 PC 전용). 작업실 애니메이션 화면이 이 기록을 읽어 그린다.

  python agents.py start 126340 010170          새 분석 시작 → 분석 번호(run) 출력
  python agents.py start --team 보안TFT팀 053800 150900 sector   팀 이름 + 섹터 담당(sector)까지
  python agents.py log <run> <종목|boss> <단계> "<한 줄>"   진행 한 줄 남기기
  python agents.py card <run> <종목> <카드.json 경로>        결과 카드 넣기 (형식 검사)
  python agents.py finish <run> "<반장 정리 한 줄>"         끝내기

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
    run = now().strftime("%Y%m%d-%H%M")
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


def card(run, code, path):
    c = json.loads(open(path, encoding="utf-8").read())
    miss = [k for k in (SECTOR_KEYS if code == "sector" else CARD_KEYS) if k not in c]
    if miss:
        sys.exit(f"카드에 빠진 칸: {miss}")
    p = AG / run / f"{code}.json"
    r = load(p, None)
    r["card"] = c
    save(p, r)
    print("카드 저장")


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
     "finish": lambda: finish(a[1], a[2] if len(a) > 2 else "")}[a[0]]()
