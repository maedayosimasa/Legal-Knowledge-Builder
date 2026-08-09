"""PostgreSQL書き込み(任意)。

接続できない場合は警告ログを出してスキップし、呼び出し元(pipeline.py)の
処理は継続する。書き込みは全削除→再投入方式(bim-aiagent01の運用方針に合わせた、
ビルドのたびに最新状態へ揃えるシンプルな方式)。
"""

from __future__ import annotations

import logging

from sqlalchemy import JSON, Float, ForeignKey, String, Text, create_engine, delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from legal_knowledge_builder.models.metadata import LawMetadata
from legal_knowledge_builder.models.reference import ReferenceEdge
from legal_knowledge_builder.models.rule import Rule
from legal_knowledge_builder.models.tree import LawTree

logger = logging.getLogger("legal_knowledge_builder.storage.postgres")


class Base(DeclarativeBase):
    pass


class LawRow(Base):
    __tablename__ = "laws"

    law_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    amend_id: Mapped[str | None] = mapped_column(String(64))
    as_of_date: Mapped[str] = mapped_column(String(16))
    law_num: Mapped[str | None] = mapped_column(Text)
    law_title: Mapped[str] = mapped_column(Text)
    law_title_kana: Mapped[str | None] = mapped_column(Text)
    abbrev: Mapped[str | None] = mapped_column(Text)
    law_type: Mapped[str] = mapped_column(String(32))
    era: Mapped[str | None] = mapped_column(String(16))
    year: Mapped[int | None]
    promulgate_month: Mapped[int | None]
    promulgate_day: Mapped[int | None]
    category: Mapped[str] = mapped_column(String(64))
    source_file: Mapped[str] = mapped_column(Text)
    parent_law_title_hint: Mapped[str | None] = mapped_column(Text)


class TreeNodeRow(Base):
    __tablename__ = "tree_nodes"

    node_id: Mapped[str] = mapped_column(String(512), primary_key=True)
    law_id: Mapped[str] = mapped_column(String(64), ForeignKey("laws.law_id"), index=True)
    node_type: Mapped[str] = mapped_column(String(32))
    num: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(String(512), index=True)
    order_index: Mapped[int]


class ReferenceEdgeRow(Base):
    __tablename__ = "reference_edges"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    from_node_id: Mapped[str] = mapped_column(String(512), index=True)
    to_node_id: Mapped[str | None] = mapped_column(String(512), index=True)
    to_law_id: Mapped[str | None] = mapped_column(String(64))
    to_law_title: Mapped[str | None] = mapped_column(Text)
    ref_type: Mapped[str] = mapped_column(String(32))
    raw_text: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool]
    unresolved_reason: Mapped[str | None] = mapped_column(Text)


class RuleRow(Base):
    __tablename__ = "rules"

    rule_id: Mapped[str] = mapped_column(String(512), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(512), index=True)
    law_id: Mapped[str] = mapped_column(String(64), index=True)
    raw_sentence: Mapped[str] = mapped_column(Text)
    modality: Mapped[str | None] = mapped_column(String(32))
    conditions: Mapped[list] = mapped_column(JSON)
    concept_ids: Mapped[list] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float)


class PostgresWriter:
    def __init__(self, url: str, connect_timeout: int = 5) -> None:
        self.url = url
        self.connect_timeout = connect_timeout
        self.engine = None

    def connect(self) -> bool:
        try:
            self.engine = create_engine(self.url, connect_args={"connect_timeout": self.connect_timeout})
            with self.engine.connect():
                pass
            Base.metadata.create_all(self.engine)
            return True
        except SQLAlchemyError as exc:
            logger.warning("PostgreSQLへ接続できないためスキップします: %s", exc)
            self.engine = None
            return False

    def write(
        self,
        metadata_by_law_id: dict[str, LawMetadata],
        trees: dict[str, LawTree],
        references_by_law: dict[str, list[ReferenceEdge]],
        rules: list[Rule],
    ) -> bool:
        if self.engine is None:
            return False
        try:
            with Session(self.engine) as session:
                session.execute(delete(RuleRow))
                session.execute(delete(ReferenceEdgeRow))
                session.execute(delete(TreeNodeRow))
                session.execute(delete(LawRow))

                for law_id, m in metadata_by_law_id.items():
                    session.add(
                        LawRow(
                            law_id=law_id,
                            amend_id=m.amend_id,
                            as_of_date=m.as_of_date,
                            law_num=m.law_num,
                            law_title=m.law_title,
                            law_title_kana=m.law_title_kana,
                            abbrev=m.abbrev,
                            law_type=m.law_type.value,
                            era=m.era,
                            year=m.year,
                            promulgate_month=m.promulgate_month,
                            promulgate_day=m.promulgate_day,
                            category=m.category,
                            source_file=m.source_file,
                            parent_law_title_hint=m.parent_law_title_hint,
                        )
                    )

                for tree in trees.values():
                    for node in tree.nodes.values():
                        session.add(
                            TreeNodeRow(
                                node_id=node.node_id,
                                law_id=node.law_id,
                                node_type=node.node_type.value,
                                num=node.num,
                                title=node.title,
                                caption=node.caption,
                                text=node.text,
                                parent_id=node.parent_id,
                                order_index=node.order,
                            )
                        )

                for edges in references_by_law.values():
                    for e in edges:
                        session.add(
                            ReferenceEdgeRow(
                                from_node_id=e.from_node_id,
                                to_node_id=e.to_node_id,
                                to_law_id=e.to_law_id,
                                to_law_title=e.to_law_title,
                                ref_type=e.ref_type.value,
                                raw_text=e.raw_text,
                                resolved=e.resolved,
                                unresolved_reason=e.unresolved_reason,
                            )
                        )

                for r in rules:
                    session.add(
                        RuleRow(
                            rule_id=r.rule_id,
                            node_id=r.node_id,
                            law_id=r.law_id,
                            raw_sentence=r.raw_sentence,
                            modality=r.modality.value if r.modality else None,
                            conditions=[c.model_dump() for c in r.conditions],
                            concept_ids=r.concept_ids,
                            confidence=r.confidence,
                        )
                    )

                session.commit()
            return True
        except SQLAlchemyError as exc:
            logger.warning("PostgreSQLへの書き込みに失敗しました: %s", exc)
            return False
