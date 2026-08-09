"""Reference Builder stage: LawTree(複数法令分) → ReferenceEdgeの一覧。

`patterns.py`の正規表現+漢数字変換で本文中の引用表現を検出し、Tree Builderが
割り当てたnode_idへ解決する。解決できない場合(未取込の法令、範囲外参照等)は
`resolved=False`として理由付きで残す(未解決率はValidation stageで集計する)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from legal_knowledge_builder.models.metadata import LawType
from legal_knowledge_builder.models.reference import ReferenceEdge, ReferenceType
from legal_knowledge_builder.models.tree import LawTree, NodeType, TreeNode
from legal_knowledge_builder.reference_builder.patterns import (
    APPLY_MUTATIS_MUTANDIS_MARKERS,
    ARTICLE_CITATION_RE,
    DEEMED_READING_MARKERS,
    DELEGATION_MARKER_TARGET_TYPES,
    DELEGATION_RE,
    GENERIC_LAW_RE,
    PARENT_LAW_ABBREVIATION_RE,
    RELATIVE_RE,
    SAME_LAW_RE,
    SAME_LAW_LIKE_TITLES,
    article_num_key,
    build_external_law_regex,
    kanji_to_int,
)
from legal_knowledge_builder.tree_builder.navigate import (
    children_of_type,
    flatten_in_document_order,
    index_by_type_and_num,
    nearest_ancestor_of_type,
)


@dataclass
class ReferenceContext:
    tree: LawTree
    all_trees: dict[str, LawTree]
    law_title_to_id: dict[str, str]
    articles_by_num: dict[str, TreeNode]
    articles_in_order: list[TreeNode]
    external_law_re: object | None
    parent_law_id: str | None = None
    parent_law_title: str | None = None
    delegate_targets: dict[LawType, list[str]] | None = None
    """この法令を親法令とする下位法令のlaw_id一覧(LawType別)。
    「政令で定める」等の委任先解決に使う(pipeline.pyがparent_law_title_hintの逆引きで構築)。"""
    law_id_to_title: dict[str, str] | None = None


def _sentence_ref_type(sentence: str, base: ReferenceType) -> ReferenceType:
    if any(marker in sentence for marker in APPLY_MUTATIS_MUTANDIS_MARKERS):
        return ReferenceType.APPLY_MUTATIS_MUTANDIS
    if any(marker in sentence for marker in DEEMED_READING_MARKERS):
        return ReferenceType.DEEMED_READING
    return base


def _resolve_citation(
    target_tree: LawTree,
    articles_by_num: dict[str, TreeNode],
    article_key: str,
    paragraph_kanji: str | None,
    item_kanji: str | None,
) -> tuple[str | None, str | None]:
    article_node = articles_by_num.get(article_key)
    if article_node is None:
        return None, f"条文が見つかりません: 第{article_key}条"
    if paragraph_kanji is None:
        return article_node.node_id, None

    paragraph_num = str(kanji_to_int(paragraph_kanji))
    paragraphs = children_of_type(target_tree, article_node, NodeType.PARAGRAPH)
    paragraph_node = next((p for p in paragraphs if p.num == paragraph_num), None)
    if paragraph_node is None:
        return article_node.node_id, f"第{paragraph_kanji}項が見つかりません"
    if item_kanji is None:
        return paragraph_node.node_id, None

    item_num = str(kanji_to_int(item_kanji))
    items = children_of_type(target_tree, paragraph_node, NodeType.ITEM)
    item_node = next((i for i in items if i.num == item_num), None)
    if item_node is None:
        return paragraph_node.node_id, f"第{item_kanji}号が見つかりません"
    return item_node.node_id, None


def _resolve_relative(phrase: str, node: TreeNode, ctx: ReferenceContext) -> list[ReferenceEdge]:
    tree = ctx.tree
    containing_article = nearest_ancestor_of_type(tree, node.node_id, NodeType.ARTICLE)
    containing_paragraph = nearest_ancestor_of_type(tree, node.node_id, NodeType.PARAGRAPH)
    containing_item = nearest_ancestor_of_type(tree, node.node_id, NodeType.ITEM)
    edges: list[ReferenceEdge] = []

    def mk(target: TreeNode | None, reason: str | None = None) -> ReferenceEdge:
        return ReferenceEdge(
            from_node_id=node.node_id,
            to_node_id=target.node_id if target else None,
            to_law_id=tree.law_id if target else None,
            ref_type=ReferenceType.RELATIVE,
            raw_text=phrase,
            resolved=target is not None,
            unresolved_reason=reason,
        )

    if phrase in ("前条", "次条", "前二条"):
        articles = ctx.articles_in_order
        if containing_article not in articles:
            return [mk(None, "所属する条が特定できません")]
        idx = articles.index(containing_article)
        if phrase == "前条":
            return [mk(articles[idx - 1])] if idx >= 1 else [mk(None, "先頭の条のため前条がありません")]
        if phrase == "次条":
            return [mk(articles[idx + 1])] if idx + 1 < len(articles) else [mk(None, "末尾の条のため次条がありません")]
        # 前二条
        for back in (1, 2):
            if idx - back >= 0:
                edges.append(mk(articles[idx - back]))
        return edges

    if phrase in ("同条", "本条"):
        return [mk(containing_article, None if containing_article else "所属する条が特定できません")]

    if phrase in ("前項", "次項", "同項", "前二項", "前三項", "前各項"):
        if containing_article is None:
            return [mk(None, "所属する条が特定できません")]
        paragraphs = children_of_type(tree, containing_article, NodeType.PARAGRAPH)
        if containing_paragraph not in paragraphs:
            return [mk(None, "所属する項が特定できません")]
        idx = paragraphs.index(containing_paragraph)
        if phrase == "前項":
            return [mk(paragraphs[idx - 1])] if idx >= 1 else [mk(None, "先頭の項のため前項がありません")]
        if phrase == "次項":
            return [mk(paragraphs[idx + 1])] if idx + 1 < len(paragraphs) else [mk(None, "末尾の項のため次項がありません")]
        if phrase == "同項":
            return [mk(containing_paragraph)]
        if phrase == "前各項":
            return [mk(p) for p in paragraphs[:idx]] or [mk(None, "先頭の項のため前各項がありません")]
        n = 2 if phrase == "前二項" else 3
        for back in range(1, n + 1):
            if idx - back >= 0:
                edges.append(mk(paragraphs[idx - back]))
        return edges

    if phrase in ("前号", "次号", "同号", "前各号", "各号"):
        item_parent = containing_paragraph or containing_article
        if item_parent is None:
            return [mk(None, "所属する項/条が特定できません")]
        items = children_of_type(tree, item_parent, NodeType.ITEM)
        if phrase == "各号":
            return [mk(i) for i in items] or [mk(None, "号がありません")]
        if phrase == "前各号":
            if containing_item in items:
                items = items[: items.index(containing_item)]
            return [mk(i) for i in items] or [mk(None, "先頭の号のため前各号がありません")]
        if containing_item not in items:
            return [mk(None, "所属する号が特定できません")]
        idx = items.index(containing_item)
        if phrase == "前号":
            return [mk(items[idx - 1])] if idx >= 1 else [mk(None, "先頭の号のため前号がありません")]
        if phrase == "次号":
            return [mk(items[idx + 1])] if idx + 1 < len(items) else [mk(None, "末尾の号のため次号がありません")]
        return [mk(containing_item)]  # 同号

    return edges


def _overlaps_any(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(s < end and start < e for s, e in spans)


def _make_external_edge(
    node: TreeNode, art_m: re.Match[str], raw_text: str, law_title: str, target_law_id: str | None, ctx: ReferenceContext
) -> ReferenceEdge:
    target_tree = ctx.all_trees.get(target_law_id) if target_law_id else None
    if target_tree is None:
        return ReferenceEdge(
            from_node_id=node.node_id,
            to_node_id=None,
            to_law_id=target_law_id,
            to_law_title=law_title,
            ref_type=ReferenceType.EXTERNAL_LAW,
            raw_text=raw_text,
            resolved=False,
            unresolved_reason=f"法令が未取込です: {law_title}",
        )
    target_articles_by_num = index_by_type_and_num(target_tree, NodeType.ARTICLE)
    article_key = article_num_key(art_m.group("article"), art_m.group("branch"))
    to_node_id, reason = _resolve_citation(
        target_tree, target_articles_by_num, article_key, art_m.group("paragraph"), art_m.group("item")
    )
    return ReferenceEdge(
        from_node_id=node.node_id,
        to_node_id=to_node_id,
        to_law_id=target_law_id,
        to_law_title=law_title,
        ref_type=ReferenceType.EXTERNAL_LAW,
        raw_text=raw_text,
        resolved=to_node_id is not None and reason is None,
        unresolved_reason=reason,
    )


def _extract_from_node(node: TreeNode, ctx: ReferenceContext) -> list[ReferenceEdge]:
    text = node.text or ""
    if not text:
        return []

    edges: list[ReferenceEdge] = []
    consumed_spans: list[tuple[int, int]] = []
    # 「同法」等を解決するために、本文中に出てきた外部法令名を出現順に記録する。
    law_mentions: list[tuple[int, str, str | None]] = []

    if ctx.external_law_re is not None:
        for m in ctx.external_law_re.finditer(text):
            law_title = m.group("law_title")
            art_m = ARTICLE_CITATION_RE.match(text, m.end())
            if art_m is None:
                continue
            span = (m.start(), art_m.end())
            consumed_spans.append(span)
            target_law_id = ctx.law_title_to_id.get(law_title)
            law_mentions.append((m.start(), law_title, target_law_id))
            edges.append(_make_external_edge(node, art_m, text[span[0] : span[1]], law_title, target_law_id, ctx))

    # 「法」単独の略称(施行令・施行規則冒頭の「以下「法」という。」を受けた慣習)。
    # 親法令(parent_law_id)が分かっている場合のみ解決を試みる。
    for m in PARENT_LAW_ABBREVIATION_RE.finditer(text):
        if _overlaps_any(m.start(), m.end(), consumed_spans):
            continue
        art_m = ARTICLE_CITATION_RE.match(text, m.end())
        if art_m is None:
            continue
        span = (m.start(), art_m.end())
        consumed_spans.append(span)
        raw_text = text[span[0] : span[1]]
        if ctx.parent_law_id is None:
            edges.append(
                ReferenceEdge(
                    from_node_id=node.node_id,
                    to_node_id=None,
                    to_law_id=None,
                    to_law_title=None,
                    ref_type=ReferenceType.EXTERNAL_LAW,
                    raw_text=raw_text,
                    resolved=False,
                    unresolved_reason="単独の「法」の参照先(親法令)を特定できません",
                )
            )
            continue
        law_mentions.append((m.start(), ctx.parent_law_title or ctx.parent_law_id, ctx.parent_law_id))
        edges.append(_make_external_edge(node, art_m, raw_text, ctx.parent_law_title or ctx.parent_law_id, ctx.parent_law_id, ctx))

    # 取込済みでない法令への引用(「◯◯法」「◯◯法律」の命名慣習ベース)。
    for m in GENERIC_LAW_RE.finditer(text):
        if _overlaps_any(m.start(), m.end(), consumed_spans):
            continue
        law_title = m.group("law_title")
        if law_title in SAME_LAW_LIKE_TITLES:
            continue
        art_m = ARTICLE_CITATION_RE.match(text, m.end())
        if art_m is None:
            continue
        span = (m.start(), art_m.end())
        consumed_spans.append(span)
        target_law_id = ctx.law_title_to_id.get(law_title)
        law_mentions.append((m.start(), law_title, target_law_id))
        edges.append(_make_external_edge(node, art_m, text[span[0] : span[1]], law_title, target_law_id, ctx))

    law_mentions.sort(key=lambda mention: mention[0])

    # 「同法」「同令」「同規則」「同条例」: 本文中で直前に登場した外部法令名で解決する
    # (このnode自身の本文内のみを見る。他ノードにまたがる文脈追跡は行わない)。
    for m in SAME_LAW_RE.finditer(text):
        if _overlaps_any(m.start(), m.end(), consumed_spans):
            continue
        art_m = ARTICLE_CITATION_RE.match(text, m.end())
        if art_m is None:
            continue
        span = (m.start(), art_m.end())
        consumed_spans.append(span)
        raw_text = text[span[0] : span[1]]
        preceding = [mention for mention in law_mentions if mention[0] < m.start()]
        if not preceding:
            edges.append(
                ReferenceEdge(
                    from_node_id=node.node_id,
                    to_node_id=None,
                    to_law_id=None,
                    to_law_title=None,
                    ref_type=ReferenceType.EXTERNAL_LAW,
                    raw_text=raw_text,
                    resolved=False,
                    unresolved_reason=f"「{m.group('marker')}」の参照先の法令名が本文中に見つかりません",
                )
            )
            continue
        _, law_title, target_law_id = preceding[-1]
        edges.append(_make_external_edge(node, art_m, raw_text, law_title, target_law_id, ctx))

    for m in ARTICLE_CITATION_RE.finditer(text):
        if _overlaps_any(m.start(), m.end(), consumed_spans):
            continue
        article_key = article_num_key(m.group("article"), m.group("branch"))
        to_node_id, reason = _resolve_citation(
            ctx.tree, ctx.articles_by_num, article_key, m.group("paragraph"), m.group("item")
        )
        ref_type = _sentence_ref_type(text, ReferenceType.ARTICLE_CITATION)
        edges.append(
            ReferenceEdge(
                from_node_id=node.node_id,
                to_node_id=to_node_id,
                to_law_id=ctx.tree.law_id if to_node_id else None,
                ref_type=ref_type,
                raw_text=m.group(0),
                resolved=to_node_id is not None and reason is None,
                unresolved_reason=reason,
            )
        )

    for m in RELATIVE_RE.finditer(text):
        edges.extend(_resolve_relative(m.group(0), node, ctx))

    for m in DELEGATION_RE.finditer(text):
        if _overlaps_any(m.start(), m.end(), consumed_spans):
            continue
        edges.append(_make_delegation_edge(node, m.group("marker"), text[m.start() : m.end()], ctx))

    return edges


def _make_delegation_edge(node: TreeNode, marker: str, raw_text: str, ctx: ReferenceContext) -> ReferenceEdge:
    target_types = DELEGATION_MARKER_TARGET_TYPES.get(marker, ())
    delegate_targets = ctx.delegate_targets or {}
    candidates: list[str] = []
    for law_type in target_types:
        candidates = delegate_targets.get(law_type, [])
        if candidates:
            break

    if len(candidates) == 1:
        to_law_id = candidates[0]
        law_id_to_title = ctx.law_id_to_title or {}
        return ReferenceEdge(
            from_node_id=node.node_id,
            to_node_id=None,
            to_law_id=to_law_id,
            to_law_title=law_id_to_title.get(to_law_id),
            ref_type=ReferenceType.DELEGATES_TO,
            raw_text=raw_text,
            resolved=True,
        )

    reason = (
        f"委任先候補が複数あります({len(candidates)}件): {candidates}"
        if candidates
        else f"委任先の{marker}に相当する法令が見つかりません(未取込または命名パターン外)"
    )
    return ReferenceEdge(
        from_node_id=node.node_id,
        to_node_id=None,
        to_law_id=None,
        to_law_title=None,
        ref_type=ReferenceType.DELEGATES_TO,
        raw_text=raw_text,
        resolved=False,
        unresolved_reason=reason,
    )


def build_reference_graph(
    tree: LawTree,
    all_trees: dict[str, LawTree],
    law_title_to_id: dict[str, str],
    parent_law_id: str | None = None,
    parent_law_title: str | None = None,
    delegate_targets: dict[LawType, list[str]] | None = None,
    law_id_to_title: dict[str, str] | None = None,
) -> list[ReferenceEdge]:
    """1法令分のLawTreeから引用エッジを抽出する。all_trees/law_title_to_idは
    他法令引用の解決に使う(未取込の法令は`resolved=False`で残る)。
    parent_law_id/parent_law_titleは、施行令・施行規則等が単独の「法」で
    親法令を指す慣習(patterns.PARENT_LAW_ABBREVIATION_RE)の解決に使う。
    delegate_targets/law_id_to_titleは、逆にこの法令を親法令とする下位法令
    (「政令で定める」等の委任先候補)の解決に使う。
    """
    external_titles = [title for title in law_title_to_id if law_title_to_id[title] != tree.law_id]
    ctx = ReferenceContext(
        tree=tree,
        all_trees=all_trees,
        law_title_to_id=law_title_to_id,
        articles_by_num=index_by_type_and_num(tree, NodeType.ARTICLE),
        articles_in_order=flatten_in_document_order(tree, NodeType.ARTICLE),
        external_law_re=build_external_law_regex(external_titles),
        parent_law_id=parent_law_id,
        parent_law_title=parent_law_title,
        delegate_targets=delegate_targets,
        law_id_to_title=law_id_to_title,
    )

    edges: list[ReferenceEdge] = []
    for node in tree.nodes.values():
        edges.extend(_extract_from_node(node, ctx))
    return edges
