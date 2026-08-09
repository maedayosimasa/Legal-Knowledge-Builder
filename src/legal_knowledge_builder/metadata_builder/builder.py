"""Metadata Builder stage: LawXmlDocument → LawMetadata。

ファイル名(law_id/as_of_date/amend_id)、`<Law>`ルート属性(Era/Year/LawType/
PromulgateMonth/PromulgateDay)、`<LawTitle>`/`<LawNum>`、取込元フォルダ名(category)
から法令メタデータをまとめる。あわせて、タイトルの命名パターン(「◯◯法施行令」等)
から親法令名を推定する(LLM不使用、正規表現のみ)。
"""

from __future__ import annotations

import re

from legal_knowledge_builder.models.metadata import LawMetadata, LawType
from legal_knowledge_builder.parser.xml_parser import LawXmlDocument, element_text

_LAW_TYPE_MAP = {
    "Act": LawType.ACT,
    "CabinetOrder": LawType.CABINET_ORDER,
    "ImperialOrdinance": LawType.CABINET_ORDER,
    "MinisterialOrdinance": LawType.MINISTERIAL_ORDINANCE,
    "Rule": LawType.RULE,
}

_CATEGORY_DATE_PREFIX_RE = re.compile(r"^\d{8}(?=\D)")

_EGOV_LAW_URL_TEMPLATE = "https://laws.e-gov.go.jp/law/{law_id}"

_PARENT_LAW_PATTERNS = [
    re.compile(r"^(?P<parent>.+)(?:施行令|施行規則|施行法)$"),
    re.compile(r"^(?P<parent>.+?)(?:の規定に基づく|に基づく)"),
    re.compile(r"^(?P<parent>.+?法)第"),
    re.compile(r"における(?P<parent>.+?法)の特例"),
]


def normalize_category(folder_name: str) -> str:
    return _CATEGORY_DATE_PREFIX_RE.sub("", folder_name)


def infer_parent_law_title_hint(title: str) -> str | None:
    for pattern in _PARENT_LAW_PATTERNS:
        m = pattern.search(title)
        if m:
            parent = m.group("parent")
            if parent and parent != title:
                return parent
    return None


def build_law_metadata(doc: LawXmlDocument) -> LawMetadata:
    law_el = doc.root
    lawbody = law_el.find("LawBody")

    title_el = lawbody.find("LawTitle") if lawbody is not None else None
    law_title = element_text(title_el) if title_el is not None else doc.law_id
    law_title_kana = title_el.get("Kana") if title_el is not None else None
    abbrev = title_el.get("Abbrev") if title_el is not None else None

    lawnum_el = lawbody.find("LawNum") if lawbody is not None else None
    law_num = element_text(lawnum_el) if lawnum_el is not None else None

    raw_law_type = law_el.get("LawType")
    law_type = _LAW_TYPE_MAP.get(raw_law_type, LawType.OTHER)

    year_raw = law_el.get("Year")
    promulgate_month_raw = law_el.get("PromulgateMonth")
    promulgate_day_raw = law_el.get("PromulgateDay")

    category = normalize_category(doc.category)

    return LawMetadata(
        law_id=doc.law_id,
        amend_id=doc.amend_id,
        as_of_date=doc.as_of_date,
        law_num=law_num,
        law_title=law_title,
        law_title_kana=law_title_kana,
        abbrev=abbrev,
        law_type=law_type,
        era=law_el.get("Era"),
        year=int(year_raw) if year_raw and year_raw.isdigit() else None,
        promulgate_month=int(promulgate_month_raw) if promulgate_month_raw and promulgate_month_raw.isdigit() else None,
        promulgate_day=int(promulgate_day_raw) if promulgate_day_raw and promulgate_day_raw.isdigit() else None,
        category=category,
        source_file=doc.source_file,
        parent_law_title_hint=infer_parent_law_title_hint(law_title),
        source_url=_EGOV_LAW_URL_TEMPLATE.format(law_id=doc.law_id),
    )
