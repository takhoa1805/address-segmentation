# Address Segmentation v2 (2-level addresses): requirements analysis

Sources: `3. Address segmentation.pdf` (slides), `GettingStarted_v2.ipynb`, the "Quick start_v2" Google Doc,
`faq.jpeg` (group summary of rules) and the HCMUT AA_HK261_CQ Telegram Q&A from 26 Nov.

## 1. Task contract

| Item | Value |
|---|---|
| Input to `process(s)` | One free-text Vietnamese address string (OCR-like, noisy) |
| Reference data | 3 flat lists passed to `__init__`: `list_province`, `list_ward`, `list_street` (no hierarchy between them) |
| Output | `{"province": str, "ward": str, "street": str}`. Each value is an **exact string from the matching list**, or `""` if that component is absent or not in the list |
| Address model | New 2-level model after the 2025 reform (34 provinces). The address has only street, ward/xã and province. No district (quận/huyện); the teacher confirmed "chỉ còn địa chỉ mới" (new-format addresses only) |
| Scoring | Each sample is worth 3 points (one per field, exact equality after `_judge_normalize`, which is the identity function in the provided notebook). Score/10 = correct / (3·N) · 10 |
| Final grade | 80% private test + 20% public test |
| Speed | `process()` only is timed: **max ≤ 0.1 s, average ≤ 0.01 s**. `__init__` is not timed |
| Method | **No machine learning**, only algorithms |

## 2. Submission and grading rules (Quick start_v2)

- The notebook goes in Colab and is named `Group_xx`. Cell 1 holds the team name, cell 2 gdown for our own DB/indexes (files shared "anyone with link"
  and kept available after grading), cell 3 all `pip install`s, cell 4 imports, cell 5 `class Solution`.
- **All code must live inside `class Solution`**: preparation in `__init__`, answering in `process`.
- The last 2 cells are replaced at grading. The next-to-last cell downloads the **private test.json and the lists**, so the lists can
  differ from the public lists and the code must stay generic.
- The notebook is run once with Run all. **If it fails twice, the score is 0.** A per-sample exception only zeroes that sample, but a crash in
  `__init__` zeroes everything.
- Submit both `Group_xx/Group_xx.ipynb` (outputs cleared) and `Group_xx/Group_xx.py` to LMS.

## 3. Rules clarified in class discussion

1. Component order is **not fixed**. Any part can be missing (for example street + city with no ward, or no city).
2. Besides prefix abbreviations (P., TP, T., X.), **names themselves can be abbreviated** (`ltk`, `HCM`, `HN`, …).
3. Input can have typos, missing diacritics, missing commas and special characters.
4. If a component is not in the list, return `""`.
5. Fuzzy tolerance agreed by the group is up to 60% error: a DB string ≥ 40% similar to the input text may be treated as a match. This is our
   tuning knob, not the grading rule. Grading is still an exact match of the returned string.
6. Abbreviations are ambiguous (`ltk` can be Lý Thái Tổ, Lê Thánh Tông or Lê Trọng Tấn), so the result should make real-world sense.
7. Q&A on real addresses: the street+ward+province combination **is mostly real**. The house number is synthetic. There is no case like
   "Phường Vườn Lài, Hà Nội".
8. Teacher on a fake combination ("Võ Văn Tần, Bãi Cháy, tỉnh Cần Thơ"): "if the database has Bãi Cháy of Cần Thơ, return Bãi Cháy, Cần Thơ".
   **Our reading:** return what the text says. Real-world knowledge may break ties but must not overwrite a clearly written component.

## 4. Public data findings (200 samples, lists 32 / 125 / 409)

- Every expected answer is a non-empty exact list string. 31/32 provinces, 86/125 wards and 177/409 streets are used.
- Samples 0–99 are clean: `[Đường|Phố|Ngõ N|Hẻm N|Kiệt N|Ngách a/b] <street>, Phường|Xã <ward>, Thành phố|Tỉnh <province>`.
- Samples 100–199 are noisy: house numbers (`124/70/108/109`, `74/59 B`), glued prefixes (`PhườngHòa Cường`, `TPĐà Nẵng`, `TỉnhNghệ An`,
  `PBồ Đề`, `TQuảng Trị`), `P.`, `P`, `X.`, `T.`, `TP.`, dropped prefixes, double spaces and **a dropped leading `Đ`** (`oàn Hoàng Minh`,
  `ặng Thái Thân`, `ại lộ Bình Dương`).
- None of these appear in the public set: reordering, missing components, no-diacritics text, name abbreviations. The private set will be harder
  than the public set, so we need our own noisy test generator.
- Traps in the lists:
  - Near-duplicates whose output must stay exact: `Trần Hưng Đạo`/`Trấn Hưng Đạo`, `Đinh Công Tráng`/`Đinh Cõng Tráng`, `Nguyễn Du`/`Nguyễn Dữ`.
    The expected answer is the typo variant when the input has the typo, so the **accent-exact match must win** over the accent-free match.
  - The same string appears in several lists: `Lào Cai` (ward + province), `Phú Thọ` (street + province), and `Bồ Đề`, `Hoàn Kiếm`, `Hồng Hà`,
    `Nguyễn Trãi`, `Phú Lợi`, `Quang Trung`, `Việt Hưng`, `Điện Biên Phủ` (ward + street). One text span cannot fill two slots, but
    `Ngõ 573 Đường Hồng Hà, Phường Hồng Hà` → street = ward = Hồng Hà.
  - Old province names are now wards: `Bắc Giang`, `Bắc Kạn`, `Bạc Liêu`, `Hà Nam`, `Hòa Bình`, `Bình Dương`, `Bình Phước`, `Hà Giang 1/2`.
  - Some streets start with digits or are digits only: `1`, `12`, `3 Tháng 2`, `2 Tháng 9`, `Số 4A`, `B5`, `D30`, `N4`. Stripping house numbers
    naively breaks these, and `Đường số 8` → `Số 8`.
  - Some streets contain a prefix word as part of the name: `Ngõ Hợp Nhất`, `Đại lộ Bình Dương`, `Khu Dân Cư Đông Phú`, `Quốc Lộ 4D`,
    `Hẻm Số 60 Đường Cách Mạng Tháng 8`. We cannot always strip `Ngõ/Hẻm/Đại lộ`, so we should match both with and without the prefix.
  - Output case comes from the list: `Sư Đoàn 3 Sao vàng` → `Sư Đoàn 3 Sao Vàng`, `Quốc lộ 4D` → `Quốc Lộ 4D`.
  - Initials are ambiguous even in the small list: `ltt` → 5 streets, `nt` → 7 streets.
- The public lists have 32 provinces. Cao Bằng and Đắk Lắk are missing, which suggests the private lists differ. The slides mention
  "34 provinces × 10 wards × ~70 streets", about **340 wards and about 24k streets**, so the design must handle that size within 10 ms on average.

## 5. Open questions

| # | Question | Why it matters | Working assumption |
|---|---|---|---|
| Q1 | Does the private test use the same lists as the public test, or bigger ones (~340 wards / ~24k streets)? | Indexing strategy and speed | Design for about 24k streets |
| Q2 | Is the grading `_judge_normalize` the identity function (case- and diacritic-sensitive)? | Whether near-duplicates and case matter | Yes, return exact list strings |
| Q3 | May we gdown our own real-world hierarchy DB (province → ward → street, crawled from public sources) to break ties? Outputs still come only from the given lists? | The `ltk` rule and Q&A #1 need real-world knowledge, which the flat lists cannot give | Allowed; use only as a tie-breaker |
| Q4 | Library policy: is `rapidfuzz` and similar acceptable, or must the core algorithms (edit distance, trie, index) be our own? | It is an algorithms course with a possible report | Implement the core ourselves (pure Python), `editdistance` at most |
| Q5 | Deadline and date of the partial private-data release ("2 days before deadline"), and our Group number | Planning | — |
| Q6 | Slides say "runs on a machine without internet", the Quick start says Colab + gdown | Whether a downloaded DB is usable | The Quick start is newer, so Colab with internet |

## 6. Proposed approach (algorithmic, no ML)

1. **`__init__` (untimed): build indexes for each list.**
   - Normalized keys at 3 levels: NFC + lowercase; then accent-free (đ→d); then accent-free with spaces removed (for `ThuanThanh`).
   - Exact hash maps per level.
   - Character n-gram (bigram/trigram) inverted index for fuzzy candidate retrieval.
   - Initials index (`ltk`, `hcm`, `hn`) plus a small alias table (`tphcm`, `sg`, `hn`).
   - Optional: the real-world hierarchy from Q3.
2. **`process()` preprocessing.** Unicode NFC, split glued prefixes (`PhườngX`, `TPX`, `TX`, `P.X`), unify separators, tokenize, and tag
   prefix tokens (`p/phường/x/xã` → ward hint, `t/tỉnh/tp/thành phố` → province hint, `đường/phố/ngõ/hẻm/kiệt/ngách` → street hint).
   Mark house-number tokens as "probably skip" but do not delete them (`3 Tháng 2`).
3. **Candidate generation.** For every token span of length ≤ max name length: exact lookup (accent level first) → initials lookup → fuzzy
   lookup via the n-gram index, verified with bounded Levenshtein/Damerau distance (early exit) and a similarity floor of about 0.4.
4. **Joint decoding.** Pick ≤ 3 non-overlapping spans, one per slot (or empty), to maximize
   `match quality + prefix-hint bonus + position prior (province right, street left) + hierarchy consistency bonus`.
   With only 3 slots and top-k candidates, a small exhaustive search or DP over spans is enough.
   Tie-breaks: accent-exact > accent-free > fuzzy; longer span; hierarchy-consistent.
5. **Safety.** Wrap everything in `try`. Never raise. Return `""` on low confidence.

Complexity per query is about O(T·K) span lookups (T tokens ≤ 25, K ≤ 6) plus bounded edit distance on a few candidates, which fits within 10 ms in Python.

## 7. Next steps

1. Local harness `evaluate.py`, a copy of the notebook scoring loop that prints per-field accuracy, failures and timing.
2. A noise generator that turns the public answers into harder cases (reorder, drop parts, strip accents, abbreviate names, typos, glue prefixes)
   to approximate the private test.
3. A baseline `Solution` (exact + accent-free matching with prefix hints), then add fuzzy, initials and decoding step by step and measure each.
4. Export into the notebook cells and produce the `.py` copy.
