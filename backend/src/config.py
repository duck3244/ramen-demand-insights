"""프로젝트 전역 설정 — 경로와 환경변수(API 키)를 한 곳에서 관리."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# 프로젝트 루트(.../ramen-demand-insights) 기준 경로
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

# .env 로드 (없으면 무시)
load_dotenv(ROOT_DIR / ".env")

# 네이버 데이터랩/검색 API 자격증명
NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET")

# Claude (VoC 단계용, MVP에서는 선택)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# 통계청 KOSIS OpenAPI (라면 소비자물가지수 = 가격 외생변수). 없으면 수출 단가 proxy 사용.
KOSIS_API_KEY = os.getenv("KOSIS_API_KEY")

# 바이두 지수(百度指数) — 중국 본토 검색 신호(구글 차단 시장). 로그인 쿠키 필요(BDUSS 포함).
# index.baidu.com 로그인 후 브라우저 DevTools에서 Cookie 헤더 전체를 복사해 설정.
BAIDU_COOKIE = os.getenv("BAIDU_COOKIE")

# 라면 분석에 쓸 기본 키워드 셋 (검색트렌드 외생변수 후보)
RAMEN_KEYWORDS = [
    "라면",
    "신라면",
    "불닭볶음면",
    "진라면",
    "짜파게티",
]

# 네이버 쇼핑인사이트 '가공식품 > 면류' 카테고리 코드 예시
# (실제 코드는 datalab.naver.com 쇼핑인사이트에서 확인 후 교체)
RAMEN_SHOPPING_CATEGORY = {"name": "면류", "param": ["50000159"]}


def assert_naver_credentials() -> None:
    """네이버 API 키가 없으면 친절한 오류를 발생시킨다."""
    if not (NAVER_CLIENT_ID and NAVER_CLIENT_SECRET):
        raise RuntimeError(
            "NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 가 설정되지 않았습니다.\n"
            ".env.example 을 .env 로 복사하고 네이버 개발자센터에서 발급받은 값을 넣어주세요."
        )
