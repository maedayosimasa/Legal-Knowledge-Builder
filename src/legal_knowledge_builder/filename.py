"""e-Gov法令XMLのファイル名規則 `{lawId}_{yyyymmdd}_{amendId}.xml` の解析。"""

from __future__ import annotations

import re
from dataclasses import dataclass

LAW_FILENAME_RE = re.compile(
    r"^(?P<law_id>[0-9A-Za-z]+)_(?P<date>\d{8})_(?P<amend_id>[0-9A-Za-z]+)\.xml$"
)


@dataclass(frozen=True)
class LawFilenameInfo:
    law_id: str
    as_of_date: str  # yyyy-mm-dd
    amend_id: str | None


def is_law_xml_filename(name: str) -> bool:
    return bool(LAW_FILENAME_RE.match(name))


def parse_law_filename(filename: str) -> LawFilenameInfo:
    m = LAW_FILENAME_RE.match(filename)
    if not m:
        raise ValueError(f"e-Gov法令XMLのファイル名規則に一致しません: {filename}")
    date = m.group("date")
    as_of_date = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
    return LawFilenameInfo(law_id=m.group("law_id"), as_of_date=as_of_date, amend_id=m.group("amend_id"))
