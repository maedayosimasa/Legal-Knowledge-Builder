from __future__ import annotations

from legal_knowledge_builder.models.tree import NodeType


def test_root_node(law_a_tree):
    root = law_a_tree.get(law_a_tree.root_id)
    assert root is not None
    assert root.node_type is NodeType.LAW
    assert root.title == "テスト建築基準法"
    assert root.parent_id is None


def test_articles_count_and_branch_numbering(law_a_tree):
    articles = law_a_tree.articles()
    nums = {a.num for a in articles}
    assert nums == {"1", "2", "2_2"}


def test_article_caption_and_title(law_a_tree):
    art2 = next(a for a in law_a_tree.articles() if a.num == "2")
    assert art2.title == "第二条"
    assert art2.caption == "（敷地と道路の関係）"


def test_paragraph_item_subitem_hierarchy(law_a_tree):
    art2 = next(a for a in law_a_tree.articles() if a.num == "2")
    paragraphs = [law_a_tree.get(cid) for cid in art2.children_ids]
    assert [p.node_type for p in paragraphs] == [NodeType.PARAGRAPH, NodeType.PARAGRAPH]
    assert [p.num for p in paragraphs] == ["1", "2"]

    para2 = paragraphs[1]
    assert "前項の規定は" in para2.text

    items = [law_a_tree.get(cid) for cid in para2.children_ids]
    assert len(items) == 2
    assert items[0].node_type is NodeType.ITEM
    assert items[0].title == "一"
    assert "十平方メートルを超えない" in items[0].text

    subitems = [law_a_tree.get(cid) for cid in items[0].children_ids]
    assert len(subitems) == 1
    assert subitems[0].node_type is NodeType.SUBITEM1
    assert subitems[0].title == "イ"


def test_parent_id_is_set_for_all_non_root_nodes(law_a_tree):
    """Tree Builder が parent_id を設定し忘れる回帰を防ぐ(構造検証の前提)。"""
    for node in law_a_tree.nodes.values():
        if node.node_id == law_a_tree.root_id:
            assert node.parent_id is None
        else:
            assert node.parent_id is not None
            parent = law_a_tree.get(node.parent_id)
            assert parent is not None
            assert node.node_id in parent.children_ids


def test_appdx_table_and_suppl_provision_present(law_a_tree):
    types = {n.node_type for n in law_a_tree.nodes.values()}
    assert NodeType.APPDX_TABLE in types
    assert NodeType.SUPPL_PROVISION in types
    assert NodeType.TABLE_COLUMN in types

    appdx = next(n for n in law_a_tree.nodes.values() if n.node_type is NodeType.APPDX_TABLE)
    assert appdx.title == "別表第一"
    assert "第二条関係" in (appdx.caption or "")
