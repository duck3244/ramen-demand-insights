"""네이버 쇼핑 검색 API 수집기 — 라면 제품 탐색(VoC 수집 진입점).

⚠️ phase 2 / 키 필요 모듈:
  - 네이버 검색 API(쇼핑)는 '상품 목록'을 반환할 뿐 '리뷰 본문'은 공식 API로 제공하지 않는다.
    리뷰 텍스트는 (a) 공식 제휴/내부 데이터, 또는 (b) robots.txt·부정경쟁방지법을 준수하는
    제한적 크롤링으로 확보해야 한다(법적 고려: docs/01 §2-1, 공식 API 우선).
  - 따라서 이 모듈은 '제품 탐색'까지 담당하고, VoC PoC의 리뷰 텍스트는 큐레이션 샘플
    (data/raw/voc_sample_reviews.json)로 대체한다(합성 데모와 동일한 접근).
  - 인증: 네이버 개발자센터 Client ID/Secret(naver_datalab와 동일). docs/02 참고.
"""
from __future__ import annotations

import requests

from src import config

SHOP_SEARCH_URL = "https://openapi.naver.com/v1/search/shop.json"


def search_products(query: str = "라면", display: int = 20, timeout: int = 15) -> list[dict]:
    """네이버 쇼핑에서 제품을 검색해 목록을 반환(리뷰 본문은 미포함).

    반환: [{title, link, mallName, price, productId}, ...]
    키 미설정 시 RuntimeError(친절 메시지) — naver_datalab와 동일한 자격증명 사용.
    """
    config.assert_naver_credentials()
    headers = {
        "X-Naver-Client-Id": config.NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": config.NAVER_CLIENT_SECRET,
    }
    resp = requests.get(
        SHOP_SEARCH_URL,
        headers=headers,
        params={"query": query, "display": display, "sort": "sim"},
        timeout=timeout,
    )
    resp.raise_for_status()
    items = resp.json().get("items", [])
    return [
        {
            "title": it.get("title", "").replace("<b>", "").replace("</b>", ""),
            "link": it.get("link"),
            "mallName": it.get("mallName"),
            "price": it.get("lprice"),
            "productId": it.get("productId"),
        }
        for it in items
    ]
