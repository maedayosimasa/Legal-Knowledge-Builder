"""Rule Builderの正規表現パターン(LLM不使用)。

数値(漢数字/算用数字)+単位+比較表現、および義務/禁止/許可/例外/定義の
言い回しを検出する。法的な適合保証ではなく参考値の抽出であることに注意。
"""

from __future__ import annotations

import re

from legal_knowledge_builder.models.rule import CategoricalComparator, Comparator, Modality
from legal_knowledge_builder.reference_builder.patterns import kanji_to_int

_NUMBER = r"[0-9]+(?:\.[0-9]+)?|[〇一二三四五六七八九十百千]+"
_UNITS = [
    "平方メートル",
    "立方メートル",
    "センチメートル",
    "ミリメートル",
    "キロメートル",
    "メートル",
    "年",
    "月",
    "日",
    "時間",
    "度",
]
_UNIT_RE = "|".join(_UNITS)

_COMPARATOR_WORDS: list[tuple[str, Comparator]] = [
    ("を超えない", Comparator.LTE),
    ("を超える", Comparator.GT),
    ("に満たない", Comparator.LT),
    ("以上", Comparator.GTE),
    ("以下", Comparator.LTE),
    ("未満", Comparator.LT),
]
_COMPARATOR_RE = "|".join(re.escape(w) for w, _ in _COMPARATOR_WORDS)
_COMPARATOR_MAP = dict(_COMPARATOR_WORDS)

# 「七分の一以上」のような分数表現(建築基準法の採光有効面積比等で頻出)。
FRACTION_RE = re.compile(
    rf"(?P<denom>{_NUMBER})分の(?P<numer>{_NUMBER})(?P<comparator>{_COMPARATOR_RE})?"
)

# 数値+単位+比較表現。単位・比較表現はいずれも省略されうる。
NUMERIC_CONDITION_RE = re.compile(
    rf"(?P<value>{_NUMBER})(?P<unit>{_UNIT_RE})?(?P<comparator>{_COMPARATOR_RE})?"
)


def _to_float(raw: str) -> float:
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
        return float(raw)
    return float(kanji_to_int(raw))


def parse_number(raw: str) -> float:
    return _to_float(raw)


def parse_comparator(word: str | None) -> Comparator | None:
    if word is None:
        return None
    return _COMPARATOR_MAP.get(word)


_MODALITY_PATTERNS: list[tuple[str, Modality]] = [
    ("この限りでない", Modality.EXCEPTION),
    # 罰則(「◯◯の罰金に処する」「懲役に処する」)。義務/禁止の言い回しと
    # 誤認しないよう先に判定する。
    ("罰金", Modality.PENALTY),
    ("懲役", Modality.PENALTY),
    # 適用除外(「前項の規定は、適用しない。」)。条文内の部分的な例外を表す
    # 「ただし〜/この限りでない」(EXCEPTION)とは異なり、規定そのものの
    # 適用対象から外れることを示す。
    ("適用しない", Modality.EXEMPTION),
    # 基準の緩和(「制限の緩和」「緩和することができる」)。一般的なPERMISSION
    # (〜することができる)より意味が具体的なため先に判定する。
    ("緩和", Modality.RELAXATION),
    # 数式・算定方法の定義。LLMではなくRule Engineが計算すべき対象を示す
    # マーカーとして、OBLIGATION等より先に判定する。
    ("算定する", Modality.CALCULATION),
    ("算定した", Modality.CALCULATION),
    ("計算する", Modality.CALCULATION),
    ("計算した", Modality.CALCULATION),
    ("算出する", Modality.CALCULATION),
    # 適用範囲・準用(「この法律において」「〜について適用する」)。
    ("この法律において", Modality.SCOPE),
    ("について適用する", Modality.SCOPE),
    ("の規定を適用する", Modality.SCOPE),
    ("に適用する", Modality.SCOPE),
    ("しなければならない", Modality.OBLIGATION),
    ("でなければならない", Modality.OBLIGATION),
    ("してはならない", Modality.PROHIBITION),
    ("することができる", Modality.PERMISSION),
    ("をいう", Modality.DEFINITION),
    # 政令・省令の技術基準で頻出する要件記述(「〜に適合するものであること。」等)。
    # 「しなければならない」と異なり具体的な数値を伴わないことが多く、その場合
    # conditionsは空のままだが、義務規定であること自体は拾えるようにする
    # (実データ調査: 本文を持つ17,702ノード中、これが無ければ拾えないケースが507件)。
    ("であること", Modality.OBLIGATION),
]


def classify_modality(sentence: str) -> Modality | None:
    if sentence.startswith("ただし") or "この限りでない" in sentence:
        return Modality.EXCEPTION
    for marker, modality in _MODALITY_PATTERNS:
        if marker in sentence:
            return modality
    return None


_CATEGORICAL_MARKER_WORDS: list[tuple[str, CategoricalComparator]] = [
    ("に限る", CategoricalComparator.LIMITED_TO),
    ("を除く", CategoricalComparator.EXCLUDES),
    ("の場合", CategoricalComparator.APPLIES_WHEN),
    ("であるとき", CategoricalComparator.APPLIES_WHEN),
]
_CATEGORICAL_MARKER_RE = "|".join(re.escape(w) for w, _ in _CATEGORICAL_MARKER_WORDS)
_CATEGORICAL_MARKER_MAP = dict(_CATEGORICAL_MARKER_WORDS)


def parse_categorical_comparator(word: str | None) -> CategoricalComparator | None:
    if word is None:
        return None
    return _CATEGORICAL_MARKER_MAP.get(word)


def build_categorical_condition_regex(term_to_concept: dict[str, str]) -> re.Pattern[str] | None:
    """Ontologyの概念(label/alias)に「に限る/を除く/の場合/であるとき」が
    続くパターンを検出する正規表現を作る(term_to_conceptはbuilder.py側で
    Ontology.conceptsから構築する: {表層形: concept_id})。
    """
    if not term_to_concept:
        return None
    terms_sorted = sorted(term_to_concept, key=len, reverse=True)
    term_alt = "|".join(re.escape(t) for t in terms_sorted)
    return re.compile(rf"(?P<term>{term_alt})(?P<marker>{_CATEGORICAL_MARKER_RE})")
