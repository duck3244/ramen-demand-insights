# 라면 수요예측 & 고객 니즈 분석 자동화 — 조사 보고서

> 조사 방식: 다중 소스 웹 검색(6개 각도) → 26개 소스 수집 → 107개 주장 추출 → 25개 적대적 검증(3표 투표) → 23개 확정
> 작성일: 2026-05-30 · 신뢰도 표기: 높음/중간 + 검증 투표(예: 3-0)

---

## 0. 핵심 결론

라면 산업 대상 **웹데이터 기반 수요예측 + 고객 니즈 분석 자동화**는 방법론·데이터·기술 세 축 모두에서 실현 가능하다. 단 두 가지를 설계 단계부터 고려해야 한다.

1. **한국어 라면 리뷰 도메인에 대한 LLM 감성분석 실증은 아직 외삽 단계** — 초기 PoC에서 직접 정확도를 측정해야 함.
2. **크롤링은 형사 무죄와 별개로 민사(부정경쟁방지법) 리스크가 존재** — 공식 API 우선, robots.txt 준수.

---

## 1. 방법론

### 1-1. 수요예측 (Demand Forecasting)

- **업계 표준의 전환** *(높음, 3-0)*: 과거 매출 단독 예측에서 벗어나 **검색트렌드·소셜 감성·날씨 등 외생변수(exogenous)를 실시간/준실시간으로 통합**하는 방향이 리테일·CPG의 표준이 되었다.
- **감성 기반 판단적 보정의 학술 근거** *(높음, 3-0)*: Badulescu et al.(2024, *Int. J. Information Management Data Insights*)는 실제 식음료 기업 사례에서 소셜미디어 감성분석으로 신상품 수요예측을 보정해 정확도를 개선. 신호를 transient / quantum jump / transferred impact / trend change 로 분류.
  - ⚠️ 저자 caveat: **안정적(스테디셀러) 상품에는 소셜 신호가 노이즈**가 될 수 있음 → 신상품·이벤트성 상품에 우선 적용.
- **ML의 위치** *(중간, 2-1)*: ML은 복잡한 변수 통합으로 정확도를 "때로 극적으로" 높이지만, **단순 통계기법을 항상 이기지는 않는다**(Makridakis M-competition, PLOS One). → 단순 베이스라인(naive/ARIMA)을 항상 함께 두고 비교할 것.

### 1-2. 라면 산업 특화 사례

- **Gompertz 성장모형 선행연구** *(높음, 본문 2-1)*: 김태호·김학선(2018, 관광학연구 42(9))이 식약처 통계로 라면 수요에 Gompertz 모형 적용 → 약 9.5년 후 포화, **2026년 ~3.1조원 정점 후 감소** 전망(2025년 실측 ~3조원과 정합). 즉 내수는 성숙기.
- **수출이 새로운 수요 동인** *(높음, 3-0)*: 2024년 라면 수출 **약 12.5억 달러(+31% YoY)**, 141개국(중국 21%·미국 17%·네덜란드 7%·일본 5%). → 예측 모델에 **수출량·해외 검색트렌드**를 외생변수로 포함할 근거.

### 1-3. 고객 니즈/감성 분석 (VoC, ABSA)

- **하이브리드 프레임워크가 효과적** *(높음, 3-0)*: LLM으로 **aspect(맛·가격·매운맛·식감 등) 식별** → 전통 ML 분류기로 대량 감성 분류. Wayfair는 49만 제품·11.8M 리뷰에 production 배포(A/B 테스트), Patil et al.(2026)은 17년간 4.7M 리뷰 분석. **비용 절감을 위해 LLM은 샘플링/aspect 단계에만, 전체 코퍼스는 저비용 ML로** 처리하는 구조가 핵심.
- **LLM zero-shot 다국어 ABSA 가능** *(중간, 3-0/2-1)*: fine-tuning 없이 프롬프트만으로 aspect 추출·감성 분류 가능. 한 비교연구에서 **Claude Sonnet-4가 F1·정확도 최고**였으나 추론비용도 최고.
  - ⚠️ 검증된 도메인은 가구·음식점·터키어 뱅킹 → **한국어 라면 리뷰(짧고 구어체·신조어 많음)로의 전이는 미검증 외삽**.
- ❌ **검증에서 기각**: "별도 분류 단계 없이 단일 통합 프레임워크로 aspect+요약을 한 번에"(1-2 반증) → aspect 추출과 감성 분류는 **단계를 분리**하는 게 안전.

---

## 2. 데이터 소스 (한국 시장)

| 소스 | 용도 | 상태 |
|------|------|------|
| **식약처 '식품 등 생산실적'** | 라면 매출/생산 공식 집계 | ✅ 검증(3-0). mfds.go.kr·data.go.kr 공개. **단 연간·산업 집계라 SKU/채널 단위 없음** |
| 네이버 데이터랩/검색 API, 구글 트렌드 | 검색량 → 수요 선행지표·외생변수 | ⚠️ 약관·쿼터 → `docs/02` 참고 |
| 쿠팡·네이버쇼핑 리뷰 | ABSA용 고객 니즈 텍스트 | ⚠️ 크롤링 법적 검토 필요 |
| 인스타/유튜브/커뮤니티(디시·뽐뿌) | 소셜 감성·트렌드 | ⚠️ robots.txt·API 정책 개별 확인 |
| 농식품 공공데이터(국가농식품통계) | — | ❌ 검증(3-0): **라면/가공식품 수요 미포함**, 직접 적용 불가 |

→ **권장 조합**: 식약처 생산실적(기준 수요) + 네이버/구글 검색트렌드(선행지표) + 수출통계(KITA) + 쇼핑몰 리뷰(니즈) + 소셜(감성).

### 2-1. ⚖️ 크롤링 법적 고려사항 (중요)

- **판단 기준** *(높음, 3-0)*: 한국에서 크롤링 적법성은 **데이터 양이 아니라 목적·대상·방법·결과**로 판단. 야놀자 v. 여기어때(대법원 2021도1533, 2022.5.12)에서 기술적 보호조치가 없고 비회원에 약관이 적용 안 되면 **이용약관만으로는 정보통신망법 위반 불성립**.
- **그러나 민사 리스크 별도** *(높음, 3-0)*: 여기어때는 형사 무죄였지만 **민사에서 부정경쟁방지법상 불법행위 인정 → 10억원 배상**(서울중앙지법 2021.8).
- ✅ 실무 시사점: robots.txt 준수, 공개 데이터만, 통상적 속도, 정제 DB 통째 미러링 금지, **상업적 무임승차로 보이지 않게** 설계. 가능하면 **공식 API 우선**.
- ❌ 기각: "robots.txt 무시·크롤러 위장이 곧 위법"이라는 단정은 검증에서 반증(1-2). 단정 불가하나 준수가 안전.

---

## 3. 기술 구현 — 추천 아키텍처

### 3-1. 기술 스택

**수집 계층**
- **Scrapy**(정적) + **Scrapy-Playwright**(동적 렌더링 쇼핑몰)
- 공식 API: 네이버 검색/쇼핑/데이터랩 API, 구글 트렌드(pytrends — 단 2025-04 아카이브, `docs/02` 참고)
- **Apache Airflow** 오케스트레이션 *(중간, 3-0)*: Scrapy+Airflow 다단계 순차 스파이더(home→category→subcategory→product) 공개 레퍼런스 존재

**분석 계층 (VoC/니즈)**
- **LLM(Claude)으로 aspect 추출·요약** → 대량 감성분류는 경량 ML(또는 fine-tuned 한국어 모델)
- 라면 aspect 예시: 맛·매운맛·면식감·국물·가격·양·조리편의·건강

**예측 계층**
- **skforecast** *(높음, 3-0)*: scikit-learn API 호환 gradient boosting(**XGBoost·LightGBM·CatBoost·HistGradientBoosting**) 재귀 다단계 예측. `ForecasterRecursive`가 **lag 자기회귀 피처 + 외생변수 + rolling window 통계** 지원.
- **Prophet** — 계절성/휴일효과 베이스라인 및 피처 생성용
- ⚠️ **핵심 제약** *(높음, 3-0)*: skforecast 외생변수는 **미래값을 알아야** 입력 가능. 검색트렌드처럼 미래 미지인 변수는 **2단계 예측(외생변수 먼저 예측 → 수요 예측)** 또는 demand-sensing 필요.
- 💡 구현 노트: 트리 기반 모델은 학습 범위 밖 추세를 외삽 못 하므로 **`differentiation=1`(1차 차분)** 을 적용해야 우상향(수출 성장) 추세를 따라간다. (본 프로젝트 MVP에서 적용·검증함)

### 3-2. 파이프라인 흐름

```
[수집] Airflow DAG (주기 스케줄)
  ├─ 식약처/공공데이터 (배치)
  ├─ 네이버·구글 검색트렌드 API
  ├─ KITA 수출통계
  └─ 쇼핑몰 리뷰·소셜 (Scrapy/Playwright, robots.txt 준수)
        ↓
[저장] 원천 데이터 레이크 (JSON/Parquet → DB)
        ↓
[분석] LLM aspect 추출 → ML 감성분류 → aspect별 니즈 집계
        ↓
[예측] 외생변수(검색·감성·수출) 2단계 예측
        → skforecast(LightGBM) 수요예측 + Prophet 베이스라인
        ↓
[산출] 대시보드: 수요 forecast + 니즈 트렌드 + 신상품 신호
```

### 3-3. 단계별 로드맵 (MVP → 확장)

1. **MVP**(본 저장소): 수요 시계열(식약처 생산실적/내부 판매데이터) 기반 라면 월별 수요 예측 (skforecast LightGBM, 롤링 백테스트로 naive/no-exog/two-stage/oracle 비교) + **구글 트렌드 2단계 외생변수 결합**(Stage1 검색 예측 → Stage2 수요 예측, `src/forecasting/two_stage.py`). **네이버 데이터랩 API는 MVP에서 제외**(별도 키·일일 쿼터·상대값 제약) → 코드는 `src/collectors/naver_datalab.py`에 보유, phase 2에서 활성화.
   - 구현 검증 발견: `differentiation>=1`이면 skforecast가 exog를 무시 → exog 경로는 '선형 detrend + 잔차예측 + 추세 재가산'으로 대체. 매끄러운 월별 검색신호는 자기회귀 lag가 대부분 흡수해 한계기여가 작으며(데모 +0.29%p), 검색을 수요 선행(lead)으로 정렬할수록 효과가 커진다.
2. **VoC 추가**: 네이버쇼핑 API/리뷰 수집 → Claude aspect 추출 → 한국어 감성 정확도 직접 측정(라면 도메인 검증)
3. **외생변수 다변량 확장**: 검색 1종 → 검색·가격·환율·기온·이벤트 다변량 2단계 결합 **구현·검증 완료**(`scripts/eval_kati.py` 누적 ablation, docs/04·docs/00). 후속: 네이버 데이터랩(내수 검색·쇼핑 트렌드) 활성화 + VoC 감성지표 결합.
4. **자동화**: Airflow DAG로 전체 주기 실행 + 대시보드

---

## 4. Open Questions (후속 검증 필요)

1. 네이버 데이터랩/검색 API·구글 트렌드의 **상업적 이용 약관·호출 제한** → `docs/02`에서 1차 추가조사함
2. 쿠팡/네이버쇼핑/커뮤니티의 robots.txt·API 정책상 **수집 허용 범위**
3. 미래 미지 외생변수(검색·감성)를 위한 **최적 2단계/demand-sensing 구조**
4. **한국어 라면 리뷰**에서 LLM aspect-감성 성능 실증(가구·뱅킹 검증치의 전이 여부)

---

## 5. 신뢰도·한계 요약

- **시간 민감**: 시장수치(2024 수출, 2026 정점)·LLM 모델·라이브러리 버전은 빠르게 갱신 → 구현 시 최신 안정버전 확인.
- **출처 품질**: ML 정확도(Circana 벤더 블로그), Scrapy+Airflow 아키텍처(단일 GitHub)는 medium. LLM ABSA 비교(EJRND)는 저티어 저널.
- **도메인 전이 미검증**: 검증된 LLM/리뷰 연구 도메인은 가구·음식점·터키어 → 한국어 라면은 외삽.
- **데이터 한계**: 식약처 생산실적은 연간 산업 집계라 SKU/채널 단위 예측에는 부족.

---

## 6. 출처 (Sources)

**방법론**
- Badulescu et al. (2024), *Int. J. Information Management Data Insights* — https://www.sciencedirect.com/science/article/pii/S2667096824000612
- Circana, *Understanding Demand Forecasting in Retail and Consumer Goods* — https://www.circana.com/post/understanding-demand-forecasting-in-retail-and-consumer-goods
- Makridakis et al., PLOS One (ML vs statistical) — https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0194889

**예측 구현**
- skforecast — XGBoost/LightGBM 가이드 — https://skforecast.org/
- skforecast — 외생변수 가이드 — https://skforecast.org/

**LLM / VoC**
- Wayfair, aspect-guided summarization (arXiv 2509.26103, EMNLP 2025 Industry)
- Patil et al. (arXiv 2602.21082, 2026) — ChatGPT aspect + ML 감성
- EJRND #659 — Claude/Gemini/LLaMA ABSA 비교 — https://journals.orclever.com/ejrnd/article/view/659

**라면 산업 / 공공데이터**
- 김태호·김학선(2018), 관광학연구 42(9), Gompertz 모형 — https://www.dbpia.co.kr/journal/articleDetail?nodeId=NODE10772084
- 식약처 식품 등 생산실적 — https://www.mfds.go.kr/brd/m_374/list.do · https://www.data.go.kr/data/15047676/fileData.do
- 라면 산업분석보고서(2025.05) — KITA 기준 수출 통계
- news1, 라면 수출 — https://www.news1.kr/industry/distribution/5650862

**법적 고려**
- 대법원 2021도1533 / 야놀자 v. 여기어때 — 법률신문 https://www.lawtimes.co.kr/news/articleView.html?idxno=182087 · 한국경제 https://www.hankyung.com/article/202404242738i
- 데이터 크롤링의 한국법상 허용기준 — Mondaq https://www.mondaq.com/copyright/1266554/
