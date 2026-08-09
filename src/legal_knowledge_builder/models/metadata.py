"""Metadata Builder の出力モデル。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class LawType(str, Enum):
    ACT = "Act"  # 法律
    CABINET_ORDER = "CabinetOrder"  # 政令
    MINISTERIAL_ORDINANCE = "MinisterialOrdinance"  # 省令
    RULE = "Rule"  # 規則
    OTHER = "Other"


class LawMetadata(BaseModel):
    law_id: str
    """e-GovのlawId(例: "325AC0000000201")。"""
    amend_id: str | None = None
    """ファイル名から得た直近改正法令のID。"""
    as_of_date: str
    """このXMLが表す時点の日付(yyyy-mm-dd、ファイル名のyyyymmddに由来)。"""
    law_num: str | None = None
    """LawNum要素の生テキスト(例: "昭和二十五年法律第二百一号")。"""
    law_title: str
    law_title_kana: str | None = None
    abbrev: str | None = None
    law_type: LawType
    era: str | None = None
    year: int | None = None
    promulgate_month: int | None = None
    promulgate_day: int | None = None
    category: str
    """取込元フォルダ名から正規化したカテゴリ(例: "建築基準法")。"""
    source_file: str
    """data/source_xml/ からの相対パス。"""
    parent_law_title_hint: str | None = None
    """タイトルの命名パターン(「◯◯法施行令」等)から推定した親法令名。未取込の場合もある。"""
    source_url: str | None = None
    """e-Gov法令検索の当該法令ページURL(law_idから決定的に生成)。"""
