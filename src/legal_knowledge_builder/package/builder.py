"""Knowledge Package assembler: 各stageの出力を`knowledge/`配下に書き出す。

AIエージェント側は`knowledge/`だけを読む前提のため、ここで書き出すファイルの
スキーマが実質的な公開インターフェースになる。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.ontology import Ontology
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree
from legal_knowledge_builder.models.validation import ValidationReport


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_legal_tree(knowledge_dir: Path, trees: dict[str, LawTree]) -> None:
    for law_id, tree in trees.items():
        _write_json(knowledge_dir / "legal_tree" / f"{law_id}.json", tree.model_dump(mode="json"))


def write_reference_graph(knowledge_dir: Path, references_by_law: dict[str, list[ReferenceEdge]]) -> None:
    for law_id, edges in references_by_law.items():
        _write_json(
            knowledge_dir / "reference_graph" / f"{law_id}.json",
            [e.model_dump(mode="json") for e in edges],
        )


def write_rule_graph(knowledge_dir: Path, rules: list[Rule]) -> None:
    by_law: dict[str, list[Rule]] = {}
    for rule in rules:
        by_law.setdefault(rule.law_id, []).append(rule)
    for law_id, law_rules in by_law.items():
        _write_json(
            knowledge_dir / "rule_graph" / f"{law_id}.json",
            [r.model_dump(mode="json") for r in law_rules],
        )


def write_ontology(knowledge_dir: Path, ontology: Ontology) -> None:
    _write_json(knowledge_dir / "ontology" / "ontology.json", ontology.model_dump(mode="json"))


def write_metadata(knowledge_dir: Path, metadata_by_law_id: dict[str, LawMetadata]) -> None:
    for law_id, m in metadata_by_law_id.items():
        _write_json(knowledge_dir / "metadata" / f"{law_id}.json", m.model_dump(mode="json"))
    _write_json(
        knowledge_dir / "metadata" / "laws.json",
        [m.model_dump(mode="json") for m in metadata_by_law_id.values()],
    )


def write_validation_report(knowledge_dir: Path, report: ValidationReport, version_id: str) -> None:
    _write_json(knowledge_dir / "validation" / f"report_{version_id}.json", report.model_dump(mode="json"))
    _write_json(knowledge_dir / "validation" / "latest.json", report.model_dump(mode="json"))


def _hash_source_files(metadata_by_law_id: dict[str, LawMetadata], source_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for law_id, m in metadata_by_law_id.items():
        path = source_root / m.source_file
        if path.exists():
            hashes[law_id] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def write_manifest(
    knowledge_dir: Path,
    metadata_by_law_id: dict[str, LawMetadata],
    validation_report: ValidationReport,
    source_root: Path,
    version_id: str,
) -> dict:
    manifest = {
        "version": version_id,
        "built_at": validation_report.built_at,
        "law_ids": sorted(metadata_by_law_id.keys()),
        "law_count": len(metadata_by_law_id),
        "node_count": validation_report.node_count,
        "reference_count": validation_report.reference_count,
        "unresolved_reference_count": validation_report.unresolved_reference_count,
        "rule_count": validation_report.rule_count,
        "validation_passed": validation_report.passed,
        "source_file_sha256": _hash_source_files(metadata_by_law_id, source_root),
    }
    _write_json(knowledge_dir / "metadata" / "manifest.json", manifest)
    return manifest


def write_version_snapshot(knowledge_dir: Path, version_id: str, manifest: dict) -> None:
    """version/ にはビルドごとの軽量なスナップショット(manifest相当)のみ保存する。

    legal_tree/等の実データはビルドのたびに最新化されるため、version/には
    「いつ・どの法令が・どんな状態でビルドされたか」の履歴だけを残す設計にしてある
    (ビルド成果物一式を毎回複製すると容量が肥大化するため)。
    """
    _write_json(knowledge_dir / "version" / f"{version_id}.json", manifest)
    _write_json(knowledge_dir / "version" / "latest.json", manifest)
