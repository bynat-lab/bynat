# `bynat` Performance Claims Specification (Phase 1)

> **Purpose:** Define the exact, defensible external performance claims for `bynat`, document every measured workload that is **not** a performance claim, and record the evidence, caveats, acceptance thresholds, and falsification conditions governing Phase 2+ benchmark verification.
>
> **Authoritative Baseline Evidence:** [BENCHMARK_DIGEST.md](BENCHMARK_DIGEST.md), distilled verbatim from `bynat_competitor_benchmark_report(1).pdf` (branch `dev @ 1ee28aa`, generated `2026-12-25T19:34:40Z`, `bynat 0.7.0`, `NATIVE_AVAILABLE=True (loaded)`, `Windows-10-10.0.19045-SP0`, `Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz`, 12 logical cores, Python `3.14.4`, `numpy 2.5.5`, `pandas 3.1.2`, `polars 2.2.0`, `feature-engine 1.9.4`, `skrub 0.12.0`, `pandera 0.37.1`, `2` warmups + `7` timed runs [with `skrub` sample-size anomalies]).
>
> **Evidence vs. Harness Separation:** This specification distinguishes three separate evidence sources: (1) **Dec 25, 2026 competitor-report baseline evidence** (`BENCHMARK_DIGEST.md`, historical only, not produced by the Phase 2+ harness), (2) **Phase 4 native `pyperf` harness runs** (`benchmarks/compare/results/native_claims/`, `native_claims_500k/`, `native_polars_10k/`, `native_polars_100k/`), and (3) **attribution recordings with `harness_source_hash` provenance** (`benchmarks/compare/results/claim1_attribution_v2/`, `claim2_attribution/`, `claim2_attribution/rows_500k/`, `claim2_attribution/long_corpus_100k/`). Internal regression benchmarks (`docs/PERFORMANCE_REPORT.md`, `benchmarks/bench_*.py`) measure internal evolution and are never conflated with competitor ratios.

---

## 1. Defensible claims

> **Current Evidence Status (2026-12-27):** See [`docs/BENCHMARKS.md`](../docs/BENCHMARKS.md) for the recorded native `pyperf` evidence and full caveats:
> - **Claim 1A (`handle_outliers` with `hierarchy_cols`):** **`NOT_ESTABLISHED`** against idiomatic `pandas 3.1.2` (`1.35x` at `10k`, `1.12x` at `100k`, `1.12x` at `500k` in `benchmarks/compare/results/claim1_attribution_v2/results.json`, `n = 25` each — below the `>= 1.5x` threshold at every claimed size); do not publish as an established `>= 1.5x` win over `pandas`. *(Prior run `claim1_attribution/results.json`: `1.32x` / `1.16x` / `1.24x`.)*
> - **Claim 2 (`extract_keywords(..., remove_extracted=True)` at `>= 100k` rows):** **`ESTABLISHED`** against the stronger single-pass union-regex `pandas_single_pass` reference at both `100,000` (`12.89x`, `benchmarks/compare/results/claim2_attribution/results.json`, `n = 25`) and `500,000` (`12.15x`, `benchmarks/compare/results/claim2_attribution/rows_500k/results.json`, `n = 9`) rows (`NATIVE_AVAILABLE=True`, `Eq = OK`, non-overlapping IQRs; vs. multi-pass `pandas`: `17.43x` at `100k`, `17.15x` at `500k`).
> - **Sub-workload 1B (`grouped_mode_imputation`):** Remains **`exploratory`** (not promoted to a claim).

Only **Claim 2** is currently authorized as an external `>= 1.5x` performance claim for `bynat`. Any other workload or competitor comparison must not be advertised as a performance advantage.

### Claim 1: Grouped operations

Claim 1 covers two grouped hierarchical operations, **neither of which is currently authorized as an external `>= 1.5x` claim**: **Sub-workload 1A (`handle_outliers` with `hierarchy_cols`)** is **`NOT_ESTABLISHED`** against idiomatic `pandas 3.1.2` across all three measured sizes in the Phase 2+ attribution harness (`1.12x`–`1.35x` in `claim1_attribution_v2/results.json`), and **Sub-workload 1B (`fill_missing` with `strategy="mode"` and `hierarchy_cols`)** remains **`exploratory`** against `pandas` only (never `Polars`).

#### Sub-workload 1A — Grouped outlier handling (`handle_outliers` with `hierarchy_cols`)

- **Workload and operation:** Multi-level hierarchical IQR outlier handling (`handle_outliers`), computing cascading group-level quartiles (`Q1`, `Q3`, `IQR`, and `1.5×IQR` fences) across `hierarchy_cols`. The source PDF describes this as 3-level hierarchical IQR outlier detection; exact column names, group cardinalities, `min_samples`, `fallback_global`, and synthetic outlier rate are `not recorded` in the competitor PDF.
  - **Why `drop_outliers` is excluded:** Every external competitor run (`pandas`, `polars (native)`, and `polars (pd rt)`) on `Hierarchical Drop Outliers` failed output equivalence (`Eq = DIFF`; `88,371` vs. `88,244` rows retained at `100,000` rows, `≈0.14%` mismatch due to group-level filtering order). `drop_outliers` cannot be cited until equivalence is resolved.
- **Dataset sizes covered:** `10,000`, `100,000`, and `500,000` rows.
- **Competitors included:** `pandas` (`3.1.2`), `polars (native)` (`2.2.0`), and `polars (pd rt)` (`2.2.0` with `pandas ↔ Polars` round-trip conversion overhead explicitly labelled as such, not pure Polars engine speed).
- **Native-kernel prerequisite:** Compiled C++20 `nanobind` native kernels active (`NATIVE_AVAILABLE=True`).
- **Exact calls:**
  - `bynat`: `df.bynat.handle_outliers(*target_cols, hierarchy_cols=[...])` (public signature: `handle_outliers(*target_cols, hierarchy_cols=None, min_samples=5, fallback_global=False, inplace=False)`).
  - `pandas` and `polars`: Exact competitor call snippets from `benchmarks/competitors/run_benchmarks.py` are `not recorded` in the source PDF or this repository checkout. Phase 2 will lock the exact equivalent multi-level cascading IQR loop/groupby implementations for `pandas` and `polars` (with `benchmarks/reference_impls.py::_legacy_handle_outliers` documenting the exact cascading semantics `bynat` must match).
- **Existing baseline evidence (`BENCHMARK_DIGEST.md`, Table 3, pp. 3–4; `Comp/Bynat = competitor mean / bynat mean`, all `Eq = OK`):**

| Rows | `bynat (native)` | `pandas` (`3.1.2`) | `polars (native)` (`2.2.0`) | `polars (pd rt)` (`2.2.0`) | Internal ablation: `bynat (pure-Py)` |
|---:|---|---|---|---|---|
| `10,000` | `12.02 ms` (`CV 4.5%`) | `26.82 ms` (**`2.23x`**, $p < 0.001 / < 0.001$) | `29.75 ms` (**`2.48x`**, $p < 0.001 / < 0.001$) | `36.00 ms` (**`3.00x`**, $p < 0.001 / < 0.001$) | `17.12 ms` (`1.42x`, $p < 0.001 / < 0.001$) |
| `100,000` | `83.13 ms` (`CV 2.8%`) | `175.76 ms` (**`2.11x`**, $p < 0.001 / < 0.001$) | `187.50 ms` (**`2.25x`** in Table 3; **`2.26x`** in Fig. 1 & Exec. Summary, $p < 0.001 / < 0.001$) | `199.48 ms` (**`2.40x`**, $p < 0.001 / < 0.001$) | `96.90 ms` (`1.17x`, $p < 0.001 / < 0.001$) |
| `500,000` | `388.43 ms` (`CV 7.2%`) | `1056.20 ms` (**`2.72x`**, $p < 0.001 / < 0.001$) | `1073.54 ms` (**`2.76x`**, $p = 0.001 / < 0.001$; **unstable: `CV = 29.1%`, `Std 311.96 ms`, `95% CI [785.02, 1362.06]`**) | `1011.98 ms` (**`2.60x`**, $p < 0.001 / < 0.001$) | `522.53 ms` (`1.34x` in Table 3; `1.35x` in Table 7, $p < 0.001 / < 0.001$) |

- **Source discrepancies disclosed:** Table 3 prints `2.25x` for `polars (native)` at `100,000` rows (`187.50 / 83.13 = 2.2555`), whereas Figure 1 and the Executive Summary print `2.26x`. Table 3 prints `1.34x` for `bynat (pure-Py)` at `500,000` rows (`522.53 / 388.43 = 1.3452`), whereas Table 7 prints `1.35x`.
- **Equivalence evidence:** `Eq = OK` across all three dataset sizes (`10,000`, `100,000`, `500,000`) and all three competitor variants in Table 3 (exact equivalence tolerance rules are `not recorded` in the source PDF).

#### Sub-workload 1B — Grouped mode imputation (`fill_missing` with `strategy="mode"` and `hierarchy_cols`)

- **Current evidentiary status — NOT currently publishable as a `>= 1.5x` win:**
  - **Against `Polars` (`native` and `pd rt`): Disqualified (`Polars` is faster at every size, `Eq = OK`).**
    - `10,000` rows: `polars (native)` `18.47 ms` (**`0.50x`**), `polars (pd rt)` `19.45 ms` (**`0.53x`**) vs. `bynat (native)` `36.87 ms`.
    - `100,000` rows: `polars (native)` `62.93 ms` (**`0.43x`**), `polars (pd rt)` `113.96 ms` (**`0.78x`**, `CV 21.3%`) vs. `bynat (native)` `145.52 ms`.
    - `500,000` rows: `polars (native)` `317.57 ms` (**`0.35x`**), `polars (pd rt)` `377.81 ms` (**`0.42x`**) vs. `bynat (native)` `897.21 ms`.
    - **`Polars` is permanently excluded from any performance-win claim for grouped mode imputation** (also cross-listed in Section 2).
  - **Against `pandas`: Provisional — currently below the `1.5x` threshold on equivalent sizes:**
    - `10,000` rows: `bynat (native)` `36.87 ms` (`CV 4.4%`) vs. `pandas` `77.60 ms` (`2.10x`, $p < 0.001 / < 0.001$), **but `Eq = DIFF` (unexplained in Section 9 of the source PDF)** — excluded from equivalent evidence until the mismatch is resolved.
    - `100,000` rows: `bynat (native)` `145.52 ms` (`CV 2.3%`) vs. `pandas` `201.34 ms` (**`1.38x`**, $p < 0.001 / < 0.001$, `Eq = OK`) — faster than `pandas`, but **below `1.5x`**.
    - `500,000` rows: `bynat (native)` `897.21 ms` (`CV 9.6%`) vs. `pandas` `1105.48 ms` (**`1.23x`**, $p = 0.010 / 0.004$, `Eq = OK`) — faster than `pandas`, but **below `1.5x`**.
    - *(Internal ablation note: at `500,000` rows, `bynat (pure-Py)` measured `842.52 ms` vs. `bynat (native)` `897.21 ms`, `0.94x`, non-significant $p = 0.335 / 0.128$.)*
- **Exact calls:**
  - `bynat`: `df.bynat.fill_missing(*target_cols, strategy="mode", hierarchy_cols=[...])` (public signature: `fill_missing(*target_cols, strategy="median", hierarchy_cols=None, min_samples=5, fallback_global=False, tie_breaker="sorted", inplace=False)`).
  - `pandas` and `polars`: Exact competitor calls from the Dec 25, 2026 PDF are `not recorded`. Phase 2 will lock exact equivalent multi-level mode imputation calls with explicit tie-breaking (`tie_breaker="sorted"` or `"first"`) so `Eq = OK` holds at all sizes including `10,000` rows.

#### Exact publishable sentence (Claim 1)

> **Claim 1A is NOT authorized as an external `>= 1.5x` performance claim against idiomatic `pandas`.** With compiled C++20 native kernels active (`NATIVE_AVAILABLE=True`), `bynat`'s hierarchical IQR outlier handling (`df.bynat.handle_outliers(..., hierarchy_cols=...)`) measures `1.35x` (`10,000` rows), `1.12x` (`100,000` rows), and `1.12x` (`500,000` rows) against idiomatic vectorized `pandas 3.1.2` (`groupby.transform`) in the authoritative run `benchmarks/compare/results/claim1_attribution_v2/results.json` (`n = 25`, `Eq = OK`, non-overlapping IQRs) — below the required `>= 1.5x` threshold at every size. Hierarchical mode imputation (`df.bynat.fill_missing(..., strategy="mode", hierarchy_cols=...)`) also remains exploratory and is **not** publishable as a `>= 1.5x` performance claim.

#### Attribution of the December 25 historical figures vs. current harness measurements

The December 25, 2026 competitor report (historical evidence only; see table above) reported `2.23x` (`10k`), `2.11x` (`100k`), and `2.72x` (`500k`) for `handle_outliers(..., hierarchy_cols=...)` against `pandas 3.1.2`. Those figures cannot be reproduced from this repository because the competitor call script (`benchmarks/competitors/run_benchmarks.py`) and exact dataset parameters were `not recorded` in the PDF, and the measurements ran on different hardware (`Intel Core i7-9750H`, Windows 10, Python `3.14.4`).

Controlled native attribution v2 (`benchmarks/compare/results/claim1_attribution_v2/results.json`, `n = 25`, `processes=5`, `values=5`, `warmups=2`, `loops=1`, `affinity=0`, `NATIVE_AVAILABLE=True`, `Eq = OK`) separates two candidate explanations:

- **Idiomatic `pandas` (`groupby.transform`):** `1.35x` (`10k`), `1.12x` (`100k`), `1.12x` (`500k`) — **`NOT_ESTABLISHED`** (`< 1.5x` at every size).
- **Explicit per-group loop `pandas_loop` (attribution reference only, never eligible for Claim 1A verdict):** `41.48x` (`10k`), `102.80x` (`100k`), `38.93x` (`500k`).
- **Prior attribution run (`claim1_attribution/results.json`, `n = 25`, preserved):** `1.32x` (`10k`), `1.16x` (`100k`), `1.24x` (`500k`) vs. idiomatic `pandas`; `42.12x`, `100.50x`, `42.99x` vs. `pandas_loop`.
- **Cardinality sensitivity probe (`grouped_outliers_200`, `100k` rows, 200 vs. 2,000 `company` groups, `benchmarks/compare/results/claim1_attribution/sensitivity_200/results.json`, `n = 25`, non-claim):** `1.19x` vs. idiomatic `pandas` (`125.74x` vs. `pandas_loop`), compared with `1.16x` at 2,000 groups.

The gap between `pandas` (`1.12x`–`1.35x`) and `pandas_loop` (`38.93x`–`102.80x`) demonstrates that `pandas` reference implementation style swings the measured speedup ratio by more than an order of magnitude, whereas reducing deepest-level cardinality 10× (2,000 → 200) shifted the idiomatic `pandas` ratio by only `0.03x`. The historical Dec 25 numbers remain preserved as historical context only and do **not** establish Claim 1A.

*Prior repository run reconciliation (all `grouped_outliers`, idiomatic `pandas`):*
- `10,000` rows: `1.35x` (`claim1_attribution_v2/results.json`, `n=25`) vs. `1.32x` (`claim1_attribution/results.json`, `n=25`), `1.27x` (`native_polars_10k/results.json`, `n=25`), and `1.34x` (`native_claims/results.json`, `n=25`).
- `100,000` rows: `1.12x` (`claim1_attribution_v2/results.json`, `n=25`) vs. `1.16x` (`claim1_attribution/results.json`, `n=25`), `1.17x` (`native_polars_100k/results.json`, `n=25`), and `1.04x` (`native_claims/results.json`, `n=25`).
- `500,000` rows: `1.12x` (`claim1_attribution_v2/results.json`, `n=25`) vs. `1.24x` (`claim1_attribution/results.json`, `n=25`) and `1.17x` (`native_claims_500k/results.json`, `n=9`).
- `benchmarks/compare/results/claim1_attribution_v2/results.json` governs the Claim 1A verdict because it records uniform `n = 25` replicates across all three sizes with `harness_source_hash` provenance; every run agrees that Claim 1A is `< 1.5x` (`NOT_ESTABLISHED`).

#### Acceptance threshold for future benchmark runs (Phase 2+ harness)

A Phase 2+ benchmark run validates Claim 1 only if **all three** criteria pass for every claimed size and competitor:

1. **Speedup ratio `>= 1.5x`:** `competitor_median / bynat_median >= 1.5` (and mean ratio `>= 1.5`). *(Note: IQR was not printed in the Dec 25, 2026 PDF and must be recorded explicitly by the Phase 2 harness.)*
2. **Non-overlapping interquartile ranges (IQRs):** `bynat_p75 < competitor_p25`.
3. **Output equivalence (`Eq = OK`):** Exact or documented tolerance-checked output parity passes on every timed dataset size (including explicit `tie_breaker` parity for grouped mode imputation).

#### Explicit falsification conditions (Claim 1)

Claim 1 is falsified — and must be withdrawn or narrowed immediately — if any of the following occurs:

- The speedup ratio for `handle_outliers(..., hierarchy_cols=...)` drops below `1.5x` against `pandas`, `polars (native)`, or `polars (pd rt)` at any covered size (`10,000`, `100,000`, or `500,000` rows).
- Interquartile ranges overlap (`bynat_p75 >= competitor_p25`) at any covered size or competitor.
- Output equivalence fails (`Eq != OK`) at any covered size.
- Stabilizing the high-variance `polars (native)` `500,000`-row measurement (`CV = 29.1%`, `Std 311.96 ms`, `95% CI [785.02, 1362.06]`) reduces the ratio below `1.5x`.
- Compiled C++20 native kernels are unavailable or disabled (`NATIVE_AVAILABLE=False`), in which case the claim does not apply.
- For grouped mode imputation (`fill_missing(..., strategy="mode", hierarchy_cols=...)`): any failure to reach `>= 1.5x` with non-overlapping IQRs and `Eq = OK` against `pandas` across covered sizes keeps it excluded from published claims; any wording that includes `Polars` while `Polars` remains faster invalidates the claim.

---

### Claim 2: Keyword extraction with removal

- **Workload and operation:** Multi-keyword extraction with whole-word boundary matching (`(?<!\w)...(?!\w)`) and simultaneous removal of matched tokens from source text column(s) (`extract_keywords(..., remove_extracted=True)`). Exact column names, keyword list, and text length distribution from the Dec 25, 2026 PDF are `not recorded` (note that `benchmarks/bench_extract_keywords.py` uses 15 literal keywords across 2 text columns for internal `0.3.0` regression benchmarking, which is a separate internal script and not the competitor study).
- **Dataset sizes covered:** **`100,000` rows and above** (`100,000` and `500,000` rows in existing baseline evidence).
- **Explicit `10,000`-row and `remove_extracted=False` exclusions:**
  - **`10,000` rows excluded:** `pandas` is faster than `bynat (native)` at `10,000` rows (`65.75 ms` vs. `77.41 ms`, **`0.85x`**, $p = 0.012 / 0.026$, `Eq = OK`). Claim 2 **must never imply an advantage at `10,000` rows** (or below `100,000` rows).
  - **`remove_extracted=False` excluded:** `pandas` is faster than `bynat (native)` at every measured size when removal is disabled (`0.46x` at `10,000`, `0.34x` at `100,000`, `0.41x` at `500,000` rows).
- **Competitors included:** **`pandas` (`3.1.2`) only.**
  - **`Polars` explicitly excluded:** Both `polars (native)` and `polars (pd rt)` raised `ERROR: ComputeError: regex error: regex par` at all three sizes because Rust's `regex` crate rejects look-around assertions `(?<!\w)...(?!\w)`. Competitor runtime errors are **not** performance wins, so `Polars` is excluded from Claim 2.
- **Native-kernel prerequisite:** Claim 2 holds **only with the compiled C++20 Aho–Corasick extension loaded (`NATIVE_AVAILABLE=True`)**. Under pure-Python fallback, `bynat (pure-Py)` is `3.57x` slower than native at `100,000` rows (`1314.96 ms` vs. `pandas` `591.06 ms`) and `3.51x` slower at `500,000` rows (`6373.89 ms` vs. `pandas` `2998.93 ms`).
- **Exact calls:**
  - `bynat`: `df.bynat.extract_keywords(*source_cols, remove_extracted=True, **target_cols_and_keywords)` (public signature: `extract_keywords(*source_cols, remove_extracted=False, use_regex=False, inplace=False, **target_cols_and_keywords)`).
  - `pandas`: Exact competitor call snippet from `benchmarks/competitors/run_benchmarks.py` is `not recorded` in the source PDF or this repository checkout (`benchmarks/reference_impls.py::_legacy_extract_keywords` documents the exact `pandas` regex extraction + removal semantics; Phase 2 will lock the exact idiomatic `pandas` equivalent call).
- **Existing baseline evidence (`BENCHMARK_DIGEST.md`, Table 4, p. 5; `Comp/Bynat = competitor mean / bynat mean`, `Eq = OK`):**

| Rows | Claim Scope | `bynat (native)` | `pandas` (`3.1.2`) | Internal ablation: `bynat (pure-Py)` | `polars (native)` & `polars (pd rt)` |
|---:|---|---|---|---|---|
| `10,000` | **Excluded** | `77.41 ms` (`CV 4.0%`) | `65.75 ms` (**`0.85x`**, $p = 0.012 / 0.026$, `Eq = OK` — **`pandas` faster**) | `205.17 ms` (`2.65x`, $p < 0.001 / < 0.001$) | `ERROR` (`ComputeError`, `Eq = NO`) |
| `100,000` | **Covered** | `368.38 ms` (`CV 8.4%`) | `591.06 ms` (**`1.60x`**, $p < 0.001 / < 0.001$, `Eq = OK`) | `1314.96 ms` (`3.57x`, $p < 0.001 / < 0.001$) | `ERROR` (`ComputeError`, `Eq = NO`) |
| `500,000` | **Covered** | `1816.36 ms` (`CV 3.3%`) | `2998.93 ms` (**`1.65x`**, $p < 0.001 / < 0.001$, `Eq = OK`) | `6373.89 ms` (`3.51x`, $p < 0.001 / < 0.001$) | `ERROR` (`ComputeError`, `Eq = NO`) |

- **Equivalence evidence:** `Eq = OK` against `pandas` at `10,000`, `100,000`, and `500,000` rows in Table 4 (exact equivalence comparison tolerance is `not recorded` in the source PDF).

#### Claim 2 attribution (`pandas` multi-pass vs. `pandas_single_pass` union regex)

Decision rule: Claim 2 is judged against the strongest equivalence-passing `pandas` reference at `100,000` and `500,000` rows (`>= 1.5x` with non-overlapping IQRs and `Eq = OK`). Because `pandas_single_pass` passed strict output equivalence against both `pandas` and `bynat` and is faster than multi-pass `pandas` at every size, **Branch 1 applies (`ESTABLISHED`)**:

- `10,000` rows (excluded from claim scope; `benchmarks/compare/results/claim2_attribution/results.json`, `n = 25`): `bynat` `46.06 ms`, `pandas` `486.40 ms` (`10.56x`), `pandas_single_pass` `339.29 ms` (`7.37x`).
- `100,000` rows (`benchmarks/compare/results/claim2_attribution/results.json`, `n = 25`): `bynat` `303.72 ms`, `pandas` `5,294.23 ms` (`17.43x`), `pandas_single_pass` `3,915.50 ms` (**`12.89x`**, non-overlapping IQRs).
- `500,000` rows (`benchmarks/compare/results/claim2_attribution/rows_500k/results.json`, `n = 9`): `bynat` `1,575.41 ms`, `pandas` `27,014.07 ms` (`17.15x`), `pandas_single_pass` `19,140.47 ms` (**`12.15x`**, non-overlapping IQRs).
- Exploratory long-corpus probe (`keyword_extraction_long`, `20–40` words/cell, `100,000` rows, `benchmarks/compare/results/claim2_attribution/long_corpus_100k/results.json`, `n = 25`, non-claim): `bynat` `606.88 ms`, `pandas` `8,683.15 ms` (`14.31x`), `pandas_single_pass` `6,510.75 ms` (`10.73x`).

#### Exact publishable sentence (Claim 2)

> With compiled C++20 native kernels active (`NATIVE_AVAILABLE=True`), `bynat`'s multi-keyword extraction with token removal (`df.bynat.extract_keywords(..., remove_extracted=True)`) is at least `1.5x` faster than the strongest equivalence-passing `pandas` regex reference (`pandas_single_pass` union regex with earliest-keyword priority and identical removal passes) at `100,000` rows (`12.89x`, `n = 25`, `benchmarks/compare/results/claim2_attribution/results.json`) and `500,000` rows (`12.15x`, `n = 9`, `benchmarks/compare/results/claim2_attribution/rows_500k/results.json`), with `Eq = OK` and non-overlapping IQRs. These ratios apply to the harness corpus (`3–8` word cells, `15` keywords, `5,000` distinct texts) and are harness-specific — not comparable to the historical Dec 25 report (`1.60x`/`1.65x`, `BENCHMARK_DIGEST.md`). This claim does **not** apply at `10,000` rows, does **not** apply when `remove_extracted=False`, does **not** apply without the C++20 extension, and excludes `Polars` (which diverged on look-around regex boundaries).

#### Acceptance threshold for future benchmark runs (Phase 2+ harness)

A Phase 2+ benchmark run validates Claim 2 only if **all three** criteria pass at `100,000` and `500,000` rows against `pandas`:

1. **Speedup ratio `>= 1.5x`:** `pandas_median / bynat_median >= 1.5` (and mean ratio `>= 1.5`).
2. **Non-overlapping interquartile ranges (IQRs):** `bynat_p75 < pandas_p25`.
3. **Output equivalence (`Eq = OK`):** Exact extracted-keyword and cleaned-text parity against `pandas`.

#### Explicit falsification conditions (Claim 2)

Claim 2 is falsified — and must be withdrawn or narrowed immediately — if any of the following occurs:

- The speedup ratio against `pandas` drops below `1.5x` at `100,000` or `500,000` rows.
- Interquartile ranges overlap (`bynat_p75 >= pandas_p25`) at `100,000` or `500,000` rows.
- Output equivalence fails (`Eq != OK`) at `100,000` or `500,000` rows.
- An idiomatic vectorized `pandas` implementation (or an equivalent non-look-around `Polars` implementation evaluated in Phase 2+) narrows the gap below `1.5x`.
- Compiled C++20 native kernels are unavailable or disabled (`NATIVE_AVAILABLE=False`; pure-Python fallback is slower than `pandas`).
- Any published text implies an advantage at `10,000` rows (or below `100,000` rows), implies an advantage for `remove_extracted=False`, or counts `Polars` regex `ComputeError`s as a `bynat` win.

---

## 2. Known limits — not performance claims

Every other measured workload in `BENCHMARK_DIGEST.md` is explicitly disqualified from external performance claims. All ratios below are `Comp/Bynat` (`< 1.0x` = competitor faster; `> 1.0x` = `bynat` faster).

1. **Single-rule validation (`Validation Micro`, Table 5, p. 7; `100k` and `500k` rows) and Composite `6-Rule Schema Validation` (Table 5, pp. 6–7; `10k`, `100k`, `500k`):**
   - `NumericRange`: `pandas` `0.03x` (`100k`) / `0.01x` (`500k`), `polars (native)` `0.02x` / `0.01x`, `pandera (lazy)` `0.59x` / `0.38x` — `bynat` loses to every competitor.
   - `Matches (Regex)`: `pandas` `0.65x` / `0.69x`, `polars (native)` `0.04x` / `0.04x`, `pandera (lazy)` `1.03x` (`100k`) / `1.00x` (`500k`, NS $p = 0.881 / 0.710$) — loses to `pandas` and `polars`, near tie with `pandera`.
   - `AllowedValues`: `pandas` `0.19x` / `0.09x`, `polars (native)` `0.06x` / `0.02x`, `pandera (lazy)` `1.15x` (`100k`) / `0.55x` (`500k`, where `bynat` jumps to `324.40 ms`, `CV 28.5%`) — loses to `pandas` and `polars`, and loses to `pandera` at `500k`.
   - `Unique`: `pandas` `0.53x` / `0.52x`, `polars (native)` `1.00x` (`100k`, NS $p = 0.961 / 0.073$, `bynat` `CV 16.4%`) / `1.02x` (`500k`, NS $p = 0.716 / 0.259`), `pandera (lazy)` `12.80x` / `12.62x` — single-competitor outlier against `pandera` only; loses to `pandas` and ties `polars`.
   - `6-Rule Schema Validation`: loses heavily to `pandas` (`0.41x` at `10k` / `0.41x` at `100k` / `0.43x` at `500k`), `polars (native)` (`0.07x` / `0.03x` / `0.03x`), and `polars (pd rt)` (`0.25x` / `0.20x` / `0.22x`). Beats `pandera (lazy)` (`3.08x` at `10k`, `1.40x` at `100k`, `1.27x` at `500k`), which is `< 1.5x` at `100k`/`500k` and dominated by `Unique`.

2. **`Analyzer` methods (Table 6, p. 8; `10k`, `100k`, `500k` rows):**
   - `Categorical Distribution`: `pandas` `0.25x` / `0.48x` / `0.80x`; `polars (native)` `0.17x` / `0.42x` / `0.64x`.
   - `Numerical Aggregation`: `pandas` `0.71x` / `0.78x` / `0.87x`; `polars (native)` `0.31x` / `0.33x` / `0.30x`.
   - `Histogram Bins`: `pandas` `0.34x` / `0.45x` / `0.74x`; `polars (native)` `0.37x` / `0.39x` / `0.77x`.
   - `bynat (Analyzer)` loses to both `pandas` and `polars (native)` across all 18 comparisons; 7 of 27 analytics cells exceed `CV > 15%` (up to `29.6%`); `get_time_series` and `get_kpi_value` were not benchmarked.

3. **`CacheManager` (Table 6, p. 8; `10,000` keys):**
   - `Cold Save (10k Keys)`: `raw sqlite3` `0.36x` (`26.72 ms` vs. `73.64 ms`), `stdlib json` `0.04x` (`3.11 ms` vs. `73.64 ms`).
   - `Incremental Update (+100 Keys)`: `raw sqlite3` `0.31x` (`19.09 ms` mean, `5.43 ms` median vs. `CacheManager` `60.93 ms` mean, `61.28 ms` median; extreme `CV = 190.3%`, CI clamped `[0.00, 52.70]`), `stdlib json` `0.20x` (`12.48 ms` vs. `60.93 ms`).

4. **Global imputation (`Global Imputation (Median + Mode)`, Table 3, p. 4; `10k`, `100k`, `500k` rows):**
   - `pandas` `0.34x` / `0.41x` / `0.44x`; `polars (native)` `0.14x` / `0.09x` / `0.07x`; `polars (pd rt)` `0.46x` / `0.41x` / `0.33x`; `feature-engine` `0.73x` (`10k`) / `ERROR` (`100k`, `ValueError` on multiple frequent categories in `dept`) / `0.71x` (`500k`).

5. **Grouped median imputation (`Hierarchical Median Imputation`, Table 3, p. 4; `10k`, `100k`, `500k` rows):**
   - `pandas` `0.72x` / `0.93x` / `0.98x` (NS at `500k`, $p = 0.328 / 0.165$); `polars (native)` `0.24x` / `0.20x` / `0.17x`; `polars (pd rt)` `0.35x` / `0.30x` / `0.26x`.

6. **Full profiling (`Full Data Profiling`, Table 5, p. 6; `10k`, `100k`, `500k` rows):**
   - Loses to `polars (native)` (`0.53x` / `0.34x` / `0.22x`) and `polars (pd rt)` (`0.65x` / `0.38x` / `0.24x`).
   - Beats manual `pandas` by `1.38x` / `1.14x` / `1.13x` — all below the `1.5x` threshold.
   - `skrub (TableReport)` (`0.00x` at `10k`/`100k`, omitted at `500k`) is a lazy constructor (`0.04 ms`) and non-comparable to eager profiling.
   - Internal ablation: `bynat (pure-Py)` was slightly faster than `bynat (native)` at `100k` (`0.96x`, tests disagree $p = 0.098 / 0.026$) and `500k` (`0.95x`, NS $p = 0.193 / 0.053$).

7. **Other disqualifying measured workloads (completeness):**
   - **`Hierarchical Mode Imputation` (Table 3, pp. 4–5):** Loses to `polars (native)` (`0.50x` / `0.43x` / `0.35x`) and `polars (pd rt)` (`0.53x` / `0.78x` / `0.42x`); against `pandas`, `10k` has `Eq = DIFF` (`2.10x`), and `100k`/`500k` (`1.38x` / `1.23x`) are `< 1.5x`.
   - **`Extract Keywords (remove=False)` (Table 4, p. 5) and `Extract Keywords (remove=True)` at `10,000` rows:** Loses to `pandas` on `remove=False` across all sizes (`0.46x` / `0.34x` / `0.41x`) and on `remove=True` at `10,000` rows (`0.85x`); all 12 `polars` runs errored (`ComputeError`).
   - **`Global Drop Outliers` (Table 3, pp. 3–4):** `polars (native)` wins (`0.83x` / `0.50x` / `0.29x`), `pandas` (`1.30x` / `1.23x` / `1.15x`) is `< 1.5x`, `polars (pd rt)` (`1.55x` / `1.22x` / `1.08x`) is `< 1.5x` at `100k`/`500k` and includes conversion overhead, and `feature-engine` (`1.93x` / `1.75x` [Fig. 1: `1.76x`] / `2.08x`) has `Eq = DIFF`.
   - **`Hierarchical Drop Outliers` (Table 3, p. 4):** All external competitors (`pandas`, `polars (native)`, `polars (pd rt)`) failed equivalence (`Eq = DIFF`, `≈0.14%` row mismatch at `100k`: `88,371` vs. `88,244`).
   - **`Column Tidying Pipeline` (Table 4, pp. 5–6):** Statistical tie with `pandas` across all three sizes (`0.94x` / `0.95x` / `1.05x`, all NS); loses to `polars (native)` (`0.23x` / `0.26x` [Fig. 1: `0.25x`] / `0.24x`); `feature-engine` (`0.80x` / `3.61x` / `16.42x`) and `polars (pd rt)` (`1.98x` / `4.21x` / `13.81x`) pay $O(N)$ copy or conversion work against metadata-only `bynat`.
   - **`Skrub Cleaner vs. bynat Tidying` (Table 4, p. 6):** Fundamentally non-equivalent workloads ($O(N)$ row-scanning `skrub.Cleaner` vs. $O(1)$ metadata-only `bynat` tidying; `53.51x` / `255.80x` / `1079.35x`, plus `n = 5` sample-size anomaly).

---

## 3. Evidence and caveats

All baseline figures in Sections 1 and 2 come from `BENCHMARK_DIGEST.md` (`bynat_competitor_benchmark_report(1).pdf`, Dec 25, 2026). Phase 2+ must resolve the following methodological limitations before any claim is treated as fully verified:

- **Output mismatches (`Eq = DIFF`, 13 rows):**
  - `Global Drop Outliers` vs. `feature-engine` (3 rows: `10k`, `100k`, `500k`) — differing missing-value / IQR handling in `OutlierTrimmer`.
  - `Hierarchical Drop Outliers` vs. `pandas`, `polars (native)`, and `polars (pd rt)` (9 rows: `10k`, `100k`, `500k`) — `≈0.14%` row mismatch at `100k` (`88,371` vs. `88,244`) due to group-level filtering order.
  - `Hierarchical Mode Imputation` vs. `pandas` at `10,000` rows (1 row) — unexplained in Section 9 of the source PDF.
- **Unstable measurements and statistical limits (`CV > 15%`, 25 cells):**
  - 25 of 225 timed cells exceed `CV > 15%`, including `190.3%` (`raw sqlite3` incremental update, CI clamped at `[0.00, 52.70]`), `29.6%` (`Analytics: Histogram Bins` `100k` `bynat`), `29.1%` (`Hierarchical Handle Outliers` `500k` `polars (native)`), and `28.5%` (`Validation Micro: AllowedValues` `500k` `bynat`).
  - Two pairwise comparisons show Welch's $t$-test vs. Mann–Whitney $U$ test disagreements at $\alpha = 0.05$ (`Full Data Profiling` `100k` `bynat (pure-Py)`: $p = 0.098 / 0.026$; `6-Rule Schema Validation` `500k` `bynat (pure-Py)`: $p = 0.031 / 0.073$).
  - No multiple-testing correction (e.g., Holm or Benjamini–Hochberg) was applied across the 170 pairwise significance tests.
  - Hidden `skrub` sample-size anomalies: despite Section 2.2 stating `n = 7` timed runs uniformly, CI half-widths and exact Mann–Whitney $U$ $p$-values indicate `n = 5` for `skrub (Cleaner)` and `n = 3` for `skrub (TableReport)`.
- **Non-equivalent workloads and competitor errors:**
  - Non-equivalent comparisons included in the source report: lazy `skrub.TableReport` constructor (`0.04 ms`) vs. eager `bynat.profiling.profile(df)`; $O(N)$ `skrub.Cleaner` vs. $O(1)$ metadata-only `bynat` tidying; and `polars (pd rt)` round-trip conversion overhead.
  - 13 competitor runtime errors (`Eq = NO`): 1 `feature-engine` tie `ValueError` (`Global Imputation` `100k`, `dept` multiple frequent categories) and 12 `polars` regex look-around `ComputeError`s (`Extract Keywords` `remove=False`/`True`, `native` and `pd rt`, all 3 sizes).
- **Missing memory and IQR measurements:**
  - Section 2.2 of the source PDF specifies IQR ($p_{75} - p_{25}$) and `tracemalloc` peak heap probing, yet **zero IQR values and zero memory measurements** appear anywhere in the PDF.
  - `tracemalloc` only tracks Python-allocator heap memory and excludes C++ (`numpy`/`nanobind`) and Rust (`polars`) heaps. Phase 2+ must report true cross-runtime RSS/memory metrics **and** explicit $p_{25}$/$p_{50}$/$p_{75}$ (IQR) percentiles to evaluate the non-overlapping IQR acceptance criterion.
- **Original test environment and reproducibility gaps:**
  - Measurements were collected on a single Windows 10 laptop (`Intel(R) Core(TM) i7-9750H`, Python `3.14.4`). RAM, SSD model, power plan/thermal state, C++ compiler/flags, Polars/BLAS thread counts, and SQLite version/PRAGMAs are `not recorded`.
  - Exact synthetic dataset schemas, validation rules, and competitor call scripts (`benchmarks/competitors/`) are `not recorded` in the PDF and absent from this repository checkout.
  - Five internal rounding discrepancies exist between tables and figures/summaries in the source PDF: `1.75x`/`1.76x` (`Global Drop Outliers` `100k` `feature-engine`), `2.25x`/`2.26x` (`Hierarchical Handle Outliers` `100k` `polars (native)`), `0.26x`/`0.25x` (`Column Tidying Pipeline` `100k` `polars (native)`), `1.34x`/`1.35x` (`Hierarchical Handle Outliers` `500k` `bynat (pure-Py)`), and `1.05x`/`1.06x` (`Full Data Profiling` `10k` `bynat (pure-Py)`).
