"""규칙 기반 aspect 추출 (offline baseline; Claude 키 없을 때 사용).

리뷰를 절(clause) 단위로 쪼개고, 절마다 aspect 키워드를 매칭해 해당 측면을 식별한다.
Claude 추출기(aspect_claude)와 동일한 출력 형식 [{aspect, evidence}, ...]을 반환해
파이프라인이 추출기를 갈아끼울 수 있게 한다.

⚠️ 단순 키워드 매칭이라 오탐/누락이 있다 — 정확도는 evaluate로 측정하고, 본 추출은
   Claude 추출의 baseline(하한)으로 쓴다.
"""
from __future__ import annotations

import re

# aspect → 트리거 키워드(부분 문자열). 너무 일반적인 '면' 단독은 제외('라면' 오탐 방지).
ASPECT_KEYWORDS: dict[str, list[str]] = {
    "맛": ["맛있", "맛없", "맛은", "맛도", "풍미", "평범"],
    "매운맛": ["매워", "매운", "맵", "순해", "순하", "맵기"],
    "면식감": ["면발", "면이", "면도", "쫄깃", "식감", "불어", "불었", "불음", "얇"],
    "국물": ["국물", "칼칼", "시원", "느끼", "짜"],
    "가격": ["가격", "가성비", "비싸", "올라", "돈", "값"],
    "양": ["양이", "양도", "양은", "푸짐", "배불", "적어", "많아", "많고"],
    "조리편의": ["조리", "끓이", "간편", "번거", "분이면", "분 만에", "5분", "3분"],
    "건강": ["나트륨", "건강", "칼로리", "다이어트"],
}

_SPLIT = re.compile(r"[.,!?\n]|(?:고\s)|(?:서\s)|(?:는데\s)|(?:지만\s)|(?:며\s)")


def split_clauses(text: str) -> list[str]:
    """리뷰를 절 단위로 분리(연결어미·구두점 기준)."""
    parts = [p.strip() for p in _SPLIT.split(text or "") if p and p.strip()]
    return parts or ([text.strip()] if text else [])


def extract_aspects(review: str) -> list[dict[str, str]]:
    """리뷰에서 언급된 aspect와 근거 절을 추출. 반환: [{aspect, evidence}, ...]"""
    found: dict[str, str] = {}
    for clause in split_clauses(review):
        for aspect, kws in ASPECT_KEYWORDS.items():
            if any(kw in clause for kw in kws) and aspect not in found:
                found[aspect] = clause
    return [{"aspect": a, "evidence": ev} for a, ev in found.items()]
