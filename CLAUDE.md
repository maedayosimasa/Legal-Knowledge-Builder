# CLAUDE.md

このファイルはClaude Codeがこのリポジトリで作業する際のガイド。

## 応答言語

このリポジトリで作業する際は、日本語で応答すること。

## プロジェクト概要

Legal Knowledge Builder — 建築関連法(建築基準法・建築士法・都市計画法・消防法など)のe-Gov法令XMLを解析し、`knowledge/`配下にKnowledge Package(Tree/Reference/Rule/Ontology/Vector/Graph)を構築するパイプライン。[`bim-aiagent01`](../bim-aiagent01)(建築設計施工BIM AIエージェント)は`knowledge/`を読むだけの疎結合構成にする。本リポジトリはbim-aiagent01とは別git管理。

## 設計方針

- **Builderは工場、Knowledge Packageが製品**。`knowledge/`配下の各サブディレクトリ(`legal_tree/reference_graph/rule_graph/ontology/vector_index/graph_index/metadata/validation/version`)がAIエージェント側の唯一の入力になる。パイプライン内部の実装が変わっても`knowledge/`のスキーマが安定していればエージェント側への影響はない。
- **LLM不使用(現状)**。Ontology Builder / Rule Builderは正規表現・構造パターンマッチのみで実装している(2026-08時点の方針)。抽出漏れ・誤抽出はconfidenceスコアで表現し、将来LLM層を追加できる設計(各builderの入出力はプレーンなpydanticモデル)にしてある。
- **DB接続は任意**。PostgreSQL/Neo4jは`docker-compose.yml`で定義しているが、未接続でも`knowledge/`へのファイル出力は必ず完走する(`storage/postgres.py`・`storage/neo4j_writer.py`は接続失敗を警告ログにして処理を継続する)。
- **法令追加はコード変更不要**。`scripts/ingest_source.py`が読み取るソースフォルダに新しい法令カテゴリ(例: 省エネ法・条例)のe-Gov XMLを追加し、`build all`を再実行するだけで`knowledge/`に取り込まれる想定(e-Gov標準法令XML形式である前提)。

## e-Gov XMLの構造(調査済み)

- ルート`<Law Lang Era Year Num LawType>` → `<LawBody>` → `<LawTitle>` / `<TOC>` / `<MainProvision>`(`Chapter>Section>Article>Paragraph>Item>Subitem1>Subitem2>Subitem3`)/ `<AppdxTable>`(`TableStruct>Table>TableRow>TableColumn`、別表)/ `<SupplProvision>`(附則)。
- ファイル名は`{lawId}_{yyyymmdd}_{amendId}.xml`(e-Gov命名規則)。`yyyymmdd`はそのXMLが表す時点(施行日ではなく取得基準日)、`amendId`は直近改正法令のID。Metadata Builderの主要情報源。
- **条文間の引用(第◯条第◯項第◯号・前条・同項など)は構造化タグではなく本文の自由文中の日本語表現**。Reference Builderは正規表現+自前の漢数字⇔算用数字変換(`reference_builder/patterns.py`の`kanji_to_int()`。外部ライブラリ`kanjize`は使っていない、条文番号特有の記法を自前実装した方が確実だった)でこれを解決する。e-Gov XMLに`<Xref>`のような参照タグは存在しない(実データで確認済み)。

## コマンド

```bash
uv sync
uv run legal-knowledge-builder ingest              # OneDriveソース → data/source_xml/
uv run legal-knowledge-builder build all            # 全ステージ実行 → knowledge/
uv run legal-knowledge-builder build all --no-db    # DB書き込みをスキップ
uv run legal-knowledge-builder serve --port 8100    # knowledge/を読み取り専用で公開する検索API(bim-aiagent01連携)
uv run pytest -q
```

## アーキテクチャ (`src/legal_knowledge_builder/`)

`pipeline.py`が`parser → tree_builder → metadata_builder → reference_builder → ontology_builder → rule_builder → validation → storage(postgres/pgvector/neo4j/vector_index/graph_index) → package`の順にステージを実行するオーケストレータ。各ステージはディレクトリで分離され、入出力は`models/`のpydanticモデルで固定されている。

- `parser/`: `lxml`でe-Gov XMLを`LawXmlDocument`(要素ツリー+ファイル名由来のメタ情報)に変換。`law_schema.py`にタグ分類定数、`xml_parser.py`の`element_text()`が振り仮名(`Ruby`/`Rt`)を除いたテキスト抽出を担う。
- `tree_builder/`: `LawXmlDocument` → 階層`LawTree`(安定node_id付き)。`navigate.py`が祖先/兄弟探索・Num引きのヘルパーを提供(Reference Builder等から利用)。
- `metadata_builder/`: ファイル名+`<Law>`属性 → `LawMetadata`(法令種別・公布日・時点日付・親子法令関係)。
- `reference_builder/`: `patterns.py`の正規表現で条文引用を検出し、`LawTree`のnode_idに解決。未解決参照は`unresolved`フラグ付きで保持。「法令名（法令番号）第◯条」の注記付き引用、「同法/同令」、施行令・施行規則特有の「単独の「法」＝親法令の略称」慣習にも対応。
- `ontology_builder/`: 構造由来のクラス階層 + 建築法規シード概念辞書(`seed_concepts.py`: 建築物/敷地/道路/容積率/建蔽率/防火地域等)によるキーワードgrounding。
- `rule_builder/`: `numeric_patterns.py`で数値(漢数字含む)+単位+比較演算子、義務/禁止/例外の言い回しを抽出し、confidence付き`Rule`を生成。
- `validation/`: 構造整合性・参照整合性・ルール妥当性のチェックと、時点日付ベースの差分(diff)。
- `storage/`: `embeddings.py`(チャンク構築+埋め込み計算を共通化する層。`EmbeddingModel`と`compute_embedded_chunks()`。埋め込み計算は重いのでChromaDB/pgvectorの両方でこの1回分の結果を使い回す)、`postgres.py`(SQLAlchemy、laws/tree_nodes/reference_edges/rules)、`pgvector_writer.py`(PostgreSQLへの追加ベクトルインデックス、任意。下記「pgvector(任意)」参照)、`neo4j_writer.py`(公式driver)、`vector_index.py`(ChromaDB PersistentClient、既定の検索先・DBサーバー不要)、`graph_index.py`(NetworkXでcontainment+reference+ontologyを統合しnode-link JSON/GraphMLに出力)。
- `package/`: 上記すべての出力を検証し、`knowledge/metadata/manifest.json`と`knowledge/version/vX.Y.Z/`スナップショットを生成して完了とする。
- `api/`: `knowledge/`をビルド後に読み取り専用で公開するFastAPIサービス(`app.py`)とそのデータ読み込み層(`store.py`)。Builderパイプラインとは完全に別プロセスで動く(`cli.py`の`serve`コマンド)。bim-aiagent01側は`backend/src/backend/legal_mcp/client.py`からこのAPIをHTTPで呼ぶだけで、埋め込みモデル等の重い依存を持ち込まない(`archicad_mcp`と同じ「別サービス+HTTPクライアント」構成)。エンドポイント: `/health` `/laws` `/search`(`backend=chroma|pgvector`) `/article` `/tree/{law_id}` `/rules` `/reference`。

### pgvector(任意)

ChromaDBを置き換えるものではなく、既存のPostgreSQL(`storage/postgres.py`)に埋め込みも書き込む追加オプション(2026-08-09追加)。構造化データ(ルール・引用関係)とベクトルを同じDBでJOINしたい場合向け。

- `docker-compose.yml`のpostgresサービスは`pgvector/pgvector:pg16`イメージを使う(公式`postgres:16`にはvector拡張が無いため)。`PgVectorWriter.connect()`が`CREATE EXTENSION IF NOT EXISTS vector`を実行する。
- 埋め込み次元は`pgvector_writer.py`の`EMBEDDING_DIMENSION = 768`に**ハードコード**している(`intfloat/multilingual-e5-base`の次元数)。埋め込みモデルを変更する場合はここも合わせて変更し、テーブルを作り直す必要がある。
- `pipeline.py`は埋め込みを1回だけ計算(`compute_embedded_chunks()`)し、ChromaDB(`VectorIndexWriter.write_chunks()`)とpgvector(`PgVectorWriter.write_chunks()`、`use_db=True`かつ接続できた場合のみ)の両方に同じ結果を書き込む。
- `/search`は既定で`backend=chroma`(常に使える)。`backend=pgvector`を明示した場合のみPostgreSQLへ接続し、失敗時はChromaDBへの自動フォールバックはせず`503`を返す(呼び出し元に選択させる機能なので失敗を隠さない設計)。

## テストのパターン

`tests/fixtures/`に実XMLから抜粋した小さなサンプル(例: 建築基準法第四十三条)を置き、各stageのunit testで使う。`tests/test_pipeline_integration.py`は縮小サンプルで全ステージを通しで実行し、`knowledge/`相当の出力構造が生成されることを確認する。

## 既知の制約

- 消防法のソースフォルダ(OneDrive)は同期状態によって読み取りエラーになることがある。`ingest_source.py`は読めないフォルダを警告してスキップし、パイプライン全体は止めない。
- VectorRAGの埋め込みモデル(`intfloat/multilingual-e5-base`)は初回実行時にHugging Faceからダウンロードが必要(ネットワーク接続前提)。オフライン環境では`build all --skip-vector-index`で回避できる。
- Rule Builderは正規表現ベースのため、複雑な条文(ただし書きの入れ子・別表参照を伴う数値基準など)では抽出漏れ・誤抽出があり得る。`confidence`フィールドと`validation/`のレポートで品質を可視化する方針とし、法的な適合保証はしない(bim-aiagent01の`code_engine.py`と同様、参考値である旨を明示する)。
- Reference Builderの`GENERIC_LAW_RE`(未取込法令名の検出)は、法令名の直前に読点・句点・かっこ・「又は」等の境界が無い場合(例:「…において準用する同法」のような動詞・助詞に直接続く場合)、まれに直前の語句を法令名に巻き込むことがある。この場合も`ref_type=EXTERNAL_LAW`かつ`resolved=False`にはなる(現在の法令自身への誤った内部引用にはならない)ため実害は限定的だが、`to_law_title`の表示文字列が不正確になることがある。"同法"/"同令"等は`SAME_LAW_RE`で個別に検出しており、この問題の影響を受けるのは主に未取込法令への言及。
