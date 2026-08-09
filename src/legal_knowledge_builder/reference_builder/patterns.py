"""条文引用の正規表現パターンと漢数字変換(LLM不使用、テキストレベルの解析のみ)。

e-Gov XMLには構造化された引用タグが無いため、本文の自由文から
「第四十三条第一項第一号」「前条」「同項」「都市計画法第十二条の十一」のような
表現を検出する。木構造への解決(node_idへのマッピング)は`builder.py`で行う。
"""

from __future__ import annotations

import re

from legal_knowledge_builder.models.metadata import LawType

_KANJI_DIGITS = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
_LARGE_UNITS = {"万": 10_000, "億": 100_000_000}
_KANJI_NUM_CHARS = "".join(_KANJI_DIGITS) + "".join(_SMALL_UNITS) + "".join(_LARGE_UNITS)


def kanji_to_int(text: str) -> int:
    """漢数字を整数に変換する(条文番号だけでなく「二十五万」のような大きな数にも対応)。

    算用数字がそのまま含まれる場合(例: "43")もそのまま返す。
    """
    if not text:
        raise ValueError("空文字列は変換できません")
    if text.isdigit():
        return int(text)

    total = 0
    section = 0
    num = 0
    for ch in text:
        if ch in _KANJI_DIGITS:
            num = _KANJI_DIGITS[ch]
        elif ch in _SMALL_UNITS:
            section += (num or 1) * _SMALL_UNITS[ch]
            num = 0
        elif ch in _LARGE_UNITS:
            section = (section + num) * _LARGE_UNITS[ch]
            total += section
            section = 0
            num = 0
        else:
            raise ValueError(f"漢数字として解釈できない文字です: {ch!r} (in {text!r})")
    total += section + num
    return total


# 条文番号(漢数字 or 算用数字)。「第四十三条」「第五条の二」等。
_NUM = rf"[{_KANJI_NUM_CHARS}0-9]+"

ARTICLE_CITATION_RE = re.compile(
    rf"第(?P<article>{_NUM})条(?:の(?P<branch>{_NUM}))?"
    rf"(?:第(?P<paragraph>{_NUM})項)?"
    rf"(?:第(?P<item>{_NUM})号)?"
)

# 相対参照。長い表現(前二項等)を先に、短い表現を後に判定できるよう順序を持つ。
RELATIVE_PATTERNS: list[str] = [
    "前二項",
    "前三項",
    "前各項",
    "前項",
    "次項",
    "同項",
    "前二条",
    "前条",
    "次条",
    "同条",
    "本条",
    "前各号",
    "各号",
    "前号",
    "次号",
    "同号",
]
RELATIVE_RE = re.compile("|".join(re.escape(p) for p in RELATIVE_PATTERNS))

APPLY_MUTATIS_MUTANDIS_MARKERS = ("準用する", "準用し")
DEEMED_READING_MARKERS = ("とみなす", "読み替える", "読み替えるもの")

# 「政令で定める」「国土交通省令で定める」等、条番号を伴わずに下位法令へ定義や
# 基準を委任する表現。委任先の法令自体は名指しされないため(命名パターンの
# 慣習+parent_law_title_hintの逆引きで)builder.py側が解決を試みる。
DELEGATION_RE = re.compile(r"(?P<marker>政令|省令|規則)で定める")

# 委任マーカー→探索対象のLawType(優先順)。「規則」は正式にはRuleだが、
# 実データ上「◯◯法施行規則」はMinisterialOrdinanceとして分類されているため
# 両方を候補にする。
DELEGATION_MARKER_TARGET_TYPES: dict[str, tuple[LawType, ...]] = {
    "政令": (LawType.CABINET_ORDER,),
    "省令": (LawType.MINISTERIAL_ORDINANCE,),
    "規則": (LawType.RULE, LawType.MINISTERIAL_ORDINANCE),
}


def article_num_key(article_kanji: str, branch_kanji: str | None) -> str:
    """引用中の条番号(漢数字)を、Tree BuilderのArticle Num属性の形式(例: "43", "5_2")に変換する。"""
    article = kanji_to_int(article_kanji)
    if branch_kanji:
        branch = kanji_to_int(branch_kanji)
        return f"{article}_{branch}"
    return str(article)


# 法令名の直後に「（昭和二十五年法律第二百一号）」のような法令番号の注記が
# 挟まってから条文引用が続くことが非常に多い(例: 「建築士法（昭和二十五年法律
# 第二百二号）第二条第六項」)。法令名と条文引用の間でこの注記を許容する。
_LAW_PAREN_ANNOTATION = r"(?:（[^（）]*）)?"

# 「同法」「同法律」「同令」「同規則」「同条例」。直前に登場した外部法令名を
# 指す相対参照(本文中で直前に出てきた法令名で解決する。builder.py参照)。
SAME_LAW_MARKERS = ("同法律", "同法", "同令", "同規則", "同条例")
SAME_LAW_RE = re.compile(
    rf"(?P<marker>{'|'.join(SAME_LAW_MARKERS)}){_LAW_PAREN_ANNOTATION}(?={ARTICLE_CITATION_RE.pattern})"
)

# 「同法」等の指示語は末尾が「法」なので、後述の汎用法令名パターンでは
# 法令名の一部として誤認識しないよう除外する。
SAME_LAW_LIKE_TITLES = {"同法", "本法", "当該法", "同法律", "本法律"}

# 法令名の前に来ることが多い境界(文頭/読点・句点・かっこの直後/又は・若しくは・
# 及び・並びにの直後)。GENERIC_LAW_RE・PARENT_LAW_ABBREVIATION_REの両方で使う。
_LAW_NAME_BOUNDARY = r"(?:\A|(?<=[、。「（])|(?<=又は)|(?<=若しくは)|(?<=及び)|(?<=並びに))"

# 政令・省令の冒頭でよく見られる「建築基準法（以下「法」という。）」のような
# 定義を受けて、本文中で単独の「法」が親法令(法律)の略称として使われる慣習
# (施行令・施行規則で非常に多い)。上記の境界に続く単独の「法」を親法令への
# 参照として扱う(builder.py側でparent_law_idに解決)。
PARENT_LAW_ABBREVIATION_RE = re.compile(
    rf"{_LAW_NAME_BOUNDARY}(?P<marker>法)(?={ARTICLE_CITATION_RE.pattern})"
)


def build_external_law_regex(law_titles: list[str]) -> re.Pattern[str] | None:
    """既知の法令名(長い順)に続けて条文引用が来るパターンを検出する正規表現を作る。"""
    if not law_titles:
        return None
    titles_sorted = sorted(set(law_titles), key=len, reverse=True)
    alternation = "|".join(re.escape(t) for t in titles_sorted)
    return re.compile(rf"(?P<law_title>{alternation}){_LAW_PAREN_ANNOTATION}(?={ARTICLE_CITATION_RE.pattern})")


# 取込済みでない法令(law_titlesに無い)への引用も、「◯◯法」「◯◯法律」という
# 命名慣習を手掛かりに検出する(未解決のEXTERNAL_LAW引用として記録することで、
# 誤って現在の法令自身への条文引用と誤認識するのを防ぐ)。
#
# 法令名の文字クラスにはひらがなも含む(「地域における歴史的風致の維持及び
# 向上に関する法律」のような正式名称にひらがなが含まれるため)。そのままでは
# 「準用する同法」のように直前の動詞・助詞まで巻き込んで誤爆するため、
# マッチ開始位置を上記の境界(_LAW_NAME_BOUNDARY)に限定する(これらの境界を
# 伴わない、文中に埋もれた法令名は拾い漏らす制約付きだが、誤検出を防ぐことを
# 優先する)。
_GENERIC_LAW_NAME_CHARS = r"[一-龥ぁ-んァ-ヶー]"
GENERIC_LAW_RE = re.compile(
    rf"{_LAW_NAME_BOUNDARY}(?P<law_title>{_GENERIC_LAW_NAME_CHARS}{{1,24}}?(?:法律|法)){_LAW_PAREN_ANNOTATION}"
    rf"(?={ARTICLE_CITATION_RE.pattern})"
)
