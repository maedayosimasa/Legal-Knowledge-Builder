"""Validation stage: 構造整合性・参照整合性・ルール妥当性のチェック。"""

from __future__ import annotations

from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.models.validation import Severity, ValidationIssue, ValidationReport

UNRESOLVED_REFERENCE_WARN_THRESHOLD = 0.9


def _check_tree_structure(tree: LawTree) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    root = tree.get(tree.root_id)
    if root is None:
        issues.append(
            ValidationIssue(
                severity=Severity.ERROR, check="missing_root", law_id=tree.law_id, message="ルートノードが見つかりません"
            )
        )
        return issues

    visited: set[str] = set()

    def walk(node_id: str, expected_parent: str | None) -> None:
        if node_id in visited:
            issues.append(
                ValidationIssue(
                    severity=Severity.ERROR,
                    check="cycle_detected",
                    law_id=tree.law_id,
                    node_id=node_id,
                    message="循環参照が検出されました",
                )
            )
            return
        visited.add(node_id)
        node = tree.get(node_id)
        if node is None:
            issues.append(
                ValidationIssue(
                    severity=Severity.ERROR,
                    check="dangling_child_reference",
                    law_id=tree.law_id,
                    node_id=node_id,
                    message="children_idsに存在しないノードIDが参照されています",
                )
            )
            return
        if node.parent_id != expected_parent:
            issues.append(
                ValidationIssue(
                    severity=Severity.ERROR,
                    check="parent_mismatch",
                    law_id=tree.law_id,
                    node_id=node_id,
                    message=f"parent_idが構造と一致しません(期待: {expected_parent}, 実際: {node.parent_id})",
                )
            )
        for child_id in node.children_ids:
            walk(child_id, node_id)

    walk(tree.root_id, None)

    unreachable = set(tree.nodes.keys()) - visited
    for node_id in sorted(unreachable):
        issues.append(
            ValidationIssue(
                severity=Severity.WARNING,
                check="unreachable_node",
                law_id=tree.law_id,
                node_id=node_id,
                message="ルートから到達できないノードです",
            )
        )

    return issues


def _check_rules(rules: list[Rule]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for rule in rules:
        for condition in rule.conditions:
            if condition.value < 0:
                issues.append(
                    ValidationIssue(
                        severity=Severity.WARNING,
                        check="negative_numeric_condition",
                        law_id=rule.law_id,
                        node_id=rule.node_id,
                        message=f"負の数値が抽出されました: {condition.raw_text!r}",
                    )
                )
    return issues


def build_validation_report(
    built_at: str,
    trees: dict[str, LawTree],
    references_by_law: dict[str, list[ReferenceEdge]],
    rules: list[Rule],
) -> ValidationReport:
    issues: list[ValidationIssue] = []
    node_count = 0
    for tree in trees.values():
        node_count += len(tree.nodes)
        issues.extend(_check_tree_structure(tree))

    reference_count = 0
    unresolved_count = 0
    for edges in references_by_law.values():
        reference_count += len(edges)
        unresolved_count += sum(1 for e in edges if not e.resolved)

    issues.extend(_check_rules(rules))

    report = ValidationReport(
        built_at=built_at,
        law_ids=sorted(trees.keys()),
        node_count=node_count,
        reference_count=reference_count,
        unresolved_reference_count=unresolved_count,
        rule_count=len(rules),
        issues=issues,
    )

    if reference_count > 0 and report.unresolved_reference_rate > UNRESOLVED_REFERENCE_WARN_THRESHOLD:
        report.issues.append(
            ValidationIssue(
                severity=Severity.WARNING,
                check="high_unresolved_reference_rate",
                message=f"未解決参照率が高すぎます: {report.unresolved_reference_rate:.1%}"
                "(他法令が未取込の場合は想定内。取込済み法令間での高い未解決率は要確認)",
            )
        )

    return report
