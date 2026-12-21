# Implementation plan — Vehicle Name Normalizer

Brief for the coding session. Read README.md first; it describes the finished product. Build it in the phases below, one phase per commit or PR, and do not start a phase until the previous one's tests pass.

## Ground rules

- Python 3.11+. Dependencies: pandas, openpyxl, rapidfuzz, typer, pyyaml, requests (scripts only). Dev: pytest, ruff. Optional extra `app`: streamlit.
- Package name `vnorm`, src layout, CLI entry point `vnorm`.
- **No network in tests or at run time.** Only `scripts/` call external APIs; their output is committed as CSV.
- **No real company data.** All samples are synthetic. Do not use any dealer or customer data.
- Never move or overwrite user files except in `sort-files` without `--dry-run`; that command copies by default, `--move` is opt-in, and it writes an undo log.
- Keep functions small and typed; dataclasses for results. ruff clean.
- Fill the README "Accuracy" table only with numbers produced by `vnorm evaluate`.

## Repository layout

```text
vehicle-name-normalizer/
├── README.md
├── IMPLEMENTATION_PLAN.md
├── LICENSE                      # MIT
├── pyproject.toml
├── .gitignore                   # .venv, output/, cache/, __pycache__
├── src/vnorm/
│   ├── __init__.py
│   ├── models.py                # Result, Reference dataclasses
│   ├── clean.py                 # normalize text
│   ├── extract.py               # years, ranges, generation codes
│   ├── reference.py             # load makes/models/aliases
│   ├── matcher.py               # make + model matching, scoring
│   ├── pipeline.py              # normalize_one / normalize_many
│   ├── report.py                # Excel report
│   ├── files.py                 # sort-files, undo log
│   ├── evaluate.py              # metrics vs expected.csv
│   └── cli.py                   # typer app
├── data/
│   ├── reference/
│   │   ├── makes_config.yaml    # makes to cover, tier 1 / tier 2 (edit this)
│   │   ├── makes.csv            # make_id, name, source, license
│   │   ├── models.csv           # model_id, make_id, name, year_from, year_to, source, license
│   │   ├── generations.csv      # model_id, code, year_from, year_to, source (small, curated)
│   │   ├── aliases.yaml         # make and model aliases
│   │   └── SOURCES.md
│   └── samples/
│       ├── messy_names.csv      # id, name
│       └── expected.csv         # id, make, model, year_from, year_to, generation, status
├── scripts/
│   ├── fetch_vpic.py
│   └── fetch_wikidata.py
├── app/streamlit_app.py
└── tests/
    ├── test_clean.py
    ├── test_extract.py
    ├── test_matcher.py
    ├── test_pipeline.py
    ├── test_files.py
    └── fixtures/
```

## Result schema

```python
@dataclass
class Result:
    input: str
    make: str | None
    model: str | None
    year_from: int | None
    year_to: int | None
    generation: str | None
    confidence: int          # 0-100
    status: str              # matched | review | unmatched
    reason: str              # short, human-readable
    matched_alias: str | None
```

## Phases

### Phase 1 — Skeleton and cleaning
- pyproject, package, CLI stub (`vnorm --help` works), ruff, pytest.
- `clean.py`: NFKD + strip accents for matching while keeping a display form; lowercase; replace `_ - / .` with spaces where safe; collapse whitespace; keep hyphenated model names recoverable (`F-150`).
- **Done when:** tests cover `Citroën`, `ŠKODA`, `  VW_Golf--mk7 `, `F-150 / F150 / F 150`.

### Phase 2 — Year and generation extraction
- Years 1950–(current year + 1); 2-digit `'19` → 2019; ranges `2015-2018`, `2015–18`, `15-18`.
- Engine sizes (`1.6`, `2.0 TDI`, `1600cc`) and numeric model names (`3008`, `1500`, `500`) must NOT be read as years.
- Generation codes from `generations.csv` plus pattern `mk\d+` (`Mk7`).
- Return the remaining text for matching.
- **Done when:** at least 30 table-driven tests pass, including `Peugeot 3008 2018`, `Fiat 500 2012`, `Ram 1500 2019`, `Golf 1.6 2014`.

### Phase 3 — Reference data
- `scripts/fetch_vpic.py`: for a configured list of makes, fetch models from the NHTSA vPIC API (JSON) and write `makes.csv` / `models.csv` with `source=NHTSA vPIC` and the access date. Cache responses under `cache/` (git-ignored). Respect the API: sleep between calls, retry with backoff.
- `scripts/fetch_wikidata.py`: SPARQL query for car models by manufacturer (production years where available), `license=CC0`, for markets vPIC does not cover (EU and Türkiye models such as Fiat Egea, Renault Clio, Togg T10X).
- The make list comes from `data/reference/makes_config.yaml` (about 70 makes, in two tiers). Scripts read it; nothing is hard-coded.
  - **Tier 1 (15 makes):** hand-checked make and model aliases plus `generations.csv` entries; these are the makes used in the evaluation sample.
  - **Tier 2 (the rest):** models built automatically from the sources, make aliases only at first. Promote a make to tier 1 when its aliases are hand-checked.
- Wikidata covers makes vPIC does not (Togg, Tofaş, Karsan, Otokar, BMC, Temsa, Chery, Geely, Haval, Proton, Lada and most EU-only models). If a make has no usable source, list it in `SOURCES.md` as "manual only" and add its models by hand with `source=manual`.
- Commercial-vehicle makes (Iveco, Isuzu, Karsan, Otokar, BMC, Temsa) need vans, trucks and buses too, not only cars.
- Hand-write `aliases.yaml` (make and model aliases) and a small `generations.csv`; mark them `source=manual`.
- Make traps to cover in aliases and tests: `SsangYong` ↔ `KGM`, `Tofaş` (also sold Fiat-badged models: `Tofaş Doğan` vs `Fiat`), `Great Wall` vs `Haval` (Haval started as a Great Wall line), `DS` vs `Citroën DS`, `Cupra` vs `Seat`, `Ram` vs `Dodge`, `Mini` vs "mini", `MG` vs "mg" units, `Smart` vs the word "smart".
- De-duplicate models across sources; keep both sources in `source` when they agree.
- **Done when:** all makes in `makes_config.yaml` are in `makes.csv`, reference loads in < 1 s, and a test checks every model's make exists and every row has a source. `SOURCES.md` lists, per make, which source it came from and how many models it has.

### Phase 4 — Matching and scoring
- Make: exact alias → exact name → rapidfuzz `WRatio` above threshold. Multi-word makes first (`Land Rover`, `Alfa Romeo`, `Mercedes-Benz`).
- Model: only among that make's models; prefer the longest matching name (`Silverado 1500` over `Silverado`); aliases before fuzzy.
- No make found: try model-only matching; if a model belongs to more than one make, status `review` with the candidates in `reason`.
- Known traps to test: `Ram` vs `Dodge Ram`, `Range Rover` (model of Land Rover), `Mini` (make) vs "mini", `Golf` alone, `Ka`, `Escape`, `3 Series` / `320i` / `3er`, `Clio Symbol`, `Doblo` / `Doblò`, `cee'd` / `Ceed`.
- Score 0–100 from: make match type, model match type, fuzzy score, ambiguity, missing year. Thresholds in `vnorm.toml` or CLI flags (defaults 90 / 70).
- **Done when:** matcher tests pass and no test row is matched to a wrong make.

### Phase 5 — Pipeline, report, CLI
- `vnorm normalize INPUT --column NAME --out report.xlsx` for CSV/XLSX; also `--format csv|json`.
- Excel: sheets Results, Review (review + unmatched), Summary (counts by status and make), Alias suggestions (frequent unmatched tokens near a known name). Freeze header, autofilter, column widths.
- Handle 50k rows in under a minute on a laptop; show a progress bar.
- **Done when:** end-to-end test on the fixture creates the workbook with the four sheets and correct counts.

### Phase 6 — File sorting
- `vnorm sort-files SRC --out DEST [--dry-run] [--move]`: parse each file name, copy to `DEST/Make/Model/`, `General/` for non-vehicle files, `_review/` for review rows.
- Never overwrite: on a name clash, add a numeric suffix and log it. Record SHA-256 before and after; write `sort_log.csv` (source, destination, status, checksum) and confirm the count matches.
- `vnorm undo sort_log.csv` reverses a `--move` run.
- **Done when:** tests on a temp folder verify counts, checksums, clash handling and undo.

### Phase 7 — Evaluation and samples
- Write `messy_names.csv` with about 300 synthetic rows (typos, aliases, years, generation codes, junk rows, ambiguous rows) and `expected.csv` with hand-checked answers.
- `vnorm evaluate` prints: correct matches, wrong matches, review rate, unmatched rate, plus a confusion list of wrong matches.
- Put the real numbers in the README Accuracy table.

### Phase 8 — Demo
- Streamlit app: upload CSV/XLSX, choose column, see results with status colours, download the report.
- Record a short GIF for `docs/`. Screenshots must use sample data only.

## Out of scope for v1
Trim levels, engine specs, VIN decoding, images, online lookups at run time.
