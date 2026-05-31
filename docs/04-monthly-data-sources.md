# 라면 월별 실데이터 수집 — 조사 + KATI 수집기 + 실데이터 재평가

> "라면 월별 실데이터를 웹 검색으로 수집할 수 있는가?"에 대한 조사와, 그 결론에 따라 구현한
> KATI 수집기 및 실데이터 재평가 결과.
> 실행: `python -m scripts.eval_kati` · 작성일: 2026-05-30

---

## 1. 조사 결론 — 데이터 유형별 수집 가능성

**가능하다. 단 '국내 판매량'이 아니라 '수출'과 '가격' 중심**이다.

| 유형 | 소스 | 단위 | 접근 | 자동수집 |
|------|------|------|------|----------|
| **수출** | [KATI 기간별 실적](https://www.kati.net/statistics/periodPerformance.do) | **월별, 2000~현재** | 무료·로그인 불필요·엑셀 | ✅ **채택** |
| 수출 | [공공데이터포털 aT 월별품목별 수출입](https://www.data.go.kr/data/15050359/fileData.do) | 월별 | 파일 | ✅ |
| 수출 | [관세청 UNIPASS Open API](https://unipass.customs.go.kr/ets/) (HS 1902.30.1010) | 월별 | 회원+API신청 | ✅ |
| 가격 | [통계청 온라인 수집 가격정보 API](https://www.data.go.kr/data/15080757/openapi.do) | 일별(~120품목) | 오픈API | ✅ |
| 가격 | 한국소비자원 참가격, KOSIS 가공식품 소비자물가 | 월별 | API/조회 | ✅ |
| **국내 소매판매(POS)** | [aT FIS 소매 POS](https://www.atfis.or.kr/home/content/89.do) | 월별(라면, 마켓링크 2020~2023) | **조회만·닐슨 저작권 사전허가** | ❌ |
| 국내 생산 | 식약처 식품생산실적 | **연간** | 파일 | △(월별 아님) |
| 검색(proxy) | 구글 트렌드, 네이버 데이터랩 | 주/월별 | API/조회 | ✅(보유) |

→ **무료 자동수집이 되는 월별 라면 실데이터는 '수출'과 '가격'**이며, **국내 소매 판매량은
라이선스 제약(닐슨 저작권)으로 무료 자동수집 불가**(내부 ERP/유료 POS 필요).

---

## 2. KATI 라면 월별 수출 수집기 (구현)

`src/collectors/kati_export.py` — reverse-engineering으로 확정한 폼 파라미터를 사용.

- **라면 품목코드(agcd) = `16231`** (품목검색 `/stat/search/item/search.do`, `ssi_word=라면`으로 확인)
- 엔드포인트: `POST https://www.kati.net/statistics/periodPerformanceExcel.do` → **xlsx 반환**
- 핵심 파라미터:
  - `products=16231` + `classification=3` ★ — 이게 없으면 '품목전체'가 반환됨(가장 흔한 함정)
  - `useTodt=FD`(식품), `productType=P`, `nationSearchType=4`(국가전체), `unit=t`
  - `fromYyyy/fromMm/toYyyy/toMm` 기간
- 세션: 첫 `GET`으로 jsessionid 워밍 후 `POST`(requests.Session)
- 파싱: 년도는 '합'(연합계) 행에만, 월행은 01~12 → 년도 ffill + '합' 행 스킵
- 반환: `export_weight_t`, `export_value_kusd`, `import_weight_t`, `import_value_kusd` (월별)

```python
from src.collectors import kati_export
df = kati_export.fetch_ramen_export(from_year=2014, to_year=2024)  # 132개월 전체 실데이터
us = kati_export.fetch_ramen_export(2016, 2024, nations="US")      # 국가별(미국)
panel = kati_export.fetch_export_panel(from_year=2016, to_year=2024)  # 주요국 패널[월×국가]
```

### 2-1. 국가별 수출 수집(다국가 패널)
- 동일 `periodPerformanceExcel.do`에 **`nationSearchType=4`(국가 모드) + `nations=<2자리 ISO코드>`**
  → 해당국 월별 수출(없으면 전체). ⚠️ `nationSearchType=5`는 '국가그룹'이라 코드 단독으론 빈 응답 — **4가 정답**.
- 국가코드(2자리 ISO)는 **`/statistics/listNationJson.do`**(264개국 code/name)에서 수집 → `kati_export.list_nations()`.
- `fetch_export_panel`이 주요 수출국(`TOP_NATIONS`)을 묶어 wide 패널 반환 → 글로벌 다계열 모델(`multi_series.py`,
  `scripts/eval_multi_series.py`) 입력. **실 10개국 패널에서 글로벌 모델이 local 대비 +1.71%p 우수**(docs/06 §4).

⚠️ KATI가 화면/파라미터를 변경하면 갱신 필요(웹 스크래핑의 본질적 취약성). 안정성이 더
필요하면 관세청 UNIPASS Open API(공식)로 대체 가능.

---

## 3. 실데이터 재평가 결과 (`scripts/eval_kati.py`)

**모두 실데이터:**
- 타깃 y: KATI 라면 월별 수출금액(천 USD), 2014-01 ~ 2024-12 (**132개월**). 최근 월 ~**$110M**.
- 외생변수(다변량): 해외 구글 트렌드 `korean ramen / buldak / samyang`(1개월 선행 정렬, **buldak
  2024년 100까지 급성장** → 수출 붐 신호) · 수출 단가 proxy(`export_unit_price`) · USD/KRW 환율 ·
  서울 월평균기온 · 신상품/바이럴 이벤트 더미. 각 신호는 **누적 ablation**으로 한계효과를 분리한다.

### 롤링 백테스트 (12개월 horizon · **8폴드·refit 3개월**(겹치는 오리진) · 누적 ablation · MAPE)

| 구성(누적) | MAPE | MASE | 승률 | 한계효과 |
|------|------|------|------|---------|
| naive (계절) | 18.48% | — | — | (베이스라인) |
| SARIMA (통계, exog 없음) | 10.09% | 1.24 | — | 통계 베이스라인 |
| **⭐ SARIMAX (통계+검색 exog)** | **9.29%** | **1.11** | — | **최우수 → 배포 모델** |
| no-exog (자기회귀, LightGBM) | 15.04% | 1.87 | — | — |
| 검색 | 11.40% | 1.42 | 8/8 | **+3.63%p** (개선) |
| +가격(수출 단가 proxy) | 10.91% | 1.36 | 8/8 | +0.49%p |
| +환율(USD/KRW) | 10.89% | 1.36 | 8/8 | +0.02%p |
| +기온(서울) | 10.71% | 1.33 | 8/8 | +0.19%p |
| +신상품/바이럴 더미 | 11.05% | 1.37 | 7/8 | −0.34%p |

- ⚠️ **SARIMA(10.09%)가 2단계 LightGBM exog(11.05%)를 이긴다** — exog는 분명히 기여하나(no-exog→전체 +3.99%p) base 모델(LightGBM detrend)이 SARIMA보다 약함. → **SARIMAX(SARIMA+검색 exog)로 결합 → 9.29% 최우수**. `eval_kati`가 후보 중 백테스트 최저 MAPE 모델(=SARIMAX)을 **배포 모델로 자동 선택**해 `forecast_kati.csv` 생성.
- **다변량 2단계 exog 총 순효과: +3.99%p** (no-exog 15.04% → 전체 11.05%), oracle 상한 11.22%.
- **검색이 지배적 유용 신호**(불닭 바이럴) — **폴드 승률 8/8, 부트스트랩 90% CI [+2.57, +4.82]%p로 0 제외 → 유의**. 가격·환율·기온은 미미(±0.5%p 내), 이벤트만 −.
- **per-horizon**: exog 이점은 **horizon이 길수록 커짐**(h=12 MAPE: no-exog 21.6% → 검색 16.7% → 전체 15.5%). no-exog 추세 외삽 오차가 장기에서 악화.
- ⚠️ 누적 한계효과는 **추가 순서에 의존**(조건부 효과) → 신호 우선순위 단정 금지.
- **이벤트 더미 공정 평가(probe, 순서 무관)**: 검색+이벤트 12.29% → 검색 단독(11.40%) 대비 −0.89%p
  (개선 없음). 원인은 **검색과의 신호 중복**(바이럴 시점엔 검색이 이미 급등). 상세·인코딩 sweep은 `docs/00` §1-3.
- 평가 방법론(폴드 증설·다지표·per-horizon·유의성)의 기술 검토는 `docs/06`.

### 향후 12개월 예측(2단계) + 예측구간
2025년 월 ~**$107~118M** 로 완만한 성장 지속 예측 + **80% conformal 구간**(백테스트 잔차 보정)
→ `data/processed/forecast_kati.csv`(forecast/lower/upper), `/api/forecast` band.

---

## 4. 세 가지 데이터셋 비교 — 외생변수는 언제 가치를 내는가

| 데이터 | exog(검색) 순효과 | 해석 |
|--------|-------------|------|
| 합성 라면(매끄러운 월별 검색) | +0.29%p | 자기회귀 lag가 흡수 |
| **KATI 실 라면 수출 + 해외 검색** | **+3.63%p**(검색 단독) | 해외 검색(불닭 바이럴)이 수출의 실질 선행정보 보유. 다변량 전체 순효과는 +3.99%p |
| Walmart 실매출 + 실외생변수 | +3.30%p | 외부 요인(기온·유가 등)이 매출을 강하게 구동 |

→ 일관된 결론: **외생변수는 자기회귀로 설명되지 않는 실질·선행 정보를 담을수록 기여가 커진다.**
라면에서는 **해외 검색트렌드(특히 불닭 바이럴)** 가 그 역할을 일부 수행함을 실데이터로 확인.

---

## 5. 한계

- **타깃이 '수출'**이다(국내 소매 판매량 아님). 국내 수요까지 보려면 내부 ERP 또는 유료 POS 필요.
- 해외 구글 트렌드(전세계)는 일본 라멘 등 노이즈 포함 → 한국 라면 수출과의 연결은 부분적.
- KATI 수집기는 웹 폼 파라미터에 의존 → 사이트 변경 시 취약. 공식 대안은 관세청 UNIPASS Open API.
- 수출금액은 천 USD 명목값(환율·물가 미보정).
