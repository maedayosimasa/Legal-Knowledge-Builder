"""OneDrive上のe-Gov法令XML取得フォルダから data/source_xml/ へ取り込む。

ソースフォルダはカテゴリ(法律名)ごとのサブフォルダに分かれており、各サブフォルダには
- 既に展開済みの `*_xml/*.xml`
- または `*_xml.zip`(展開すると同名の単一XMLが出てくる、e-Gov標準形式)
のいずれかが混在する。OneDriveの同期状態によっては特定フォルダの読み取りが
`OSError`(Input/output error)になることがあるため、フォルダ単位でスキップして
警告を出し、全体のingestは止めない。
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from legal_knowledge_builder.config import DATA_SOURCE_XML_DIR
from legal_knowledge_builder.filename import is_law_xml_filename

logger = logging.getLogger("legal_knowledge_builder.ingest")

DEFAULT_SOURCE_DIR = Path("/mnt/c/Users/gdre1/OneDrive/デスクトップ/AIエージェント法規関係")
DEFAULT_DEST_DIR = DATA_SOURCE_XML_DIR


@dataclass
class IngestResult:
    copied: list[Path] = field(default_factory=list)
    skipped_categories: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"取り込んだXML: {len(self.copied)}件"]
        if self.skipped_categories:
            lines.append(f"読み取れず全体スキップしたカテゴリ: {', '.join(self.skipped_categories)}")
        if self.skipped_files:
            lines.append(f"個別にスキップしたファイル: {len(self.skipped_files)}件")
        return "\n".join(lines)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_if_changed(src: Path, dest: Path) -> bool:
    """内容が変わっている場合のみコピーする。コピーしたらTrueを返す。"""
    if dest.exists() and dest.stat().st_size == src.stat().st_size:
        if _sha256(src) == _sha256(dest):
            return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return True


def _extract_zip_xml(zip_path: Path, dest_dir: Path, result: IngestResult) -> None:
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.namelist():
                member_name = Path(member).name
                if not is_law_xml_filename(member_name):
                    result.skipped_files.append(f"{zip_path.name}:{member} (命名規則に一致しないためスキップ)")
                    continue
                dest = dest_dir / member_name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src_f, dest.open("wb") as dest_f:
                    shutil.copyfileobj(src_f, dest_f)
                result.copied.append(dest)
    except (zipfile.BadZipFile, OSError) as exc:
        logger.warning("zip展開に失敗、スキップします: %s (%s)", zip_path, exc)
        result.skipped_files.append(f"{zip_path} ({exc})")


def _ingest_category(category_dir: Path, dest_root: Path, result: IngestResult) -> None:
    category = category_dir.name
    dest_dir = dest_root / category
    try:
        entries = list(category_dir.iterdir())
    except OSError as exc:
        logger.warning(
            "カテゴリ '%s' を読み取れないためスキップします(OneDrive未同期の可能性): %s", category, exc
        )
        result.skipped_categories.append(category)
        return

    for entry in entries:
        try:
            if entry.is_dir() and entry.name.endswith("_xml"):
                for xml_file in entry.rglob("*.xml"):
                    if not is_law_xml_filename(xml_file.name):
                        result.skipped_files.append(f"{xml_file} (命名規則に一致しないためスキップ)")
                        continue
                    dest = dest_dir / xml_file.name
                    if _copy_if_changed(xml_file, dest):
                        result.copied.append(dest)
            elif entry.is_file() and entry.suffix == ".zip" and entry.name.endswith("_xml.zip"):
                _extract_zip_xml(entry, dest_dir, result)
        except OSError as exc:
            logger.warning("エントリを読み取れずスキップします: %s (%s)", entry, exc)
            result.skipped_files.append(f"{entry} ({exc})")


def ingest(source_dir: Path = DEFAULT_SOURCE_DIR, dest_dir: Path = DEFAULT_DEST_DIR) -> IngestResult:
    result = IngestResult()
    if not source_dir.exists():
        raise FileNotFoundError(f"ソースフォルダが見つかりません: {source_dir}")

    for category_dir in sorted(p for p in source_dir.iterdir() if p.is_dir()):
        _ingest_category(category_dir, dest_dir, result)

    return result
