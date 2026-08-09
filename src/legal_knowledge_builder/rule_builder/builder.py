"""Rule Builder stage(正規表現ベース、LLM不使用)。

条文本文(Paragraph/Item/Subitem/TableColumnの`.text`)から数値基準
(数値+単位+比較演算子、分数表現)と義務/禁止/許可/例外/定義の言い回しを抽出し、
confidence付きの候補ルールを生成する。Ontology Builderの結果(grounding_edges)を
使い、ルールに関連するconcept_idも付与する。法的な適合保証ではなく参考値。
"""

from __future__ import annotations

from collections import defaultdict

from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.rule import NumericCondition, Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.rule_builder.numeric_patterns import (
    FRACTION_RE,
    NUMERIC_CONDITION_RE,
    classify_modality,
    parse_comparator,
    parse_number,
)


def _extract_conditions(text: str) -> list[NumericCondition]:
    conditions: list[NumericCondition] = []
    consumed_spans: list[tuple[int, int]] = []

    for m in FRACTION_RE.finditer(text):
        try:
            denom = parse_number(m.group("denom"))
            numer = parse_number(m.group("numer"))
        except ValueError:
            continue
        if denom == 0:
            continue
        consumed_spans.append(m.span())
        conditions.append(
            NumericCondition(
                raw_text=m.group(0),
                value=numer / denom,
                unit="fraction",
                comparator=parse_comparator(m.group("comparator")),
            )
        )

    for m in NUMERIC_CONDITION_RE.finditer(text):
        if any(s <= m.start() < e for s, e in consumed_spans):
            continue
        unit = m.group("unit")
        comparator_word = m.group("comparator")
        if unit is None and comparator_word is None:
            # 単位も比較表現も伴わない裸の数値は、条文番号等の引用ノイズである
            # 可能性が高いため候補ルールに含めない。
            continue
        try:
            value = parse_number(m.group("value"))
        except ValueError:
            continue
        conditions.append(
            NumericCondition(
                raw_text=m.group(0),
                value=value,
                unit=unit,
                comparator=parse_comparator(comparator_word),
            )
        )

    return conditions


def _confidence(modality, conditions: list[NumericCondition]) -> float:
    score = 0.3
    if modality is not None:
        score += 0.2
    if conditions:
        score += 0.3
        if any(c.comparator is not None for c in conditions):
            score += 0.2
    return min(score, 0.95)


def build_rules(trees: dict[str, LawTree], ontology: Ontology) -> list[Rule]:
    node_to_concepts: dict[str, set[str]] = defaultdict(set)
    for edge in ontology.grounding_edges:
        node_to_concepts[edge.node_id].add(edge.concept_id)

    rules: list[Rule] = []
    for law_id, tree in trees.items():
        for node in tree.nodes.values():
            text = node.text
            if not text:
                continue
            conditions = _extract_conditions(text)
            modality = classify_modality(text)
            if not conditions and modality is None:
                continue
            rules.append(
                Rule(
                    rule_id=f"rule:{node.node_id}",
                    node_id=node.node_id,
                    law_id=law_id,
                    raw_sentence=text,
                    modality=modality,
                    conditions=conditions,
                    concept_ids=sorted(node_to_concepts.get(node.node_id, set())),
                    confidence=_confidence(modality, conditions),
                )
            )
    return rules
