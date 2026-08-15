"""`knowledge/`配下のKnowledge Packageを読み込み、APIから使いやすい形で
キャッシュ付きで提供する読み取り専用レイヤー。

このモジュールはBuilderパイプラインを一切呼ばない(ビルド済みの成果物を
読むだけ)。埋め込みモデル・ChromaDBコレクションは初回の検索リクエスト時に
遅延ロードする(起動を速くするため)。
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.storage.embeddings import EmbeddingModel

logger = logging.getLogger("legal_knowledge_builder.api.store")


class KnowledgeNotBuiltError(RuntimeError):
    """knowledge/ が未ビルド(manifest.jsonが無い)場合に送出する。"""


class PgVectorUnavailableError(RuntimeError):
    """pgvector検索を要求されたがPostgreSQL(pgvector拡張)に接続できない場合に送出する。

    既定の検索先(ChromaDB、ファイルベース)は常に使えるため、これは
    `backend=pgvector`を明示的に指定した場合のみ発生する。
    """


class KnowledgeStore:
    def __init__(self, knowledge_dir: Path, embedding_model_name: str) -> None:
        self.knowledge_dir = knowledge_dir
        self.embedding_model_name = embedding_model_name

        self._manifest: dict | None = None
        self._laws: list[LawMetadata] | None = None
        self._law_by_id: dict[str, LawMetadata] | None = None
        self._trees: dict[str, LawTree] = {}
        self._references: dict[str, list[ReferenceEdge]] = {}
        self._incoming_references: dict[str, dict[str, list[ReferenceEdge]]] = {}
        self._rules: dict[str, list[Rule]] = {}
        self._ontology: Ontology | None = None

        self._chroma_collection = None
        self._embedding_model: EmbeddingModel | None = None
        self._pgvector_writer = None
        self._graph_index = None

    # --- manifest / laws -------------------------------------------------

    @property
    def manifest(self) -> dict:
        if self._manifest is None:
            path = self.knowledge_dir / "metadata" / "manifest.json"
            if not path.exists():
                raise KnowledgeNotBuiltError(
                    f"{path} が見つかりません。先に `legal-knowledge-builder build all` を実行してください。"
                )
            self._manifest = json.loads(path.read_text(encoding="utf-8"))
        return self._manifest

    @property
    def laws(self) -> list[LawMetadata]:
        if self._laws is None:
            path = self.knowledge_dir / "metadata" / "laws.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self._laws = [LawMetadata.model_validate(d) for d in data]
        return self._laws

    @property
    def law_by_id(self) -> dict[str, LawMetadata]:
        if self._law_by_id is None:
            self._law_by_id = {m.law_id: m for m in self.laws}
        return self._law_by_id

    # --- tree / reference / rule (法令ごとに遅延ロード&キャッシュ) --------

    def get_tree(self, law_id: str) -> LawTree | None:
        if law_id not in self._trees:
            path = self.knowledge_dir / "legal_tree" / f"{law_id}.json"
            if not path.exists():
                return None
            self._trees[law_id] = LawTree.model_validate_json(path.read_text(encoding="utf-8"))
        return self._trees[law_id]

    def get_references(self, law_id: str) -> list[ReferenceEdge]:
        if law_id not in self._references:
            path = self.knowledge_dir / "reference_graph" / f"{law_id}.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self._references[law_id] = [ReferenceEdge.model_validate(d) for d in data]
        return self._references[law_id]

    def get_incoming_references(self, law_id: str, node_id: str) -> list[ReferenceEdge]:
        if law_id not in self._incoming_references:
            index: dict[str, list[ReferenceEdge]] = defaultdict(list)
            for edge in self.get_references(law_id):
                if edge.to_node_id:
                    index[edge.to_node_id].append(edge)
            self._incoming_references[law_id] = index
        return self._incoming_references[law_id].get(node_id, [])

    def get_rules(self, law_id: str) -> list[Rule]:
        if law_id not in self._rules:
            path = self.knowledge_dir / "rule_graph" / f"{law_id}.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            self._rules[law_id] = [Rule.model_validate(d) for d in data]
        return self._rules[law_id]

    def get_rules_by_concept(self, concept_id: str) -> list[Rule]:
        """全法令を横断してconcept_idに紐づくRuleを集める(law_id指定不要)。

        bim-aiagent01のRule Engineが「この概念に関する法令Ruleを全部見せてほしい」
        という使い方をするため(概念がどの法令に属するかは呼び出し側は知らない)。
        """
        return [rule for law in self.laws for rule in self.get_rules(law.law_id) if concept_id in rule.concept_ids]

    @property
    def ontology(self) -> Ontology:
        if self._ontology is None:
            path = self.knowledge_dir / "ontology" / "ontology.json"
            self._ontology = (
                Ontology.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else Ontology()
            )
        return self._ontology

    # --- 検索(埋め込みモデル・ChromaDBは初回アクセス時に遅延ロード) -------

    def _get_chroma_collection(self):
        if self._chroma_collection is None:
            import chromadb

            client = chromadb.PersistentClient(path=str(self.knowledge_dir / "vector_index"))
            self._chroma_collection = client.get_collection("legal_articles")
        return self._chroma_collection

    def _get_embedding_model(self) -> EmbeddingModel:
        if self._embedding_model is None:
            logger.info("埋め込みモデルを読み込んでいます: %s", self.embedding_model_name)
            self._embedding_model = EmbeddingModel(self.embedding_model_name)
        return self._embedding_model

    def search(self, query: str, top_k: int = 5, law_id: str | None = None) -> list[dict]:
        """既定の検索(ChromaDB、ファイルベース。DBサーバー不要)。"""
        collection = self._get_chroma_collection()
        model = self._get_embedding_model()
        query_embedding = [model.embed_query(query)]

        where = {"law_id": law_id} if law_id else None
        results = collection.query(query_embeddings=query_embedding, n_results=top_k, where=where)

        hits: list[dict] = []
        ids = results["ids"][0] if results.get("ids") else []
        metadatas = results["metadatas"][0] if results.get("metadatas") else []
        distances = results["distances"][0] if results.get("distances") else []
        for node_id, meta, distance in zip(ids, metadatas, distances):
            law_id_hit = meta.get("law_id")
            law_meta = self.law_by_id.get(law_id_hit)
            hits.append(
                {
                    "node_id": node_id,
                    "law_id": law_id_hit,
                    "law_title": law_meta.law_title if law_meta else law_id_hit,
                    "citation": meta.get("citation"),
                    # チャンク化時に埋め込んだ本文をそのまま返す(木構造から
                    # node.textを再取得すると、別表の行単位チャンク(TableRow)は
                    # 自身のtextを持たない=Noneになってしまうため。
                    # bodyが無い古いインデックス(移行前)向けにcitation由来の
                    # フォールバックは持たない — build allの再実行を促す。
                    "text": meta.get("body"),
                    "distance": distance,
                }
            )
        return hits

    def search_pgvector(self, query: str, top_k: int = 5, law_id: str | None = None) -> list[dict]:
        """任意の追加検索先(PostgreSQL+pgvector)。接続できない場合は
        `PgVectorUnavailableError`を送出する(ChromaDBへは自動フォールバックしない
        — 呼び出し元に明示的に選ばせるための機能なので、失敗を隠さない)。
        """
        if self._pgvector_writer is None:
            from legal_knowledge_builder.config import SETTINGS
            from legal_knowledge_builder.storage.pgvector_writer import PgVectorWriter

            writer = PgVectorWriter(SETTINGS.postgres_url)
            if not writer.connect():
                raise PgVectorUnavailableError(
                    "PostgreSQL(pgvector拡張)に接続できません。"
                    "docker compose up -d でpostgresを起動しているか確認してください。"
                )
            self._pgvector_writer = writer

        model = self._get_embedding_model()
        query_embedding = model.embed_query(query)
        rows = self._pgvector_writer.search(query_embedding, top_k=top_k, law_id=law_id)

        hits: list[dict] = []
        for row in rows:
            law_meta = self.law_by_id.get(row["law_id"])
            hits.append(
                {
                    "node_id": row["node_id"],
                    "law_id": row["law_id"],
                    "law_title": law_meta.law_title if law_meta else row["law_id"],
                    "citation": row["citation"],
                    "text": row["text"],
                    "distance": row["distance"],
                }
            )
        return hits

    # --- 条文の便利ルックアップ -------------------------------------------

    def find_article(self, law_id: str, article_num: str):
        from legal_knowledge_builder.models.tree import NodeType
        from legal_knowledge_builder.tree_builder.navigate import index_by_type_and_num

        tree = self.get_tree(law_id)
        if tree is None:
            return None
        articles_by_num = index_by_type_and_num(tree, NodeType.ARTICLE)
        return articles_by_num.get(article_num)

    # --- GraphRAG(graph_index) --------------------------------------------
    # containment(HAS_CHILD/BELONGS_TO)+reference_graph+ontologyを統合した
    # graph_index/graph.jsonをロードし、ノードを起点にした多段階の隣接探索を
    # 提供する。構築はしていたがAPIから一度も参照していなかった機能
    # (2026-08-10追加)。

    def _get_graph_index(self):
        if self._graph_index is None:
            import networkx as nx

            path = self.knowledge_dir / "graph_index" / "graph.json"
            if not path.exists():
                logger.warning("graph_index/graph.json が見つかりません: %s", path)
                self._graph_index = nx.MultiDiGraph()
            else:
                data = json.loads(path.read_text(encoding="utf-8"))
                self._graph_index = nx.node_link_graph(data)
        return self._graph_index

    def graph_neighbors(self, node_id: str, depth: int = 1, edge_types: list[str] | None = None) -> dict:
        """node_idを起点に、depth段階までの隣接ノード・エッジを幅優先探索で集める。

        edge_typesを指定すると、そのedge_type(contains/reference/mentions/
        isA/partOf)のみを辿る(未指定なら全種別)。入次・出次の両方向を辿る
        (例: あるルールの根拠条文だけでなく、その条文を引用している側も
        一度に把握できるようにするため)。
        """
        graph = self._get_graph_index()
        if node_id not in graph:
            return {"nodes": [], "edges": []}

        visited_nodes = {node_id}
        edges_out: list[dict] = []
        frontier = {node_id}

        for _ in range(max(depth, 0)):
            next_frontier: set[str] = set()
            for current in frontier:
                for _, target, data in graph.out_edges(current, data=True):
                    if edge_types and data.get("edge_type") not in edge_types:
                        continue
                    edges_out.append({"source": current, "target": target, **data})
                    if target not in visited_nodes:
                        visited_nodes.add(target)
                        next_frontier.add(target)
                for source, _, data in graph.in_edges(current, data=True):
                    if edge_types and data.get("edge_type") not in edge_types:
                        continue
                    edges_out.append({"source": source, "target": current, **data})
                    if source not in visited_nodes:
                        visited_nodes.add(source)
                        next_frontier.add(source)
            frontier = next_frontier
            if not frontier:
                break

        nodes_out = [{"id": n, **graph.nodes[n]} for n in visited_nodes]
        return {"nodes": nodes_out, "edges": edges_out}
