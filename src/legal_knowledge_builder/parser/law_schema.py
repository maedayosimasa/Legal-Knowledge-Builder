"""e-Gov標準法令XMLのタグ分類(実データ調査済み)。

`<Law>` (ルート) → `<LawBody>` → `LawTitle` / `TOC` / `MainProvision`(Chapter>Section>
Article>Paragraph>Item>Subitem1-3) / `SupplProvision`(附則、複数) / `AppdxTable`(別表、
`LawBody`直下でMainProvisionの外にある点に注意)。

条文間の引用は構造化タグではなく自由文中の表現なので、ここではタグの構造のみを扱う
(引用解決は `reference_builder/` を参照)。
"""

from __future__ import annotations

from legal_knowledge_builder.models.tree import NodeType

# 実データでの最深ネスト(Subitem3)を確認済みだが、他法令での深いネストに備えて
# Subitem1〜Subitem10までを機械的にサポートする(NodeTypeにはSUBITEM1-3のみ定義済み
# のため、4以降は同じNodeType.SUBITEM3として扱い、node_id側で深さを区別する)。
_MAX_SUBITEM_LEVEL = 10
_SUBITEM_NODE_TYPES = {
    1: NodeType.SUBITEM1,
    2: NodeType.SUBITEM2,
    3: NodeType.SUBITEM3,
}

# 独自のTreeNodeとして扱うタグ(構造ノード)。値はTreeNodeのnode_type。
STRUCTURAL_TAGS: dict[str, NodeType] = {
    "MainProvision": NodeType.MAIN_PROVISION,
    "Part": NodeType.PART,
    "Chapter": NodeType.CHAPTER,
    "Section": NodeType.SECTION,
    "Subsection": NodeType.SUBSECTION,
    "Division": NodeType.DIVISION,
    "Article": NodeType.ARTICLE,
    "Paragraph": NodeType.PARAGRAPH,
    "Item": NodeType.ITEM,
    "SupplProvision": NodeType.SUPPL_PROVISION,
    "AppdxTable": NodeType.APPDX_TABLE,
    "TableStruct": NodeType.TABLE_STRUCT,
    "Table": NodeType.TABLE,
    "TableRow": NodeType.TABLE_ROW,
    "TableColumn": NodeType.TABLE_COLUMN,
    **{
        f"Subitem{n}": _SUBITEM_NODE_TYPES.get(n, NodeType.SUBITEM3)
        for n in range(1, _MAX_SUBITEM_LEVEL + 1)
    },
}

# 見出し(title)として扱うタグ。
TITLE_TAGS = {
    "PartTitle",
    "ChapterTitle",
    "SectionTitle",
    "SubsectionTitle",
    "DivisionTitle",
    "ArticleTitle",
    "ItemTitle",
    "SupplProvisionLabel",
    "AppdxTableTitle",
    *(f"Subitem{n}Title" for n in range(1, _MAX_SUBITEM_LEVEL + 1)),
}

# 括弧書き見出し(caption)として扱うタグ。
CAPTION_TAGS = {
    "ArticleCaption",
    "ParagraphCaption",
}

# 本文(text)として連結するタグ(いずれも内部にSentence/Column/Ruby等をネストしうる)。
# これらの直下要素をitertext相当で連結すれば、Column/Sentence/Rubyの入れ子構造は
# まとめて回収できる(振り仮名Rtだけは除外する。parser/xml_parser.pyのelement_text参照)。
TEXT_CONTAINER_TAGS = {
    "ParagraphSentence",
    "ItemSentence",
    "Sentence",  # TableColumn直下など、*Sentenceでラップされない場合
    *(f"Subitem{n}Sentence" for n in range(1, _MAX_SUBITEM_LEVEL + 1)),
}

# AppdxTableのTitle/Captionには入らないが、引用解決の手掛かりとして
# captionへ折り込む要素(「（第六条、第二十一条…関係）」のような関連条文列挙)。
RELATED_ARTICLE_TAGS = {"RelatedArticleNum"}

# 完全に無視するタグ(TOC・表示用の項番号ラベル・書式属性用の空要素など)。
IGNORED_TAGS = {
    "TOC",
    "TOCLabel",
    "TOCChapter",
    "TOCSection",
    "TOCSubsection",
    "TOCDivision",
    "TOCArticle",
    "TOCSupplProvision",
    "ParagraphNum",
    "ArticleRange",
}
