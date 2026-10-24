# Scope: Gunung Nyiut zoning and trade-off explorer

*Written 24 Oct 2026. v1 target 20 Nov 2026, polish 25 Nov 2026.*

## Purpose

A reproducible, open-data demonstrator of the workflow the ARIES studentship
(STRUEBIG_KENT_ARIES27) describes: combine biodiversity, carbon, habitat condition, human
pressure and livelihood layers, solve a multi-zone spatial optimisation, and let people explore
the trade-offs through a static web app. It is a *method demonstrator* built to be re-run on the
real project landscape and data. It is not a zoning recommendation.

## Background research (public sources only)

- **Planet Indonesia's West Kalimantan sites** ([where we work](https://www.planetindonesia.org/where-we-work)):
  Gunung Nyiut–Penrissen forest complex (Bengkayang/Landak/Sanggau, on the Sarawak border;
  ~180,000 ha; Dayak communities; co-management since 2015; Pondok Tagong hornbill station;
  a published carbon analysis of ~150 tC/ha), Gunung Naning protection forest (Schwaner
  complex, Sekadau), Kubu Raya mangrove village forests (Kubu/Teluk Pakedai; the village forests
  are 0.6–17 kha each inside a 317 kha forest-management unit), and the Karimata marine reserve.
- **The studentship's landscape** ("12 villages, >300,000 ha of forest and agroforestry land") is
  **not publicly delineated**. Of the four sites, the interior forest–agroforestry mosaic around
  Gunung Nyiut is the closest public analogue.
- **The "existing spatial optimisation plan"**: no landscape-level plan is public. The closest
  published work is Struebig, Muenzel, … Smith (2026, *Research Square* preprint,
  [10.21203/rs.3.rs-10818958/v1](https://doi.org/10.21203/rs.3.rs-10818958/v1)), a national
  multi-objective optimisation of social-forestry allocation across 81,912 villages. Hughes,
  Deere, … Smith, Winarni, Banin & Struebig (2026, *J. Appl. Ecol.* 63: e70518) found that
  structural connectivity is the strongest driver of mammal occurrence in community forests.
  This project works at the **landscape scale, with zones**, and complements the national
  allocation work. Its connectivity terms follow Hughes et al.

## Study area (approximate, stated as such)

- **Core:** Cagar Alam Gunung Nyiut (OSM way 542814748, "Nyiut Penrissen Nature Reserve",
  ~91,800 ha by OSM geometry).
- **Planning region:** the reserve plus a **10 km belt of surrounding village land**, clipped to
  Indonesia (geoBoundaries ADM2: Bengkayang, Landak, Sanggau). That gives roughly 300–350 kha,
  similar in size to the studentship landscape.
- **CRS / grids:** UTM 49N (EPSG:32649). 100 m analysis grid. **500 m (25 ha) planning units**,
  about 13–14k PUs.
- The region is defined by a single config file (`config/study_area.yaml`), so moving to the
  real project boundary is a one-line change.

## Data layers (open data only, scripted, clipped on read)

| Layer | Source | Access |
|---|---|---|
| Tree cover 2000, loss year 2001–2024 | Hansen GFC v1.12 | HTTP range reads (GCS) |
| Land cover 2021 (10 m) | ESA WorldCover v200 | COG on AWS |
| Above-ground biomass 2024 + SD (100 m) | ESA CCI Biomass v7.0 | CEDA HTTP range reads |
| Elevation / slope | Copernicus DEM GLO-30 | COG on AWS |
| Habitat condition | Biodiversity Intactness Index 2020 (Impact Observatory) | Planetary Computer STAC |
| Structural connectivity, fragmentation | derived from Hansen forest | computed |
| Roads, tracks, settlements, rivers | OpenStreetMap | Overpass API |
| Travel time (access / hunting pressure) | derived: Tobler walking + road speeds | computed |
| Livelihood opportunity | derived: slope/elevation suitability × access × current use | computed |
| Indicator-species habitat | AOH-style rules (IUCN habitat/elevation + condition + hunting) | computed, GBIF plausibility check |
| Admin boundaries | geoBoundaries (IDN ADM2) | GitHub raw |

Biodiversity features (11, plus carbon as a separate feature):
- 4 coarse-filter forest ecosystem types: lowland (<300 m), hill (300–900 m), upper/montane
  (>900 m), riparian.
- 7 indicator species: helmeted hornbill, rhinoceros hornbill, Abbott's grey gibbon, Sunda
  pangolin, Sunda clouded leopard, sun bear, bearded pig.

**Limitation (stated up front):** the species layers are rule-based habitat models, not
occupancy models. They are placeholders for exactly what the PhD would produce (validated
camera-trap and acoustic detections → occupancy/SDM layers), and the pipeline is built so those
layers can be dropped in.

## Zones

| Zone | Meaning | Biodiversity / carbon secured | Livelihood opportunity kept |
|---|---|---|---|
| **P** Protection | no clearing, no hunting of protected species | 100% | ~5% (NTFP) |
| **A** Sustainable use / agroforestry | tembawang, rubber agroforest, NTFP, no clearing of forest | species-specific κ (scenario axis) | 50% |
| **C** Community use (unrestricted) | farming and other uses not restricted by the plan | 0% (not secured) | 100% |

Locked in: the nature reserve goes to P. PUs that are ≥25% built-up go to C.

## Formulation

Multi-zone **minimum-set** problem (Marxan-with-Zones / prioritizr style):

- Minimise forgone livelihood opportunity plus a small management cost per zone.
- Subject to: a target for each biodiversity feature (secured in P + κ·A), a carbon-secured
  target, every PU in exactly one zone, the locked-in constraints, and a zone boundary penalty
  (compactness/connectivity).

**Solver:** prioritizr with HiGHS if R is approved. Otherwise the same integer programme in
Python (highspy), with prioritizr cited as the reference formulation.
*Outcome:* the build uses Python + HiGHS. After Jan approved an R install, prioritizr 9.0.1
was added as a cross-check; it gives identical solutions (see REPORT.md).

## Scenarios (150)

Biodiversity target {30, 40, 50, 60, 70}% × carbon target {30, 45, 60, 75, 90}% ×
agroforestry compatibility κ {low, central, high} × connectivity penalty {off, on}.

Metrics per scenario:
- target attainment (mean and minimum across features)
- carbon secured (tC, %)
- livelihood opportunity retained (%)
- area by zone
- connectivity of P ∪ A: share of area in the largest patch, number of patches, boundary length
- solver gap and run time

## Explorer app (static, GitHub Pages)

MapLibre GL, no server.
- **Sliders:** biodiversity target, carbon target, agroforestry compatibility, connectivity.
  They pick from the precomputed scenarios instantly; all zonings ship in one compact binary.
- **Map:** zoning on Sentinel-2 cloudless/OSM basemaps, with toggles for land cover, forest loss,
  carbon, condition, travel time, livelihood opportunity and each species layer.
- **Selection-frequency map:** how often each PU is protected across all scenarios.
- **Trade-off chart:** biodiversity vs livelihood vs carbon for all scenarios, with the Pareto
  frontier and the current scenario highlighted.
- **Framing text:** this is a starting point for co-production with communities (FPIC,
  participatory mapping). It does not replace that.

## Engineering

- `uv` lockfile (and renv if R is used).
- One-command pipeline (`make all` or `uv run zx all`) with cached, idempotent stages.
- pytest suite: grid/area accounting, accessibility on synthetic surfaces, habitat-rule bounds,
  solver correctness on a tiny brute-forceable instance, app-data schema.
- GitHub Actions: lint + tests + solver smoke test, plus a Pages deploy workflow.
- README with screenshots; `docs/methods.pdf` (2 pages, Typst source); `REPORT.md`.

## Milestones

| Date | Milestone |
|---|---|
| 26 Oct | Scope, environment, study area fixed |
| 2 Nov | Data download + derived layers + QA figures |
| 9 Nov | Planning problem, solver, 150-scenario run, metrics |
| 16 Nov | Explorer app feature-complete |
| **20 Nov** | **v1:** tests + CI green, README, methods PDF, REPORT |
| **25 Nov** | **Polish:** screenshots, review pass. Push and enable Pages after Jan's OK |

(Work is front-loaded; most of this is being built in the current session.)

## Out of scope / needs Jan

- Creating the GitHub repo, pushing, enabling Pages (only after explicit OK).
- Any contact with Planet Indonesia or the supervisors.
- Real project data (camera traps, acoustics, SMART patrols, village boundaries) are not public.
