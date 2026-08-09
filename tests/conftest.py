from __future__ import annotations

from pathlib import Path

import pytest

from legal_knowledge_builder.metadata_builder.builder import build_law_metadata
from legal_knowledge_builder.parser.xml_parser import parse_law_xml
from legal_knowledge_builder.tree_builder.builder import build_law_tree

FIXTURES_DIR = Path(__file__).parent / "fixtures"
FIXTURES_SOURCE_DIR = FIXTURES_DIR  # run_pipeline()等が読むsource_dir(カテゴリ配下にXML)
CATEGORY_DIR = FIXTURES_DIR / "テストカテゴリ"
LAW_A_FILENAME = "999TEST0000000001_20260101_999TEST0000000002.xml"
LAW_B_FILENAME = "999TEST0000000003_20260101_999TEST0000000004.xml"


@pytest.fixture
def law_a_doc():
    return parse_law_xml(CATEGORY_DIR / LAW_A_FILENAME, "テストカテゴリ", FIXTURES_DIR)


@pytest.fixture
def law_b_doc():
    return parse_law_xml(CATEGORY_DIR / LAW_B_FILENAME, "テストカテゴリ", FIXTURES_DIR)


@pytest.fixture
def law_a_tree(law_a_doc):
    return build_law_tree(law_a_doc)


@pytest.fixture
def law_b_tree(law_b_doc):
    return build_law_tree(law_b_doc)


@pytest.fixture
def law_a_metadata(law_a_doc):
    return build_law_metadata(law_a_doc)


@pytest.fixture
def law_b_metadata(law_b_doc):
    return build_law_metadata(law_b_doc)


@pytest.fixture
def trees(law_a_tree, law_b_tree):
    return {law_a_tree.law_id: law_a_tree, law_b_tree.law_id: law_b_tree}


@pytest.fixture
def metadata_by_law_id(law_a_metadata, law_b_metadata):
    return {law_a_metadata.law_id: law_a_metadata, law_b_metadata.law_id: law_b_metadata}
