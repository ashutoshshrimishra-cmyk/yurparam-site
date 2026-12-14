# ANVESHA blueprint: module status (14 Dec 2026)

Evidence = code and tests in this repo. "Not run" = never executed on real expert questions, the real model or the deployed Space. No accuracy number exists for any module.

| Module | Status | Code | Tests | Not run / missing |
|---|---|---|---|---|
| 1. Query understanding | Partial | `query_rules.py`, `text_normalize.py`, `lexicon.py` | `test_lexicon_and_query.py` | Rules only; AyurParam not used for query understanding; emergency wording proposed, not enabled |
| 2. Classical retrieval | Built (pilot) | `classical_ingest.py`, `unified_index.py`, `citations.py`, `sanskrit_search.py`, `caraka_verse_table.py` | parser, index, citation and pilot tests | Public display blocked by licence review; no lemma layer |
| 3. Modern retrieval | Partial | `build_index.py`, `unified_index.py` | `test_unified_index.py` | Europe PMC only (500-paper pilot); no PubMed/OpenAlex/Crossref/CT.gov, reranker or retraction check |
| 4. Study extraction | Built (rules) | `study_extraction.py` + config | `test_study_extraction.py` | Rule recall unmeasured; model proposals hook unused |
| 5. Concept mapping | Built (review flow) | `concept_mapping.py` | `test_concept_mapping.py` | No reviewed mappings yet, so no bridge is ever shown |
| 6. Research-gap engine | Built (13 rules, 6 categories) | `gap_engine.py` + config | `test_gap_engine.py` | Gap precision unmeasured; all gaps are candidates |
| 7. Verification layer | Built | `claim_check.py`, `answer_guards.py`, `evidence.py`, `evidence_tiers.py`, critic/arbiter | `test_evidence_and_claims.py`, `test_answer_guards.py`, `test_evidence_tiers.py`, `test_agents.py` | Semantic and tier thresholds uncalibrated |
| 8. Report interface | Partial | `research_api.py`, `rag_space/`, `api/chat.mjs` | `test_research_api.py`, `chat.test.mjs` | Space not deployed; UI shows only `answer`; 13-section report missing |

| Evaluation | Status | Code | Not run / missing |
|---|---|---|---|
| A/B/C on 10–15 expert questions | Harness built | `eval_abc.py`, `docs/expert_abc_review_template.csv` | Questions (owner, private), reviewers, system A/B generator wiring |
| Retrieval recall@k, hit@k, MRR, abstention | Built | `eval_retrieval.py` | Real gold set |
| Citation validity | Built (auto + expert) | `eval_abc.py`, `claim_check.py` | Real run |
| Extraction accuracy, mapping agreement, gap precision / false-gap rate, blinded usefulness | Built (expert CSV) | `eval_abc.py` | Expert review |
