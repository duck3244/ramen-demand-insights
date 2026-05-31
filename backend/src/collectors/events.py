"""신상품 출시·바이럴 이벤트 더미 외생변수.

다른 외생변수(검색·가격·환율·기온)와 달리, 이벤트 더미는 '미래값이 확정적으로 알려진'
변수다(이미 일어난 이벤트 + 예정된 출시는 미리 알 수 있음). 따라서 2단계 예측에서
Stage1 재예측을 건너뛰고 값을 그대로 쓸 수 있어, 재예측 노이즈가 없다는 장점이 있다
(two_stage.forecast_exog 의 known_future 경로 참고).

큐레이션한 이벤트 캘린더(라이브 수집이 아니라 문헌에 기록된 공개 사건들):
  - 한국 라면 '수출'을 끌어올린 글로벌 바이럴/신상품 시점을 월 단위로 표기.
  - 각 이벤트는 발생월에 펄스 1.0 → 반감기(HALFLIFE_MONTHS)로 지수 감쇠.
    여러 이벤트가 겹치면 max(가장 최근·강한 파동)로 합성해 [0,1]에 둔다.
새 이벤트가 생기면 VIRAL_EVENTS 에 (YYYY-MM, 설명)을 추가하면 된다.

⚠️ 검증 결과(2026-05-31, eval_kati 백테스트): 이 더미는 KATI '수출' 예측을 개선하지 못함.
  - 반감기 변경(6~72개월)은 효과 0 — 트리 모델(LightGBM)은 단일 피처의 단조변환에 불변이고,
    max-지수감쇠는 '최근 이벤트 경과개월' 순위만 담아 그 순위가 반감기와 무관하기 때문.
    → 효과를 바꾸려면 반감기가 아니라 더미의 '모양'(윈도우/합산/이벤트별 분리)을 바꿔야 함.
  - 모양 변형(윈도우·합산·누적카운트·이벤트별 분리)도 검색 baseline(10.72%)을 못 넘김
    (최선 6개월 윈도우 −0.10%p, noise 수준).
  - 근본 원인: 바이럴 시점엔 '검색'이 이미 급등 → 검색 트렌드가 바이럴의 실시간 proxy이고,
    별도 이벤트 더미는 검색과 중복이라 추가 정보가 없음.
  → 인프라(미래값 기지 deterministic 경로)는 유효하나, 효과를 보려면 실 출시일·수출국별
    바이럴 등 '검색과 중복되지 않는' 이벤트 신호가 필요(docs/00 §4).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# (발생월, 설명) — 공개적으로 알려진 한국 라면 수출 관련 바이럴/신상품 사건.
VIRAL_EVENTS: list[tuple[str, str]] = [
    ("2014-08-01", "Fire Noodle Challenge(불닭볶음면) 유튜브 글로벌 바이럴"),
    ("2016-04-01", "까르보불닭볶음면 출시(해외 히트)"),
    ("2020-02-01", "영화 '기생충' 오스카 수상 → 짜파구리(짜파게티+너구리) 글로벌 화제"),
    ("2020-03-01", "코로나19 글로벌 사재기 → 라면 수출 급증"),
    ("2022-10-01", "불닭 시리즈 틱톡 재바이럴(북미·중동 수요 확대)"),
]
HALFLIFE_MONTHS = 6  # 바이럴 효과 반감기(개월)


def build_viral_dummy(
    from_year: int = 2014,
    to_year: int = 2025,
    halflife: int = HALFLIFE_MONTHS,
    events: list[tuple[str, str]] | None = None,
) -> pd.DataFrame:
    """월별 바이럴/신상품 이벤트 강도(0~1)를 DataFrame으로 반환.

    각 이벤트 발생월=1.0, 이후 반감기 halflife로 지수 감쇠. 미래(예측 horizon)까지
    포함하도록 to_year 를 데이터 끝보다 크게 잡아도 된다(미래값이 확정적이므로 안전).
    반환: index=월초(MS), 컬럼=[viral_event]
    """
    events = events or VIRAL_EVENTS
    idx = pd.date_range(f"{from_year}-01-01", f"{to_year}-12-01", freq="MS")
    decay = np.log(2) / halflife
    val = np.zeros(len(idx))
    for date_str, _ in events:
        ev = pd.Timestamp(date_str)
        months = ((idx.year - ev.year) * 12 + (idx.month - ev.month)).to_numpy(dtype=float)
        contrib = np.where(months >= 0, np.exp(-decay * months), 0.0)
        val = np.maximum(val, contrib)   # 겹치면 가장 강한 파동 채택 → [0,1] 유지
    return pd.Series(val, index=idx, name="viral_event").to_frame()
