"""Rule Builderの正規表現パターン(LLM不使用)。

数値(漢数字/算用数字)+単位+比較表現、および義務/禁止/許可/例外/定義の
言い回しを検出する。法的な適合保証ではなく参考値の抽出であることに注意。
"""

from __future__ import annotations

import re

from legal_knowledge_builder.models.rule import Comparator, Modality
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
