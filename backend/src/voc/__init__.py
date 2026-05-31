"""VoC(고객 니즈·감성) 분석 — 라면 리뷰 ABSA 파이프라인.

조사 결정(docs/01 §1-3)에 따른 하이브리드 구조:
  Stage 1  aspect 추출  : Claude(LLM)로 리뷰에서 언급된 측면을 식별(`aspect_claude`).
                          키 없을 땐 규칙 기반 baseline(`aspect_rule`)으로 대체.
  Stage 2  감성 분류    : 경량 lexicon 분류기로 측면별 pos/neg/neutral(`sentiment`).
  → aspect 추출과 감성 분류는 '단계 분리'(단일 통합 프레임워크는 검증에서 기각됨).

한국어 라면 도메인 감성 정확도는 외삽 미검증이므로 gold 샘플로 직접 측정한다(`evaluate`).
"""
