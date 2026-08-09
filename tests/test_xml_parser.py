from __future__ import annotations

from lxml import etree

from legal_knowledge_builder.parser.xml_parser import element_text


def test_parse_law_xml_basic_attrs(law_a_doc):
    assert law_a_doc.law_id == "999TEST0000000001"
    assert law_a_doc.as_of_date == "2026-01-01"
    assert law_a_doc.amend_id == "999TEST0000000002"
    assert law_a_doc.category == "テストカテゴリ"
    assert law_a_doc.root.tag == "Law"


def test_element_text_excludes_ruby_reading():
    el = etree.fromstring("<Sentence>これは<Ruby>跨<Rt>こ</Rt></Ruby>線橋です。</Sentence>")
    assert element_text(el) == "これは跨線橋です。"


def test_element_text_plain_text():
    el = etree.fromstring("<Sentence>単純な本文</Sentence>")
    assert element_text(el) == "単純な本文"
