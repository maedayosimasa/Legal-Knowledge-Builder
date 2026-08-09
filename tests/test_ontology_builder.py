from __future__ import annotations

from legal_knowledge_builder.ontology_builder.builder import build_ontology


def test_class_hierarchy_is_a_law_type(trees, metadata_by_law_id):
    ontology = build_ontology(trees, metadata_by_law_id)
    is_a_edges = [e for e in ontology.class_hierarchy_edges if e.relation == "isA"]
    assert any(e.child_id == "999TEST0000000001" and e.parent_id == "LawType:Act" for e in is_a_edges)


def test_concept_grounding_finds_building_and_road(trees, metadata_by_law_id):
    ontology = build_ontology(trees, metadata_by_law_id)
    law_a = trees["999TEST0000000001"]
    art2 = next(n for n in law_a.articles() if n.num == "2")
    para1 = law_a.get(art2.children_ids[0])

    grounded_concepts = {
        e.concept_id for e in ontology.grounding_edges if e.node_id == para1.node_id
    }
    assert "building" in grounded_concepts
    assert "road" in grounded_concepts
    assert "site" in grounded_concepts
