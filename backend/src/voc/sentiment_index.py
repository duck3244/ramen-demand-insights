"""VoC 감성지표 → 월별 외생변수 브리지 (VoC ↔ 수요예측 연계).

날짜가 있는 리뷰 코퍼스(date,text)에 VoC 파이프라인(aspect 추출 + lexicon 감성)을 적용해
월별 '순감성지수'(net sentiment = 평균(+1 pos / −1 neg / 0 neu))를 산출한다.
이 월별 시리즈를 eval_kati의 2단계 exog로 넣어 '감성이 수출 수요를 선행하는가'를 검증한다.

⚠️ 감성은 미래값 미지 → 검색·가격처럼 Stage1에서 예측해야 하는 stochastic exog
   (이벤트 더미 같은 known-future 아님).
⚠️ 2014~2024 월별 '실' 리뷰 코퍼스가 아직 없다. `data/raw/voc_reviews.csv`(date,text)를
   넣으면 실데이터 기반 월별 감성지표를 쓰고, 없으면 데모 합성 코퍼스로 '연결(plumbing)'만
   검증한다(수치는 무의미). docs/00 §2 P2 참고.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pandas as pd

from src import config
from src.voc import aspect_rule, sentiment

COL = "voc_net_sentiment"
_SCORE = {"pos": 1.0, "neg": -1.0, "neutral": 0.0}


def _review_score(text: str, extractor: Callable[[str], list[dict]]) -> float | None:
    """리뷰 1건의 순감성 점수(측면별 감성의 평균). 측면 없으면 None."""
    items = extractor(text)
    if not items:
        return None
    vals = [_SCORE[sentiment.classify(it.get("evidence") or text)] for it in items]
    return sum(vals) / len(vals)


def monthly_sentiment(
    dated_reviews: list[dict],
    extractor: Callable[[str], list[dict]] | None = None,
    col: str = COL,
) -> pd.DataFrame:
    """날짜별 리뷰 → 월별 순감성지수 DataFrame(index=MS, 컬럼=[col]).

    extractor: 리뷰→[{aspect, evidence}] 추출기(기본 규칙 baseline; Claude로 교체 가능).
    """
    extractor = extractor or aspect_rule.extract_aspects
    recs = []
    for r in dated_reviews:
        score = _review_score(r["text"], extractor)
        if score is None:
            continue
        recs.append({"period": pd.Timestamp(r["date"]).replace(day=1), "score": score})
    if not recs:
        return pd.DataFrame()
    m = pd.DataFrame(recs).groupby("period")["score"].mean()
    m.index = pd.DatetimeIndex(m.index)
    return m.sort_index().asfreq("MS").rename(col).to_frame()


def load_corpus(path: str | Path) -> list[dict]:
    """실 리뷰 코퍼스 CSV(date,text 컬럼)를 [{date, text}, ...]로 로드."""
    df = pd.read_csv(path)
    return [{"date": d, "text": t} for d, t in zip(df["date"], df["text"])]


def build_demo_corpus(from_year: int = 2014, to_year: int = 2024) -> list[dict]:
    """데모용 합성 dated 코퍼스 — gold 샘플 텍스트를 월마다 결정적으로 샘플링.

    실 코퍼스가 없을 때 2단계 exog '연결'만 검증하기 위한 것(수치는 무의미).
    난수 없이 월 인덱스로 부분집합을 바꿔 비자명한 월별 변동을 만든다.
    """
    sample = config.RAW_DIR / "voc_sample_reviews.json"
    texts = [r["text"] for r in json.loads(sample.read_text(encoding="utf-8"))["reviews"]]
    n = len(texts)
    idx = pd.date_range(f"{from_year}-01-01", f"{to_year}-12-01", freq="MS")
    rows = []
    for i, d in enumerate(idx):
        for off in (0, 5, 11):                       # 결정적 부분집합 → 월별 변동
            rows.append({"date": d, "text": texts[(i + off) % n]})
    return rows
