"""XML Parser stage: e-Gov法令XMLファイルを読み込み、後続ステージが使う
`LawXmlDocument`(lxml要素ツリー + ファイル名由来のメタ情報)に変換する。

構造の階層化(Tree Builder)や引用解決(Reference Builder)はここでは行わない。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from legal_knowledge_builder.filename import parse_law_filename


@dataclass
class LawXmlDocument:
    law_id: str
    as_of_date: str
    amend_id: str | None
    category: str
    source_file: str
    root: etree._Element


def element_text(el: etree._Element) -> str:
    """要素の内部テキストを連結して返す。Rt(振り仮名)は読みなので除外する。

    例: <Ruby>跨<Rt>こ</Rt></Ruby>線橋 → "跨線橋"(「こ」は含めない)。
    """
    parts: list[str] = []
    if el.text:
        parts.append(el.text)
    for child in el:
        if child.tag == "Rt":
            # Rt自体のtextは読み仮名なので除外するが、tail(Rt閉じタグ後の地の文)は含める
            if child.tail:
                parts.append(child.tail)
            continue
        parts.append(element_text(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def parse_law_xml(path: Path, category: str, source_root: Path) -> LawXmlDocument:
    filename_info = parse_law_filename(path.name)
    tree = etree.parse(str(path))
    root = tree.getroot()
    return LawXmlDocument(
        law_id=filename_info.law_id,
        as_of_date=filename_info.as_of_date,
        amend_id=filename_info.amend_id,
        category=category,
        source_file=str(path.relative_to(source_root)),
        root=root,
    )
