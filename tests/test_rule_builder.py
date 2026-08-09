from __future__ import annotations

from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.rule import Comparator, Modality
from legal_knowledge_builder.rule_builder.builder import build_rules
from legal_knowledge_builder.rule_builder.numeric_patterns import classify_modality


def test_classify_modality_obligation():
    assert classify_modality("建築物の敷地は道路に接しなければならない。") is Modality.OBLIGATION


def test_classify_modality_exception():
    assert classify_modality("ただし、特定行政庁が認めるものはこの限りでない。") is Modality.EXCEPTION


def test_classify_modality_dearu_koto_is_obligation():
    # 「〜であること。」は「〜しなければならない」と同義の要件記述として政令・
    # 省令の技術基準で頻出するが、具体的な数値を伴わないことが多い(実データで
    # 507件確認、以前はmodality=None・conditions=[]で丸ごと捨てられていた)。
    assert (
        classify_modality(
            "当該外壁開口部設備の構造に応じて算出した延焼防止時間以上であること。"
        )
        is Modality.OBLIGATION
    )


def test_classify_modality_denakereba_naranai_is_obligation():
    assert classify_modality("相当なものでなければならない。") is Modality.OBLIGATION


def test_build_rules_extracts_numeric_condition_with_unit_and_comparator(trees):
    law_a = trees["999TEST0000000001"]
    rules = build_rules({law_a.law_id: law_a}, Ontology())

    art2 = next(n for n in law_a.articles() if n.num == "2")
    para1 = law_a.get(art2.children_ids[0])
    rule = next(r for r in rules if r.node_id == para1.node_id)

    assert rule.modality is Modality.OBLIGATION
    assert len(rule.conditions) == 1
    condition = rule.conditions[0]
    assert condition.value == 2.0
    assert condition.unit == "メートル"
    assert condition.comparator is Comparator.GTE
    assert rule.confidence > 0.5


def test_build_rules_skips_nodes_without_modality_or_conditions(trees):
    law_a = trees["999TEST0000000001"]
    rules = build_rules({law_a.law_id: law_a}, Ontology())
    art1 = next(n for n in law_a.articles() if n.num == "1")
    para1 = law_a.get(art1.children_ids[0])
    assert not any(r.node_id == para1.node_id for r in rules)
