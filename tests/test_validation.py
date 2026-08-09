from __future__ import annotations

from legal_knowledge_builder.models.validation import Severity
from legal_knowledge_builder.validation.schema_checks import build_validation_report


def test_valid_tree_has_no_structural_errors(trees):
    report = build_validation_report("2026-01-01T00:00:00Z", trees, {}, [])
    errors = [i for i in report.issues if i.severity is Severity.ERROR]
    assert errors == []
    assert report.passed


def test_dangling_child_reference_is_detected(trees):
    law_a = trees["999TEST0000000001"]
    root = law_a.get(law_a.root_id)
    root.children_ids.append("this-node-id-does-not-exist")

    report = build_validation_report("2026-01-01T00:00:00Z", trees, {}, [])
    errors = [i for i in report.issues if i.severity is Severity.ERROR and i.check == "dangling_child_reference"]
    assert len(errors) == 1
    assert not report.passed


def test_unresolved_reference_rate_computed():
    from legal_knowledge_builder.models.reference import ReferenceEdge, ReferenceType

    edges = [
        ReferenceEdge(from_node_id="a", to_node_id="b", ref_type=ReferenceType.ARTICLE_CITATION, raw_text="x", resolved=True),
        ReferenceEdge(from_node_id="a", to_node_id=None, ref_type=ReferenceType.ARTICLE_CITATION, raw_text="y", resolved=False),
    ]
    report = build_validation_report("2026-01-01T00:00:00Z", {}, {"law": edges}, [])
    assert report.reference_count == 2
    assert report.unresolved_reference_count == 1
    assert report.unresolved_reference_rate == 0.5
