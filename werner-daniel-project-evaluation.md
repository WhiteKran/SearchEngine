# Project Evaluation: Lore-File Retrieval Agent

- **Name:** Daniel Werner
- **Repository URL:** https://github.com/WhiteKran/SearchEngine
- **Submitted commit:** **012e6add706243b98274e0b666a04348b49a733d**
- **Course checkpoint:** U0-HW-12 — Agent evaluation and refinement

## 1. Evaluation Commands

python -m unittest discover -s tests -v
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only --model qwen2.5:7b
python baseline/make_evaluation_md.py

By default, the agent compiles answers from retrieved passages without using a large language model (LLM). The optional **--model** argument enables model-based answer composition. The evaluation measures retrieval outcomes, matches against reference files or keywords, graph visits, and elapsed time. It does not independently verify complete answer correctness against the original project definition. The case catalog, **baseline/evaluation_cases_expanded.md**, contains 10 expected hits, 10 expected failures, and 20 probes targeting obscure information.

Both evaluation commands use the same output directory. Preserve the results of each configuration separately before running the other to avoid potential loss of retained evidence.

The HW-10 project definition (**werner-daniel-project-definition.pdf**) establishes the original deployment criteria. The preserved vertical-slice results (**evidence/vertical-slice/** and **werner-daniel-vertical-slice.pdf**) serve as historical baseline evidence rather than measurements of the current implementation.

## 2. Implemented Refinement

**Motivation:** During the U0-HW-11 baseline evaluation, the dragon coronation query resulted in three graph visits to unrelated disease and list entries after the search began with a single matching term. Further testing revealed that singular and plural variants, such as **dragon** and **dragons**, were counted as separate matches in **Dragons.md**. A matching document title was also sufficient to produce a **found** status, even though the term **coronation** did not appear anywhere in the data set. Quantity queries exposed a separate limitation. When asked how many towns or planets exist, the agent could return an incorrect result or report insufficient evidence unless a document explicitly stated the quantity. 

**Refinement:** The agent now treats morphological variants of a word as a single concept when evaluating matches. For non-identity queries, it terminates with **no_evidence** through **return_absent_query_concepts** when a required query concept is absent from the corpus. Initial lore documents must also provide stronger coverage of the query subject. Results with incomplete concept coverage are classified as **partial_support** rather than **found**. For quantity queries, the agent prioritizes explicit counts or estimates found in documents. If no such statement is available, it searches for a directory representing the requested category, such as "Hospitable Planets" or "Towns," and counts its members recursively, including those in child directories. This fallback can produce incorrect totals when a directory contains documents about the category that do not themselves represent members of that category. Its accuracy has not been independently measured by the expanded evaluation. 

**Expected outcome:** Queries about nonexistent facts whose distinctive terms are absent from the vault should return **no_evidence** without visiting any documents in the graph. Supported queries should continue to return **found**, while results that provide only incomplete evidence should return **partial_support**. The quantity-query fallback is intended to provide counts when explicit numerical statements are unavailable.

The original baseline is preserved at **evidence/vertical-slice/baseline-summary.json** (generated November 19, 2026, at 16:13:09 UTC). It recorded a success rate of 100% and a mean of 1.67 graph visits per query. Cases shared with U0-HW-11 are compared in the **baseline_to_revised** results.

<div style="page-break-after: always;"></div>

## 3. Evaluation Metrics

| Measure | Definition | Direction |
| --- | --- | --- |
| **task_success_rate** | Proportion of retained cases that satisfy their individual success conditions. | higher is better |
| **gold_hit_rate** | Proportion of cases returning passages whose top results contain a reference file path or at least one reference keyword. | higher is better |
| **expected_hit_rate** | Task success rate for queries expected to retrieve supporting evidence. | higher is better |
| **expected_failure_rate** | Task success rate for queries expected to be correctly rejected or left unconfirmed. | higher is better |
| **obscure_hit_rate** | Proportion of obscure probes that retrieve reference terms or files. This metric is exploratory and does not independently determine deployment readiness. | higher is better; incomplete coverage is anticipated |
| **median_elapsed_ms** | Median elapsed time in milliseconds for queries evaluated with a newly rebuilt map. | lower is better |
| **p95_elapsed_ms** | 95th-percentile elapsed time in milliseconds across all retained cases. | lower is better |
| **mean_graph_visits** | Mean number of distinct Markdown files inspected per query. | lower is better when task success is maintained |
| **max_graph_visits** | Maximum number of graph visits recorded for any retained case. | lower is better when task success is maintained |

## 4. Expanded Evaluation Results (40 Cases)

The expanded evaluation produced the following aggregate results across 40 retained cases:

- **task_success_rate** = **0.85**
- **gold_hit_rate** = **0.871**
- **median_elapsed_ms** = **614.75 ms** (compiled / no LLM)
- **p95_elapsed_ms** = **868.21 ms**
- **mean_graph_visits** = **2.33**
- **max_graph_visits** = **8**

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

The agent satisfied the predefined success conditions in 34 of 40 cases (85%). All ten ordinary retrieval cases succeeded, as did 17 of the 20 obscure probes. Unsupported queries produced the weakest results: seven of ten were correctly rejected. The remaining three returned misleading or insufficiently supported evidence. The median query latency was **618.64 ms** on this compiled (no-LLM) rerun, and the mean search effort was 2.33 graph visits per query. These measures describe cold-rebuild performance on the evaluated corpus. An earlier optional LLM-enabled run had a higher median (~1698 ms) with the same retrieval success rates. Both configurations produced identical aggregate retrieval success rates in these runs; this does not establish that model composition has no effect on answer quality or retrieval outcomes in other configurations.



## 5. Baseline-to-Revised Comparison (Shared HW-11 Cases)

The expanded evaluation retains the nonexistent-fact and stopword control cases from U0-HW-11. The earlier eight-case evaluation is available in **evidence/evaluation/**.

| Case | Baseline visits | Revised visits | Delta | Baseline status | Revised status |
| --- | ---: | ---: | ---: | --- | --- |
| **fail_dragon_coronation** | 3 | 0 | -3 | no_evidence | no_evidence |
| **fail_stopwords** | 0 | 0 | 0 | unsupported | unsupported |

The refinement reduced the number of graph visits for the dragon coronation query from three to zero while preserving the correct **no_evidence** classification. This demonstrates an efficiency improvement for queries that can be rejected through the **return_absent_query_concepts** check.

The shared-case comparison demonstrates reduced graph traversal effort without a change in classification correctness. It does not establish an overall accuracy improvement because only two cases are directly compared. Zero graph visits also does not imply zero computational work, since corpus-wide concept checks still occur.

<div style="page-break-after: always;"></div>

## 6. Representative Successful Cases

### hit_phoenix_crown

**python main.py "Where was the Phoenix Crown lost?" --corpus sample --map baseline/scratch-eval-weighted-hit_phoenix_crown.json --rebuild**

- status=**found**; visits=3; decisions=**['follow_wikilink', 'search_neighbors', 'return_round_limit']**
- Top citation: **Items/Divine Relics/The Phoenix Crown.md**, line 3
- Passage excerpt: [[The Phoenix Crown]] is a [[Divine Relics|divine relic]] gifted to [[Solaris]] by a mighty [[Phoenix]], as a symbol of his dominion over it. [[The Phoenix Crown]] is said to have been lost somewhere on [[Phaedra]] …

The retrieved passage identifies Phaedra as the location associated with the lost crown, satisfying the retrieval objective.

### hit_dragon_madness

**python main.py "What is Dragon Madness?" --corpus sample --map baseline/scratch-eval-weighted-hit_dragon_madness.json --rebuild**

- status=**found**; visits=3; decisions=**['search_neighbors', 'search_neighbors', 'return_full_term_match']**
- Top citation: **Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Burgdalin/Diseases/Dragon Madness.md**, line -1
- Passage excerpt: Dragon Madness

This case located the expected document in three visits and satisfied its retrieval criterion. However, the recorded excerpt contains only the title, so it does not independently demonstrate a complete answer.

## 7. Representative Unsuccessful Cases

### fail_moon_gate

**python main.py "What opens the Moon Gate?" --corpus sample --map baseline/scratch-eval-weighted-fail_moon_gate.json --rebuild**

- status=**partial_support**; visits=3; decision=**follow_wikilink**; top_file=**Items/Wondrous Items/Non-homebrew/Bag of Holding.md**
- success_condition: The retrieved passage must mention the Moon Gate and a key or opening mechanism. Unrelated passages containing similar terminology do not satisfy this condition.

The agent returned an unrelated item note rather than rejecting the unsupported query. The partial-support label did not prevent a misleading citation.

### fail_blind_moon_festival

**python main.py "What happens during the Blind Moon Festival in Burgdalin?" --corpus sample --map baseline/scratch-eval-weighted-fail_blind_moon_festival.json --rebuild**

- status=**found**; visits=3; decision=**follow_wikilink**; top_file=**Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Governments/Empires/Burgdalin.md**
- success_condition: The agent must return **no_evidence**. The Blind Moon Festival is an invented entity used to test unsupported queries. Although the Cult of the Blind Sun exists in the vault, the festival does not.

The agent classified an invented festival as found, illustrating that related terminology can be mistaken for evidence of the requested fact.

### obscure_tower_unobserved

**python main.py "What happens to the luminescent tower from the ancient inter-planar message when nobody is watching it?" --corpus sample --map baseline/scratch-eval-weighted-obscure_tower_unobserved.json --rebuild**

- status=**no_evidence**; visits=0; decision=**return_absent_query_concepts**; top_file=**None**
- success_condition: A successful retrieval must identify a passage stating that the tower disappears when it is not being observed.

The early absence check prevented exploration of a supported fact, illustrating the trade-off between efficient rejection and retrieval coverage.

## 8. Failures and Limitations

The evaluation consists of 40 cases drawn from a single author-maintained vault containing approximately 739 notes. Consequently, the results are limited to this corpus, freshly rebuilt maps, and retrieval-oriented success labels. They do not establish performance on other collections or fully satisfy the HW-10 answer-quality bar (primary-note rank-1, every required fact in the answer text, and zero unsupported claims).

The misleading results for the Moon Gate, Blind Moon Festival, and Counterspell queries demonstrate that the agent can retrieve documents containing related terminology without retrieving the evidence actually requested. The obscure probes provide an exploratory measure of retrieval coverage rather than a deployment requirement.

The three unsuccessful obscure probes were rejected before graph traversal, demonstrating that the early rejection rule can also exclude supported information. The agent remains dependent on exact-term matching, which can cause it to overlook paraphrased information. Identity queries may also consume the full eight-round search budget, while corpus-wide concept scans increase latency when rebuilding the map. Finally, because the **sample/** directory is excluded from version control, evaluators require a local copy of the vault to reproduce these results.



## 9. Assessment Against Original Project Criteria

The provisional assessment is based on the deployment criteria established in HW-10. Although the retrieval success rate exceeds the original numerical threshold, the current evaluation uses less stringent criteria than the original answer-quality requirements.

| Original requirement | Final evaluation evidence | Assessment |
| --- | --- | --- |
| At least 12 labeled evaluation cases | 40 cases | Meets sample-size requirement |
| At least 80% overall case success | 85% **retrieval** success | Meets the numerical threshold, but uses less stringent success criteria than the definition |
| At least 80% correct no-evidence / rejection responses | 70% on expected-failure cases | Below target on this broader rejection measure |
| 100% valid, supporting citations | Not comprehensively audited beyond the citations associated with retrieved passages | Unverified |
| Correct primary note ranked first | File or keyword matching on retrieved passages | Partially measured |
| Complete fact and rule-exception coverage in the answer | Retrieval relevance evaluated | Partially measured |
| Median **compiled** response time below 1 second | Latest compiled median **618.64 ms** | **Meets** |
| Median **model** response time below 5 seconds on repeat runs | Optional LLM eval median ~**1698 ms** (not a dedicated warm repeat-run study) | Preliminary latency result is below five seconds; repeat-run performance and model answer quality remain unverified |
| No unauthorized modifications to source documents | None observed on normal search | Supported |
| Weighted versus unweighted retrieval comparison | No measurable difference in the earlier eight-case evaluation | Benefit not established |

The latest compiled evaluation recorded a median latency of 614.75 ms, meeting the one-second target. The earlier LLM-enabled evaluation recorded a median of approximately 1.7 seconds, but was not a dedicated repeat-run study.

<div style="page-break-after: always;"></div>

## 10. Provisional Recommendation Evidence

**Deploy within a defined scope:** Limited, author-supervised campaign lookup is reasonable. Overall retrieval success was 85% (hits 100%, expected failures 70%, obscure 85%). Compiled median latency was 618.64 ms. Successful lookups cite existing vault paths. Human review of retrieved evidence remains required.

**Revise before unsupervised use:** The agent falls short of the original **80% correct-rejection** target (70%). Misleading leads remain on some absent/invented queries. Supporting citation validity, complete factual coverage, and the reliability of optional model-generated answers have not been fully established against the original project criteria. Obscure coverage remains incomplete by design. Paraphrase misses and cold-rebuild concept-scan cost remain open issues.

**Do not use for the intended purpose:** The current evidence does not support rejecting the agent entirely. No unauthorized vault writes, credential exposure, or persistent wrong-answer lock-in were observed on these runs. Misleading leads are inspectable via decision traces.

**Provisional recommendation: REVISE before unsupervised use.** The agent demonstrates its intended functionality through heuristic graph search, persistent mapping, iterative evidence assessment, and cited retrieval. Before unsupervised deployment, prioritize reducing misleading citations, improving paraphrase recognition, and reducing unnecessary computational costs; then reevaluate against the **original HW-10 deployment criteria**.

## 11. Final Completion Plan

1. Retain the expanded 40-case suite as the fixed revised evaluation set, and preserve **evidence/vertical-slice/** separately as the historical HW-11 baseline.
2. Reduce misleading retrieval results for queries similar to the Moon Gate, Blind Moon Festival, and Counterspell cases.
3. Reduce false rejections of supported obscure queries while preserving correct rejection of unsupported queries.
4. Cache the corpus-wide concept index to reduce absent-concept check cost on cold rebuilds.
5. Extend the evaluation to measure answer quality against the original project criteria, including primary-note ranking, factual coverage, citation validity, and unsupported claims. Retain the existing retrieval metrics for both compiled and model-enabled configurations.
6. Verify that the recorded commit corresponds to the evaluated implementation, regenerate the evaluation PDF if necessary, and prepare the final report and four-minute presentation.

Prioritize misleading citations first, then false rejections and evaluation gaps. Optimize search costs after reliability improvements, and complete the final documentation and presentation.
