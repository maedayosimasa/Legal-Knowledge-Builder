# CLAUDE.md

このファイルはClaude Codeがこのリポジトリで作業する際のガイド。

## 応答言語

このリポジトリで作業する際は、日本語で応答すること。

## プロジェクト概要

Legal Knowledge Builder — 建築関連法(建築基準法・建築士法・都市計画法・消防法など)のe-Gov法令XMLを解析し、`knowledge/`配下にKnowledge Package(Tree/Reference/Rule/Ontology/Vector/Graph)を構築するパイプライン。[`bim-aiagent01`](../bim-aiagent01)(建築設計施工BIM AIエージェント)は`knowledge/`を読むだけの疎結合構成にする。本リポジトリはbim-aiagent01とは別git管理。

## 設計方針

- **Builderは工場、Knowledge Packageが製品**。`knowledge/`配下の各サブディレクトリ(`legal_tree/reference_graph/rule_graph/ontology/vector_index/graph_index/metadata/validation/version`)がAIエージェント側の唯一の入力になる。パイプライン内部の実装が変わっても`knowledge/`のスキーマが安定していればエージェント側への影響はない。
- **LLM不使用(現状)**。Ontology Builder / Rule Builderは正規表現・構造パターンマッチのみで実装している(2026-08時点の方針)。抽出漏れ・誤抽出はconfidenceスコアで表現し、将来LLM層を追加できる設計(各builderの入出力はプレーンなpydanticモデル)にしてある。
- **DB接続は任意**。PostgreSQL/Neo4j/pgvectorは`docker-compose.yml`で定義しているが、未接続でも`knowledge/`へのファイル出力は必ず完走する(`storage/postgres.py`・`storage/neo4j_writer.py`・`storage/pgvector_writer.py`は接続失敗を警告ログにして処理を継続する)。
- **`knowledge/`だけが正データ、DBは常に復元可能な派生データ**(2026-08-09、`load`コマンド追加時に明文化)。PostgreSQL/pgvector/Neo4jの中身は`knowledge/`の別形態にすぎない(pgvectorの埋め込み=`vector_index/`のChromaDBと同一、PostgreSQLの構造化データ=`legal_tree/`等のJSONと同一、Neo4jのグラフ=`graph_index/graph.json`と同一)。そのため専用のダンプファイルは持たず、`legal-knowledge-builder load`が`knowledge/`のファイルだけから3つのDBを再構築する(XML原本の再解析も埋め込みモデルの再計算も不要、`package/loader.py`参照)。`knowledge/`フォルダをコピーするだけで別環境に持ち出せる。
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
uv run legal-knowledge-builder load                 # knowledge/のファイルだけからPostgreSQL/pgvector/Neo4jを復元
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
- `storage/`: `embeddings.py`(チャンク構築+埋め込み計算を共通化する層。`EmbeddingModel`と`compute_embedded_chunks()`。埋め込み計算は重いのでChromaDB/pgvectorの両方でこの1回分の結果を使い回す。チャンク化・見出し生成の詳細は下記「チャンク化と見出し(citation)の設計」参照)、`postgres.py`(SQLAlchemy、laws/tree_nodes/reference_edges/rules)、`pgvector_writer.py`(PostgreSQLへの追加ベクトルインデックス、任意。下記「pgvector(任意)」参照)、`neo4j_writer.py`(公式driver)、`vector_index.py`(ChromaDB PersistentClient、既定の検索先・DBサーバー不要)、`graph_index.py`(NetworkXでcontainment+reference+ontologyを統合しnode-link JSON/GraphMLに出力)。
- `package/`: `builder.py`が上記すべての出力を検証し`knowledge/metadata/manifest.json`と`knowledge/version/vX.Y.Z/`スナップショットを生成する(build時、書き込み側)。`loader.py`はその逆方向(`knowledge/`のファイル→build時と同じ形のPython値)で、`cli.py`の`load`コマンドが使う(読み込み側)。`PackageLoader.load_embedded_chunks()`は`vector_index/`のChromaDBから埋め込みをそのまま`collection.get(include=["embeddings",...])`で読み出す(埋め込みモデルは一切ロードしない)。
- `api/`: `knowledge/`をビルド後に読み取り専用で公開するFastAPIサービス(`app.py`)とそのデータ読み込み層(`store.py`)。Builderパイプラインとは完全に別プロセスで動く(`cli.py`の`serve`コマンド)。bim-aiagent01側は`backend/src/backend/legal_mcp/client.py`からこのAPIをHTTPで呼ぶだけで、埋め込みモデル等の重い依存を持ち込まない(`archicad_mcp`と同じ「別サービス+HTTPクライアント」構成)。エンドポイント: `/health` `/laws` `/search`(`backend=chroma|pgvector`) `/article` `/tree/{law_id}` `/rules` `/reference` `/graph/neighbors`(下記参照)。

### チャンク化と見出し(citation)の設計(2026-08-10改修)

`format_citation()`(`storage/embeddings.py`)は「祖先に条(Article)があるか」で見出しを組み立てるが、別表(`AppdxTable`)・附則(`SupplProvision`)はいずれも`LawBody`直下の要素で条の子ではないため、素朴に実装すると見出しが壊れる。優先順位は **条 → 附則 → 別表 → (どれでもなければ法令名のみ)**。附則配下は`SupplProvisionLabel`(「附則」)を明示し、「建築基準法 第1項」のように本則の条文であるかのような誤表示を避ける。別表配下は`AppdxTable`の`title`(別表第一等)+`caption`(関連条文)を使う。

別表のセル(`TableColumn`)は単体でチャンク化しない。「二百平方メートル以上」のようなセル単体では何の基準か分からないため、`TableRow`単位でその行の全列を` | `連結し、さらに表の先頭行(見出し行であることが多い)を「見出し: 」として文脈添付する(`_table_row_chunks()`)。この結果、埋め込み対象は`TableColumn`13,235件から`TableRow`3,629件に集約される(セルの個別ルール抽出自体はrule_builderが引き続き`TableColumn`単位で行うため影響しない)。

`TextChunk`/`EmbeddedChunk`は`text`(citation+本文、埋め込み対象)とは別に`body`(本文のみ)を持つ。`TableRow`チャンクは自分自身の`.text`を持たない(子の`TableColumn`が持つ)ため、検索結果の表示には木構造から`node.text`を再取得するのではなく、埋め込み時に確定した`body`をChromaDBのmetadata・pgvectorの列にそのまま保存し、そこから返す(`api/store.py`の`search()`/`search_pgvector()`)。

### GraphRAG(`/graph/neighbors`、2026-08-10追加)

`graph_index/graph.json`(containment+reference_graph+ontologyを統合したグラフ)は以前から構築していたが、検索APIのどのエンドポイントからも参照されておらず、実質未使用だった。`KnowledgeStore.graph_neighbors(node_id, depth, edge_types)`が`networkx`をロードし、起点ノードから指定ホップ数まで入次・出次の両方向を幅優先探索する(`edge_types`で`contains`/`reference`/`mentions`/`isA`/`partOf`を絞り込み可能)。ある条文の根拠条文・引用元・関連概念を一度に把握できる(実データで19MBのgraph.jsonを0.3秒程度でロード・探索できることを確認済み)。

### pgvector(任意)

ChromaDBを置き換えるものではなく、既存のPostgreSQL(`storage/postgres.py`)に埋め込みも書き込む追加オプション(2026-08-09追加)。構造化データ(ルール・引用関係)とベクトルを同じDBでJOINしたい場合向け。

- `docker-compose.yml`のpostgresサービスは`pgvector/pgvector:pg16`イメージを使う(公式`postgres:16`にはvector拡張が無いため)。`PgVectorWriter.connect()`が`CREATE EXTENSION IF NOT EXISTS vector`を実行する。
- 埋め込み次元は`pgvector_writer.py`の`EMBEDDING_DIMENSION = 768`に**ハードコード**している(`intfloat/multilingual-e5-base`の次元数)。埋め込みモデルを変更する場合はここも合わせて変更し、テーブルを作り直す必要がある。
- `pipeline.py`は埋め込みを1回だけ計算(`compute_embedded_chunks()`)し、ChromaDB(`VectorIndexWriter.write_chunks()`)とpgvector(`PgVectorWriter.write_chunks()`、`use_db=True`かつ接続できた場合のみ)の両方に同じ結果を書き込む。
- `/search`は既定で`backend=chroma`(常に使える)。`backend=pgvector`を明示した場合のみPostgreSQLへ接続し、失敗時はChromaDBへの自動フォールバックはせず`503`を返す(呼び出し元に選択させる機能なので失敗を隠さない設計)。
- `build all`時に(`use_db=True`かつ接続できれば)自動でpgvectorへも書き込まれるが、`legal-knowledge-builder load`で`knowledge/`のファイルから後追いで投入することもできる(`package/loader.py`の`load_embedded_chunks()`がChromaDBから埋め込みを読み出すので埋め込みモデルは不要)。

### `serve`のコンテナ化(2026-08-14追加)

これまで検索API(`uv run legal-knowledge-builder serve`)自体はコンテナ化されておらず、`docker-compose.yml`はpostgres/neo4j(いずれも任意)のみを定義していた。bim-aiagent01をAWS EC2へデプロイする検討(2つのプロジェクトを1台のEC2に同居させる案)の一環として、`serve`用の`Dockerfile`と`docker-compose.yml`への`legal-knowledge-builder`サービスを追加した。

- `Dockerfile`: bim-aiagent01の`backend/Dockerfile`と同じ最小構成(`python:3.12-slim` + `uv sync`)。`CMD`は`uv run legal-knowledge-builder serve --host 0.0.0.0`(既定の`127.0.0.1`のままだとコンテナ外からアクセスできないため)。`/health`エンドポイントを使った`HEALTHCHECK`を追加した。
- `.dockerignore`: `knowledge/`(Knowledge Package)と`data/source_xml/`(OneDrive依存のingest元データ)をビルドコンテキストから除外している。**`knowledge/`は`.gitignore`済みでOneDrive上のWindowsパスに依存するingestパイプラインでしか生成できず、EC2上のLinuxコンテナでは再生成できない**(このリポジトリの成果物の中で唯一「消えたら復元不可能」なデータ)。そのためイメージに焼き込まず、`docker-compose.yml`の`legal-knowledge-builder`サービスで`./knowledge:/app/knowledge`としてホスト側ディレクトリをbind mountする運用にした(デプロイ先(EC2等)には、WSL側で`build all`済みの`knowledge/`をあらかじめ`rsync`/`scp`等で転送しておく必要がある)。この方式ならknowledge/を更新するたびにDockerイメージを再ビルドする必要がない(ディレクトリを同期し直すだけでコンテナに反映される)。
- `legal-knowledge-builder`サービスにはpostgres/neo4j用の環境変数を渡していない。`/search`等の既定の検索経路(`backend=chroma`)はファイルベースのChromaDB PersistentClientのみで完結しpostgres/neo4jへは接続しないこと、加えて`.env.example`の`POSTGRES_HOST`等はホストで直接`uv run`するCLI(ingest/build)がdocker-composeのpostgres/neo4jへポートマッピング越しに繋ぐ用途の値(`POSTGRES_HOST=localhost`)を前提にしており、これをそのまま`legal-knowledge-builder`コンテナへ渡すと「コンテナ内から見たlocalhost」(自分自身)を指してしまい接続できない、という2つの理由による。postgres/neo4jへの書き込みが必要な処理(`build`/`ingest`)は引き続きホスト側から`uv run`する運用を前提とする。
- 実際のビルド・起動確認はこの開発環境からはDocker CLIが使えず(WSL側にDocker統合が無効)行えていない。EC2デプロイ時に`docker compose build legal-knowledge-builder && docker compose up legal-knowledge-builder`で疎通確認が必要。
- bim-aiagent01との連携方法(共有ネットワーク経由での接続、docker-compose.ymlの統合可否の検討)は`bim-aiagent01`リポジトリ側の`deployment/`(新規、EC2デプロイ専用の第3のディレクトリ)を参照。

### メタデータ拡張(2026-08-10改修: source_url/is_repealed/DELEGATES_TO/Modality拡張/CategoricalCondition)

ユーザー提案の5層メタデータ構成(①資料②構造③意味④BIM対応⑤検索)と現状実装を比較した結果に基づく追加。DBは接続不要、ネットワーク接続も不要(すべてXML本文の解析かlaw_idからの決定的な文字列生成のみ)。

- **`LawMetadata.source_url`**: `https://laws.e-gov.go.jp/law/{law_id}`をlaw_idから決定的に生成。法令の「施行中/廃止」ステータスは、そもそもe-Govの現行法令XMLデータセット自体が施行中の法令のみを配布しているため、法令単位のstatusフィールドとしては意味を持たない(常にin_forceになるだけ)。代わりに実データで検証できた**条・項単位の「削除」欠番**(本文が正確に「削除」のみの条項、実データで15件)を`TreeNode.is_repealed`として検出する方が有意な信号になる(`tree_builder/builder.py`)。
- **`ReferenceType.DELEGATES_TO`**: 「政令で定める」「省令で定める」「規則で定める」のように条番号を伴わない下位法令への委任表現(実データで1,553件)。委任先は本文に書かれていないため、`parent_law_title_hint`の逆引き(この法令を親とする下位法令をLawType別に集計、`pipeline.py`の`delegate_targets_by_parent`)で一意に絞り込めた場合のみ`to_law_id`を解決する(候補0件または複数件の場合は`resolved=False`。実データでの解決率は256/1553=16.5%で、大半は候補が複数ある法令カテゴリ(施行令・施行規則が両方存在する等)か、委任先が本データセットに含まれない場合)。
- **`Modality`拡張**: 従来のobligation/prohibition/permission/exception/definitionの5種に、実データで検証した上で**PENALTY(罰金/懲役)・EXEMPTION(適用しない、EXCEPTIONとは異なり規定全体の適用除外)・RELAXATION(緩和)・SCOPE(適用範囲・準用)・CALCULATION(算定する/計算する等、数式定義の目印)**を追加(いずれも追加前はmodality=Noneだった条項が大半、実データで各16〜147件)。`_MODALITY_PATTERNS`の判定順序はこれらの具体的なマーカーを一般的なOBLIGATION/PERMISSIONより先に置く(例:「緩和することができる」は`することができる`ではなくRELAXATIONとして判定されるべきため)。
- **`CategoricalCondition`**: 数値条件(`NumericCondition`)では表現できない、Ontology概念(建築物/開発行為等、`seed_concepts.py`の38概念)の限定・除外条件(「特定木造建築物に限る」「用途変更をする建築物を除く」)。自由文の列挙(「A、B又はC」)を汎用的に抽出しようとすると誤検出が多く(引用条文リストの誤爆等)実用に耐えなかったため、既存のOntology語彙(label/alias)に限定してマッチさせる設計にした(`rule_builder/builder.py`の`_build_categorical_term_map`/`_extract_categorical_conditions`、実データで75件)。

### BIM対応Metadata(2026-08-10追加: `ConceptNode.bim_mapping`)

ユーザー提案の④BIM対応Metadataに対応する最初の実装。着手前にExplore agentで`bim-aiagent01`の実コード・実SQLite(`bim_cache.db`、実案件データ)を調査し、以下を確認した上で設計した:

- **Entity語彙に独自enumは無い**。Archicad Tapir APIの`type`文字列をそのまま素通しする設計(`archicad_mcp/tapir.py`)。実データでは`Room`は1件も存在せず(`Zone`のみ)、`Stair`はTapirが詳細を返さない(bboxのみ、実データ2件)。
- **単位の不整合**: ジオメトリ座標はmm統一だが、`archicad_details.width/height`(ドア幅等)はメートルのまま変換されず、単位を示すフィールドも無い。
- **関係語彙はadjacent/connectsの2種のみ**(`graph/relation_rules.py`)。`contains`/`opens_to`等は存在しない。
- 唯一の一貫したID体系は`guid`。
- `engine/code_engine.py`が採光比(1/7)とドア幅(0.8m)の2チェックを「定数+比較+免責文言」で実装済み(法的適合保証ではない参考値)。

この実態を踏まえ、ユーザー提案にあった「Canonical BIM Concept→Archicad/IFC/Revit複数実装へのMapping Layer」は、bim-aiagent01がArchicad以外を一切扱っていない現時点では時期尚早と判断し、**bim-aiagent01の実語彙に直接マッピングする縮小版**で実装した(ユーザー確認済み)。`models/ontology.py`の`BimMapping`/`BimPropertyRequirement`が`ConceptNode.bim_mapping`として保持する。

- `bim_entity_types`はbim-aiagent01が実際に使うtype文字列をそのまま使う(独自リネームしない)。
- 38概念のうち、物理的なBIM要素に対応するもの(`opening`/`daylighting`/`stairs`/`barrier_free`/`floor_area`)だけに付与し、手続き・地域地区概念(建築確認・用途地域等)には付与しない(該当するBIM要素が存在しないため、force-fitしない)。
- `daylighting`は`relation_dependent=True`(Room/Zone-Windowの`adjacent`関係が必要)。これは`code_engine.py`の`check_daylighting()`と同じ構造。
- 各`notes`にbim-aiagent01側の実装上の制約(単位・実データの有無等)を明記する。

## テストのパターン

`tests/fixtures/`に実XMLから抜粋した小さなサンプル(例: 建築基準法第四十三条)を置き、各stageのunit testで使う。`tests/test_pipeline_integration.py`は縮小サンプルで全ステージを通しで実行し、`knowledge/`相当の出力構造が生成されることを確認する。

## 既知の制約

- 消防法のソースフォルダ(OneDrive)は同期状態によって読み取りエラーになることがある。`ingest_source.py`は読めないフォルダを警告してスキップし、パイプライン全体は止めない。
- VectorRAGの埋め込みモデル(`intfloat/multilingual-e5-base`)は初回実行時にHugging Faceからダウンロードが必要(ネットワーク接続前提)。オフライン環境では`build all --skip-vector-index`で回避できる。
- Rule Builderは正規表現ベースのため、複雑な条文(ただし書きの入れ子・別表参照を伴う数値基準など)では抽出漏れ・誤抽出があり得る。`confidence`フィールドと`validation/`のレポートで品質を可視化する方針とし、法的な適合保証はしない(bim-aiagent01の`code_engine.py`と同様、参考値である旨を明示する)。
- Reference Builderの`GENERIC_LAW_RE`(未取込法令名の検出)は、法令名の直前に読点・句点・かっこ・「又は」等の境界が無い場合(例:「…において準用する同法」のような動詞・助詞に直接続く場合)、まれに直前の語句を法令名に巻き込むことがある。この場合も`ref_type=EXTERNAL_LAW`かつ`resolved=False`にはなる(現在の法令自身への誤った内部引用にはならない)ため実害は限定的だが、`to_law_title`の表示文字列が不正確になることがある。"同法"/"同令"等は`SAME_LAW_RE`で個別に検出しており、この問題の影響を受けるのは主に未取込法令への言及。
