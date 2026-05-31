"""경량 lexicon 기반 한국어 감성 분류기 (하이브리드의 Stage 2).

조사 결정(docs/01 §1-3): LLM은 비싸므로 aspect 식별/샘플링에만 쓰고, 대량 감성 분류는
경량 분류기로 처리한다. 여기서는 의존성 없는 규칙/lexicon 분류기를 둔다(향후 한국어
fine-tuned 모델로 교체 가능). 부정어(안/별로/않)와 라면 도메인 표현을 일부 처리한다.

⚠️ 한국어 라면 리뷰(짧고 구어체)에서의 정확도는 미검증 → evaluate로 직접 측정한다.
"""
from __future__ import annotations

import re

# 일반 긍정/부정 단서(부분 문자열 매칭)
POS_CUES = [
    "좋", "최고", "괜찮", "푸짐", "쫄깃", "시원", "칼칼", "진하", "간편",
    "가성비", "만족", "맛있", "적당", "순해", "순하", "부담 없", "부담없", "추천",
]
NEG_CUES = [
    "별로", "느끼", "번거", "부담스", "비싸", "아쉽", "맛없", "최악", "실망",
    "불어", "불었", "불음", "짜", "적어", "적게", "너무 매", "입에 불", "안 좋", "올라",
]
# 부정어(뒤따르는 긍정 단서를 뒤집음)
NEGATORS = ["안", "않", "못", "별로", "안돼", "안 돼"]


def _has(text: str, cues: list[str]) -> int:
    return sum(1 for c in cues if c in text)


def classify(text: str) -> str:
    """짧은 텍스트(절/문장 또는 evidence 스니펫)의 감성을 pos/neg/neutral로 분류."""
    if not text:
        return "neutral"
    t = text.strip()

    # '적당'은 긍정인데 '적'(양 적음, 부정)과 충돌 → 먼저 보정
    pos = _has(t, POS_CUES)
    neg = _has(t, NEG_CUES)

    # 부정어 + 긍정단서( "안 좋", "별로 안 좋" 등 )는 부정으로 본다
    if re.search(r"(안|않|못)\s*좋", t) or "별로" in t:
        neg += 1
        pos = max(0, pos - 1)
    # '맛없'은 POS의 '맛있'과 구분(이미 NEG에 있음) — 추가 보정 불필요

    if neg > pos:
        return "neg"
    if pos > neg:
        return "pos"
    return "neutral"
