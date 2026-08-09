"""package/loader.py(`load`コマンドの読み込み層)のテスト。

`build_pipeline(..., skip_vector_index=True)`で構築したknowledge/を使う
(埋め込み計算はネットワーク接続前提のため)ので、`load_embedded_chunks()`は
別途、ChromaDBを直接使う小さなfixtureで検証する。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from legal_knowledge_builder.package.loader import PackageLoader
from legal_knowledge_builder.pipeline import run_pipeline

FIXTURES_SOURCE_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def built_knowledge_dir(tmp_path_factory):
    knowledge_dir = tmp_path_factory.mktemp("knowledge")
    run_pipeline(
        source_dir=FIXTURES_SOURCE_DIR,
        knowledge_dir=knowledge_dir,
        use_db=False,
        skip_vector_index=True,
    )
    return knowledge_dir


def test_is_built_false_for_empty_dir(tmp_path):
    loader = PackageLoader(tmp_path / "does_not_exist")
    assert loader.is_built() is False


def test_is_built_true_after_build(built_knowledge_dir):
    loader = PackageLoader(built_knowledge_dir)
    assert loader.is_built() is True


def test_load_metadata_matches_manifest(built_knowledge_dir):
    loader = PackageLoader(built_knowledge_dir)
    metadata = loader.load_metadata()
    assert set(metadata.keys()) == {"999TEST0000000001", "999TEST0000000003"}


def test_load_trees_reconstructs_full_structure(built_knowledge_dir):
    loader = PackageLoader(built_knowledge_dir)
    trees = loader.load_trees()
    assert len(trees) == 2
    tree_a = trees["999TEST0000000001"]
    assert len(tree_a.articles()) == 3


def test_load_references_and_rules(built_knowledge_dir):
    loader = PackageLoader(built_knowledge_dir)
    references = loader.load_references()
    assert sum(len(edges) for edges in references.values()) > 0

    rules = loader.load_rules()
    assert any(r.conditions for r in rules)


def test_load_ontology(built_knowledge_dir):
    loader = PackageLoader(built_knowledge_dir)
    ontology = loader.load_ontology()
    assert len(ontology.concepts) > 0


def test_load_embedded_chunks_empty_when_no_vector_index(built_knowledge_dir):
    # このfixtureはskip_vector_index=Trueで構築しているのでvector_index/は空。
    loader = PackageLoader(built_knowledge_dir)
    assert loader.load_embedded_chunks() == []


def test_load_embedded_chunks_reads_back_stored_vectors(tmp_path):
    chromadb = pytest.importorskip("chromadb")

    persist_dir = tmp_path / "vector_index"
    client = chromadb.PersistentClient(path=str(persist_dir))
    collection = client.get_or_create_collection("legal_articles")
    collection.upsert(
        ids=["node-1"],
        embeddings=[[0.1, 0.2, 0.3]],
        documents=["テスト法 第一条\n本文"],
        metadatas=[{"law_id": "L1", "node_type": "Paragraph", "citation": "テスト法 第一条"}],
    )

    knowledge_dir = tmp_path
    loader = PackageLoader(knowledge_dir)
    chunks = loader.load_embedded_chunks()

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.node_id == "node-1"
    assert chunk.law_id == "L1"
    assert chunk.citation == "テスト法 第一条"
    assert chunk.embedding == pytest.approx([0.1, 0.2, 0.3])
