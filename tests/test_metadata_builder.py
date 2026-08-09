from __future__ import annotations

from legal_knowledge_builder.metadata_builder.builder import infer_parent_law_title_hint, normalize_category
from legal_knowledge_builder.models.metadata import LawType


def test_law_a_metadata(law_a_metadata):
    assert law_a_metadata.law_id == "999TEST0000000001"
    assert law_a_metadata.law_title == "テスト建築基準法"
    assert law_a_metadata.law_type is LawType.ACT
    assert law_a_metadata.era == "Reiwa"
    assert law_a_metadata.year == 8
    assert law_a_metadata.category == "テストカテゴリ"
    assert law_a_metadata.parent_law_title_hint is None


def test_normalize_category_strips_date_prefix():
    assert normalize_category("20260803建築基準法") == "建築基準法"
    assert normalize_category("建築士法") == "建築士法"


def test_infer_parent_law_title_hint_suffix_patterns():
    assert infer_parent_law_title_hint("建築基準法施行令") == "建築基準法"
    assert infer_parent_law_title_hint("建築基準法施行規則") == "建築基準法"
    assert infer_parent_law_title_hint("都市計画法施行法") == "都市計画法"
    assert infer_parent_law_title_hint("建築基準法") is None


def test_infer_parent_law_title_hint_based_on_article_reference():
    assert infer_parent_law_title_hint("建築基準法第四条第一項の人口二十五万以上の市を指定する政令") == "建築基準法"


def test_infer_parent_law_title_hint_ni_motozuku_pattern():
    assert (
        infer_parent_law_title_hint("建築基準法に基づく指定建築基準適合判定資格者検定機関等に関する省令")
        == "建築基準法"
    )


def test_infer_parent_law_title_hint_ni_okeru_tokurei_pattern():
    assert (
        infer_parent_law_title_hint("地方拠点都市地域における都市計画法の特例等に関する省令") == "都市計画法"
    )
