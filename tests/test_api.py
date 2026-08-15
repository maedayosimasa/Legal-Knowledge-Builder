"""api/store.py・api/app.pyのテスト。

`/search`(埋め込みモデルが必要)はネットワーク接続前提になるため対象外とし、
`build_pipeline(..., skip_vector_index=True)`で構築したknowledge/を使う
他の読み取り系エンドポイントのみを検証する。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from legal_knowledge_builder.api.store import KnowledgeNotBuiltError, KnowledgeStore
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


@pytest.fixture
def store(built_knowledge_dir):
    return KnowledgeStore(built_knowledge_dir, "intfloat/multilingual-e5-base")


def test_store_manifest_and_laws(store):
    manifest = store.manifest
    assert manifest["law_count"] == 2

    laws = store.laws
    titles = {law.law_title for law in laws}
    assert titles == {"テスト建築基準法", "テスト建築士法"}


def test_store_manifest_missing_raises(tmp_path):
    empty_store = KnowledgeStore(tmp_path / "does_not_exist", "intfloat/multilingual-e5-base")
    with pytest.raises(KnowledgeNotBuiltError):
        _ = empty_store.manifest


def test_store_get_tree_and_find_article(store):
    tree = store.get_tree("999TEST0000000001")
    assert tree is not None
    assert len(tree.articles()) == 3

    article = store.find_article("999TEST0000000001", "2")
    assert article is not None
    assert article.caption == "（敷地と道路の関係）"


def test_store_references_and_rules(store):
    references = store.get_references("999TEST0000000001")
    assert len(references) > 0

    rules = store.get_rules("999TEST0000000001")
    assert any(r.conditions for r in rules)


@pytest.fixture
def client(built_knowledge_dir):
    from legal_knowledge_builder.api import app as api_app_module

    api_app_module.store = KnowledgeStore(built_knowledge_dir, "intfloat/multilingual-e5-base")
    return TestClient(api_app_module.app)


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_laws_endpoint(client):
    response = client.get("/laws")
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_article_endpoint(client):
    response = client.get("/article", params={"law_id": "999TEST0000000001", "num": "2"})
    assert response.status_code == 200
    body = response.json()
    assert body["article"]["num"] == "2"
    assert len(body["article"]["children"]) == 2  # Paragraph 1, 2


def test_article_endpoint_not_found(client):
    response = client.get("/article", params={"law_id": "999TEST0000000001", "num": "999"})
    assert response.status_code == 404


def test_tree_endpoint(client):
    response = client.get("/tree/999TEST0000000001")
    assert response.status_code == 200
    assert response.json()["law_id"] == "999TEST0000000001"


def test_rules_endpoint(client):
    response = client.get("/rules", params={"law_id": "999TEST0000000001"})
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_rules_by_concept_endpoint_does_not_require_law_id(client):
    response = client.get("/rules/by_concept", params={"concept_id": "road"})
    assert response.status_code == 200
    rules = response.json()
    assert isinstance(rules, list)
    assert all("road" in r["concept_ids"] for r in rules)


def test_concepts_endpoint_returns_all_seed_concepts(client):
    response = client.get("/concepts")
    assert response.status_code == 200
    concepts = response.json()
    assert len(concepts) == 38
    assert any(c["concept_id"] == "opening" for c in concepts)


def test_concepts_endpoint_filters_by_bim_mapping(client):
    response = client.get("/concepts", params={"has_bim_mapping": True})
    assert response.status_code == 200
    concepts = response.json()
    assert concepts
    assert all(c["bim_mapping"] is not None for c in concepts)
    concept_ids = {c["concept_id"] for c in concepts}
    assert "opening" in concept_ids
    assert "building" not in concept_ids


def test_search_pgvector_backend_returns_503_when_unreachable(client):
    # このテスト環境にPostgreSQL(pgvector)は無いので、backend=pgvectorは
    # クラッシュせず503(ChromaDBへの自動フォールバックはしない)になることを確認する。
    response = client.get("/search", params={"q": "テスト", "backend": "pgvector"})
    assert response.status_code == 503


def test_pgvector_writer_connect_fails_gracefully_when_unreachable():
    from legal_knowledge_builder.storage.pgvector_writer import PgVectorWriter

    writer = PgVectorWriter("postgresql+psycopg://nouser:nopass@127.0.0.1:1/does_not_exist", connect_timeout=1)
    assert writer.connect() is False
    assert writer.write_chunks([]) is False
    assert writer.search([0.0] * 768) == []


def test_store_graph_neighbors_follows_reference_and_containment(store):
    # law_a(999TEST0000000001)の第二条の二は「前条」(第二条)を引用しており、
    # 第二条自身は第一項の下に号(Item)を包含している。1ホップで両方拾えること。
    node_id = "999TEST0000000001:Law:MP#1:Ch1:Art2_2:Para1"
    result = store.graph_neighbors(node_id, depth=1)
    edge_types = {e["edge_type"] for e in result["edges"]}
    assert "reference" in edge_types
    targets = {e["target"] for e in result["edges"]}
    assert "999TEST0000000001:Law:MP#1:Ch1:Art2" in targets


def test_store_graph_neighbors_unknown_node_returns_empty(store):
    result = store.graph_neighbors("does-not-exist", depth=1)
    assert result == {"nodes": [], "edges": []}


def test_store_graph_neighbors_edge_type_filter(store):
    node_id = "999TEST0000000001:Law:MP#1:Ch1:Art2_2:Para1"
    result = store.graph_neighbors(node_id, depth=1, edge_types=["contains"])
    assert all(e["edge_type"] == "contains" for e in result["edges"])


def test_graph_neighbors_endpoint(client):
    response = client.get(
        "/graph/neighbors",
        params={"node_id": "999TEST0000000001:Law:MP#1:Ch1:Art2_2:Para1", "depth": 1},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["nodes"]) > 0
    assert len(body["edges"]) > 0
