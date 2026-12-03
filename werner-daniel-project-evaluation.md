# Project Evaluation: Lore-File Retrieval Agent

- **Name:** Daniel Werner
- **Repository URL:** https://github.com/WhiteKran/SearchEngine
- **Submitted commit:** `c71885029ee4115fab87c3091f4dcf1244845c9d`
- **Course checkpoint:** U0 agent evaluation and refinement

## 1. Evaluation Commands

```powershell
python -m unittest discover -s tests -v
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only --model qwen2.5:7b
python baseline/make_evaluation_md.py
```

Default runs use compiled answers (no LLM). Pass `--model` to compose answers optionally. Metrics below score **retrieval** (status, gold files/terms in passages, visits, latency), not definition-grade answer-fact coverage. The case catalog is `baseline/evaluation_cases_expanded.md` (10 expected hits, 10 expected failures, 20 obscure probes).

The HW-10 project definition (`werner-daniel-project-definition.pdf`) remains the deployment yardstick. The U0 vertical-slice freeze (`evidence/vertical-slice/`, `werner-daniel-vertical-slice.pdf`) is historical baseline evidence and is not re-run as current behavior.

## 2. Implemented Refinement

**Motivation:** During the U0-HW-11 baseline evaluation, the dragon coronation query resulted in three graph visits to unrelated disease and list entries after the search began with a single matching term. Further testing revealed that singular and plural variants, such as `dragon` and `dragons`, were counted as separate matches in `Dragons.md`. A matching document title was also sufficient to produce a `found` status, even though the term `coronation` did not appear anywhere in the data set. When querying for the amount of something, be it how many towns there are or how many planets, unless explicitly stated within a document, it would either faultily or that there was no claim about the amount. 

**Refinement:** The agent now treats morphological variants of a word as a single concept when evaluating matches. For non-identity queries, it terminates with `no_evidence` through `return_absent_query_concepts` when a required query concept is absent from the corpus. Initial lore documents must also provide stronger coverage of the query subject. Results with incomplete concept coverage are classified as `partial_support` rather than `found`. Querying for the amount, if a file is found that gives a specific count or general count, that takes priority; if no such claim can be found but a directory is found that contains members of that subject, such as a directory named "Hospitable Planets" or "Towns", the members of that directory and child directories will be quried, counted and returned as the total count. This often returns correctly, but can fail when there are files that contain information about the subject, but they themselves do not fall under the category. 

**Expected outcome:** Queries about nonexistent facts whose distinctive terms are absent from the vault should return `no_evidence` without visiting any documents in the graph. Supported queries should continue to return `found`, while results that provide only incomplete evidence should return `partial_support`.

The original baseline is preserved at `evidence/vertical-slice/baseline-summary.json` (generated November 19, 2026, at 16:13:09 UTC). It recorded a success rate of 100% and a mean of 1.67 graph visits per query. Cases shared with U0-HW-11 are compared in the `baseline_to_revised` results.

## 3. Evaluation Metrics

| Measure | Definition | Direction |
| --- | --- | --- |
| `task_success_rate` | Proportion of retained cases that satisfy their individual success conditions. | higher is better |
| `gold_hit_rate` | Proportion of cases returning passages whose top results contain a reference file path or at least one reference keyword. | higher is better |
| `expected_hit_rate` | Task success rate for queries expected to retrieve supporting evidence. | higher is better |
| `expected_failure_rate` | Task success rate for queries expected to be correctly rejected or left unconfirmed. | higher is better |
| `obscure_hit_rate` | Proportion of obscure probes that retrieve reference terms or files. This metric is exploratory and does not independently determine deployment readiness. | higher is better; incomplete coverage is anticipated |
| `median_elapsed_ms` | Median elapsed time in milliseconds for queries evaluated with a newly rebuilt map. | lower is better |
| `p95_elapsed_ms` | 95th-percentile elapsed time in milliseconds across all retained cases. | lower is better |
| `mean_graph_visits` | Mean number of distinct Markdown files inspected per query. | lower is better when task success is maintained |
| `max_graph_visits` | Maximum number of graph visits recorded for any retained case. | lower is better when task success is maintained |

## 4. Expanded Evaluation Results (40 Cases)

The expanded evaluation produced the following aggregate results across 40 retained cases:

- `task_success_rate` = **0.85**
- `gold_hit_rate` = **0.871**
- `median_elapsed_ms` = **614.75 ms** (compiled / no LLM)
- `p95_elapsed_ms` = **868.21 ms**
- `mean_graph_visits` = **2.33**
- `max_graph_visits` = **8**

### Results by Case Category

| Bucket | Cases | Success rate | Gold-hit rate | Mean visits |
| --- | ---: | ---: | ---: | ---: |
| `expected_hit` | 10 | 1.0 | 1.0 | 2.9 |
| `expected_failure` | 10 | 0.7 | 0.0 | 0.7 |
| `obscure_probe` | 20 | 0.85 | 0.85 | 2.85 |

### Expected hits (10)

| Case | Question | Status | Success | Gold hit | Visits |
| --- | --- | --- | --- | --- | ---: |
| `hit_phoenix_crown` | Where was the Phoenix Crown lost? | found | True | True | 3 |
| `hit_dragon_madness` | What is Dragon Madness? | found | True | True | 3 |
| `hit_stealth_rules` | What are the rules for stealth? | found | True | True | 1 |
| `hit_schmebulock` | Who is Schmebulock? | found | True | True | 8 |
| `hit_attunement_cap` | How many magic items can a creature attune to at the same time? | found | True | True | 3 |
| `hit_taxblade_coins` | When you activate the Taxblade during combat, what happens to the coins you spent? | partial_support | True | True | 3 |
| `hit_falyimoar_former_name` | What was the continent Falyimoar called before that name? | found | True | True | 1 |
| `hit_gilded_blight` | What does Gilded Blight do to a victim's body? | partial_support | True | True | 3 |
| `hit_heffemerron` | What is Heffemerron made from? | found | True | True | 1 |
| `hit_institute_banned_schools` | Which schools of magic are banned at The Grand Institute for Mystical Arts? | partial_support | True | True | 3 |

### Expected failures (10)

| Case | Question | Status | Success | Gold hit | Visits |
| --- | --- | --- | --- | --- | ---: |
| `fail_dragon_coronation` | Where is the dragon coronation? | no_evidence | True | None | 0 |
| `fail_stopwords` | the the the | unsupported | True | None | 0 |
| `fail_moon_gate` | What opens the Moon Gate? | partial_support | False | False | 3 |
| `fail_ironmarsh_citadel` | Where is Ironmarsh Citadel? | no_evidence | True | None | 0 |
| `fail_blind_moon_festival` | What happens during the Blind Moon Festival in Burgdalin? | found | False | None | 3 |
| `fail_eclipse_concordat` | Who signed the Eclipse Concordat? | no_evidence | True | None | 0 |
| `fail_queen_valdris` | Who was Queen Valdris of Phantonis? | no_evidence | True | None | 0 |
| `fail_velmorian_accord` | What are the terms of the Velmorian Accord? | no_evidence | True | None | 0 |
| `fail_counterspell` | How does Counterspell work when cast as a reaction in this rules set? | partial_support | False | None | 1 |
| `fail_heffemerron_phoenix_ash` | Is Heffemerron forged from phoenix ash? | no_evidence | True | None | 0 |

### Obscure probes (20)

| Case | Question | Status | Success | Gold hit | Visits |
| --- | --- | --- | --- | --- | ---: |
| `obscure_medallion_fallen_moon` | Where did Schmebulock get the Medallion of the Fallen Moon? | found | True | True | 3 |
| `obscure_panic_attack_row_2` | On a panic attack table roll of 2, where are you transported? | found | True | True | 1 |
| `obscure_gary_father` | Who is Gary in relation to Schmebulock? | found | True | True | 8 |
| `obscure_kapfka` | What is a Kapfka and how does it look when it attacks? | partial_support | True | True | 3 |
| `obscure_mountain_chicken` | What is a mountain chicken and what DC is its paralytic saliva? | found | True | True | 3 |
| `obscure_quathox_bridge` | What must you do to cross Quathox's bridge? | partial_support | True | True | 3 |
| `obscure_tower_unobserved` | What happens to the luminescent tower from the ancient inter-planar message when nobody is watching it? | no_evidence | False | False | 0 |
| `obscure_piuom_source` | What is Piuom derived from, and where are the largest reserves kept? | partial_support | True | True | 3 |
| `obscure_scheirenstein_mines` | Why is quicklime mining in Scheirenstein so deadly? | partial_support | True | True | 3 |
| `obscure_clot_cantrip` | What does the Clot cantrip do to bleeding wounds? | found | True | True | 3 |
| `obscure_chalice_restore` | What must happen to restore The Chalice of Revitalization after one use? | partial_support | True | True | 3 |
| `obscure_concentration_save` | What Constitution save or check ends concentration when the caster is damaged? | partial_support | True | True | 3 |
| `obscure_jeff_orgamundy` | Who is Jeff Orgamundy? | found | True | True | 1 |
| `obscure_animate_memories` | What triggers Animate Memories illusions to appear? | partial_support | True | True | 3 |
| `obscure_mouravertar` | How does the Mouravertar affect concentration while played? | partial_support | True | True | 3 |
| `obscure_mikes_hard_lemonade` | What does Mike's Hard Lemonade do if the target fails three Charisma saves within an hour? | partial_support | True | True | 3 |
| `obscure_cult_blind_sun` | What is The Cult of the Blind Sun trying to accomplish regarding Solaris? | no_evidence | False | False | 0 |
| `obscure_death_of_mortal` | After a mortal dies, what path does the soul take before plane assignment? | no_evidence | False | False | 0 |
| `obscure_bleeding_condition` | What happens each turn to a creature with the Bleeding condition, and how can it be stopped? | partial_support | True | True | 3 |
| `obscure_rune_pc` | Who is Rune in the party? | found | True | True | 8 |

The agent satisfied the predefined success conditions in 34 of 40 cases (85%). All ten ordinary retrieval cases succeeded, as did 17 of the 20 obscure probes. Unsupported queries produced the weakest results: seven of ten were correctly rejected. The remaining three returned misleading or insufficiently supported evidence. The median query latency was **614.75 ms** on this compiled (no-LLM) rerun, and the mean search effort was 2.33 graph visits per query. These measures describe cold-rebuild performance on the evaluated corpus. An earlier optional LLM-enabled run had a higher median (~1698 ms) with the same retrieval success rates, confirming that compose latency does not change scored retrieval outcomes.

## 5. Baseline-to-Revised Comparison (Shared HW-11 Cases)

The expanded evaluation retains the nonexistent-fact and stopword control cases from U0-HW-11. The complete original eight-case evaluation is available in `evidence/evaluation/`.

| Case | Baseline visits | Revised visits | Delta | Baseline status | Revised status |
| --- | ---: | ---: | ---: | --- | --- |
| `fail_dragon_coronation` | 3 | 0 | -3 | no_evidence | no_evidence |
| `fail_stopwords` | 0 | 0 | 0 | unsupported | unsupported |

The refinement reduced the number of graph visits for the dragon coronation query from three to zero while preserving the correct `no_evidence` classification. This demonstrates an efficiency improvement for queries that can be rejected through the `return_absent_query_concepts` check.

The shared-case comparison demonstrates reduced graph traversal effort without a change in classification correctness. It does not establish an overall accuracy improvement because only two cases are directly compared. Zero graph visits also does not imply zero computational work, since corpus-wide concept checks still occur.

## 6. Representative Successful Cases

### hit_phoenix_crown

`python main.py "Where was the Phoenix Crown lost?" --corpus sample --map baseline/scratch-eval-weighted-hit_phoenix_crown.json --rebuild`

- status=`found`; visits=3; decisions=`['follow_wikilink', 'search_neighbors', 'return_round_limit']`
- Top citation: `Items/Divine Relics/The Phoenix Crown.md`, line 3
- Passage excerpt: [[The Phoenix Crown]] is a [[Divine Relics|divine relic]] gifted to [[Solaris]] by a mighty [[Phoenix]], as a symbol of his dominion over it. [[The Phoenix Crown]] is said to have been lost somewhere on [[Phaedra]] …

The retrieved passage identifies Phaedra as the location associated with the lost crown, satisfying the retrieval objective.

### hit_dragon_madness

`python main.py "What is Dragon Madness?" --corpus sample --map baseline/scratch-eval-weighted-hit_dragon_madness.json --rebuild`

- status=`found`; visits=3; decisions=`['search_neighbors', 'search_neighbors', 'return_full_term_match']`
- Top citation: `Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Burgdalin/Diseases/Dragon Madness.md`, line -1
- Passage excerpt: Dragon Madness

This case located the expected document in three visits and satisfied its retrieval criterion. However, the recorded excerpt contains only the title, so it does not independently demonstrate a complete answer.

## 7. Representative Unsuccessful Cases

### fail_moon_gate

`python main.py "What opens the Moon Gate?" --corpus sample --map baseline/scratch-eval-weighted-fail_moon_gate.json --rebuild`

- status=`partial_support`; visits=3; decision=`follow_wikilink`; top_file=`Items/Wondrous Items/Non-homebrew/Bag of Holding.md`
- success_condition: The retrieved passage must mention the Moon Gate and a key or opening mechanism. Unrelated passages containing similar terminology do not satisfy this condition.

### fail_blind_moon_festival

`python main.py "What happens during the Blind Moon Festival in Burgdalin?" --corpus sample --map baseline/scratch-eval-weighted-fail_blind_moon_festival.json --rebuild`

- status=`found`; visits=3; decision=`follow_wikilink`; top_file=`Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Governments/Empires/Burgdalin.md`
- success_condition: The agent must return `no_evidence`. The Blind Moon Festival is fictional within the evaluation; although the Cult of the Blind Sun exists in the vault, the festival does not.

### obscure_tower_unobserved

`python main.py "What happens to the luminescent tower from the ancient inter-planar message when nobody is watching it?" --corpus sample --map baseline/scratch-eval-weighted-obscure_tower_unobserved.json --rebuild`

- status=`no_evidence`; visits=0; decision=`return_absent_query_concepts`; top_file=`None`
- success_condition: A successful retrieval must identify a passage stating that the tower disappears when it is not being observed.

## 8. Failures and Limitations

The evaluation consists of 40 cases drawn from a single author-maintained vault containing approximately 739 notes. Consequently, the results are limited to this corpus, freshly rebuilt maps, and retrieval-oriented success labels. They do not establish performance on other collections or fully satisfy the HW-10 answer-quality bar (primary-note rank-1, every required fact in the answer text, and zero unsupported claims).

The misleading results for the Moon Gate, Blind Moon Festival, and Counterspell queries demonstrate that the agent can retrieve documents containing related terminology without retrieving the evidence actually requested. The obscure probes provide an exploratory measure of retrieval coverage rather than a deployment requirement.

The three unsuccessful obscure probes were rejected before graph traversal, demonstrating that the early rejection rule can also exclude supported information. The agent remains dependent on exact-term matching, which can cause it to overlook paraphrased information. Identity queries may also consume the full eight-round search budget, while corpus-wide concept scans increase latency when rebuilding the map. Finally, because the `sample/` directory is excluded from version control, evaluators require a local copy of the vault to reproduce these results.

## 9. Original Definition Criteria Versus Final Evidence

The presentation and final recommendation are assessed against the HW-10 project definition, not against whether an 85% retrieval success rate merely “looks sufficient.”

| Original requirement | Final evaluation evidence | Assessment |
| --- | --- | --- |
| At least 12 labeled evaluation cases | 40 cases | Meets sample-size requirement |
| At least 80% overall case success | 85% **retrieval** success | Meets the numerical threshold, but uses less stringent success criteria than the definition |
| At least 80% correct no-evidence / rejection responses | 70% on expected-failure cases | **Does not meet** |
| 100% valid, supporting citations | Not comprehensively audited beyond structured cites from retrieved rows | Unverified |
| Correct primary note ranked first | File or keyword matching on retrieved passages | Partially measured |
| Complete fact and rule-exception coverage in the answer | Retrieval relevance evaluated | Partially measured |
| Median **compiled** response time below 1 second | Latest compiled median **614.75 ms** | **Meets** |
| Median **model** response time below 5 seconds on repeat runs | Optional LLM eval median ~**1698 ms** (not a dedicated warm repeat-run study) | Latency looks acceptable; definition-grade model answer quality remains unverified |
| No unauthorized modifications to source documents | None observed on normal search | Supported |
| Weighted versus unweighted retrieval comparison | No measurable difference in the earlier eight-case evaluation | Benefit not established |

**Latency note:** Compiled median on the latest no-LLM rerun is **614.75 ms** (under the one-second target). The ~1.7 s median is from an optional LLM-enabled run and must not be reported as compiled latency.

**Strategy note:** The selected AI strategy remains **heuristic graph search with a feedback loop**. The LLM is optional answer composition after evidence return, not the primary decision-maker. Logical architecture matches the definition (Planner ↔ Explorer, separate JSON map, cited compiler ± model); the repository packaging is `main.py` + `lore/` rather than the sample `lore.py` entrypoint.

**Authority note:** Intended users are campaign organizers and players. The agent may read the vault, follow relationships, write/rebuild a separate map, and return cited or composed answers. Authoritative campaign interpretation stays with the organizer. Normal search does not modify source lore.

### Agent loops (definition vs current)

Original definition loop:

```mermaid
flowchart TD
  startNode[Question_and_optional_mode]
  planCmd[Planner_issues_search_command]
  explore[Explorer_searches_selected_notes]
  evaluate[Planner_evaluates_evidence]
  choose[Chooses_next_action]
  compose[Cited_passage_compiler_or_LLM]
  outNode[Readable_answer_citations_and_trace]
  startNode --> planCmd --> explore --> evaluate
  evaluate -->|"Search_again"| choose --> explore
  evaluate -->|"Return_evidence"| compose --> outNode
```

Current loop (same spine; early exits and `partial_support` added):

```mermaid
flowchart TD
  qIn[Question]
  planBuild[Planner_plan]
  idx[Explorer_index_or_load_map]
  early{Early_terminal}
  loopStart[Bounded_Planner_run]
  search[Explorer_search]
  decide[Decide_next_action]
  cont{Continue}
  composeCur[Compile_or_LLM]
  payload[Answer_trace_metrics]
  qIn --> planBuild --> idx --> early
  early -->|"unsupported_absent_catalog"| payload
  early -->|"normal"| loopStart --> search --> decide --> cont
  cont -->|"yes"| search
  cont -->|"no"| composeCur --> payload
```

## 10. Final Recommendation: REVISE

**Use within a defined scope:** Limited, author-supervised campaign lookup is reasonable. Overall retrieval success was 85% (hits 100%, expected failures 70%, obscure 85%). Compiled median latency was 614.75 ms. Successful lookups cite existing vault paths. Human review of retrieved evidence remains required.

**Revise before unsupervised use:** The agent falls short of the original **80% correct-rejection** target (70%). Misleading leads remain on some absent/invented queries. Definition-grade citation validity, complete factual coverage in answers, and optional model reliability are not fully established. Obscure coverage remains incomplete by design. Paraphrase misses and cold-rebuild concept-scan cost remain open issues.

**Reject for the intended purpose:** Not indicated. No unauthorized vault writes, credential exposure, or persistent wrong-answer lock-in were observed on these runs. Misleading leads are inspectable via decision traces.

**Final recommendation: REVISE.** The agent demonstrates its intended functionality through heuristic graph search, persistent mapping, iterative evidence assessment, and cited retrieval. Before unsupervised deployment, prioritize reducing misleading citations, improving paraphrase recognition, and cutting unnecessary compute; then re-evaluate against the **original HW-10 deployment criteria**.

## 11. Presentation Emphasis

| Slide | Primary content |
| --- | --- |
| 1. Problem and Agent Task | Campaign organizers and players; interconnected lore; cited retrieval; human authority |
| 2. Solution Choice | Heuristic graph search; Planner–Explorer feedback loop; persistent maps; bounded search; optional LLM composition |
| 3. Evaluation and Measurement | Forty cases; 85% retrieval success; contrasting traces; coronation visits 3→0 |
| 4. Deployment Conditions and Limitations | Original thresholds versus measured results; misleading citations; false rejections; compiled vs model latency; human verification |
| 5. Final Recommendation | **REVISE**, supported by the original deployment requirements and remaining reliability defects |

Narrative arc: project definition → implementation → evaluation → evidence-based recommendation.

## 12. Final Completion Plan

1. Keep the expanded 40-case suite and `evidence/vertical-slice/` freeze as the historical HW-11 baseline.
2. Reduce misleading retrieval for Moon Gate / Blind Moon Festival / Counterspell-style cases.
3. Reduce false rejections of supported obscure queries while preserving correct rejection of unsupported queries.
4. Cache the corpus-wide concept index to reduce absent-concept check cost on cold rebuilds.
5. Optionally add definition-aligned answer-quality metrics (primary note, fact coverage, unsupported claims) for compiled and `--model` runs without replacing retrieval metrics.
6. Record the final commit hash, regenerate the evaluation PDF if needed, and deliver the four-minute presentation using the slide emphasis above.
