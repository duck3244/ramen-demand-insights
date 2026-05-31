# Open Questions 추가 조사 — 데이터 소스 API (검색트렌드)

> `docs/01` Open Question #1(네이버 데이터랩/구글 트렌드의 약관·호출 제한·접근 방법)에 대한 추가 웹 조사.
> 작성일: 2026-05-30

---

## 1. 네이버 데이터랩 API (한국 내수 1차 소스 — phase 2)

한국 시장 라면 검색트렌드의 **1차 데이터 소스**(공식 API라 크롤링 법적 리스크 없음, 검색·쇼핑 양쪽 트렌드 제공). 단, **별도 키 발급·일일 쿼터·상대값 제약**이 있어 **MVP에서는 제외**하고 phase 2(외생변수 통합 단계)에서 활성화한다. 코드는 `src/collectors/naver_datalab.py`에 구현되어 있다.

### 1-1. 접근 방법
- 네이버 개발자센터(https://developers.naver.com) → 애플리케이션 등록 → **Client ID / Client Secret** 발급
- 사용할 API에 "데이터랩(검색어트렌드)" + "데이터랩(쇼핑인사이트)" 추가
- 인증 헤더: `X-Naver-Client-Id`, `X-Naver-Client-Secret`

### 1-2. 엔드포인트

| 기능 | URL | 메서드 |
|------|-----|--------|
| 통합 검색어 트렌드 | `https://openapi.naver.com/v1/datalab/search` | POST |
| 쇼핑인사이트 분야별 트렌드 | `https://openapi.naver.com/v1/datalab/shopping/categories` | POST |
| 쇼핑인사이트 키워드별 트렌드 | `https://openapi.naver.com/v1/datalab/shopping/category/keywords` | POST |

### 1-3. 요청 바디 예시 (검색어 트렌드)

```json
{
  "startDate": "2021-01-01",
  "endDate": "2024-12-31",
  "timeUnit": "month",
  "keywordGroups": [
    {"groupName": "신라면", "keywords": ["신라면"]},
    {"groupName": "불닭볶음면", "keywords": ["불닭볶음면"]}
  ]
}
```

쇼핑인사이트 분야별은 `keywordGroups` 대신 `category: [{"name": "면류", "param": ["50000159"]}]` 사용. (카테고리 코드는 datalab.naver.com 쇼핑인사이트 화면에서 확인 후 교체)

### 1-4. ⚠️ 제약 / 주의

- **상대값만 제공**: 응답 `ratio`는 기간 내 최댓값을 100으로 정규화한 **상대 검색량**이며 절대 검색 수가 아니다. → 수요예측 외생변수로 쓸 때 "추세 신호"로만 활용.
- **호출 제한**: 네이버 오픈 API는 초당 요청 수 제한이 있고, 데이터랩 API는 일일 쿼터가 있다(앱 대시보드 "API 호출 사용량"에서 확인). 정확한 일일 한도는 공식 문서/대시보드 확인 필요 → **수집 결과 캐싱 권장**.
- **상업적 이용**: 검색 결과상 명시적 금지는 확인되지 않았으나, 데이터랩 데이터의 **재배포·2차 가공 판매**는 약관 검토 필요. 내부 분석/마케팅 의사결정 용도는 일반적으로 허용 범위.
- 공식 문서: https://developers.naver.com/docs/serviceapi/datalab/search/search.md , `.../datalab/shopping/shopping.md`

---

## 2. 구글 트렌드 (보조 소스 — 수출/해외 수요)

### 2-1. pytrends (비공식)
- **2025-04-17 GitHub 아카이브됨 → 유지보수 종료.** 구글이 내부 API를 바꾸면 수정 안 됨.
- **429(Too Many Requests)** 가 빈번. 일/시간당 한도를 구글이 공개하지 않아 예측 불가.
- 한 번에 최대 5개 키워드 비교, 최대 5년 데이터.
- → **production 비권장.** 본 프로젝트에서는 graceful degradation(실패 시 건너뜀)으로만 포함.

### 2-2. 공식 Google Trends API (alpha)
- 2025-07 구글이 공식 Trends API(alpha) 발표 — interest over time(일/주/월/년 집계), 지역 분해, 최대 1,800일(5년) 이력.
- **단 승인된 소수 테스터만 사용 가능**, GA(일반 공개) 미정.

### 2-3. 권장
- 한국 내수 수요는 **네이버 데이터랩**을 1차로.
- 구글 트렌드는 **수출 대상국(미국·중국·네덜란드·일본 등) 해외 검색 수요** 외생변수 보조 용도로만, 실패에 견고하게 설계.
- 대량/안정성이 필요하면 상용 Trends 스크래핑 API(ScrapingBee, Decodo 등) 검토.

---

## 3. 수집 설계 권고 요약

| 항목 | 권고 |
|------|------|
| 한국 내수 검색트렌드 | 네이버 데이터랩 검색 API (1차) |
| 한국 쇼핑 카테고리 트렌드 | 네이버 쇼핑인사이트 API |
| 해외 수출 수요 신호 | 구글 트렌드(보조, 견고하게) |
| 절대 매출/생산 기준선 | 식약처 '식품 등 생산실적' + 내부 ERP 판매데이터 |
| 호출 안정성 | 초당 sleep + 일일 쿼터 내 캐싱, 수집 결과 `data/raw`에 저장 |

---

## 4. 아직 남은 Open Questions

- 쿠팡/네이버쇼핑 **리뷰 본문** 수집의 robots.txt·API 허용 범위(리뷰는 데이터랩에 없음 → 별도 수집/크롤링 설계 필요, `docs/01` 2-1 법적 고려 적용).
- 네이버 데이터랩 API의 **정확한 일일 쿼터 수치**(대시보드 실측 필요).
- 미래 미지 외생변수(검색트렌드)를 위한 2단계 예측 구조의 실증 성능.

---

## 출처

- 네이버 데이터랩 쇼핑인사이트 API 활용 — https://velog.io/@sae0912/웹-크롤링-네이버-API-활용-2-데이터랩쇼핑인사이트
- 네이버 데이터랩(통합 검색어 트렌드) 리뷰 — https://www.dinolabs.ai/390
- 네이버 키워드 API 최적화(초당 제한) — https://velog.io/@pon06188/naver-keyword-api
- pytrends PyPI / 아카이브 상태 — https://pypi.org/project/pytrends/
- Best Google Trends Scraper 2026 (pytrends 아카이브·공식 alpha API) — https://scrapebadger.com/blog/best-google-trends-scraper-in-2026-every-tool-compared-honestly
- Best Google Trends Scraping APIs 2026 — https://www.scrapingbee.com/blog/best-google-trends-api/
