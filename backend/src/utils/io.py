"""저장/로드 헬퍼."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src import config


def save_df(df: pd.DataFrame, name: str, processed: bool = False) -> Path:
    """DataFrame을 data/raw(또는 processed)에 CSV로 저장하고 경로를 반환."""
    target_dir = config.PROCESSED_DIR if processed else config.RAW_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{name}.csv"
    df.to_csv(path, encoding="utf-8-sig")
    return path
