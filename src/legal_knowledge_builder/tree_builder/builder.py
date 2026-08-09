"""Tree Builder stage: LawXmlDocument(lxml要素ツリー) → LawTree(階層JSON)。

Law → LawBody直下の MainProvision(Chapter>Section>...>Article>Paragraph>Item>
Subitem1-3) / SupplProvision(附則、複数) / AppdxTable(別表) を再帰的に走査し、
安定したnode_idを持つTreeNodeの集合を構築する。

node_idは "{law_id}:{parent_suffix}:...:{own_suffix}" の形式(親からの経路を
コロン区切りで連結)。Num属性を持つ要素はその値を、持たない要素(TableRow/
TableColumn/AppdxTable等)は兄弟内の出現順カウンタをsuffixに使う。
"""

from __future__ import annotations

from legal_knowledge_builder.models.tree import LawTree, NodeType, TreeNode
from legal_knowledge_builder.parser.law_schema import (
    CAPTION_TAGS,
    RELATED_ARTICLE_TAGS,
    STRUCTURAL_TAGS,
    TEXT_CONTAINER_TAGS,
    TITLE_TAGS,
)
from legal_knowledge_builder.parser.xml_parser import LawXmlDocument, element_text

TAG_ABBREV: dict[str, str] = {
    "MainProvision": "MP",
    "Part": "Part",
    "Chapter": "Ch",
    "Section": "Sec",
    "Subsection": "Subsec",
    "Division": "Div",
    "Article": "Art",
    "Paragraph": "Para",
    "Item": "Item",
    "SupplProvision": "Suppl",
    "AppdxTable": "Appdx",
    "TableStruct": "TblStruct",
    "Table": "Tbl",
    "TableRow": "Row",
    "TableColumn": "Col",
}


def _abbrev(tag: str) -> str:
    if tag in TAG_ABBREV:
        return TAG_ABBREV[tag]
    if tag.startswith("Subitem"):
        return f"Sub{tag[len('Subitem'):]}"
    return tag


def _next_suffix(el, counters: dict[str, int]) -> str:
    """兄弟間で一意なsuffixを決める。Num属性があればそれを、無ければ出現順を使う。"""
    tag = el.tag
    abbrev = _abbrev(tag)
    num = el.get("Num")
    if num is not None:
        return f"{abbrev}{num}"
    counters[tag] = counters.get(tag, 0) + 1
    return f"{abbrev}#{counters[tag]}"


def _unique_id(candidate: str, nodes: dict[str, TreeNode]) -> str:
    if candidate not in nodes:
        return candidate
    i = 2
    while f"{candidate}~{i}" in nodes:
        i += 1
    return f"{candidate}~{i}"


def _build_node(el, parent_id: str, suffix: str, law_id: str, nodes: dict[str, TreeNode], order: int) -> str:
    node_type = STRUCTURAL_TAGS[el.tag]
    node_id = _unique_id(f"{parent_id}:{suffix}", nodes)

    node = TreeNode(
        node_id=node_id, law_id=law_id, node_type=node_type, num=el.get("Num"), order=order, parent_id=parent_id
    )
    nodes[node_id] = node

    child_counters: dict[str, int] = {}
    child_order = 0
    for child in el:
        tag = child.tag
        if tag in STRUCTURAL_TAGS:
            child_suffix = _next_suffix(child, child_counters)
            child_id = _build_node(child, node_id, child_suffix, law_id, nodes, child_order)
            node.children_ids.append(child_id)
            child_order += 1
        elif tag in TITLE_TAGS:
            node.title = element_text(child)
        elif tag in CAPTION_TAGS:
            node.caption = element_text(child)
        elif tag in TEXT_CONTAINER_TAGS:
            text = element_text(child)
            node.text = (node.text + text) if node.text else text
        elif tag in RELATED_ARTICLE_TAGS:
            related = element_text(child)
            node.caption = f"{node.caption} {related}" if node.caption else related
        # それ以外(TOC*, ParagraphNum, ArticleRange等)は構造・引用解決に不要なため無視

    if node.text is not None and node.text.strip() == "削除":
        node.is_repealed = True

    return node_id


def build_law_tree(doc: LawXmlDocument) -> LawTree:
    law_id = doc.law_id
    root_id = f"{law_id}:Law"
    nodes: dict[str, TreeNode] = {}

    lawbody = doc.root.find("LawBody")
    law_title = None
    if lawbody is not None:
        title_el = lawbody.find("LawTitle")
        if title_el is not None:
            law_title = element_text(title_el)

    root_node = TreeNode(node_id=root_id, law_id=law_id, node_type=NodeType.LAW, title=law_title, order=0)
    nodes[root_id] = root_node

    if lawbody is not None:
        counters: dict[str, int] = {}
        order = 0
        for child in lawbody:
            if child.tag not in STRUCTURAL_TAGS:
                continue
            suffix = _next_suffix(child, counters)
            child_id = _build_node(child, root_id, suffix, law_id, nodes, order)
            root_node.children_ids.append(child_id)
            order += 1

    return LawTree(law_id=law_id, root_id=root_id, nodes=nodes)
