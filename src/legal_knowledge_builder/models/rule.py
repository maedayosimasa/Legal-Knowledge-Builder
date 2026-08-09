"""Rule Builder の出力モデル(正規表現ベース、LLM不使用)。

条文本文から数値基準(数値+単位+比較演算子)と義務/禁止/例外の言い回しを検出し、
confidence付きの候補ルールとして出力する。法的な適合保証ではなく参考値。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Modality(str, Enum):
    OBLIGATION = "obligation"  # 〜しなければならない
    PROHIBITION = "prohibition"  # 〜してはならない
    PERMISSION = "permission"  # 〜することができる
    EXCEPTION = "exception"  # ただし〜/この限りでない
    DEFINITION = "definition"  # 〜をいう


class Comparator(str, Enum):
    GTE = "gte"  # 以上
    LTE = "lte"  # 以下
    LT = "lt"  # 未満
    GT = "gt"  # 超える
    EQ = "eq"


class NumericCondition(BaseModel):
    raw_text: str
    value: float
    unit: str | None = None
    comparator: Comparator | None = None


class Rule(BaseModel):
    rule_id: str
    node_id: str
    law_id: str
    raw_sentence: str
    modality: Modality | None = None
    conditions: list[NumericCondition] = Field(default_factory=list)
    concept_ids: list[str] = Field(default_factory=list)
    confidence: float = 0.5
