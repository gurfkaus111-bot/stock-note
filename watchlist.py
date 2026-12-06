# -*- coding: utf-8 -*-
"""관심종목 목록. 코드·티커는 2026-12-06 상장 목록(FinanceDataReader)에서 확인했다.
domain: 회사 마크(웹사이트 아이콘)를 가져올 주소. 비우면 한국거래소 등록 홈페이지를 쓰고, 그것도 없으면 글자 동그라미.
query: (선택) 뉴스 검색어. 이름이 흔해서 엉뚱한 뉴스가 섞일 때만 쓴다."""

WATCHLIST = [
    # 해외 (나스닥·뉴욕)
    {"name": "앤트로픽", "ticker": "ANT", "market": "US", "domain": "anthropic.com"},
    {"name": "스페이스X", "ticker": "SPCX", "market": "US", "domain": "spacex.com"},
    {"name": "엔비디아", "ticker": "NVDA", "market": "US", "domain": "nvidia.com"},
    {"name": "블룸에너지", "ticker": "BE", "market": "US", "domain": "bloomenergy.com"},
    {"name": "네비우스", "ticker": "NBIS", "market": "US", "domain": "nebius.com"},
    # 국내
    {"name": "삼성전자", "ticker": "005930", "market": "KR", "domain": "samsung.com"},
    {"name": "SK하이닉스", "ticker": "000660", "market": "KR", "domain": "skhynix.com"},
    {"name": "삼성전기", "ticker": "009150", "market": "KR", "domain": "samsungsem.com"},
    {"name": "에이피알", "ticker": "278470", "market": "KR", "domain": ""},
    {"name": "스피어", "ticker": "347700", "market": "KR", "domain": "", "query": '"스피어" 주가 OR 특수합금 -다이슨'},
    {"name": "비나텍", "ticker": "126340", "market": "KR", "domain": "vinatech.com"},
    {"name": "대한광통신", "ticker": "010170", "market": "KR", "domain": "taihanfiber.com"},
    {"name": "안랩", "ticker": "053800", "market": "KR", "domain": "ahnlab.com"},
    {"name": "파수AI", "ticker": "150900", "market": "KR", "domain": "fasoo.com"},
    {"name": "고영", "ticker": "098460", "market": "KR", "domain": "kohyoung.com"},
    {"name": "레인보우로보틱스", "ticker": "277810", "market": "KR", "domain": "rainbow-robotics.com"},
    {"name": "현대차", "ticker": "005380", "market": "KR", "domain": "hyundai.com"},
    {"name": "한화에어로스페이스", "ticker": "012450", "market": "KR", "domain": "hanwhaaerospace.com"},
    {"name": "LG에너지솔루션", "ticker": "373220", "market": "KR", "domain": "lgensol.com"},
    {"name": "삼성SDI", "ticker": "006400", "market": "KR", "domain": "samsungsdi.com"},
    {"name": "효성중공업", "ticker": "298040", "market": "KR", "domain": ""},
    {"name": "HD현대일렉트릭", "ticker": "267260", "market": "KR", "domain": ""},
]
