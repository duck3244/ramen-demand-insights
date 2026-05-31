"""라면 리뷰 aspect(측면) 분류 체계 + 감성 라벨 정의.

조사(docs/01)에서 제시한 라면 aspect 8종을 단일 소스로 관리한다.
aspect_rule(규칙 추출)·aspect_claude(LLM 추출)·sentiment·evaluate가 공유한다.
"""
from __future__ import annotations

# aspect 코드 → 설명(사람·LLM 프롬프트용)
ASPECTS: dict[str, str] = {
    "맛": "전반적인 맛·풍미(맛있다/평범하다 등)",
    "매운맛": "맵기 정도(너무 맵다/적당하다/순하다)",
    "면식감": "면발의 식감(쫄깃함·불음·두께 등)",
    "국물": "국물의 맛·농도(칼칼/시원/짜다/느끼)",
    "가격": "가격·가성비(싸다/비싸다/가성비)",
    "양": "양·포만감(푸짐/적다/많다)",
    "조리편의": "조리 간편성·시간(간편/번거롭다/N분)",
    "건강": "건강 관련(나트륨·칼로리·다이어트)",
}

ASPECT_KEYS: list[str] = list(ASPECTS.keys())

# 감성 라벨(3클래스)
SENTIMENTS: list[str] = ["pos", "neg", "neutral"]
