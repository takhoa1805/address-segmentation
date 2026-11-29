# Test data for address segmentation v2

## Quick use: `generated_test_data/` (the simple copy)

The exercise folder has a simple copy laid out exactly like `original_test_data/`:

| File | Content |
|---|---|
| `generated.json` | 32,895 generated cases (4,000 of them made up on purpose), with `address` and `result` only, like `public.json` |
| `generated_hard.json` | 1,584 cases that need an order prior or real-world knowledge (a stretch goal) |
| `generated_list_province.txt` | 34 provinces (all of them after the 2025 reform) |
| `generated_list_ward.txt` | 2,853 ward/commune names (all 3,321 official units; some names repeat across provinces) |
| `generated_list_street.txt` | 7,398 streets (the 409 original streets plus OSM streets of 338 wards) |

To score them with the notebook, copy them next to it as `test.json` and `list_*.txt`, and skip the download cell, which runs
`rm -rf test.json` and downloads the public files.

The `data/` folder below is the detailed version: the same cases with a `meta` object, split by category and by list size.

Each case has the same `address`/`result` shape as `public.json`, plus a `meta` object that the scoring cell ignores:

```json
{"address": "Ngõ 76 Phố Yên Phụ, P. Tây Hồ, TP.Hà Nội",
 "result": {"street": "Yên Phụ", "ward": "Tây Hồ", "province": "Hà Nội"},
 "meta": {"id": "prefix_variants-00012", "category": "prefix_variants", "ops": ["random_prefixes", "glued_prefix_maybe"],
          "source": "public#1", "level": "unambiguous", "profile_min": "public"}}
```

## Layout

```
data/
  lists/{public,extended,full}/list_*.txt   3 sizes of reference lists (see Profiles)
  tests/{public,extended,full}/test.json    cases valid for each list profile (with meta; full = generated.json + the 200 public cases)
  tests/by_category/NN_<category>.json      the same cases split by noise type (use with the full lists)
  tests/hard/hard.json                      1,584 cases that need an order prior or real-world hierarchy (NOT in test.json)
  db/admin_units_2025.json                  34 provinces → 3,321 wards with type (phường / xã / đặc khu)
  db/streets_by_ward.json                   province → ward → streets (real street-in-ward facts)
  db/heldout_streets_not_in_list.json       real streets deliberately left out of the street list
  db/street_db_wards.json                   the 338 wards whose streets are in the list
  stats.json                                counts
  tools/                                    scripts that produced everything (for reproducibility)
```

### Profiles (which lists to run a test file with)

| Profile | Provinces | Wards | Streets | Cases | Mimics |
|---|---|---|---|---|---|
| `public` | 32 | 125 | 409 | 8,056 | the original public lists, unchanged |
| `extended` | 34 | 340 | 7,398 | 29,351 | the slides' private design (~10 street wards per province) |
| `full` (= `generated_test_data/` lists) | 34 | 2,853 | 7,398 | 33,095 | worst case: every ward name is a possible distractor |

To run a profile: `.venv/bin/python tools/evaluate.py --profile <p>`.

## Categories (`meta.category`)

| # | Category | Cases | What changes |
|---|---|---|---|
| 00 | `public_original` | 200 | the instructor's public cases, untouched |
| 01 | `clean` | 999 | full prefixes, canonical order |
| 02 | `house_number` | 1,474 | `12/34/56`, `Ngõ 76`, `Ngách 34/9`, `Hẻm 50/3`, `Kiệt 19`, `K19`, `Số 12`, by region |
| 03 | `prefix_variants` | 1,966 | `P.` `P` `PX` `PhườngX` `X.` `TP.` `TPX` `Tp` `T.` `TX` `tỉnh`, dropped prefixes |
| 04 | `no_prefix` | 1,423 | no Phường/Tỉnh/Đường words at all |
| 05 | `separators` | 1,457 | no commas, `;`, ` - `, double spaces |
| 06 | `case` | 988 | all lower / ALL UPPER |
| 07 | `no_accent` | 1,602 | all diacritics removed |
| 08 | `encoding_tone` | 925 | Unicode NFD, `hoà`↔`hòa` tone placement, one component without accents |
| 09 | `reorder` | 1,945 | the 5 non-canonical orders of street/ward/province |
| 10 | `missing_parts` | 1,955 | 1 or 2 components dropped (expected `""`) |
| 11 | `typo_light` | 2,477 | one Vietnamese-typical typo: wrong tone (hỏi/ngã…), dropped tone, â→a, i/y, ch/tr s/x r/d/gi l/n n/ng c/t, keyboard slip, deletion, insertion, swap, Telex residue (`Nguyênx`), OCR (`rn`/`m`), split word |
| 12 | `typo_heavy` | 1,492 | 20–60% random character noise on one component (`meta.noise_ratio`) |
| 13 | `abbreviation` | 1,486 | `HCM`/`TP.HCM`/`HN`, initials `NTMK` `V.N.G` `B.T.X`, `Nguyễn Đ. Chiểu`, `Ng. Văn Linh`, `3/2`, `Đ.` for Đường |
| 14 | `glued_words` | 981 | `NinhKiều`, `SơnTrà`, `HồChí Minh` |
| 15 | `drop_first_letter` | 496 | leading `Đ` dropped (`oàn Hoàng Minh`), the pattern seen in public.json |
| 16 | `not_in_list` | 170 | real street that is not in the list, so expected street is `""` |
| 17 | `combo` | 2,817 | 2–4 of the above at once |
| 18 | `ward_province_all_units` | 2,844 | ward + province only, covering the 3,321 official units |
| 19 | `made_up_combo` | 2,000 | **fake combinations of real names**, like the teacher's "Võ Văn Tần, Bãi Cháy, tỉnh Cần Thơ": a ward put in a province where it does not exist. Expected = what the text says (`meta.ward_really_in` shows the real province) |
| 20 | `made_up_names` | 2,000 | **invented names** in no list (`Đường Kiều Tạo Nghĩa`, `Phường Lăng Liêm Nguyệt`, `Tỉnh Thịnh Châu Kim`). Expected `""` for them; the real parts are still expected (`meta.made_up` lists the invented names) |
| 21 | `no_separators` | 1,398 | **every separator removed**: no `,` `;` ` - ` and no prefix dots, so the parts run together (`Số 12 Đường Lê Lợi Phường Bến Thành TP Hồ Chí Minh`). Prefixes full / random / none, with house numbers, reordering, one part dropped, lower/upper case or no accents on top. Added later by `tools/gen_no_separators.py` with its own seed, so categories 00–20 are unchanged |

## How correctness is guaranteed

1. **Real combinations only.** Every case starts from a real (street, ward, province):
   - **Ward → province** comes from the official 2025 list. Three copies agree on all 3,321 (province, ward) pairs:
     GSO via [sunshine-tech/VietnamProvinces](https://github.com/sunshine-tech/VietnamProvinces), and sapnhap.bando.com.vn via
     [tranngocminhhieu/vietnamadminunits](https://github.com/tranngocminhhieu/vietnamadminunits) and
     [ThangLeQuoc/vietnamese-provinces-database](https://github.com/ThangLeQuoc/vietnamese-provinces-database).
     All 200 public (ward, province) pairs and all their Phường/Xã prefixes match it. The public lists match the GSO spelling exactly (125/125).
   - **Street → ward** comes from OpenStreetMap (Geofabrik extract, 27 Nov 2026). A street counts as in a ward only when ≥ 2 of its nodes lie inside the
     official ward polygon. Each polygon is matched to its ward by name and checked by the ward's official administrative-center coordinate.
     The method reproduces 188 of the 193 public triples and 389 of the instructor's 409 street names, so it is the instructor's own construction.
2. **Expected answers are exact list strings.** The noise is applied to the address text only.
3. **Each case must have exactly one reading.** The generator parses every case against all three `full` lists and keeps it only if every reading
   that fills the most slots gives the expected answer. Noised words must also be strictly closer (accent-free edit distance, margin ≥ 2) to their
   true entry than to any other entry in any list. Typos that land on another real name are rejected, and so is `Trần`/`Trấn` without accents.
4. **Two-step check.** `tools/validate.py` re-checks the exported files independently:
   - every value is in the list it will run with
   - every ward is in its province
   - every street is in its ward
   - no address appears twice with different answers
   - in noise-free categories, every expected name is visible in the address

   Result: 0 errors.

### Made-up data (categories 19–20)

The Q&A says addresses are "not all, but mostly" real, and the teacher said that for "Võ Văn Tần, Bãi Cháy, tỉnh Cần Thơ" you return what is written.
- `made_up_combo`: every (ward, province) pair is **certified fake** against the official list. The expected answer is the written names, never a "corrected" province.
  So a solver must not let real-world knowledge override clear text.
- `made_up_names`: an invented name is built from Vietnamese syllables. It is not in any list and is < 60% similar to every list entry, so it can't pass for a typo.
  Its slot is expected `""`.
- Both categories keep only cases that are unambiguous from the text alone. No order prior or hierarchy is allowed to rescue them.

## Known limits

- **Street names are as OpenStreetMap contributors typed them**, the same as the instructor's list (`Dế Thám`, `Lê Văntám`). Junk was filtered:
  bridges, numbered alleys, house addresses, admin words, punctuation, non-Latin text.
- **4 wards have a disputed type** between sources (Hải Phòng: Vĩnh Hòa, Việt Hòa; Cần Thơ: Phong Điền, Tân Lộc). They are never written with a
  Phường/Xã prefix.
- **`hard/hard.json`** holds cases where the text alone allows two answers. 428 need the street → ward → province order, and 1,054 need real-world
  knowledge (for example `Bồ Đề, Ngọc Lâm, Hà Nội` without prefixes). They have one correct answer but aren't purely textual, so they are kept out of the main test files.
- **`typo_heavy` at 50–60%** is deliberately garbled ("có thể sai 60%"). Each case was kept only if the truth is still the unique nearest entry.
- **`not_in_list`** keeps only held-out streets whose closest list street is < 60% similar.
