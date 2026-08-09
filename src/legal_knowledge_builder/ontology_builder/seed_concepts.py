"""建築法規ドメインのシード概念辞書(LLM不使用、人手で定義した固定リスト)。

Ontology Builderがこのリストのラベル/エイリアスを条文本文中でキーワード検索し、
grounding edge(concept_id ⇔ node_id)を機械的に付与する。将来的にLLMで
自動抽出したものと差し替え・併用できるよう、単純なConceptNodeの一覧として
分離してある。
"""

from __future__ import annotations

from legal_knowledge_builder.models.ontology import BimMapping, BimPropertyRequirement, ConceptNode

# bim_mappingは、bim-aiagent01の実データ調査(2026-08-10、Explore agentによる
# コード・実SQLite調査)で存在が確認できた要素・プロパティにのみ付与する。
# 38概念のうち大半(用途地域・建築確認等の手続き・地域地区概念)は対応する
# BIM要素が存在しないため付与しない(force-fitしない)。
# 詳細はCLAUDE.mdの「BIM対応Metadata」節を参照。

SEED_CONCEPTS: list[ConceptNode] = [
    ConceptNode(concept_id="building", label="建築物", aliases=["建物", "工作物"], category="対象物"),
    ConceptNode(concept_id="site", label="敷地", aliases=[], category="対象物"),
    ConceptNode(concept_id="road", label="道路", aliases=["道路の幅員"], category="対象物"),
    ConceptNode(concept_id="building_coverage_ratio", label="建蔽率", aliases=["建ぺい率"], category="規制指標"),
    ConceptNode(concept_id="floor_area_ratio", label="容積率", aliases=[], category="規制指標"),
    ConceptNode(concept_id="height_restriction", label="高さの制限", aliases=["高さ制限", "斜線制限", "日影規制"], category="規制指標"),
    ConceptNode(concept_id="building_height", label="建築物の高さ", aliases=["軒の高さ"], category="規制指標"),
    ConceptNode(
        concept_id="floor_area",
        label="床面積",
        aliases=["延べ面積"],
        category="規制指標",
        bim_mapping=BimMapping(
            bim_entity_types=["Zone"],
            geometry_required=True,
            notes=(
                "bim-aiagent01の実データにRoom型は存在せずZoneのみ(archicad_mcp/tapir.py"
                "が明示的にリネームしない設計のため)。面積はZoneのpolygon geometryから"
                "shapelyで計算する派生値であり、プロパティとして保存されてはいない"
                "(engine/room_engine.py の _room_area_m2() と同じ計算)。"
            ),
        ),
    ),
    ConceptNode(concept_id="building_area", label="建築面積", aliases=[], category="規制指標"),
    ConceptNode(concept_id="number_of_stories", label="階数", aliases=[], category="規制指標"),
    ConceptNode(concept_id="use_district", label="用途地域", aliases=[], category="地域地区"),
    ConceptNode(concept_id="city_planning_area", label="都市計画区域", aliases=["準都市計画区域"], category="地域地区"),
    ConceptNode(concept_id="fire_prevention_area", label="防火地域", aliases=[], category="地域地区"),
    ConceptNode(concept_id="semi_fire_prevention_area", label="準防火地域", aliases=[], category="地域地区"),
    ConceptNode(concept_id="district_plan", label="地区計画", aliases=[], category="地域地区"),
    ConceptNode(concept_id="fireproof_building", label="耐火建築物", aliases=[], category="防火"),
    ConceptNode(concept_id="quasi_fireproof_building", label="準耐火建築物", aliases=[], category="防火"),
    ConceptNode(concept_id="fire_compartment", label="防火区画", aliases=[], category="防火"),
    ConceptNode(concept_id="smoke_exhaust", label="排煙", aliases=["排煙設備"], category="防火"),
    ConceptNode(concept_id="fire_resistant_structure", label="耐火構造", aliases=["準耐火構造", "防火構造"], category="防火"),
    ConceptNode(
        concept_id="daylighting",
        label="採光",
        aliases=["採光有効面積"],
        category="居室性能",
        bim_mapping=BimMapping(
            bim_entity_types=["Window"],
            required_properties=[
                BimPropertyRequirement(property="width", unit="m"),
                BimPropertyRequirement(property="height", unit="m"),
            ],
            relation_dependent=True,
            geometry_required=True,
            notes=(
                "窓面積単独では判定できず、Room/Zoneとの'adjacent'関係(隣接する窓の集計)"
                "および床面積(Zoneのgeometry)との比率が必要。bim-aiagent01の"
                "engine/code_engine.py の check_daylighting() が同じ構造で実装済み"
                "(参考比率1/7、法定の採光補正係数計算ではない旨の免責付き)。"
            ),
        ),
    ),
    ConceptNode(concept_id="ventilation", label="換気", aliases=["換気設備"], category="居室性能"),
    ConceptNode(
        concept_id="opening",
        label="開口部",
        aliases=["窓その他の開口部"],
        category="居室性能",
        bim_mapping=BimMapping(
            bim_entity_types=["Door", "Window"],
            required_properties=[
                BimPropertyRequirement(property="width", unit="m"),
                BimPropertyRequirement(property="height", unit="m"),
            ],
            notes=(
                "width/height はproperties.archicad_details直下にArchicad由来のメートル値"
                "としてそのまま入っており、ジオメトリ座標(mm)とは単位系が異なる点に注意"
                "(bim-aiagent01側に単位を示すフィールドは無い)。"
            ),
        ),
    ),
    ConceptNode(concept_id="evacuation", label="避難", aliases=["避難経路", "避難階段"], category="避難"),
    ConceptNode(
        concept_id="stairs",
        label="階段",
        aliases=[],
        category="避難",
        bim_mapping=BimMapping(
            bim_entity_types=["Stair"],
            notes=(
                "Tapir APIがStairの詳細プロパティを返さない(bim-aiagent01実データでは"
                "{'error': 'Not yet supported element type'})ため、幅等の数値取得は"
                "現状不可(bounding boxからの概算のみ)。実データでも2件のみと少ない。"
            ),
        ),
    ),
    ConceptNode(concept_id="corridor", label="廊下", aliases=[], category="避難"),
    ConceptNode(concept_id="exit", label="出口", aliases=["避難口"], category="避難"),
    ConceptNode(concept_id="elevator", label="昇降機", aliases=["エレベーター"], category="設備"),
    ConceptNode(
        concept_id="barrier_free",
        label="バリアフリー",
        aliases=["移動等円滑化", "高齢者、障害者等"],
        category="設備",
        bim_mapping=BimMapping(
            bim_entity_types=["Door"],
            required_properties=[BimPropertyRequirement(property="width", unit="m")],
            notes=(
                "bim-aiagent01の engine/code_engine.py の check_accessible_door_width() が"
                "参考値0.8mとの比較を実装済み(自治体条例等により基準が異なる旨の免責付き)。"
            ),
        ),
    ),
    ConceptNode(concept_id="structural_calculation", label="構造計算", aliases=["構造耐力"], category="構造"),
    ConceptNode(concept_id="building_confirmation", label="建築確認", aliases=["確認済証", "確認申請"], category="手続き"),
    ConceptNode(concept_id="specific_administrative_agency", label="特定行政庁", aliases=[], category="手続き"),
    ConceptNode(concept_id="building_official", label="建築主事", aliases=[], category="手続き"),
    ConceptNode(concept_id="designated_confirmation_body", label="指定確認検査機関", aliases=[], category="手続き"),
    ConceptNode(concept_id="development_permission", label="開発許可", aliases=["開発行為"], category="手続き"),
    ConceptNode(concept_id="architect", label="建築士", aliases=["一級建築士", "二級建築士", "木造建築士"], category="資格"),
    ConceptNode(concept_id="design_supervision", label="工事監理", aliases=["設計監理"], category="資格"),
    ConceptNode(concept_id="setback_line", label="壁面線", aliases=[], category="敷地・道路"),
]

SEED_CONCEPTS_BY_ID: dict[str, ConceptNode] = {c.concept_id: c for c in SEED_CONCEPTS}
