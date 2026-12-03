# Project Evaluation: Lore-file Retrieval Agent

- **Name:** Daniel Werner
- **Repository URL:** https://github.com/WhiteKran/SearchEngine
- **Submitted commit:** `e4e2d226646c2f5a46bacf10ce70a65a57b216e3 (plus uncommitted evaluation refinements; re-run after commit)`
- **Course checkpoint:** U0 agent evaluation and refinement

## 1. Exact evaluation command

```powershell
cd D:\Senior_Year\CS-4300\Final
python --version   # requires Python 3.10+
python -m unittest discover -s tests -v
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only
python baseline/run_baseline.py   # frozen U0-HW-11 baseline; do not overwrite
python baseline/make_evaluation_md.py
```

Case catalog: `baseline/evaluation_cases_expanded.md` (10 expected hits, 10 expected failures, 20 obscure probes).

Compile this Markdown to PDF yourself (for example Pandoc):

```powershell
pandoc werner-daniel-project-evaluation.md -o werner-daniel-project-evaluation.pdf
```

## 2. Implemented refinement

**Motivated by U0-HW-11:** U0-HW-11 dragon-coronation baseline spent three graph visits on disease/list distractor wikilinks after a weak one-term seed. Re-measurement after plural expansion showed dragon+dragons counted as overlap 2 on Dragons.md alone, and any subject-title hit forced status=found even when coronation had 0 vault hits.

**Change:** Score acceptance with morph-collapsed concepts (no plural double-count); terminate with no_evidence via return_absent_query_concepts when any non-identity query concept is missing from the corpus; require strong subject coverage for lore seeds; label incomplete concept coverage partial_support instead of found.

**Expected effect:** Absent-fact queries whose distinctive terms are missing from the vault return no_evidence with zero graph visits; ordinary supported lookups stay found; incomplete but corpus-supported hits stay partial_support.

Comparable baseline preserved at `evidence/vertical-slice/baseline-summary.json` (generated 20261119T161309Z; success_rate=1.0, mean_graph_visits=1.67). Shared HW-11 cases remain comparable under `baseline_to_revised`.

## 3. Measure definitions

| Measure | Definition | Direction |
| --- | --- | --- |
| `task_success_rate` | Fraction of retained cases meeting the case-specific success_condition. | higher is better |
| `gold_hit_rate` | Fraction of passage-returning cases whose top results include a gold file path or at least one gold keyword. | higher is better |
| `expected_hit_rate` | task_success_rate restricted to bucket=expected_hit. | higher is better |
| `expected_failure_rate` | task_success_rate restricted to bucket=expected_failure (correct rejection / non-affirmation). | higher is better |
| `obscure_hit_rate` | Fraction of obscure_probe cases that retrieved gold terms/files. Informational; not a deployment bar by itself. | higher is better, but expected to be incomplete |
| `median_elapsed_ms` | Median wall-clock milliseconds for a cold rebuild query. | lower is better |
| `p95_elapsed_ms` | 95th-percentile wall-clock milliseconds across retained cases. | lower is better |
| `mean_graph_visits` | Mean number of distinct Markdown files inspected per query. | lower is better at equal task success |

## 4. Expanded result table (40 cases)

Aggregates on **40** retained cases:

- `task_success_rate` = **0.85**
- `gold_hit_rate` = **0.871**
- `median_elapsed_ms` = **694.3900000000001**
- `p95_elapsed_ms` = **991.54**
- `mean_graph_visits` = **2.33**
- `max_graph_visits` = **8**

### Bucket summary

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

## 5. Baseline-to-revised comparison (HW-11 shared cases)

The expanded suite reuses the absent-fact and stopword controls from U0-HW-11. Full 8-case legacy packet remains under `evidence/evaluation/`.

| Case | Baseline visits | Revised visits | Delta | Baseline status | Revised status |
| --- | ---: | ---: | ---: | --- | --- |
| `fail_dragon_coronation` | 3 | 0 | -3 | no_evidence | no_evidence |
| `fail_stopwords` | 0 | 0 | 0 | unsupported | unsupported |

Material efficiency gain: dragon-coronation style absent facts drop to 0 graph visits via `return_absent_query_concepts` while keeping correct `no_evidence`.

## 6. Representative successful examples

### hit_phoenix_crown

`python main.py "Where was the Phoenix Crown lost?" --corpus sample --map baseline/scratch-eval-weighted-hit_phoenix_crown.json --rebuild`

- status=`found`; visits=3; decisions=`['follow_wikilink', 'search_neighbors', 'return_round_limit']`
- Top citation: `Items/Divine Relics/The Phoenix Crown.md`, line 3
- Passage excerpt: [[The Phoenix Crown]] is a [[Divine Relics|divine relic]] gifted to [[Solaris]] by a mighty [[Phoenix]], as a symbol of his dominion over it. [[The Phoenix Crown]] is said to have been lost somewhere on [[Phaedra]] durin

### hit_dragon_madness

`python main.py "What is Dragon Madness?" --corpus sample --map baseline/scratch-eval-weighted-hit_dragon_madness.json --rebuild`

- status=`found`; visits=3; decisions=`['search_neighbors', 'search_neighbors', 'return_full_term_match']`
- Top citation: `Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Burgdalin/Diseases/Dragon Madness.md`, line -1
- Passage excerpt: Dragon Madness

## 7. Representative unsuccessful / limited examples

### fail_moon_gate

`python main.py "What opens the Moon Gate?" --corpus sample --map baseline/scratch-eval-weighted-fail_moon_gate.json --rebuild`

- status=`partial_support`; visits=3; decision=`follow_wikilink`; top_file=`Items/Wondrous Items/Non-homebrew/Bag of Holding.md`
- success_condition: passage must mention Moon Gate and a key or opening mechanism; lexical distractors alone fail

### fail_blind_moon_festival

`python main.py "What happens during the Blind Moon Festival in Burgdalin?" --corpus sample --map baseline/scratch-eval-weighted-fail_blind_moon_festival.json --rebuild`

- status=`found`; visits=3; decision=`follow_wikilink`; top_file=`Locations/Celestial Bodies/Planets/Hospitable/Astea/Continents/Falyimoar/Governments/Empires/Burgdalin.md`
- success_condition: status=no_evidence; Blind Moon Festival is invented (Blind Sun cult exists, festival does not)

### obscure_tower_unobserved

`python main.py "What happens to the luminescent tower from the ancient inter-planar message when nobody is watching it?" --corpus sample --map baseline/scratch-eval-weighted-obscure_tower_unobserved.json --rebuild`

- status=`no_evidence`; visits=0; decision=`return_absent_query_concepts`; top_file=`None`
- success_condition: gold hit if passage says the tower disappears when unobserved

## 8. Variation, failures, and limitations

n=40 retained cases on one author vault (~739 notes). Conclusions do not generalize beyond this corpus, cold-rebuild maps, and compiled answers. Expected-hit misses (for example attunement) and expected-failure false leads (Moon Gate, Blind Moon Festival, Counterspell) show the agent can still retrieve related but wrong notes. Obscure probes are informational and should not be read as a deploy bar. Exact-term matching still misses paraphrases. Identity mode can spend the full eight-round budget. Corpus-wide concept scans raise cold-rebuild latency. `sample/` is gitignored; evaluators need the local vault to reproduce runs.

## 9. Provisional recommendation evidence

**Deploy or use within a defined scope:** overall `task_success_rate=0.85` on the 40-case set (hits=1.0, correct-rejections=0.7, obscure=0.85); `median_elapsed_ms=694.3900000000001`; citations resolve to real vault paths on successful lookups. Scope would be author-supervised proper-name / rules citation lookup on this vault with human review.

**Revise before use:** misleading leads remain on some absent/invented queries; attunement-style rules misses remain; obscure coverage is incomplete by design; HW-10 deploy bar is not fully measured. **Current provisional stance: revise before unsupervised use.**

**Do not use for the intended purpose:** not indicated by these runs. No corpus mutation, credential exposure, or persistent wrong-answer lock-in was observed. Misleading leads exist but are inspectable via traces.

## 10. Final-completion plan (before December 3)

1. Keep the expanded 40-case suite as the frozen evaluation set for the final report.
2. Reduce misleading distractors on Moon Gate / festival / Counterspell-style queries.
3. Fix remaining expected-hit misses (attunement subject seeding).
4. Cache corpus concept postings so absent-concept checks stay cheap.
5. Write the final report and four-minute presentation from `evidence/evaluation-expanded/evaluation-summary.json`.

Priority order follows evaluation evidence: misleading citations first, then remaining expected-hit gaps, then documentation/presentation.
