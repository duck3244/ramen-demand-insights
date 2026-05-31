"""VoC PoC — 라면 리뷰 aspect 추출 + 감성 분류 + 한국어 도메인 정확도 측정.

파이프라인(조사 결정 docs/01 §1-3, 하이브리드):
  Stage 1  aspect 추출 : Claude(키 있으면) 또는 규칙 baseline(키 없으면, 자동 fallback)
  Stage 2  감성 분류   : 경량 lexicon 분류기(측면별 pos/neg/neutral)
  평가               : gold 샘플 대비 aspect 검출 P/R/F1 + 감성 정확도
  집계               : 측면별 언급 빈도·감성 분포(니즈 트렌드 맛보기)

리뷰 텍스트는 큐레이션 gold 샘플(data/raw/voc_sample_reviews.json) 사용
  — 네이버 쇼핑 공식 API는 리뷰 본문 미제공, 크롤링은 법적 고려(docs/01 §2-1) → PoC는 샘플.

실행:
    python -m scripts.voc_poc
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.voc import aspect_claude, aspect_rule, evaluate, sentiment  # noqa: E402
from src.voc.aspects import ASPECT_KEYS  # noqa: E402

SAMPLE = config.RAW_DIR / "voc_sample_reviews.json"


def load_sample() -> list[dict]:
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    return data["reviews"]


def predict(reviews: list[str]) -> tuple[list[list[dict]], str]:
    """Stage 1 aspect 추출 — Claude(키 있으면) 우선, 없으면 규칙 baseline."""
    if aspect_claude.is_available():
        print("[stage1] Claude aspect 추출 사용(claude-opus-4-8, 프롬프트 캐싱).")
        try:
            return aspect_claude.extract_aspects(reviews), "claude"
        except Exception as exc:  # noqa: BLE001
            print(f"[stage1] Claude 사용 불가({exc}) → 규칙 baseline로 대체.")
    else:
        print("[stage1] ANTHROPIC_API_KEY 미설정 → 규칙 baseline 사용(키 넣으면 Claude 자동).")
    return [aspect_rule.extract_aspects(r) for r in reviews], "rule"


def main() -> None:
    print("=" * 68)
    print(" VoC PoC — 라면 리뷰 aspect 추출 + 감성 분류 + 정확도 측정")
    print("=" * 68)

    rows = load_sample()
    reviews = [r["text"] for r in rows]
    gold = {r["id"]: r["labels"] for r in rows}
    print(f"[data] gold 샘플 {len(rows)}건 로드 ({SAMPLE.name})\n")

    extracted, engine = predict(reviews)

    # Stage 2: 측면별 감성 분류(lexicon) → {review_id: {aspect: sentiment}}
    pred: dict[str, dict[str, str]] = {}
    for row, items in zip(rows, extracted):
        pred[row["id"]] = {
            it["aspect"]: sentiment.classify(it.get("evidence") or row["text"])
            for it in items
        }

    # 평가
    m = evaluate.evaluate(pred, gold)
    print(f"\n[eval] 추출엔진='{engine}' · gold {len(rows)}건")
    print(f"       aspect 검출  : P={m['aspect_precision']:.2f} R={m['aspect_recall']:.2f} "
          f"F1={m['aspect_f1']:.2f}  (tp={m['tp']} fp={m['fp']} fn={m['fn']})")
    print(f"       감성 정확도  : {m['sentiment_accuracy']:.2f} "
          f"({m['sentiment_correct']}/{m['sentiment_total']} 정답)")
    print("       ⚠️ 한국어 라면 도메인 실측치 — 규칙 baseline은 하한, Claude로 개선 기대.")

    # 니즈 트렌드 집계(측면별 언급 빈도·감성 분포)
    freq: Counter = Counter()
    sent_dist: dict[str, Counter] = defaultdict(Counter)
    for amap in pred.values():
        for aspect, s in amap.items():
            freq[aspect] += 1
            sent_dist[aspect][s] += 1
    print("\n[needs] 측면별 언급 빈도·감성 분포(예측 기준):")
    for aspect in ASPECT_KEYS:
        if freq[aspect]:
            d = sent_dist[aspect]
            print(f"       {aspect:<6} 언급 {freq[aspect]:>2}건  "
                  f"(pos {d['pos']} / neg {d['neg']} / neu {d['neutral']})")
    print("\n완료. 후속: 감성지표를 수요예측 외생변수로 연계(2단계 exog), 리뷰 수집 확대 — docs/00 §2 P2.")


if __name__ == "__main__":
    main()
