"""LawTree上のナビゲーション用ヘルパー。

Reference Builder(相対参照「前条」「同項」等の解決)とRule Builder(条文の
文脈把握)の両方から使う、木構造の走査ユーティリティ。
"""

from __future__ import annotations

from legal_knowledge_builder.models.tree import LawTree, NodeType, TreeNode


def parent(tree: LawTree, node_id: str) -> TreeNode | None:
    node = tree.get(node_id)
    if node is None or node.parent_id is None:
        return None
    return tree.get(node.parent_id)


def ancestors_including_self(tree: LawTree, node_id: str) -> list[TreeNode]:
    result: list[TreeNode] = []
    current = tree.get(node_id)
    while current is not None:
        result.append(current)
        current = parent(tree, current.node_id) if current.parent_id else None
    return result


def nearest_ancestor_of_type(tree: LawTree, node_id: str, node_type: NodeType) -> TreeNode | None:
    for node in ancestors_including_self(tree, node_id):
        if node.node_type is node_type:
            return node
    return None


def children_of_type(tree: LawTree, node: TreeNode, node_type: NodeType) -> list[TreeNode]:
    children = [tree.get(cid) for cid in node.children_ids]
    typed = [c for c in children if c is not None and c.node_type is node_type]
    return sorted(typed, key=lambda c: c.order)


def flatten_in_document_order(tree: LawTree, node_type: NodeType) -> list[TreeNode]:
    result: list[TreeNode] = []

    def _walk(node: TreeNode) -> None:
        if node.node_type is node_type:
            result.append(node)
        for cid in sorted(node.children_ids, key=lambda cid: tree.nodes[cid].order):
            child = tree.get(cid)
            if child is not None:
                _walk(child)

    root = tree.get(tree.root_id)
    if root is not None:
        _walk(root)
    return result


def index_by_type_and_num(tree: LawTree, node_type: NodeType) -> dict[str, TreeNode]:
    """指定した種別のノードを、そのNum属性値(例: "43", "5_2")でひけるようにする。

    Numが重複する場合(通常は起こらない)は最初に出現したものを採用する。
    """
    index: dict[str, TreeNode] = {}
    for node in tree.nodes.values():
        if node.node_type is node_type and node.num is not None:
            index.setdefault(node.num, node)
    return index
