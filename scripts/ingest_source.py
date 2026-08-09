#!/usr/bin/env python3
"""`uv sync`前でも(stdlibのみで)実行できる、ingestの薄いCLIラッパー。

実体は `src/legal_knowledge_builder/ingest.py`。`src/`をsys.pathに追加して
importするだけなので、パッケージのインストールは不要(依存ライブラリを
使わないingest.py自身の性質による)。
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from legal_knowledge_builder.ingest import DEFAULT_DEST_DIR, DEFAULT_SOURCE_DIR, ingest  # noqa: E402


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(os.environ.get("LKB_SOURCE_DIR", DEFAULT_SOURCE_DIR)),
        help="e-Gov XML取得元フォルダ",
    )
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST_DIR, help="取り込み先フォルダ")
    args = parser.parse_args()

    result = ingest(args.source, args.dest)
    print(result.summary())


if __name__ == "__main__":
    main()
