# Legal Knowledge Builder

建築設計施工BIM AIエージェント([`bim-aiagent01`](../bim-aiagent01))向けに、建築関連法(建築基準法・建築士法・都市計画法・消防法など)のe-Gov法令XMLを解析し、**Knowledge Package**(`knowledge/`)を構築するパイプライン。

```
e-Gov XML
   │
   ▼
XML Parser → Tree Builder → Reference Builder → Metadata Builder
   → Ontology Builder → Rule Builder → Validation
   → PostgreSQL / Neo4j (任意、接続できれば書き込み)
   → GraphRAG(graph_index) / VectorRAG(vector_index)
   → Knowledge Package (knowledge/)
```

`knowledge/` はこのプロジェクトの最終成果物であり、唯一の可搬な正データ。AIエージェント側はこれを**読むだけ**にする(疎結合)。PostgreSQL/pgvector/Neo4jはこの`knowledge/`から`load`コマンドでいつでも復元できる派生インデックス(下記「PostgreSQL / Neo4j / pgvector」参照)なので、`knowledge/`フォルダさえあれば完全に復元可能。

```
knowledge/
├── legal_tree/       # 法令ごとの階層構造(条/項/号/別表)JSON
├── reference_graph/  # 条文間・法令間の引用関係エッジ
├── rule_graph/       # 抽出された数値・義務/禁止ルール
├── ontology/         # 法令種別・概念(建築物/敷地/道路等)グラウンディング
├── vector_index/      # 条文チャンクのローカル埋め込みインデックス(ChromaDB)
├── graph_index/       # GraphRAG用統合グラフ(NetworkX node-link JSON + GraphML)
├── metadata/          # 法令id・公布日・法令種別・manifest
├── validation/        # 構造/参照整合性レポート、差分
└── version/           # ビルドごとのスナップショット
```

## セットアップ

```bash
uv sync
cp .env.example .env   # 必要に応じて編集
```

## 使い方

```bash
# 1. OneDriveのソースXMLを data/source_xml/ に取り込む
uv run legal-knowledge-builder ingest

# 2. パイプライン全体を実行し knowledge/ を構築する
uv run legal-knowledge-builder build all

# カテゴリを絞る場合
uv run legal-knowledge-builder build all --category 建築基準法

# PostgreSQL/Neo4jへの書き込みをスキップしてファイル出力のみ行う場合
uv run legal-knowledge-builder build all --no-db

# 埋め込みモデルをDLできない環境では VectorRAG構築だけスキップできる
uv run legal-knowledge-builder build all --skip-vector-index
```

## 検索API(bim-aiagent01連携)

`build all`実行後、`knowledge/`を読み取り専用で公開する検索APIを起動できる。bim-aiagent01はこれをHTTP経由で呼ぶだけで、Legal Knowledge Builder自体の再ビルドはbim-aiagent01の開発サイクルとは無関係に行える(`archicad-mcp`と同じ「別サービス+HTTPクライアント」構成、詳細は[`CLAUDE.md`](./CLAUDE.md)参照)。

```bash
uv run legal-knowledge-builder serve --port 8100
```

```bash
curl "http://127.0.0.1:8100/search?q=敷地が道路に接する長さの基準は?&top_k=5"
curl "http://127.0.0.1:8100/article?law_id=325AC0000000201&num=43"
curl "http://127.0.0.1:8100/laws"

# GraphRAG: ある条文から引用・被引用・関連概念を辿る(containment+reference_graph+ontologyを統合したグラフ)
curl "http://127.0.0.1:8100/graph/neighbors?node_id=325AC0000000201:Law:MP%231:Ch3:Sec2:Art43:Para1&depth=1"

# BIM対応Metadataを持つ概念一覧(bim-aiagent01のRule Engineが法令Ruleと紐付ける)
curl "http://127.0.0.1:8100/concepts?has_bim_mapping=true"
```

bim-aiagent01側は`.env`の`LEGAL_API_URL`(既定 `http://127.0.0.1:8100`)でこのAPIを参照する(backendの`legal_mcp/client.py`、フロントエンドの「法令検索」タブ)。

## PostgreSQL / Neo4j / pgvector (任意)

```bash
docker compose up -d
```

未起動・未接続でもパイプラインは警告を出して継続し、`knowledge/`へのファイル出力は必ず完走する(`storage/postgres.py` / `storage/neo4j_writer.py` 参照)。

PostgreSQLには`pgvector/pgvector:pg16`イメージ(pgvector拡張同梱)を使っている。接続できれば、ChromaDBに書き込むのと同じ埋め込みをPostgreSQLにも書き込み(`storage/pgvector_writer.py`)、`/search?backend=pgvector`で使える。**既定の検索先はあくまでChromaDB(ファイルベース、DB不要)のまま**で、pgvectorは構造化データ(ルール・引用関係)とベクトルを1つのDBでJOINしたい場合の追加オプション。

### knowledge/ からPostgreSQL/pgvector/Neo4jを復元する(`load`)

`build all`はXML原本の解析・埋め込み計算を伴う重い処理。`knowledge/`フォルダだけを別環境(本番サーバー等)にコピーした後や、DBだけ作り直したい場合は、`load`コマンドで`knowledge/`のファイルだけからPostgreSQL/pgvector/Neo4jを高速に復元できる(XML原本もHugging Faceへのネットワーク接続も不要。pgvectorの埋め込みは`vector_index/`のChromaDBから直接読み出す)。

```bash
uv run legal-knowledge-builder load
uv run legal-knowledge-builder load --no-neo4j   # 一部だけスキップも可能
```

## テスト

```bash
uv run pytest -q
```

## 詳細

アーキテクチャ・各ステージの実装方針は [`CLAUDE.md`](./CLAUDE.md) を参照。
