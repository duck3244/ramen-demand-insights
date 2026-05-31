"""네이버 데이터랩 API 수집기.

⚠️ MVP 범위 제외 (phase 2 모듈):
    이 모듈은 MVP 실행 경로(scripts/run_mvp.py)에서 호출되지 않는다.
    네이버 API는 별도 키 발급·일일 쿼터·상대값 제약이 있어 MVP에서 제외했으며,
    한국 내수 검색/쇼핑 트렌드를 외생변수로 통합하는 phase 2에서 활성화한다.
    배경은 docs/02-open-questions-data-sources.md 참고.

두 가지 엔드포인트를 래핑한다:
  1) 통합 검색어 트렌드  : /v1/datalab/search
  2) 쇼핑인사이트 분야별 : /v1/datalab/shopping/categories

참고:
  - 인증: 네이버 개발자센터(https://developers.naver.com) 앱 등록 → Client ID/Secret
  - 헤더: X-Naver-Client-Id, X-Naver-Client-Secret
  - 일일 호출 쿼터는 앱 대시보드에서 확인(데이터랩 API는 제한이 있으므로 캐싱 권장).
    자세한 약관/쿼터는 docs/02-open-questions-data-sources.md 참고.
"""
from __future__ import annotations

import time
from typing import Iterable

import pandas as pd
import requests

from src import config

SEARCH_URL = "https://openapi.naver.com/v1/datalab/search"
SHOPPING_CATEGORY_URL = "https://openapi.naver.com/v1/datalab/shopping/categories"


class NaverDataLabClient:
    """네이버 데이터랩 API 클라이언트."""

    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        config.assert_naver_credentials()
        self.client_id = client_id or config.NAVER_CLIENT_ID
        self.client_secret = client_secret or config.NAVER_CLIENT_SECRET

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "X-Naver-Client-Id": self.client_id,
            "X-Naver-Client-Secret": self.client_secret,
            "Content-Type": "application/json",
        }

    def _post(self, url: str, body: dict) -> dict:
        # 초당 요청 제한이 있으므로 호출 간 짧은 간격을 둔다.
        time.sleep(0.3)
        resp = requests.post(url, headers=self._headers, json=body, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def search_trend(
        self,
        keywords: Iterable[str],
        start_date: str,
        end_date: str,
        time_unit: str = "date",  # "date" | "week" | "month"
    ) -> pd.DataFrame:
        """통합 검색어 트렌드를 조회해 long-format DataFrame으로 반환.

        반환 컬럼: [period(datetime index), keyword, ratio]
        ratio 는 기간 내 최대 검색량을 100으로 정규화한 상대값(절대 검색량 아님).
        """
        groups = [{"groupName": kw, "keywords": [kw]} for kw in keywords]
        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": time_unit,
            "keywordGroups": groups,
        }
        data = self._post(SEARCH_URL, body)
        return self._flatten(data, value_key="ratio")

    def shopping_category_trend(
        self,
        category: dict | None = None,
        start_date: str = "2023-01-01",
        end_date: str = "2024-12-31",
        time_unit: str = "month",
    ) -> pd.DataFrame:
        """쇼핑인사이트 분야별 클릭 추이 조회.

        category: {"name": "면류", "param": ["50000159"]} 형태.
        """
        category = category or config.RAMEN_SHOPPING_CATEGORY
        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": time_unit,
            "category": [category],
        }
        data = self._post(SHOPPING_CATEGORY_URL, body)
        return self._flatten(data, value_key="ratio")

    @staticmethod
    def _flatten(payload: dict, value_key: str) -> pd.DataFrame:
        """네이버 응답(results[].data[])을 tidy DataFrame으로 변환."""
        rows = []
        for result in payload.get("results", []):
            label = result.get("title") or result.get("name")
            for point in result.get("data", []):
                rows.append(
                    {
                        "period": point["period"],
                        "keyword": label,
                        value_key: point["ratio"],
                    }
                )
        df = pd.DataFrame(rows)
        if not df.empty:
            df["period"] = pd.to_datetime(df["period"])
        return df
