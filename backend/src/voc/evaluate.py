"""ABSA 정확도 측정 — 예측 {aspect: sentiment} vs gold 라벨.

두 가지를 분리 측정한다(조사: aspect 추출과 감성 분류는 별개 단계):
  1) aspect 검출 : (리뷰, aspect) 쌍 기준 micro precision/recall/F1
  2) 감성 정확도 : '정확히 검출된 aspect'에 한해 pos/neg/neutral 일치율
한국어 라면 도메인에서의 실측치를 직접 얻는 게 목적(외삽 미검증 해소).
"""
from __future__ import annotations


def evaluate(
    pred: dict[str, dict[str, str]],
    gold: dict[str, dict[str, str]],
) -> dict[str, float]:
    """pred/gold: {review_id: {aspect: sentiment}}.

    반환: precision/recall/f1(검출) + sentiment_accuracy + 카운트.
    """
    tp = fp = fn = 0
    sent_correct = sent_total = 0

    for rid, g in gold.items():
        p = pred.get(rid, {})
        g_set, p_set = set(g), set(p)
        tp += len(g_set & p_set)
        fp += len(p_set - g_set)
        fn += len(g_set - p_set)
        for aspect in g_set & p_set:               # 둘 다 검출한 aspect만 감성 채점
            sent_total += 1
            if p[aspect] == g[aspect]:
                sent_correct += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    sent_acc = sent_correct / sent_total if sent_total else 0.0

    return {
        "aspect_precision": precision,
        "aspect_recall": recall,
        "aspect_f1": f1,
        "sentiment_accuracy": sent_acc,
        "tp": tp, "fp": fp, "fn": fn,
        "sentiment_correct": sent_correct, "sentiment_total": sent_total,
    }
