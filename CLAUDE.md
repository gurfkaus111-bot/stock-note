# 내 주식 노트 — 클로드코드 작업 안내

사용자는 파이썬 초보이고 한국어로 쉽게 설명해야 한다. 이 프로젝트는 **API 요금 없이** 돈다:
자료는 GitHub Actions가 `collect.py`로 무료로 모으고, 토스 수급은 집 PC에서 `flows.py`로 받고,
요약·평가는 클로드코드(구독)가 직접 읽고 써서 `data/claude/날짜.json`에 넣는다. 화면은 GitHub Pages.

## 규칙 (사용자가 정한 것)
- 설치·실행·시스템 변경(작업 스케줄러 등) 전에 무엇을 왜 하는지 말하고 허락받기
- 주문 기능은 만들지 않기 (토스 API는 조회 전용 `toss.py`의 GET 주소만)
- API 키·비밀번호를 채팅으로 요구하지 않기. `.env` 값은 읽거나 출력하지 않기 (이름만 확인)
- `.env`, `.toss_token.json`은 절대 GitHub에 올리지 않기 (공개 저장소)
- 데이터를 못 받으면 가짜 값을 넣지 말고 알려주기
- 평가는 투자 권유가 아닌 실험 기록. 사용자가 판단한다

## 누가 어떤 파일을 쓰나 (충돌 방지 — 꼭 지키기)
| 파일 | 쓰는 곳 |
|---|---|
| `data/latest.json`, `data/briefs/`, `data/score.json`, `data/index.json`, `data/charts.json`, `data/logos/` | GitHub Actions만 |
| `data/flows.json` (토스 수급) | 집 PC만 (`flows.py`, 토스에 등록한 IP라서) |
| `data/holdings.json` (내 보유: 평단·수량, 사용자가 공개 허락 — 매수·매도 말하면 고침) | 집 PC 클로드코드만 |
| `data/claude/날짜.json` (요약·평가), `data/agents/` (단타 분석 에이전트, `score.json` 채점) | 집 PC 클로드코드만 |

집 PC에서는 **항상 먼저 `git pull`**, 끝나면 `data/claude/`·`data/flows.json`만 `git add` → commit → push.
집 PC에서 `collect.py`를 돌렸다면 그 결과는 올리지 말고 `git checkout -- data/latest.json data/briefs data/score.json data/index.json data/charts.json`로 되돌린다.
(git이 PATH에 없으면 `C:\Program Files\Git\cmd\git.exe`, gh는 `C:\Program Files\GitHub CLI\gh.exe`)

## 실행
- 클라우드 자동 수집: `.github/workflows/collect.yml` — 한국 07:00 월~토, 10:30·18:00 월~금 (몇 분~수십 분 늦을 수 있음)
  - 지금 바로 한 번: `gh workflow run collect -f slot=close` (us/mid/close) → 1~3분 뒤 `git pull`
- 수급(집 PC): `$env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe flows.py`
- 로컬로 확인만: `collect.py` (관심종목 + 지금 시간대), `collect.py us|mid|close` (시간대만), `collect.py all close`
- 화면: GitHub Pages 주소의 `/web/`. 집에서 미리보기는 `.\.venv\Scripts\python.exe -m http.server 8502` → http://localhost:8502/web/
- 관심종목 바꾸기: `watchlist.py` / 섹터·종목 설명 바꾸기: `sectors.py` (고친 뒤 commit·push 해야 클라우드에 반영)
  - 섹터 종목 설명(`ABOUT`)은 사업 내용만, 주가 전망은 쓰지 않는다. 시총 순위는 화면이 자동 계산
- Claude 평가는 관심종목(`watchlist.py`)만 한다. 섹터 종목은 사용자가 따로 말할 때만

## "실시간 점검" (장중, 집 PC)
- `$env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe live.py` (조회만). 확인선은 `notes/live.json` (로컬, 안 올림), 점검 기록은 `notes/live_코드.csv`
- 사용자가 `/loop 10m 파수AI 실시간 점검`을 켜면 매번 live.py 결과를 2~4줄로: 가격·확인선 위치, 직전 대비, 오늘 수급(외국인·기관), 사용자가 정한 조건에 닿았는지. 매도·매수 지시는 하지 않고 조건만 알린다
- 장중 수급은 잠정치라 늦거나 없을 수 있다 → 없으면 "아직 없음"이라고 말한다

## "수급 업데이트해줘"
1. `git pull`
2. `flows.py` 실행. 실패(키 없음·IP 미등록 등)면 이유를 알려주고 끝 (flows.json은 그대로 둠)
3. `git add data/flows.json` → commit "수급 날짜" → push

## "브리핑 정리해줘" / "OO 정리해줘"
1. `git pull` 후 `data/briefs/오늘.json`의 `slots.<slot>` (뉴스 제목, 지수, 주도 업종·종목, 핫종목)을 읽는다
   - 그 시간대 자료가 아직 없으면 `gh workflow run collect -f slot=<slot>`로 클라우드에 모으게 하고 끝나면 다시 pull
2. `data/claude/오늘.json`의 `briefs.<slot>`에 쓴다 (파일이 있으면 다른 내용은 그대로 두고 이 칸만 갱신):
   `{"headline": "한 줄 제목", "points": ["3~5개, 각 1문장"], "written_at": "YYYY-MM-DDTHH:MM"}`
   - 자료에 있는 숫자·뉴스만 쓴다. 뉴스 제목만으로 확실하지 않은 건 "~라는 보도" 식으로 쓴다
3. `git add data/claude` → commit → push

## "오늘 평가 업데이트해줘"
1. `git pull` (최신 시세·뉴스), 집 PC면 수급도 갱신 (위 "수급 업데이트" 1~2)
2. `data/latest.json`의 각 종목 `stats`(박스권은 `stats.box`, 이평선 분류는 `stats.ma`), `news`와 `data/flows.json`의 `stocks[ticker]`(`signals`, `watch`)를 읽는다 (필요하면 뉴스 원문 링크를 열어 확인)
3. 기준: **단기 추세매매 — 사서 2~3거래일 안에 수익 내고 파는 관점**
   - 추천: 추세·거래량·수급·재료가 같은 방향으로 받쳐 주고, 손절 기준이 가까운 경우
   - 보류: 신호가 섞였거나 확인이 더 필요한 경우 (급락 직후 반등 확인 전 등)
   - 비추천: 단기 추세가 꺾였거나 악재·매도 수급이 이어지는 경우
   - 자료가 부족하면(시세 없음 등) 평가하지 않고 빼거나 보류 + 이유
4. `data/claude/오늘.json`의 `evals`에 종목별로 쓴다 (키는 ticker):
   ```
   "009150": {"name": "삼성전기", "rating": "추천|보류|비추천",
              "summary": "목록에 보일 한 줄 (25자 안팎)",
              "reasons": ["근거 2~4개, 숫자는 자료에 있는 것만"],
              "entry": "들어가려면 확인할 것 (가격·조건)", "invalid": "이렇게 되면 생각을 바꿈",
              "news_summary": "최근 뉴스 한두 줄", "ref_date": "stats.date 그대로", "ref_price": stats.price}
   ```
   파일 맨 위에 `"date": "오늘", "written_at": "..."`. `ref_date`는 채점 기준(그날 종가 → 3거래일 뒤 종가)이라 꼭 `stats.date`를 쓴다.
5. `git add data/claude data/flows.json` → commit → push. 채점(`score.json`)은 다음 클라우드 수집 때 자동 갱신된다
6. 사용자에게 결과를 짧게 알려준다 (추천·비추천 종목과 이유 한 줄씩, 투자 권유 아님)

## "오늘치 실행해줘" (퇴근 뒤 하루치 전부)
1. `git pull` → **뉴스 브리핑**(아래 "브리핑 정리" 절차로 그날 us·mid·close 중 `data/claude/오늘.json`에 비어 있는 칸 전부, 전날 빠진 칸도) → 수급 업데이트 → 오늘 평가
   - close 자료가 아직 없으면 `gh workflow run collect -f slot=close` 후 pull. 지수·업종 표가 mid와 똑같으면(멈춘 자료) 지수는 네이버 마감 시세로, 내용은 마감 뉴스 제목으로 쓰고 그렇다고 적는다
2. 기존 단타팀 재분석 (`agents.py start --team 단타팀 …` 아래 절차), 사용자가 새 팀을 말하면 **추가로** 같이 (예: 보안TFT팀 = 안랩(대장)·파수AI·지니언스·라온시큐어·샌즈랩 + 섹터 담당 `sector`, `prompts/sector-analyst.md`)
3. **채점**: `score_signals.py` → 끝난 신호 중 손절·마이너스 마감이 나오면 반장이 **원인 분석**:
   그 종목 deep·뉴스·수급(그날 누가 팔았나, 시장 전체, 갭, 재료 소멸, 에이전트 cautions가 맞았나)을 보고
   `score_signals.py note <id> "원인 한두 문장"`. 같은 원인이 반복되면 진입법·규칙 수정을 사용자에게 제안
4. `git add data/agents data/claude data/flows.json` → commit → push
5. 보고: 판정·주인공·들어갈 조건·볼 것 (사용자가 보유하지 않은 종목은 손절가 생략), 성적표 요약

## "OO, OO 단타 분석해줘" (에이전트 분업 — 사용자가 말한 국내 종목만)
1. `git pull`. 종목 이름 → 코드는 `data/latest.json`이나 `sectors.py`에서 찾는다 (없으면 사용자에게 확인)
2. 작업실 화면: 집 미리보기 서버가 꺼져 있으면 켜고(`python -m http.server 8502`, 백그라운드) http://localhost:8502/web/agents.html 를 알려 준다
3. `agents.py start 코드…` → 분석 번호(RUN). `agents.py log RUN boss 자료 "…"`로 반장 진행도 남긴다
4. `deep.py 코드…` (토스 기관별 1년(250거래일)·공매도·시세·뉴스·공시 → `data/deep/코드.json`). 실패한 종목은 이유를 알려 주고 뺀다
5. 종목마다 에이전트를 **동시에** 띄운다 (Agent 도구, 한 메시지에 여러 개, general-purpose):
   프롬프트 = "`prompts/danta-analyst.md`를 읽고 그대로 해. RUN=…, CODE=…, 종목=…"
   - 판정은 `agents.py card`가 신호대로 기계적으로 정한다 (통한 진입법의 오늘신호 → 진입 조건 충족). 에이전트 의견은 agent_verdict·cautions
6. 다 끝나면 카드들을 읽고 확인(숫자가 deep 파일과 맞는지) → `agents.py finish RUN "총평 한 줄 (40자 안팎, 종목별 내용은 화면이 카드에서 자동으로 번호 목록을 만든다)"`
7. `git add data/agents` → commit → push (휴대폰 다시보기용). `data/deep/`, `notes/`는 올리지 않는다 (.gitignore)
8. 사용자에게 종목별 판정·주된 주체·핵심 조건을 짧게 (투자 권유 아님)
- 사용자 종목 메모는 `notes/코드.md` (비나텍 = `notes/126340.md`, 사용자가 준 인수인계). 메모의 "에이전트에게 요청"도 따른다
- 공시는 `.env`의 `DART_API_KEY`가 있어야 받는다 (값은 읽지 않기)
