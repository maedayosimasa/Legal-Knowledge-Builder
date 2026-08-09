"""Legal Knowledge Builder CLI(typer)。"""

from __future__ import annotations

import logging
from pathlib import Path

import typer

from legal_knowledge_builder.config import DATA_SOURCE_XML_DIR, KNOWLEDGE_DIR

app = typer.Typer(help="Legal Knowledge Builder — e-Gov法令XMLからKnowledge Packageを構築するCLI")
build_app = typer.Typer(help="Knowledge Packageのビルド")
app.add_typer(build_app, name="build")


def _setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


@app.command()
def ingest(
    source: Path = typer.Option(None, help="e-Gov XML取得元フォルダ(未指定時はLKB_SOURCE_DIR環境変数、それも無ければ既定値)"),
    dest: Path = typer.Option(DATA_SOURCE_XML_DIR, help="取り込み先フォルダ"),
) -> None:
    """OneDriveのソースXMLを data/source_xml/ に取り込む。"""
    _setup_logging()
    from legal_knowledge_builder.ingest import DEFAULT_SOURCE_DIR, ingest as run_ingest

    result = run_ingest(source or DEFAULT_SOURCE_DIR, dest)
    typer.echo(result.summary())


@build_app.command("all")
def build_all(
    category: str = typer.Option(None, help="カテゴリ名でフィルタ(例: 建築基準法)、未指定時は全カテゴリ"),
    no_db: bool = typer.Option(False, "--no-db", help="PostgreSQL/Neo4jへの書き込みをスキップする"),
    skip_vector_index: bool = typer.Option(
        False, "--skip-vector-index", help="VectorRAGインデックス構築をスキップする(埋め込みモデルをDLできない場合等)"
    ),
) -> None:
    """パイプライン全体を実行し、knowledge/ を構築する。"""
    _setup_logging()
    from legal_knowledge_builder.pipeline import run_pipeline

    manifest = run_pipeline(category=category, use_db=not no_db, skip_vector_index=skip_vector_index)
    typer.echo(
        f"Knowledge Package構築完了: 法令{manifest['law_count']}件 "
        f"ノード{manifest['node_count']}件 参照{manifest['reference_count']}件"
        f"(未解決{manifest['unresolved_reference_count']}件) ルール{manifest['rule_count']}件"
    )
    typer.echo(f"出力先: {KNOWLEDGE_DIR}")


@app.command()
def load(
    no_postgres: bool = typer.Option(False, "--no-postgres", help="PostgreSQLへの投入をスキップする"),
    no_pgvector: bool = typer.Option(False, "--no-pgvector", help="pgvectorへの投入をスキップする"),
    no_neo4j: bool = typer.Option(False, "--no-neo4j", help="Neo4jへの投入をスキップする"),
) -> None:
    """knowledge/ のファイルだけからPostgreSQL/pgvector/Neo4jを復元する。

    XML原本の再解析も埋め込みモデルの再計算も行わない(pgvectorの埋め込みは
    vector_index/のChromaDBから直接読み出す)。build allとは独立して、
    knowledge/フォルダを別環境にコピーした後などに使う。
    """
    _setup_logging()
    from legal_knowledge_builder.config import SETTINGS
    from legal_knowledge_builder.package.loader import PackageLoader
    from legal_knowledge_builder.storage.neo4j_writer import Neo4jWriter
    from legal_knowledge_builder.storage.pgvector_writer import PgVectorWriter
    from legal_knowledge_builder.storage.postgres import PostgresWriter

    loader = PackageLoader(KNOWLEDGE_DIR)
    if not loader.is_built():
        typer.echo(f"knowledge/ が未ビルドです。先に `build all` を実行してください: {KNOWLEDGE_DIR}")
        raise typer.Exit(code=1)

    metadata_by_law_id = loader.load_metadata()
    trees = loader.load_trees()
    references_by_law = loader.load_references()
    rules = loader.load_rules()
    typer.echo(f"knowledge/ から読み込み完了: 法令{len(metadata_by_law_id)}件")

    if not no_postgres:
        pg_writer = PostgresWriter(SETTINGS.postgres_url)
        if pg_writer.connect() and pg_writer.write(metadata_by_law_id, trees, references_by_law, rules):
            typer.echo("PostgreSQLへの投入完了")

    if not no_pgvector:
        chunks = loader.load_embedded_chunks()
        if chunks:
            pgvector_writer = PgVectorWriter(SETTINGS.postgres_url)
            if pgvector_writer.connect() and pgvector_writer.write_chunks(chunks):
                typer.echo(f"pgvectorへの投入完了({len(chunks)}件)")
        else:
            typer.echo("vector_index/に埋め込みが見つからないため、pgvectorへの投入をスキップしました")

    if not no_neo4j:
        ontology = loader.load_ontology()
        neo4j_writer = Neo4jWriter(SETTINGS.neo4j_uri, SETTINGS.neo4j_user, SETTINGS.neo4j_password)
        if neo4j_writer.connect():
            if neo4j_writer.write(metadata_by_law_id, trees, references_by_law, ontology):
                typer.echo("Neo4jへの投入完了")
            neo4j_writer.close()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="バインドするホスト(bim-aiagent01等の他プロセスから呼ぶ場合は0.0.0.0)"),
    port: int = typer.Option(8100, help="ポート番号"),
    reload: bool = typer.Option(False, help="開発用の自動リロード"),
) -> None:
    """knowledge/ を読み取り専用で公開する検索APIを起動する(build all実行後に使う)。"""
    _setup_logging()
    import uvicorn

    uvicorn.run("legal_knowledge_builder.api.app:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
