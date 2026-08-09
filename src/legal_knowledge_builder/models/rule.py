"""Rule Builder の出力モデル(正規表現ベース、LLM不使用)。

条文本文から数値基準(数値+単位+比較演算子)と義務/禁止/例外の言い回しを検出し、
confidence付きの候補ルールとして出力する。法的な適合保証ではなく参考値。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Modality(str, Enum):
    OBLIGATION = "obligation"  # 〜しなければならない/〜であること
    PROHIBITION = "prohibition"  # 〜してはならない
    PERMISSION = "permission"  # 〜することができる
    EXCEPTION = "exception"  # ただし〜/この限りでない(条文内の局所的な例外)
    EXEMPTION = "exemption"  # 〜の規定は、適用しない(規定全体の適用除外)
    RELAXATION = "relaxation"  # 〜の緩和(基準そのものを緩める規定)
    DEFINITION = "definition"  # 〜をいう
    SCOPE = "scope"  # 〜について適用する/この法律において(適用範囲・準用)
    CALCULATION = "calculation"  # 〜を算定する/計算する(数式・算定方法の定義)
    PENALTY = "penalty"  # 〜の罰金/懲役に処する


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


class CategoricalComparator(str, Enum):
    LIMITED_TO = "limited_to"  # 〜に限る(列挙されたものだけに絞る)
    EXCLUDES = "excludes"  # 〜を除く(列挙されたものを対象から外す)
    APPLIES_WHEN = "applies_when"  # 〜の場合/であるとき(数値でない条件での適用条件)


class CategoricalCondition(BaseModel):
    """数値ではなくOntologyの概念(建築物の用途等)による条件。

    e.g. 「特定木造建築物に限る」「用途変更をする建築物を除く」のような、
    Ontology Builderのシード概念(seed_concepts.py)に対する限定/除外/適用条件。
    """

    raw_text: str
    concept_id: str | None = None
    """マッチしたOntology概念のconcept_id(既知の概念に一致した場合のみ)。"""
    value: str
    """マッチした表層形(概念のlabel/aliasそのもの)。"""
    comparator: CategoricalComparator | None = None


class Rule(BaseModel):
    rule_id: str
    node_id: str
    law_id: str
    raw_sentence: str
    modality: Modality | None = None
    conditions: list[NumericCondition] = Field(default_factory=list)
    categorical_conditions: list[CategoricalCondition] = Field(default_factory=list)
    concept_ids: list[str] = Field(default_factory=list)
    confidence: float = 0.5
