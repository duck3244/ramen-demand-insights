"""Claude 기반 aspect 추출 (하이브리드의 Stage 1).

조사 결정(docs/01 §1-3): LLM(Claude)으로 리뷰에서 '언급된 aspect'를 식별하고, 감성 분류는
별도 경량 단계(sentiment)로 분리한다. 따라서 이 모듈은 aspect와 근거(evidence)만 추출하고
감성은 매기지 않는다(단일 통합 프레임워크는 검증에서 기각).

구현(claude-api 스킬 가이드 반영):
  - 모델 기본값: claude-opus-4-8 (호출부에서 교체 가능).
  - 구조화 출력: 강제 tool use(tool_choice=record_aspects) → 항상 스키마에 맞는 JSON.
  - 프롬프트 캐싱: 측면 분류체계가 담긴 system 프롬프트를 cache_control로 캐시(반복 호출 절감).
  - anthropic SDK는 지연 import → 키/패키지 없어도 모듈 import는 성공(규칙 baseline로 대체).

키 미설정 시 RuntimeError를 던지므로 호출부(scripts/voc_poc)가 규칙 추출로 fallback한다.
"""
from __future__ import annotations

from src import config
from src.voc.aspects import ASPECTS, ASPECT_KEYS

MODEL = "claude-opus-4-8"

_SYSTEM = (
    "너는 한국어 라면 제품 리뷰에서 '언급된 측면(aspect)'만 정확히 식별하는 분석기다.\n"
    "측면 목록(이 중에서만 선택):\n"
    + "\n".join(f"- {k}: {v}" for k, v in ASPECTS.items())
    + "\n\n규칙:\n"
    "1) 리뷰에 명시적으로 언급된 측면만 고른다(추론·확대해석 금지).\n"
    "2) 측면마다 근거가 된 리뷰 원문 구절(evidence)을 그대로 인용한다.\n"
    "3) 감성(좋다/나쁘다)은 판단하지 않는다 — 그건 별도 단계에서 처리한다.\n"
    "4) 반드시 record_aspects 도구로만 답한다."
)

_TOOL = {
    "name": "record_aspects",
    "description": "리뷰에서 식별한 측면과 근거 구절을 기록한다.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "aspects": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "aspect": {"type": "string", "enum": ASPECT_KEYS},
                        "evidence": {"type": "string"},
                    },
                    "required": ["aspect", "evidence"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["aspects"],
        "additionalProperties": False,
    },
}


def is_available() -> bool:
    """ANTHROPIC_API_KEY가 설정돼 있으면 True."""
    return bool(config.ANTHROPIC_API_KEY)


def _client():
    try:
        import anthropic
    except ImportError as exc:  # noqa: BLE001
        raise RuntimeError("anthropic 패키지 미설치 — `pip install anthropic`.") from exc
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY 미설정 — .env에 키를 넣어주세요.")
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


def extract_one(client, review: str, model: str = MODEL) -> list[dict[str, str]]:
    """리뷰 1건에서 aspect+evidence 추출. system은 캐시되어 반복 호출 시 저렴."""
    resp = client.messages.create(
        model=model,
        max_tokens=1024,
        system=[{"type": "text", "text": _SYSTEM, "cache_control": {"type": "ephemeral"}}],
        tools=[_TOOL],
        tool_choice={"type": "tool", "name": "record_aspects"},
        messages=[{"role": "user", "content": f"리뷰: {review}"}],
    )
    for block in resp.content:
        if block.type == "tool_use" and block.name == "record_aspects":
            items = block.input.get("aspects", [])
            return [
                {"aspect": it["aspect"], "evidence": it.get("evidence", "")}
                for it in items if it.get("aspect") in ASPECT_KEYS
            ]
    return []


def extract_aspects(reviews: list[str], model: str = MODEL) -> list[list[dict[str, str]]]:
    """여러 리뷰를 순차 추출(system 프롬프트 캐시 재사용). 호출 실패 건은 빈 리스트."""
    client = _client()
    out: list[list[dict[str, str]]] = []
    for r in reviews:
        try:
            out.append(extract_one(client, r, model=model))
        except Exception as exc:  # noqa: BLE001
            print(f"[aspect_claude] 추출 실패(건너뜀): {exc}")
            out.append([])
    return out
