"""Validation stage: 前回ビルドとの差分検出。

e-Gov XMLのファイル名が表す時点日付(`LawMetadata.as_of_date`)を基準に、
前回`knowledge/version/`に保存したLawTreeスナップショットと比較し、
追加・削除・変更されたノードを検出する(増分更新の把握に使う)。
"""

from __future__ import annotations

from pydantic import BaseModel

from legal_knowledge_builder.models.tree import LawTree


class TreeDiff(BaseModel):
    law_id: str
    added_node_ids: list[str] = []
    removed_node_ids: list[str] = []
    changed_node_ids: list[str] = []

    @property
    def has_changes(self) -> bool:
        return bool(self.added_node_ids or self.removed_node_ids or self.changed_node_ids)


def diff_trees(old: LawTree | None, new: LawTree) -> TreeDiff:
    if old is None:
        return TreeDiff(law_id=new.law_id, added_node_ids=sorted(new.nodes.keys()))

    old_ids = set(old.nodes.keys())
    new_ids = set(new.nodes.keys())
    added = sorted(new_ids - old_ids)
    removed = sorted(old_ids - new_ids)

    changed = []
    for node_id in sorted(old_ids & new_ids):
        o, n = old.nodes[node_id], new.nodes[node_id]
        if (o.text, o.title, o.caption, o.num) != (n.text, n.title, n.caption, n.num):
            changed.append(node_id)

    return TreeDiff(law_id=new.law_id, added_node_ids=added, removed_node_ids=removed, changed_node_ids=changed)
