"""パイプラインオーケストレータ。

XML Parser → Tree Builder → Reference Builder → Metadata Builder → Ontology Builder
→ Rule Builder → Validation → PostgreSQL/pgvector/Neo4j(任意) → GraphRAG/VectorRAG
→ Knowledge Package、の順にステージを実行する。

PostgreSQL/pgvector/Neo4jは未接続でも警告を出してスキップし、`knowledge/`への
ファイル出力(ChromaDBベースのVectorRAGを含む)は必ず完走する。埋め込みは
ChromaDB/pgvectorの両方で使い回すため1回だけ計算する(`storage/embeddings.py`)。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from legal_knowledge_builder.config import DATA_SOURCE_XML_DIR, KNOWLEDGE_DIR, SETTINGS
from legal_knowledge_builder.filename import is_law_xml_filename
from legal_knowledge_builder.metadata_builder.builder import build_law_metadata
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.ontology_builder.builder import build_ontology
from legal_knowledge_builder.package import builder as package_builder
from legal_knowledge_builder.parser.xml_parser import parse_law_xml
from legal_knowledge_builder.reference_builder.builder import build_reference_graph
from legal_knowledge_builder.rule_builder.builder import build_rules
from legal_knowledge_builder.storage import graph_index as graph_index_mod
from legal_knowledge_builder.storage.embeddings import EmbeddingModel, compute_embedded_chunks
from legal_knowledge_builder.storage.neo4j_writer import Neo4jWriter
from legal_knowledge_builder.storage.pgvector_writer import PgVectorWriter
from legal_knowledge_builder.storage.postgres import PostgresWriter
from legal_knowledge_builder.storage.vector_index import VectorIndexWriter
from legal_knowledge_builder.tree_builder.builder import build_law_tree
from legal_knowledge_builder.validation.schema_checks import build_validation_report

logger = logging.getLogger("legal_knowledge_builder.pipeline")


def discover_source_files(source_dir: Path, category: str | None = None) -> list[tuple[Path, str]]:
    """(xml_path, category_folder_name) の一覧を返す。"""
    results: list[tuple[Path, str]] = []
    if not source_dir.exists():
        return results
    for category_dir in sorted(p for p in source_dir.iterdir() if p.is_dir()):
        if category is not None and category not in category_dir.name:
            continue
        for xml_file in sorted(category_dir.glob("*.xml")):
            if is_law_xml_filename(xml_file.name):
                results.append((xml_file, category_dir.name))
    return results


def run_pipeline(
    source_dir: Path = DATA_SOURCE_XML_DIR,
    knowledge_dir: Path = KNOWLEDGE_DIR,
    category: str | None = None,
    use_db: bool = True,
    skip_vector_index: bool = False,
) -> dict:
    now = datetime.now(UTC)
    built_at = now.isoformat()
    version_id = now.strftime("v%Y%m%dT%H%M%SZ")

    # 1. XML Parser / 2. Tree Builder / 4. Metadata Builder
    trees: dict[str, LawTree] = {}
    metadata_by_law_id = {}
    for xml_path, category_name in discover_source_files(source_dir, category):
        doc = parse_law_xml(xml_path, category_name, source_dir)
        tree = build_law_tree(doc)
        metadata = build_law_metadata(doc)
        trees[doc.law_id] = tree
        metadata_by_law_id[doc.law_id] = metadata
        logger.info("パース完了: %s (%s) ノード数=%d", metadata.law_title, doc.law_id, len(tree.nodes))

    if not trees:
        raise RuntimeError(
            f"取り込み対象のXMLが見つかりません: {source_dir}"
            "(先に `legal-knowledge-builder ingest` を実行してください)"
        )

    # 3. Reference Builder
    law_title_to_id = {m.law_title: law_id for law_id, m in metadata_by_law_id.items()}
    law_id_to_title = {law_id: m.law_title for law_id, m in metadata_by_law_id.items()}
    # 「政令で定める」等の委任先解決用: この法令を親法令とする下位法令をLawType別に逆引きする。
    delegate_targets_by_parent: dict[str, dict] = {}
    for law_id, m in metadata_by_law_id.items():
        if not m.parent_law_title_hint:
            continue
        parent_id = law_title_to_id.get(m.parent_law_title_hint)
        if not parent_id:
            continue
        by_type = delegate_targets_by_parent.setdefault(parent_id, {})
        by_type.setdefault(m.law_type, []).append(law_id)

    references_by_law: dict[str, list[ReferenceEdge]] = {}
    for law_id, tree in trees.items():
        metadata = metadata_by_law_id[law_id]
        parent_law_id = (
            law_title_to_id.get(metadata.parent_law_title_hint) if metadata.parent_law_title_hint else None
        )
        references_by_law[law_id] = build_reference_graph(
            tree,
            trees,
            law_title_to_id,
            parent_law_id=parent_law_id,
            parent_law_title=metadata.parent_law_title_hint,
            delegate_targets=delegate_targets_by_parent.get(law_id),
            law_id_to_title=law_id_to_title,
        )
        logger.info("引用抽出完了: %s 件数=%d", law_id, len(references_by_law[law_id]))

    # 5. Ontology Builder
    ontology = build_ontology(trees, metadata_by_law_id)
    logger.info("オントロジー構築完了: 概念%d件 grounding%d件", len(ontology.concepts), len(ontology.grounding_edges))

    # 6. Rule Builder
    rules: list[Rule] = build_rules(trees, ontology)
    logger.info("ルール抽出完了: %d件", len(rules))

    # 7. Validation
    validation_report = build_validation_report(built_at, trees, references_by_law, rules)
    logger.info(
        "Validation完了: エラー%d件 未解決参照率=%.1f%%",
        validation_report.error_count,
        validation_report.unresolved_reference_rate * 100,
    )

    # 埋め込みはChromaDB/pgvectorの両方で使い回すため、ここで1回だけ計算する。
    embedded_chunks = []
    if not skip_vector_index:
        try:
            embedding_model = EmbeddingModel(SETTINGS.embedding_model)
            embedded_chunks = compute_embedded_chunks(trees, metadata_by_law_id, embedding_model)
            logger.info("埋め込み計算完了: %d件", len(embedded_chunks))
        except Exception as exc:  # noqa: BLE001 - 初回はネットワーク接続が必要等、失敗要因が多岐にわたる
            logger.warning(
                "埋め込みモデル(%s)の読み込みに失敗しました(初回はネットワーク接続が必要です): %s",
                SETTINGS.embedding_model,
                exc,
            )

    # 8/9. Storage(任意)
    if use_db:
        pg_writer = PostgresWriter(SETTINGS.postgres_url)
        if pg_writer.connect():
            if pg_writer.write(metadata_by_law_id, trees, references_by_law, rules):
                logger.info("PostgreSQLへの書き込み完了")

        # pgvector(任意の追加ベクトルインデックス。ChromaDBを置き換えるものではない)
        if embedded_chunks:
            pgvector_writer = PgVectorWriter(SETTINGS.postgres_url)
            if pgvector_writer.connect():
                if pgvector_writer.write_chunks(embedded_chunks):
                    logger.info("pgvectorへの書き込み完了")

        neo4j_writer = Neo4jWriter(SETTINGS.neo4j_uri, SETTINGS.neo4j_user, SETTINGS.neo4j_password)
        if neo4j_writer.connect():
            if neo4j_writer.write(metadata_by_law_id, trees, references_by_law, ontology):
                logger.info("Neo4jへの書き込み完了")
            neo4j_writer.close()

    # GraphRAG
    graph = graph_index_mod.build_graph_index(trees, references_by_law, ontology)
    graph_index_mod.write_graph_index(graph, knowledge_dir / "graph_index")
    logger.info("GraphRAGインデックス構築完了: ノード%d件 エッジ%d件", graph.number_of_nodes(), graph.number_of_edges())

    # VectorRAG(ChromaDB。knowledge/への出力なのでuse_dbに関係なく常に書く)
    if embedded_chunks:
        vector_writer = VectorIndexWriter(knowledge_dir / "vector_index", SETTINGS.embedding_model)
        vector_writer.write_chunks(embedded_chunks)

    # Knowledge Package
    package_builder.write_legal_tree(knowledge_dir, trees)
    package_builder.write_reference_graph(knowledge_dir, references_by_law)
    package_builder.write_rule_graph(knowledge_dir, rules)
    package_builder.write_ontology(knowledge_dir, ontology)
    package_builder.write_metadata(knowledge_dir, metadata_by_law_id)
    package_builder.write_validation_report(knowledge_dir, validation_report, version_id)
    manifest = package_builder.write_manifest(knowledge_dir, metadata_by_law_id, validation_report, source_dir, version_id)
    package_builder.write_version_snapshot(knowledge_dir, version_id, manifest)

    logger.info("Knowledge Package構築完了: %s", knowledge_dir)
    return manifest
