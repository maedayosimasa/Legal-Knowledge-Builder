"""Neo4j書き込み(任意)。

接続できない場合は警告ログを出してスキップし、呼び出し元(pipeline.py)の
処理は継続する。tree containment(HAS_CHILD/BELONGS_TO)、reference_graph
(REFERENCES)、ontology(IS_A/PART_OF/MENTIONS)を書き込む。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from typing import Any

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.tree import LawTree

logger = logging.getLogger("legal_knowledge_builder.storage.neo4j_writer")

_BATCH_SIZE = 1000


def _chunks(items: list[Any], size: int) -> Iterator[list[Any]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class Neo4jWriter:
    def __init__(self, uri: str, user: str, password: str, connect_timeout: int = 5) -> None:
        self.uri = uri
        self.user = user
        self.password = password
        self.connect_timeout = connect_timeout
        self.driver = None

    def connect(self) -> bool:
        try:
            self.driver = GraphDatabase.driver(
                self.uri, auth=(self.user, self.password), connection_timeout=self.connect_timeout
            )
            self.driver.verify_connectivity()
            return True
        except Exception as exc:  # noqa: BLE001 - neo4jドライバは接続失敗時に多様な例外を送出する
            logger.warning("Neo4jへ接続できないためスキップします: %s", exc)
            self.driver = None
            return False

    def close(self) -> None:
        if self.driver is not None:
            self.driver.close()

    def write(
        self,
        metadata_by_law_id: dict[str, LawMetadata],
        trees: dict[str, LawTree],
        references_by_law: dict[str, list[ReferenceEdge]],
        ontology: Ontology,
    ) -> bool:
        if self.driver is None:
            return False
        try:
            with self.driver.session() as session:
                session.execute_write(self._clear)
                session.execute_write(self._write_laws, metadata_by_law_id)
                for tree in trees.values():
                    session.execute_write(self._write_tree_nodes, tree)
                for edges in references_by_law.values():
                    session.execute_write(self._write_references, edges)
                session.execute_write(self._write_ontology, ontology)
            return True
        except Neo4jError as exc:
            logger.warning("Neo4jへの書き込みに失敗しました: %s", exc)
            return False

    @staticmethod
    def _clear(tx: Any) -> None:
        tx.run("MATCH (n) DETACH DELETE n")

    @staticmethod
    def _write_laws(tx: Any, metadata_by_law_id: dict[str, LawMetadata]) -> None:
        rows = [
            {
                "law_id": m.law_id,
                "title": m.law_title,
                "law_type": m.law_type.value,
                "category": m.category,
                "as_of_date": m.as_of_date,
                "abbrev": m.abbrev,
            }
            for m in metadata_by_law_id.values()
        ]
        for batch in _chunks(rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MERGE (l:Law {law_id: row.law_id})
                SET l.title = row.title, l.law_type = row.law_type, l.category = row.category,
                    l.as_of_date = row.as_of_date, l.abbrev = row.abbrev
                """,
                rows=batch,
            )

    @staticmethod
    def _write_tree_nodes(tx: Any, tree: LawTree) -> None:
        node_rows = [
            {
                "node_id": n.node_id,
                "law_id": n.law_id,
                "node_type": n.node_type.value,
                "num": n.num,
                "title": n.title,
                "caption": n.caption,
                "order": n.order,
            }
            for n in tree.nodes.values()
        ]
        for batch in _chunks(node_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MERGE (n:Node {node_id: row.node_id})
                SET n.law_id = row.law_id, n.node_type = row.node_type, n.num = row.num,
                    n.title = row.title, n.caption = row.caption, n.order = row.order
                """,
                rows=batch,
            )
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (n:Node {node_id: row.node_id})
                MATCH (l:Law {law_id: row.law_id})
                MERGE (n)-[:BELONGS_TO]->(l)
                """,
                rows=batch,
            )

        child_rows = [
            {"parent_id": n.parent_id, "node_id": n.node_id} for n in tree.nodes.values() if n.parent_id is not None
        ]
        for batch in _chunks(child_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (p:Node {node_id: row.parent_id})
                MATCH (c:Node {node_id: row.node_id})
                MERGE (p)-[:HAS_CHILD]->(c)
                """,
                rows=batch,
            )

    @staticmethod
    def _write_references(tx: Any, edges: Iterable[ReferenceEdge]) -> None:
        rows = [
            {
                "from_node_id": e.from_node_id,
                "to_node_id": e.to_node_id,
                "ref_type": e.ref_type.value,
                "raw_text": e.raw_text,
            }
            for e in edges
            if e.resolved and e.to_node_id is not None
        ]
        for batch in _chunks(rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (a:Node {node_id: row.from_node_id})
                MATCH (b:Node {node_id: row.to_node_id})
                MERGE (a)-[r:REFERENCES {ref_type: row.ref_type}]->(b)
                SET r.raw_text = row.raw_text
                """,
                rows=batch,
            )

    @staticmethod
    def _write_ontology(tx: Any, ontology: Ontology) -> None:
        concept_rows = [
            {"concept_id": c.concept_id, "label": c.label, "category": c.category}
            for c in ontology.concepts.values()
        ]
        for batch in _chunks(concept_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MERGE (c:Concept {concept_id: row.concept_id})
                SET c.label = row.label, c.category = row.category
                """,
                rows=batch,
            )

        grounding_rows = [
            {"node_id": e.node_id, "concept_id": e.concept_id, "match_text": e.match_text}
            for e in ontology.grounding_edges
        ]
        for batch in _chunks(grounding_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (n:Node {node_id: row.node_id})
                MATCH (c:Concept {concept_id: row.concept_id})
                MERGE (n)-[r:MENTIONS]->(c)
                SET r.match_text = row.match_text
                """,
                rows=batch,
            )

        is_a_rows = [
            {"child_id": e.child_id, "parent_id": e.parent_id}
            for e in ontology.class_hierarchy_edges
            if e.relation == "isA"
        ]
        for batch in _chunks(is_a_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (child:Law {law_id: row.child_id})
                MERGE (t:LawType {name: row.parent_id})
                MERGE (child)-[:IS_A]->(t)
                """,
                rows=batch,
            )

        part_of_rows = [
            {"child_id": e.child_id, "parent_id": e.parent_id}
            for e in ontology.class_hierarchy_edges
            if e.relation == "partOf"
        ]
        for batch in _chunks(part_of_rows, _BATCH_SIZE):
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (child:Law {law_id: row.child_id})
                MATCH (parent:Law {law_id: row.parent_id})
                MERGE (child)-[:PART_OF]->(parent)
                """,
                rows=batch,
            )
