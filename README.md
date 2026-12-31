# Vehicle Name Normalizer

Turn messy vehicle names into clean, consistent make / model / year records — and flag the ones a human should check instead of guessing.

```text
"chevy silverado 1500 '19"     →  Chevrolet | Silverado 1500 | 2019        | matched
"VW Golf mk7 1.6 TDI"          →  Volkswagen | Golf | Mk7                  | matched
"Merc C200 2015-2018"          →  Mercedes-Benz | C-Class | 2015–2018      | matched
"Ford F 150"                   →  Ford | F-150                             | matched
"Ram 1500"                     →  Ram | 1500  (not Dodge — see reason)     | review
"golf cart battery"            →  —                                        | unmatched
```

> Status: **work in progress.** Results below are filled in from the evaluation script, not estimated.

## Why

Vehicle lists from spreadsheets, file names, scraped catalogues and staff input rarely agree with each other. "Chevy" and "Chevrolet", "F150" and "F-150", "Mercedes", "Merc" and "MB" end up as different vehicles, and every report built on top of them is wrong.

This tool cleans those names with a reviewable alias table and a scoring step. Anything it is not sure about goes to a review list with the reason, so nothing lands in the wrong folder or row silently.

It comes from day-to-day work: I manage IT for an automotive glass dealer, where matching vehicles to the right part depends on getting make, model and year right.

## Features

- **Make and model matching** with an editable alias table (`Chevy → Chevrolet`, `F 150 → F-150`) and fuzzy matching for typos
- **Year and generation extraction**: `2019`, `'19`, `2015-2018`, `14 - 18`, open-ended `2014-` and `2014+` (year_to left empty), `Mk7`, `E210`, `W205`; engine sizes like `1.6` are not mistaken for years
- **Confidence score and status** for every row: `matched`, `review` or `unmatched`, each with a short reason
- **Excel report**: results, review list, summary and suggested new aliases on separate sheets
- **Works on file names too**: sort thousands of files into `Make/Model` folders, with a dry run first and an undo log
- **Source-tracked reference data**: every make and model records where it came from and under which license
- **No external calls at run time**: reference data is built once and stored in the repo

## Quick start

```bash
git clone https://github.com/fmcoskun/vehicle-name-normalizer.git
cd vehicle-name-normalizer
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# Normalize a CSV or Excel column
vnorm normalize data/samples/messy_names.csv --column name --out output/report.xlsx

# Preview sorting files into Make/Model folders (nothing is moved)
vnorm sort-files ./templates --out ./sorted --dry-run

# Measure accuracy against the labelled sample
vnorm evaluate data/samples/messy_names.csv data/samples/expected.csv
```

## Demo

![Demo: the sample list in the Streamlit app, filtered to the review rows](docs/demo.gif)

A small web page for people who do not use the command line: upload a CSV or Excel file, choose the column, check the results by status and download the same Excel report the CLI writes. It runs on your own computer, and the list is not sent anywhere.

```bash
pip install -e ".[app]"
streamlit run app/streamlit_app.py
```

The recording uses the synthetic sample list only.

## Output

| input | make | model | year_from | year_to | generation | confidence | status | reason |
|---|---|---|---|---|---|---|---|---|
| chevy silverado 1500 '19 | Chevrolet | Silverado 1500 | 2019 | 2019 | | 97 | matched | alias: chevy |
| VW Golf mk7 1.6 TDI | Volkswagen | Golf | | | Mk7 | 95 | matched | generation code |
| Ram 1500 | Ram | 1500 | | | | 78 | review | brand split from Dodge in 2010; year missing |

The Excel report has four sheets: **Results**, **Review**, **Summary** and **Alias suggestions**.

The full output also has the column `matched_alias`, and the Excel sheets start with `row`, the row number in the input file. Use `--format csv` or `--format json` (or an `--out` name ending in `.csv` / `.json`) for plain results. An existing file is only overwritten with `--force`.

## Sorting files

```bash
vnorm sort-files ./templates --out ./sorted --dry-run   # show what would happen
vnorm sort-files ./templates --out ./sorted             # copy
vnorm sort-files ./templates --out ./sorted --move      # move
vnorm undo ./sorted/sort_log.csv                        # move everything back
```

Files go to `Make/Model/`, unclear names to `_review/` and other files to `General/`. Only the file name counts, not the folder it is in. No file is ever overwritten: if a name is taken, the new file gets a number (`golf_2.pdf`). Every copy is compared with its original by SHA-256, and `sort_log.csv` lists what went where.

## How it works

```text
input ─▶ clean ─▶ extract year / generation ─▶ match make ─▶ match model ─▶ score ─▶ report
          │                                       │             │
          unicode, case,                          alias table + fuzzy match,
          punctuation                             limited to models of that make
```

1. **Clean**: normalize unicode (`Citroën`, `Škoda`), case, punctuation and spacing.
2. **Extract**: pull out years, year ranges and generation codes before matching, so they do not confuse it.
3. **Match make**: exact alias first, then fuzzy match above a threshold.
4. **Match model**: only among the models of the matched make, so "Golf" never matches a Ford.
5. **Score**: combine match quality, ambiguity and missing parts into 0–100. Defaults: `≥ 90` matched, `70–89` review, `< 70` unmatched. Thresholds can be changed in `vnorm.toml`:

   ```toml
   [thresholds]
   matched = 90
   review = 70
   ```

## Reference data and licensing

| Source | Used for | License |
|---|---|---|
| NHTSA vPIC API | US makes and models | US government data, check the current terms |
| Wikidata | European and other market models | CC0 |
| `data/reference/aliases.yaml` | Nicknames, abbreviations, local spellings | This repo (MIT) |

Coverage: about 80 makes across Europe, Türkiye, Asia and North America, including commercial vehicles, buses and a few construction machines, listed in [`makes_config.yaml`](data/reference/makes_config.yaml). Fifteen of them have hand-checked aliases and generation codes; the rest are built from the sources and improved over time.

To rebuild the data after editing `makes_config.yaml`, `aliases.yaml` or `manual.yaml` (needs network; responses are cached in `cache/`):

```bash
pip install -e ".[scripts]"
python scripts/fetch_vpic.py && python scripts/fetch_wikidata.py && python scripts/build_reference.py
```

A new make also needs its Wikidata id in `source_ids.yaml`.

Each reference row has a `source` column. See [`data/reference/SOURCES.md`](data/reference/SOURCES.md). No data was copied from commercial vehicle databases.

## Accuracy

Measured on the 333 synthetic names in `data/samples/` with `vnorm evaluate`:

| Metric | Rows | Share |
|---|---|---|
| Rows | 333 | |
| Matched correctly | 278 | 83.5% |
| Matched incorrectly | 0 | 0.0% |
| Sent to review | 31 | 9.3% |
| Unmatched | 24 | 7.2% |

A match counts as correct only if make, model, years and generation are all right, and as incorrect if the name should have gone to review. Of the unmatched rows, 21 are not vehicles and 3 are vehicles the tool did not recognize.

Read these numbers as a best case. The names were labelled before the tool first ran on them, and that run gave 275 correct and 1 incorrect; three gaps it showed were then fixed. The names also come from the same author as the alias table, so real lists will do worse. Label a few hundred of your own names to know how much.

The goal is fewer wrong matches, not fewer review rows: a name sent to review costs a minute, a wrong match costs a wrong part.

## Project structure

```text
src/vnorm/      cleaning, extraction, matching, scoring, reports, CLI
data/reference/ makes, models, aliases and their sources
data/samples/   synthetic messy names and expected results
scripts/        build reference data from NHTSA vPIC and Wikidata
app/            optional Streamlit demo
tests/          unit and end-to-end tests (no network)
```

## Roadmap

- [x] Core pipeline and CLI
- [x] Excel report
- [x] File sorting with dry run and undo log
- [x] Evaluation results in this README
- [x] Streamlit demo
- [ ] Turkish and Persian display names

## License

MIT. Reference data keeps the license of its source (see above).
