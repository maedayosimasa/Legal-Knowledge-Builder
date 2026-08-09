"""Reference Builderの境界条件・低頻度パスの検証。

test_reference_builder.pyは実XMLフィクスチャ経由のend-to-endテストが中心だが、
ここでは「前条/次条/前項/次項/前号/次号」等が起点ノードの位置(先頭/末尾)を
基準に正しく解釈されることと、施行令・施行規則特有の「単独の「法」=親法令の
略称」が実際に親法令へ解決されることを、木構造を直接組み立てて厳密に検証する。
"""

from __future__ import annotations

from legal_knowledge_builder.models.reference import ReferenceType
from legal_knowledge_builder.models.tree import LawTree, NodeType, TreeNode
from legal_knowledge_builder.reference_builder.builder import (
    ReferenceContext,
    _resolve_relative,
    build_reference_graph,
)
from legal_knowledge_builder.tree_builder.navigate import flatten_in_document_order, index_by_type_and_num


def _node(node_id: str, law_id: str, node_type: NodeType, num: str, parent_id: str, order: int, text: str | None = None) -> TreeNode:
    return TreeNode(node_id=node_id, law_id=law_id, node_type=node_type, num=num, parent_id=parent_id, order=order, text=text)


def _build_two_article_tree(law_id: str = "T1") -> LawTree:
    """第一条(第一項に号2件・第二項)、第二条(第一項のみ)という最小構成の木。

    「起点ノードの位置を基準にした前後・先頭・末尾の解釈」を検証するための
    最小フィクスチャ(第一条=先頭の条、第二条=末尾の条、という位置関係を持つ)。
    """
    root_id = f"{law_id}:Law"
    art1_id = f"{law_id}:Art1"
    art2_id = f"{law_id}:Art2"
    art1_para1_id = f"{art1_id}:Para1"
    art1_para2_id = f"{art1_id}:Para2"
    item1_id = f"{art1_para1_id}:Item1"
    item2_id = f"{art1_para1_id}:Item2"
    art2_para1_id = f"{art2_id}:Para1"

    nodes: dict[str, TreeNode] = {
        root_id: TreeNode(node_id=root_id, law_id=law_id, node_type=NodeType.LAW, order=0, children_ids=[art1_id, art2_id]),
        art1_id: TreeNode(
            node_id=art1_id, law_id=law_id, node_type=NodeType.ARTICLE, num="1", parent_id=root_id, order=0,
            children_ids=[art1_para1_id, art1_para2_id],
        ),
        art2_id: TreeNode(
            node_id=art2_id, law_id=law_id, node_type=NodeType.ARTICLE, num="2", parent_id=root_id, order=1,
            children_ids=[art2_para1_id],
        ),
        art1_para1_id: TreeNode(
            node_id=art1_para1_id, law_id=law_id, node_type=NodeType.PARAGRAPH, num="1", parent_id=art1_id, order=0,
            children_ids=[item1_id, item2_id], text="第一項本文",
        ),
        art1_para2_id: _node(art1_para2_id, law_id, NodeType.PARAGRAPH, "2", art1_id, 1, "第二項本文"),
        item1_id: _node(item1_id, law_id, NodeType.ITEM, "1", art1_para1_id, 0, "第一号本文"),
        item2_id: _node(item2_id, law_id, NodeType.ITEM, "2", art1_para1_id, 1, "第二号本文"),
        art2_para1_id: _node(art2_para1_id, law_id, NodeType.PARAGRAPH, "1", art2_id, 0, "第二条第一項本文"),
    }
    return LawTree(law_id=law_id, root_id=root_id, nodes=nodes)


def _make_ctx(tree: LawTree) -> ReferenceContext:
    return ReferenceContext(
        tree=tree,
        all_trees={tree.law_id: tree},
        law_title_to_id={},
        articles_by_num=index_by_type_and_num(tree, NodeType.ARTICLE),
        articles_in_order=flatten_in_document_order(tree, NodeType.ARTICLE),
        external_law_re=None,
    )


# --- 前条/次条: 条(Article)を起点にした前後・先頭/末尾 ---------------------


def test_zenjo_from_first_article_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1")
    edges = _resolve_relative("前条", node, ctx)
    assert len(edges) == 1
    assert edges[0].resolved is False
    assert "先頭の条" in edges[0].unresolved_reason


def test_jijo_from_first_article_resolves_to_second_article():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1")
    edges = _resolve_relative("次条", node, ctx)
    assert len(edges) == 1
    assert edges[0].resolved is True
    assert edges[0].to_node_id == f"{tree.law_id}:Art2"


def test_jijo_from_last_article_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art2:Para1")
    edges = _resolve_relative("次条", node, ctx)
    assert edges[0].resolved is False
    assert "末尾の条" in edges[0].unresolved_reason


def test_zenjo_from_last_article_resolves_to_first_article():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art2:Para1")
    edges = _resolve_relative("前条", node, ctx)
    assert edges[0].resolved is True
    assert edges[0].to_node_id == f"{tree.law_id}:Art1"


def test_maenikajo_only_returns_available_articles():
    # 全体で条は2つしかないため、第二条から見た「前二条」は第一条の1件のみ
    # (2つ前は存在しないため、その分は単に含まれない)。
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art2:Para1")
    edges = _resolve_relative("前二条", node, ctx)
    assert [e.to_node_id for e in edges] == [f"{tree.law_id}:Art1"]


# --- 前項/次項: 項(Paragraph)を起点にした前後・先頭/末尾 -------------------


def test_zenko_from_first_paragraph_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1")
    edges = _resolve_relative("前項", node, ctx)
    assert edges[0].resolved is False
    assert "先頭の項" in edges[0].unresolved_reason


def test_jiko_from_first_paragraph_resolves_to_second_paragraph():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1")
    edges = _resolve_relative("次項", node, ctx)
    assert edges[0].resolved is True
    assert edges[0].to_node_id == f"{tree.law_id}:Art1:Para2"


def test_jiko_from_last_paragraph_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para2")
    edges = _resolve_relative("次項", node, ctx)
    assert edges[0].resolved is False
    assert "末尾の項" in edges[0].unresolved_reason


def test_zenko_from_last_paragraph_resolves_to_first_paragraph():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para2")
    edges = _resolve_relative("前項", node, ctx)
    assert edges[0].resolved is True
    assert edges[0].to_node_id == f"{tree.law_id}:Art1:Para1"


# --- 前号/次号/各号: 号(Item)を起点にした前後・先頭/末尾 -------------------


def test_zengo_from_first_item_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1:Item1")
    edges = _resolve_relative("前号", node, ctx)
    assert edges[0].resolved is False
    assert "先頭の号" in edges[0].unresolved_reason


def test_jigo_from_first_item_resolves_to_second_item():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1:Item1")
    edges = _resolve_relative("次号", node, ctx)
    assert edges[0].resolved is True
    assert edges[0].to_node_id == f"{tree.law_id}:Art1:Para1:Item2"


def test_jigo_from_last_item_is_unresolved():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1:Item2")
    edges = _resolve_relative("次号", node, ctx)
    assert edges[0].resolved is False
    assert "末尾の号" in edges[0].unresolved_reason


def test_kakugo_resolves_to_all_items_in_containing_paragraph():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1")
    edges = _resolve_relative("各号", node, ctx)
    assert {e.to_node_id for e in edges} == {
        f"{tree.law_id}:Art1:Para1:Item1",
        f"{tree.law_id}:Art1:Para1:Item2",
    }


def test_maekakugo_from_second_item_resolves_to_preceding_items_only():
    tree = _build_two_article_tree()
    ctx = _make_ctx(tree)
    node = tree.get(f"{tree.law_id}:Art1:Para1:Item2")
    edges = _resolve_relative("前各号", node, ctx)
    assert [e.to_node_id for e in edges] == [f"{tree.law_id}:Art1:Para1:Item1"]


# --- 単独の「法」略称(施行令・施行規則が親法令を指す慣習)---------------------


def test_bare_law_abbreviation_resolves_to_parent_law(law_a_tree):
    # 「法」単独の略称は、施行令・施行規則冒頭の「建築基準法(以下「法」という。)」
    # を受けた慣習。実データ(建築基準法施行令等)では406件この形で解決している。
    # ここでは親法令(law_a_tree="テスト建築基準法")を持つ子法令(施行令相当)を
    # 直接組み立て、単独の「法」が実際にその親法令の条文へ解決されることを検証する。
    child_law_id = "999TEST0000000005"
    root_id = f"{child_law_id}:Law"
    art1_id = f"{child_law_id}:Art1"
    para1_id = f"{art1_id}:Para1"

    child_tree = LawTree(
        law_id=child_law_id,
        root_id=root_id,
        nodes={
            root_id: TreeNode(node_id=root_id, law_id=child_law_id, node_type=NodeType.LAW, order=0, children_ids=[art1_id]),
            art1_id: TreeNode(
                node_id=art1_id, law_id=child_law_id, node_type=NodeType.ARTICLE, num="1", parent_id=root_id, order=0,
                children_ids=[para1_id],
            ),
            para1_id: TreeNode(
                node_id=para1_id, law_id=child_law_id, node_type=NodeType.PARAGRAPH, num="1", parent_id=art1_id, order=0,
                text="、法第一条の規定による目的を達成するため、次の各号に掲げる基準による。",
            ),
        },
    )

    all_trees = {law_a_tree.law_id: law_a_tree, child_law_id: child_tree}
    law_title_to_id = {"テスト建築基準法": law_a_tree.law_id}

    edges = build_reference_graph(
        child_tree,
        all_trees,
        law_title_to_id,
        parent_law_id=law_a_tree.law_id,
        parent_law_title="テスト建築基準法",
    )

    external_edges = [e for e in edges if e.ref_type is ReferenceType.EXTERNAL_LAW]
    assert len(external_edges) == 1
    edge = external_edges[0]
    assert edge.raw_text.startswith("法第一条")
    assert edge.to_law_id == law_a_tree.law_id
    assert edge.resolved is True

    target = law_a_tree.get(edge.to_node_id)
    assert target is not None
    assert target.num == "1"


def test_bare_law_abbreviation_without_parent_is_unresolved(law_a_tree):
    # 親法令が分からない(parent_law_id未指定)場合は、解決できない旨を理由付きで残す。
    child_law_id = "999TEST0000000005"
    root_id = f"{child_law_id}:Law"
    art1_id = f"{child_law_id}:Art1"
    para1_id = f"{art1_id}:Para1"

    child_tree = LawTree(
        law_id=child_law_id,
        root_id=root_id,
        nodes={
            root_id: TreeNode(node_id=root_id, law_id=child_law_id, node_type=NodeType.LAW, order=0, children_ids=[art1_id]),
            art1_id: TreeNode(
                node_id=art1_id, law_id=child_law_id, node_type=NodeType.ARTICLE, num="1", parent_id=root_id, order=0,
                children_ids=[para1_id],
            ),
            para1_id: TreeNode(
                node_id=para1_id, law_id=child_law_id, node_type=NodeType.PARAGRAPH, num="1", parent_id=art1_id, order=0,
                text="、法第一条の規定による目的を達成するため、次の各号に掲げる基準による。",
            ),
        },
    )

    edges = build_reference_graph(child_tree, {child_law_id: child_tree}, {}, parent_law_id=None, parent_law_title=None)

    external_edges = [e for e in edges if e.ref_type is ReferenceType.EXTERNAL_LAW]
    assert len(external_edges) == 1
    assert external_edges[0].resolved is False
    assert "親法令" in external_edges[0].unresolved_reason
