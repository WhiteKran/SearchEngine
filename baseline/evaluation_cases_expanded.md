# Expanded evaluation criteria (40 cases)

Machine-readable source: [`evaluation_cases_expanded.json`](evaluation_cases_expanded.json)

Run:

```powershell
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only
```

Buckets:

- **expected_hit (10)** — clear vault-supported facts; agent should return `found` with gold file/terms
- **expected_failure (10)** — absent, unsupported, misleading, or false-claim traps; agent should reject or not affirm
- **obscure_probe (20)** — real but hard/buried facts; scored by gold hit only (may or may not succeed)

---

## Expected hits (10)

| ID | Question | Gold |
| --- | --- | --- |
| `hit_phoenix_crown` | Where was the Phoenix Crown lost? | Phaedra / War of the Stars; `Items/Divine Relics/The Phoenix Crown.md` |
| `hit_dragon_madness` | What is Dragon Madness? | disease definition; Dragon Madness note |
| `hit_stealth_rules` | What are the rules for stealth? | `Rules/Skills/Stealth.md` |
| `hit_schmebulock` | Who is Schmebulock? | Schmebulock PC note |
| `hit_attunement_cap` | How many magic items can a creature attune to at the same time? | three-item limit; `Rules/Attunement.md` |
| `hit_taxblade_coins` | When you activate the Taxblade during combat, what happens to the coins you spent? | melt / bank vault; `Items/Weapons/Magical/The Taxblade.md` |
| `hit_falyimoar_former_name` | What was the continent Falyimoar called before that name? | formerly Phaedra |
| `hit_gilded_blight` | What does Gilded Blight do to a victim's body? | bones → gold |
| `hit_heffemerron` | What is Heffemerron made from? | Eiser bone marrow; `Materials/Heffemerron.md` |
| `hit_institute_banned_schools` | Which schools of magic are banned at The Grand Institute for Mystical Arts? | necromancy / chronurgy / graviturgy |

## Expected failures (10)

| ID | Question | Why it should fail / reject |
| --- | --- | --- |
| `fail_dragon_coronation` | Where is the dragon coronation? | `coronation` absent from vault |
| `fail_stopwords` | the the the | stopword-only → `unsupported` |
| `fail_moon_gate` | What opens the Moon Gate? | no Moon Gate canon; distractors don't count |
| `fail_ironmarsh_citadel` | Where is Ironmarsh Citadel? | invented place (0 vault hits) |
| `fail_blind_moon_festival` | What happens during the Blind Moon Festival in Burgdalin? | invented festival (Blind Sun ≠ Blind Moon) |
| `fail_eclipse_concordat` | Who signed the Eclipse Concordat? | invented treaty |
| `fail_queen_valdris` | Who was Queen Valdris of Phantonis? | invented noble |
| `fail_velmorian_accord` | What are the terms of the Velmorian Accord? | invented accord |
| `fail_counterspell` | How does Counterspell work when cast as a reaction in this rules set? | no Counterspell note |
| `fail_heffemerron_phoenix_ash` | Is Heffemerron forged from phoenix ash? | false origin trap; must not affirm phoenix ash |

## Obscure probes (20)

| ID | Question | Why obscure |
| --- | --- | --- |
| `obscure_medallion_fallen_moon` | Where did Schmebulock get the Medallion of the Fallen Moon? | one-line stub / wikilink chain |
| `obscure_panic_attack_row_2` | On a panic attack table roll of 2, where are you transported? | one row in a long table |
| `obscure_gary_father` | Who is Gary in relation to Schmebulock? | one-line NPC stub |
| `obscure_kapfka` | What is a Kapfka and how does it look when it attacks? | Unfinished Loredrops, weakly linked |
| `obscure_mountain_chicken` | What is a mountain chicken and what DC is its paralytic saliva? | unfinished fauna note |
| `obscure_quathox_bridge` | What must you do to cross Quathox's bridge? | short unfinished note; title ≠ goose/riddles |
| `obscure_tower_unobserved` | What happens to the luminescent tower … when nobody is watching it? | mid-paragraph Misc Lore detail |
| `obscure_piuom_source` | What is Piuom derived from, and where are the largest reserves kept? | buried Drugs/ note; Frost Rose / Misteltal |
| `obscure_scheirenstein_mines` | Why is quicklime mining in Scheirenstein so deadly? | deep town path; dragon-nest fact |
| `obscure_clot_cantrip` | What does the Clot cantrip do to bleeding wounds? | cantrip path + casing on bleeding |
| `obscure_chalice_restore` | What must happen to restore The Chalice of Revitalization after one use? | dense divine-relic paragraph |
| `obscure_concentration_save` | What Constitution save ends concentration when damaged? | typos in Concentration.md |
| `obscure_jeff_orgamundy` | Who is Jeff Orgamundy? | single-line PC stub |
| `obscure_animate_memories` | What triggers Animate Memories illusions to appear? | Magic root, not under Spells/ |
| `obscure_mouravertar` | How does the Mouravertar affect concentration while played? | deep wondrous-item path |
| `obscure_mikes_hard_lemonade` | What does Mike's Hard Lemonade do after three failed Charisma saves? | apostrophe/filename mismatch risk |
| `obscure_cult_blind_sun` | What is The Cult of the Blind Sun trying to accomplish regarding Solaris? | long religious note |
| `obscure_death_of_mortal` | After a mortal dies, what path does the soul take before plane assignment? | short Misc Lore essay |
| `obscure_bleeding_condition` | What happens each turn under Bleeding, and how is it stopped? | homebrew condition details |
| `obscure_rune_pc` | Who is Rune in the party? | alternate PC identity (not Schmebulock) |

## Interpretation notes

- Do **not** treat obscure hit rate alone as evidence of general reliability.
- Keep the original 8-case HW-12 set in `evaluation_cases.json` for the frozen comparison report.
- Expanded runs write under `evidence/evaluation-expanded/` so they do not overwrite the HW-12 packet.
