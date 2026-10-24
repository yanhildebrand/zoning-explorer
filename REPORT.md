# Build report

*24 Oct 2026. Status: **v1 complete locally**. It has not been pushed or published; that
waits for Jan's OK.*

## What was built

| Piece | Where | Notes |
|---|---|---|
| Scope | [SCOPE.md](SCOPE.md) | Background research, study area, plan, milestones |
| Pipeline | `src/zoning/`, `config/` | One command: `uv run zx all` / `make all`. Cached stages, ~3 min end to end on a laptop (downloads ~55 MB) |
| Data layers | `data/interim/layers` (rebuilt) | Hansen GFC v1.12, WorldCover 2021, CCI Biomass v7 (2024), Copernicus DEM, BII 2020, OSM, geoBoundaries |
| Derived layers | `layers.py`, `accessibility.py`, `hydrology.py` | Connectivity (2 km), condition, travel time (Tobler + roads), DEM streams (priority-flood + D8), livelihood opportunity |
| Biodiversity features | `species.py`, `config/features.yaml` | 4 forest types and 7 indicator species, with a GBIF plausibility check (`results/gbif_check.csv`) |
| Zoning optimisation | `problem.py`, `solver.py` | Multi-zone min-set MILP (prioritizr / Marxan-with-Zones formulation), HiGHS 1.15, 11,730 PUs of 25 ha |
| prioritizr cross-check | `R/prioritizr_crosscheck.R`, `src/zoning/crosscheck.py`, `results/prioritizr_crosscheck.csv` | Six scenarios: prioritizr 9.0.1 and the Python solver give identical objectives (relative difference ~1e-11) and identical zonings |
| Scenarios | `results/scenarios.csv`, `results/zones.parquet` | 150 plans (5 × 5 × 3 × 2), all optimal within 0.83 %, 111 s wall time |
| Explorer app | `app/` | MapLibre, no server, 3 MB of data. Sliders, shareable URLs, protection-frequency map, 18 data layers, PU pop-ups, trade-off chart, feature bars. Checked on desktop and phone widths with no console errors |
| Engineering | `pyproject.toml`, `uv.lock`, `Makefile`, `.github/workflows/` | 26 tests (solver vs brute force, re-solve of committed results, geometry, hydrology, app data), ruff, CI, Pages deploy |
| Docs | `README.md`, `docs/methods.pdf` (2 pages, Typst), figures, screenshots | The methods note reads its numbers from `docs/numbers.json`, so it cannot go stale |

## Key results (demonstrator data)

- The reserve covers 50–56 % of each species' modelled habitat. It covers only 17 % of lowland
  and 32 % of riparian forest, and those two features drive zoning in the village belt.
- Livelihood opportunity kept ranges from 89 % to 51 % across the plans. A 90 % carbon target
  is the costly constraint.
- Agroforestry compatibility κ matters most at high ambition: 51 % vs 63 % of livelihood
  opportunity kept. That makes "how much biodiversity do agroforests retain?" the most
  decision-relevant field question, and it is one camera traps and acoustics can answer.

## What is approximate (stated in the app, README and methods)

1. **Study area.** The studentship's 12-village landscape is not public. I used the
   Gunung Nyiut nature reserve plus a 10 km village belt (294 kha), Planet Indonesia's
   longest-running forest site, as a stand-in. Changing it is one config file.
2. **Species layers.** These are rule-based area-of-habitat models whose parameters are expert
   judgement informed by IUCN accounts. They are not fitted. GBIF has almost no nearby records
   for most of the species.
3. **Livelihood opportunity.** A biophysical proxy (slope, elevation, travel time, current
   use), not household data.
4. **Biomass and forest loss.** ESA CCI uncertainty is large and low biomass is overestimated.
   Hansen "loss" includes rotation.
5. **"Existing spatial optimisation plan".** No landscape plan is public. The closest
   published work is Struebig et al. (2026, Research Square), a national multi-objective
   optimisation of social-forestry allocation. This project is framed as its zoned,
   landscape-scale complement.

## Verification

- **From-scratch rebuild.** A fresh clone, with all generated outputs deleted, was rebuilt by
  `uv sync --locked && uv run zx all` in 10 min 19 s (7 min of downloads). It reproduced
  the planning-unit table and all 150 zonings **identically** to the committed results.
  OSM and GBIF are live sources, so later rebuilds can drift slightly; download dates are in
  `data/manifest.json`.
- **Tests and lint.** 26 tests pass, and ruff lint and format checks are clean.
- **prioritizr.** prioritizr 9.0.1 reproduces six connectivity-off scenarios exactly: same
  objective to ~1e-11 relative, 100 % identical zonings.
- **Methods note.** Compiles to exactly 2 pages.
- **Explorer.** Checked in a browser at desktop and phone widths, in light and dark mode:
  sliders, chart click-to-select, layer switching, pop-ups and shareable URLs all work, with
  no console errors.

## Decisions and deviations from the brief

- **Solver: Python + HiGHS (highspy), cross-checked against prioritizr.** The main pipeline
  stays single-language, which keeps CI and Windows setup simple. Jan then approved an R
  install ("yes, but please install to D:\Programs"). R 4.5.3 was installed per-user, without
  admin rights, to `D:\Programs\R\R-4.5.3`. The installer was the official CRAN one, checked
  against the winget SHA-256 and its signature; winget itself only offers a machine-wide
  installer. Its only registry writes are its own `HKCU\Software\R-core` keys and an
  uninstall entry. The binary packages prioritizr 9.0.1, highs 1.15.1.1 and terra 1.9.50 are in
  `D:\Programs\R\library`. `zx crosscheck` re-solves six scenarios without the boundary term in
  prioritizr; they match exactly. prioritizr's zone boundary penalty is formulated differently
  from the buffer-weighted edge penalty here, so connectivity-on scenarios are not compared.
  A CI job repeats the cross-check on Linux.
- **Targets rather than weights.** The sliders set targets (biodiversity, carbon) plus
  agroforestry compatibility and connectivity. Livelihood is the objective, so every plan is
  efficient: there is no weighted-sum plan that loses on all fronts.
- **Riparian forest** comes from DEM-derived streams (≥10 km² catchment, 100 m buffer),
  because OSM maps only a few rivers here.

## Needs Jan

1. **OK to publish.** Create `github.com/yanhildebrand/zoning-explorer` (public), push `main`,
   then enable *Settings → Pages → Source: GitHub Actions*. The commands are below; I can run
   them after an explicit go-ahead.
2. **Commit identity.** Local commits use `Jan Hildebrand <yanhildebrand@users.noreply.github.com>`,
   so the private email stays out of public history. If your GitHub no-reply address has a
   numeric prefix (`12345+yanhildebrand@…`), update it with
   `git config user.email` and `git commit --amend --reset-author --no-edit` before pushing.
3. **Read-through.** The species parameters (`config/features.yaml`) and the stand-in framing
   should be ones you are comfortable defending in an interview.

```bash
gh repo create yanhildebrand/zoning-explorer --public --source . --remote origin --push
```

## What could come next

- **Camera-trap and acoustic indicator species.** Replace the rule-based layers with occupancy
  models from AI-classified, human-validated detections, and propagate detection and
  occupancy uncertainty into the targets (robust or probabilistic targets).
- **Empirical κ.** Paired surveys in tembawang and rubber agroforests vs forest, so the
  dominant uncertainty axis becomes an estimate.
- **Threats and management.** SMART patrol encounter rates as a threat layer and as a spatial
  management-cost surface.
- **Equity.** Village boundaries plus per-village livelihood constraints (easy in the MILP),
  so no village carries a disproportionate share of protection.
- **Agent-based model** of village forest use under each zoning: does compliance and
  displacement erode the planned gains?
- **Participatory serious-game mode.** Workshop groups lock or paint zones, and the optimiser
  completes the plan and reports the cost of each choice.
- **Carbon uncertainty.** Use the CCI SD layer for chance-constrained carbon targets.
- **An R vignette** that builds the same problem with prioritizr, including its own boundary
  penalties, for reviewers who live in R.

## Milestones

| Planned | Status |
|---|---|
| 26 Oct: scope, environment, study area | Done 24 Oct |
| 2 Nov: data + layers | Done 24 Oct |
| 9 Nov: solver + scenarios | Done 24 Oct |
| 16 Nov: app | Done 24 Oct |
| **20 Nov: v1** (tests, CI, README, methods, report) | Done 24 Oct, locally. CI has not run yet (needs a push) |
| **25 Nov: polish + publish** | Waiting for Jan's review and OK to push |
