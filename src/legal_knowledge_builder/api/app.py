"""Knowledge Package(`knowledge/`)を読み取り専用で公開するFastAPIサービス。

Builderパイプライン(`pipeline.py`)とは完全に別プロセスで動かす想定。
bim-aiagent01側からはこのAPIをHTTP経由で呼ぶだけにし(`archicad-mcp`と同じ
「別サービス+HTTPクライアント」構成)、bim-aiagent01自体には埋め込みモデル等の
重い依存を持ち込まない。

起動: `legal-knowledge-builder serve --host 0.0.0.0 --port 8100`
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from legal_knowledge_builder.api.store import KnowledgeNotBuiltError, KnowledgeStore, PgVectorUnavailableError
from legal_knowledge_builder.config import KNOWLEDGE_DIR, SETTINGS
from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import ConceptNode
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import TreeNode

logger = logging.getLogger("legal_knowledge_builder.api")

store = KnowledgeStore(KNOWLEDGE_DIR, SETTINGS.embedding_model)

app = FastAPI(
    title="Legal Knowledge Builder API",
    description="e-Gov法令XMLから構築したKnowledge Package(knowledge/)の読み取り専用検索API",
)

# 開発時はbim-aiagent01のfrontend/backendから直接叩けるよう緩めに許可する。
# 本番はbim-aiagent01のbackendを経由させ、このAPI自体は外部非公開が前提。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


class SearchHit(BaseModel):
    node_id: str
    law_id: str | None
    law_title: str | None
    citation: str | None
    text: str | None
    distance: float


class SearchResponse(BaseModel):
    query: str
    results: list[SearchHit]


class ArticleNodeView(BaseModel):
    node_id: str
    node_type: str
    num: str | None
    title: str | None
    caption: str | None
    text: str | None
    children: list["ArticleNodeView"] = []


class ArticleResponse(BaseModel):
    law_id: str
    law_title: str
    article: ArticleNodeView


def _node_view(tree, node: TreeNode, max_depth: int = 4) -> ArticleNodeView:
    children = []
    if max_depth > 0:
        for child_id in node.children_ids:
            child = tree.get(child_id)
            if child is not None:
                children.append(_node_view(tree, child, max_depth - 1))
    return ArticleNodeView(
        node_id=node.node_id,
        node_type=node.node_type.value,
        num=node.num,
        title=node.title,
        caption=node.caption,
        text=node.text,
        children=children,
    )


@app.get("/health")
def health() -> dict:
    try:
        manifest = store.manifest
    except KnowledgeNotBuiltError as exc:
        return {"status": "not_built", "detail": str(exc)}
    return {"status": "ok", "manifest": manifest}


@app.get("/laws", response_model=list[LawMetadata])
def list_laws() -> list[LawMetadata]:
    return store.laws


@app.get("/search", response_model=SearchResponse)
def search(
    q: str = Query(..., min_length=1, description="検索クエリ(自然文可)"),
    top_k: int = Query(5, ge=1, le=50),
    law_id: str | None = Query(None, description="法令idで絞り込む(任意)"),
    backend: str = Query(
        "chroma",
        pattern="^(chroma|pgvector)$",
        description="chroma(既定、ファイルベースでDB不要)またはpgvector(PostgreSQL、任意・要接続)",
    ),
) -> SearchResponse:
    try:
        if backend == "pgvector":
            hits = store.search_pgvector(q, top_k=top_k, law_id=law_id)
        else:
            hits = store.search(q, top_k=top_k, law_id=law_id)
    except KnowledgeNotBuiltError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PgVectorUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - 埋め込みモデル未DL等、初回失敗要因が多岐にわたる
        logger.exception("検索に失敗しました")
        raise HTTPException(status_code=500, detail=f"検索に失敗しました: {exc}") from exc
    return SearchResponse(query=q, results=[SearchHit(**h) for h in hits])


@app.get("/article", response_model=ArticleResponse)
def get_article(
    law_id: str = Query(..., description="法令id(例: 325AC0000000201)"),
    num: str = Query(..., description="条番号(例: 43, 5_2)"),
) -> ArticleResponse:
    tree = store.get_tree(law_id)
    if tree is None:
        raise HTTPException(status_code=404, detail=f"法令が見つかりません: {law_id}")
    article = store.find_article(law_id, num)
    if article is None:
        raise HTTPException(status_code=404, detail=f"第{num}条が見つかりません")
    law_meta = store.law_by_id.get(law_id)
    return ArticleResponse(
        law_id=law_id,
        law_title=law_meta.law_title if law_meta else law_id,
        article=_node_view(tree, article),
    )


@app.get("/tree/{law_id}")
def get_tree(law_id: str) -> dict:
    tree = store.get_tree(law_id)
    if tree is None:
        raise HTTPException(status_code=404, detail=f"法令が見つかりません: {law_id}")
    return tree.model_dump(mode="json")


@app.get("/rules", response_model=list[Rule])
def get_rules(
    law_id: str = Query(...),
    node_id: str | None = Query(None),
    concept_id: str | None = Query(None),
) -> list[Rule]:
    rules = store.get_rules(law_id)
    if node_id:
        rules = [r for r in rules if r.node_id == node_id]
    if concept_id:
        rules = [r for r in rules if concept_id in r.concept_ids]
    return rules


@app.get("/rules/by_concept", response_model=list[Rule])
def get_rules_by_concept(concept_id: str = Query(...)) -> list[Rule]:
    """law_idを指定せず、全法令を横断してconcept_idに紐づくRuleを返す
    (bim-aiagent01のRule EngineがBIM Concept→法令Ruleを引く際に使う)。
    """
    return store.get_rules_by_concept(concept_id)


@app.get("/concepts", response_model=list[ConceptNode])
def list_concepts(
    has_bim_mapping: bool = Query(
        False, description="BIM対応Metadata(bim_mapping)を持つ概念のみに絞り込む(bim-aiagent01のRule Engineが使う)"
    ),
) -> list[ConceptNode]:
    concepts = list(store.ontology.concepts.values())
    if has_bim_mapping:
        concepts = [c for c in concepts if c.bim_mapping is not None]
    return concepts


@app.get("/reference")
def get_reference(law_id: str = Query(...), node_id: str = Query(...)) -> dict[str, list[ReferenceEdge]]:
    outgoing = [e for e in store.get_references(law_id) if e.from_node_id == node_id]
    incoming = store.get_incoming_references(law_id, node_id)
    return {"outgoing": outgoing, "incoming": incoming}


@app.get("/graph/neighbors")
def graph_neighbors(
    node_id: str = Query(..., description="起点ノードid(条文node_idまたは'concept:xxx')"),
    depth: int = Query(1, ge=1, le=3, description="何ホップ辿るか(既定1、最大3)"),
    edge_types: str | None = Query(
        None, description="カンマ区切りで絞り込み(contains,reference,mentions,isA,partOf)。未指定なら全種別"
    ),
) -> dict:
    """graph_index(containment+reference_graph+ontologyを統合したグラフ)を
    起点ノードからdepth段階まで幅優先探索する(GraphRAGの多段階検索)。
    """
    types = [t.strip() for t in edge_types.split(",") if t.strip()] if edge_types else None
    try:
        return store.graph_neighbors(node_id, depth=depth, edge_types=types)
    except Exception as exc:  # noqa: BLE001
        logger.exception("グラフ探索に失敗しました")
        raise HTTPException(status_code=500, detail=f"グラフ探索に失敗しました: {exc}") from exc
