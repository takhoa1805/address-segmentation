# Address Segmentation v2: our approach

**Visual walkthrough:** [How the address solver reads an address](https://claude.ai/artifact/91GpqGFdUsy9zTxYU1euu7)
shows diagrams of the pipeline, scoring, decoding and fuzzy search, plus a step-by-step trace of five real addresses
(local copy: `docs/algorithm_explainer.html`).

## Problem
Split one noisy Vietnamese address (typos, missing accents, abbreviations, random order, missing parts) into **street, ward and
province**. Each answer must be an exact string from the given lists, or `""`. Each `process()` call must take **≤ 0.1 s at most and
≤ 0.01 s on average**. Machine learning is not allowed.

## How we worked: test-driven
1. **Analyse.** We read the slides, the notebook, the FAQ and the 200 public cases, and listed the rules, constraints and data traps (`ANALYSIS.md`).
2. **Generate tests.** The public set is easier than the private one, so we built about 30k cases from **real** (street, ward, province) combinations,
   using the official 2025 administrative list and OpenStreetMap. Each case carries one noise type: typos, no accents, abbreviations, reordering,
   glued words, missing parts, names that aren't in the list, made-up combinations, and so on. Cases come in 3 list sizes (`data/README.md`).
3. **Design the algorithm.** We compared the options against the time limit (below).
4. **Implement in phases.** Each phase makes a group of test categories pass without breaking earlier ones (`IMPLEMENTATION_PLAN.md`).

## Algorithm
**Preprocess.** Normalize Unicode and tone placement, lowercase, and keep an accented copy and an accent-free copy. Split glued prefixes
(`PhườngX`, `TPX`), then tag prefix hints (Phường/Tỉnh/Đường…) and house numbers. Tags are hints and never delete text.

**Index (built once in `__init__`, which is untimed).** Every list name is stored in hash maps under several keys: with accents
(tone-placement-insensitive, so `hoà` = `hòa`), without accents, glued without spaces, and a few aliases (`hcm`, `tphcm`, `hn`, `ql 4d`,
`3/2`, and `TP.ĐN` / `TP.CT` / `TP.HP`, since only the 6 centrally-run cities can follow "TP"). An initials index (`ntmk`, `cmt8`) serves abbreviations, and a character-bigram inverted index per level serves typos.

**Search, as a cascade ordered by trustworthiness, then cost:**

| Level | Method | Cost |
|---|---|---|
| L0 | exact hash with accents, over every word span | O(1) per span |
| L1 | exact hash without accents, glued words, glued prefixes (`PhườngHòa`, `thành phốđà`) | O(1) per span |
| L2 | initials / partial abbreviations (`NTMK`, `N.T.M.Khai`, `Ng. Văn Linh`, `Nguyễn T. M. Khai`), verified word by word, unique only. Bare 2-letter initials (`P.NK`) only right after a prefix of the same level | O(1) + small group |
| L3 | bigram top-25 retrieval + `editdistance` verification, only on text the exact levels left unexplained | ~0.1–1 ms |

L0–L2 always run. L3 runs only for unexplained regions and only before a **40 ms internal deadline**. A fuzzy match is accepted on three tiers:
similarity ≥ 0.82, or ≥ 0.70 with context (a matching prefix or an empty slot), or ≥ 0.62 with context and a 0.10 margin over the runner-up.
The tiers were chosen by grid search on the generated categories.

**Decode.** Pick the best combination of non-overlapping (street, ward, province) candidates, with "empty" allowed for each slot. The score is the
match quality per word, plus a prefix-hint bonus or penalty, a small position prior and an order bonus. A **weak** match (accent conflict, glued,
abbreviation, fuzzy, or right after a prefix of another level) is only allowed when every name word in its region is explained. This is what keeps
invented names (`Đường Vũ Kiết Kinh`) from grabbing a nearby real name (`Vũ Kiệt`). No real-world hierarchy is used, so made-up combinations follow
the text.

## Why this design
- **Hashing first.** The exact lookups are both the fastest and the most reliable, and most inputs are solved there.
- **Several keys per name.** One lookup covers full names, names without accents, glued words and abbreviations.
- **Fuzzy search only when needed, always time-boxed.** Brute-force edit distance against about 7k–24k names is far too slow in Python. Indexed
  candidate retrieval keeps the work small and bounded.
- **Joint decoding instead of greedy.** It handles random order and names shared between lists (`Hồng Hà` as ward and street, `Lào Cai` as ward and province).

## Pros and cons
| Pros | Cons |
|---|---|
| Fast: most cases take microseconds, with a hard time cap | Many weights and thresholds to tune |
| Works with any list (built at run time), so private lists are fine | Heavy noise (≥ 50%) and very short abbreviations stay ambiguous |
| Explainable and deterministic, with no ML | Telling heavy typos (must match) from made-up names (must be `""`) is a trade-off |
| Never crashes: always returns an answer | Indexes use memory (several key variants per name) |

## Results
Measured on 28 Nov 2026 on a Mac, with `tools/evaluate.py`, which mirrors the notebook's scoring. The submission notebook was also run top to bottom.

**Scores (notebook formula, correct / 3N × 10)**

| Test set | Cases | Score / 10 | Max time | Avg time |
|---|---|---|---|---|
| Official public test, downloaded by the notebook's own gdown links, **Run all** on `submission/Group_xx/Group_xx.ipynb` | 200 | **10.0** (600/600) | 0.4 ms | 0.1 ms |
| Updated public test (`new_test_data/test.rar`, 40 new cases), after the 2-letter abbreviation fix of 29 Nov 2026 (before: 9.94, 716/720) | 240 | **10.0** (720/720) | 0.4 ms | 0.07 ms |
| Generated, `public` lists (32 / 125 / 409) | 7,688 | **10.0** | 0.6 ms | 0.08 ms |
| Generated, `extended` lists (34 / 340 / 7,398) | 27,953 | **9.98** | 1.7 ms | 0.16 ms |
| Generated, `full` lists (34 / 2,853 / 7,398), also run through the notebook | 31,697 | **9.98** | 3.9 ms | 0.18 ms |
| 36k-street list (real + 29k random distractors) | 10,566 | 9.88 | 3.8 ms | 0.24 ms |
| `hard.json` (needs order or real-world knowledge, not a target) | 1,482 | 8.69 | 1.4 ms | 0.11 ms |
| Python 3.9 without `editdistance` (pure-Python fallback), `full` | 31,697 | 9.98 | 6.1 ms | 0.38 ms |

Limits are max ≤ 100 ms and average ≤ 10 ms, so the margin is ≥ 25× on max and ≥ 40× on average, enough for Colab's slower CPU. `__init__` takes ≤ 0.1 s.

**Per category (`full` profile, % of cases with all 3 fields right)**

| 100% | ≥ 99.6% | lower |
|---|---|---|
| public_original, clean, house_number, prefix_variants, no_prefix, separators, case, encoding_tone, reorder, missing_parts, glued_words, drop_first_letter, not_in_list, ward_province_all_units, made_up_combo | abbreviation 99.93, no_accent 99.94, combo 99.79, typo_light 99.64 | made_up_names 97.80, typo_heavy 94.17 |

Every per-field target of `IMPLEMENTATION_PLAN.md` §6 is met on all three profiles (`pytest tests/`: 24 passed). There were 0 exceptions on all files,
on 300 random-garbage inputs, on 10 kB inputs and on broken lists.

**Remaining failures and the trade-off we chose**
- **Heavy typos against invented names.** At 50–60% noise the true name and an unrelated name can be equally far from the text. Stricter thresholds
  raise `made_up_names` to ~98.2% but drop `typo_heavy` to ~93%. The private test is described as "can be 60% wrong", so we kept the setting that
  favors heavy typos.
- **`hard.json`.** Cases like `Bồ Đề, Ngọc Lâm, Hà Nội`, with no prefixes, need real-world knowledge. The optional hierarchy phase (P8) was not
  built, because it would risk `made_up_combo` (100%) and needs a database shipped through gdown.
- **A few odd list entries** (`01 Nguyễn Văn Trỗi`, `A-10` written `ĐA-10`) start with what looks like a house number or a prefix.

**Files:**
- `solution/solution.py`: the only source (`class Solution` plus imports)
- `submission/Group_xx/Group_xx.{ipynb,py}`: built by `tools/export_notebook.py --team Group_xx`
- `tools/evaluate.py`, `tests/`
- test data:
  - `original_test_data/`: the official public test
  - `generated_test_data/`: all generated cases, in the same simple format
  - `data/`: the detailed version, by category and list size
