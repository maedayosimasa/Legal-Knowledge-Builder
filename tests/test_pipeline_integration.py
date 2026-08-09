from __future__ import annotations

import json
from pathlib import Path

from legal_knowledge_builder.pipeline import run_pipeline

FIXTURES_SOURCE_DIR = Path(__file__).parent / "fixtures"


def test_run_pipeline_end_to_end_produces_knowledge_package(tmp_path):
    knowledge_dir = tmp_path / "knowledge"

    manifest = run_pipeline(
        source_dir=FIXTURES_SOURCE_DIR,
        knowledge_dir=knowledge_dir,
        use_db=False,
        skip_vector_index=True,
    )

    assert manifest["law_count"] == 2
    assert set(manifest["law_ids"]) == {"999TEST0000000001", "999TEST0000000003"}
    assert manifest["validation_passed"] is True

    expected_subdirs = [
        "legal_tree",
        "reference_graph",
        "rule_graph",
        "ontology",
        "graph_index",
        "metadata",
        "validation",
        "version",
    ]
    for subdir in expected_subdirs:
        assert (knowledge_dir / subdir).is_dir(), f"{subdir} が生成されていません"

    tree_file = knowledge_dir / "legal_tree" / "999TEST0000000001.json"
    assert tree_file.exists()
    tree_data = json.loads(tree_file.read_text(encoding="utf-8"))
    assert tree_data["law_id"] == "999TEST0000000001"

    manifest_file = knowledge_dir / "metadata" / "manifest.json"
    assert manifest_file.exists()
    assert json.loads(manifest_file.read_text(encoding="utf-8"))["law_count"] == 2

    version_latest = knowledge_dir / "version" / "latest.json"
    assert version_latest.exists()

    validation_latest = knowledge_dir / "validation" / "latest.json"
    validation_data = json.loads(validation_latest.read_text(encoding="utf-8"))
    assert validation_data["node_count"] > 0


def test_run_pipeline_raises_when_no_source_xml(tmp_path):
    import pytest

    empty_source = tmp_path / "empty_source"
    empty_source.mkdir()
    with pytest.raises(RuntimeError):
        run_pipeline(source_dir=empty_source, knowledge_dir=tmp_path / "knowledge", use_db=False, skip_vector_index=True)
