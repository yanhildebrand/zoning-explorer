// Methods note. Build: `uv run zx methods` (Typst, numbers come from docs/numbers.json).
#let N = json("numbers.json")
#let pc(v, d: 0) = str(calc.round(v * 100, digits: d)) + "%"
#let kha(v) = str(calc.round(v / 1000)) + " kha"
#let ex(id) = N.examples.at(id)
#let num(v) = {
  let s = str(calc.round(v))
  let out = ""
  for (i, c) in s.clusters().rev().enumerate() {
    if i > 0 and calc.rem(i, 3) == 0 { out = "," + out }
    out = c + out
  }
  out
}

#set document(title: "Gunung Nyiut zoning explorer: methods note", author: "Jan Hildebrand")
#set page(paper: "a4", margin: (x: 1.5cm, top: 1.35cm, bottom: 1.3cm), numbering: "1 / 1",
  number-align: right)
#set text(font: ("Libertinus Serif", "New Computer Modern"), size: 9.3pt, lang: "en")
#set par(justify: true, leading: 0.52em, spacing: 0.62em)
#set heading(numbering: none)
#show heading.where(level: 2): it => block(above: 0.75em, below: 0.4em,
  text(size: 9.6pt, weight: "bold", fill: rgb("#1b6b3a"), it.body))
#show figure.caption: set text(size: 7.8pt)
#show link: set text(fill: rgb("#1b6b3a"))

#align(center)[
  #text(size: 13.5pt, weight: "bold")[A multi-zone conservation planning and trade-off explorer \ for a community-forest landscape in West Kalimantan]
  #v(0.15em)
  #text(size: 9pt)[Jan Hildebrand · methods note, November 2026 · code, data provenance and live app: #link("https://github.com/yanhildebrand/zoning-explorer")[github.com/yanhildebrand/zoning-explorer]]
]
#v(0.2em)

#columns(2, gutter: 0.55cm)[

== Purpose
This is an open, fully scripted demonstrator of the workflow in the ARIES studentship _Integrating biodiversity, climate mitigation and livelihoods in Borneo's largest community-led nature-based solution_. It integrates biodiversity, carbon, condition, pressure and livelihood layers. It solves a multi-zone spatial optimisation and lets users explore the trade-offs in a static web app. It is meant to be re-run on the project's own landscape and data. It is a method, not a zoning proposal.

== Study area and planning units
The project's 12-village landscape is not publicly delineated. I therefore used the closest public analogue among Planet Indonesia's sites, the forest–agroforestry mosaic around *Cagar Alam Gunung Nyiut* on the Sarawak border (#N.regencies.join(", ") regencies). The planning region is the reserve (#kha(N.core_area_ha), OpenStreetMap boundary) plus a 10 km belt of village land on the Indonesian side, #kha(N.region_area_ha) in total. Layers were harmonised to a 100 m grid (UTM 49N) and aggregated to #num(N.n_pu) 500 m (25 ha) planning units (PUs). The #num(N.n_locked_P) PUs inside the reserve are locked into protection. The whole study area is defined in one configuration file.

== Data (open, no accounts, clipped by HTTP range requests)
Tree cover and loss 2001–2024 (Hansen GFC v1.12, 30 m). Land cover (ESA WorldCover 2021, 10 m). Above-ground biomass 2024 and its SD (ESA CCI Biomass v7.0, 100 m, with C = 0.47 × AGB). Elevation (Copernicus GLO-30). Biodiversity Intactness Index 2020 (Impact Observatory, via the Planetary Computer STAC). Roads, settlements and rivers (OpenStreetMap). Boundaries (geoBoundaries). GBIF occurrences. Hansen "loss" covers #pc(N.forest_loss_share_2001_2024) of the year-2000 forest. That figure includes swidden and plantation rotations, so it overstates permanent deforestation (@fig-area).

#place(bottom, float: true, scope: "parent", clearance: 0.8em)[
  #figure(image("figures/study_area.png", width: 100%),
    caption: [Planning region (solid) and nature reserve (dashed) with four of the input layers.]) <fig-area>
]

*Derived layers.* _Structural connectivity_ is the forest share within 2 km (Hughes et al. 2026 found it the strongest driver of mammal occurrence in Indonesian community forests). _Condition_ is forest share × √connectivity × BII. _Travel time_ from settlements is least-cost over Tobler walking speeds and OSM road speeds (Indonesian side only). _Streams_ are D8 flow accumulation (≥10 km²) after priority-flood filling of the DEM. _Livelihood opportunity_ (0–1 ha#super[−1]) is slope suitability × elevation suitability × e#super[−t/1 h] (t = travel time) × a current-use factor (open/fallow land 1, low-biomass tree cover 0.85, mature forest 0.5).

== Biodiversity features
*Four coarse-filter forest types*, each condition-weighted: lowland (\<300 m), hill (300–900 m), upper/montane (>900 m) and riparian (≤100 m from streams). *Seven indicator species*: helmeted and rhinoceros hornbills, Abbott's grey gibbon, Sunda pangolin, Sunda clouded leopard, sun bear and bearded pig. Each has an area-of-habitat-style rule model (Brooks et al. 2019):
$ H = [f(1 - w + w s) + m mu] dot E("elev") dot k^gamma dot (1 - h e^(-t\/tau)) $
where $f, m$ are the forest and open-mosaic shares, $s$ is forest structure (AGB/250), $k$ is connectivity and the last term is hunting pressure. The parameters ($w, mu, gamma, h$, elevation limit) are placeholders informed by IUCN accounts, not reviewed by an ecologist or fitted to field data. GBIF shows why primary data are needed: there is no helmeted hornbill record within 500 km and no clouded leopard or sun bear record within 250 km, while bearded pig and rhinoceros hornbill are recorded close by (@tab-gbif).

#figure(
  text(size: 7.6pt, table(
    columns: (auto, auto, auto, auto), align: (left, right, right, right), stroke: none,
    inset: (x: 4pt, y: 1.6pt),
    table.hline(stroke: 0.5pt),
    table.header([*Species*], [*Borneo*], [*≤100 km*], [*Nearest (km)*]),
    table.hline(stroke: 0.4pt),
    ..N.gbif.map(r => (r.species, num(r.gbif_records_borneo), str(r.records_within_100km),
      num(r.nearest_record_km))).flatten(),
    table.hline(stroke: 0.5pt),
  )),
  caption: [GBIF occurrence records (open API) for the indicator species: on Borneo, within 100 km of the planning region, and distance to the nearest record.],
  kind: table,
) <tab-gbif>

== Formulation
Each PU $i$ takes one zone: *P* protection, *A* sustainable use/agroforestry (no forest clearing) or *C* community use (unrestricted, the remainder). With binaries $x_(i P), x_(i A)$ and $s_i = x_(i P) + x_(i A) <= 1$:
$ min & sum_i (c_(i P) x_(i P) + c_(i A) x_(i A)) \
  & + beta sum_((i,j)) l_(i j) (w_P |x_(i P) - x_(j P)| + w_S |s_i - s_j|) \
  "s.t." & sum_i a_(i f)(x_(i P) + kappa_f x_(i A)) >= T_f quad forall f $
Here $c_(i z)$ is the livelihood opportunity forgone in zone $z$ (P keeps 5 %, A keeps 50 %) plus a small management cost. $kappa_f$ is the share of feature $f$ that zone A still secures. The boundary term penalises P|C edges twice as much as P|A or A|C edges, which favours protection cores buffered by agroforestry. $beta$ is scaled to the median PU cost. This is the prioritizr / Marxan-with-Zones minimum-set problem with zone contributions, mandatory allocation, locked-in PUs and zone boundary penalties (Watts et al. 2009, Hanson et al. 2025). It is solved exactly as a MILP with HiGHS #N.solver.highs (1 % gap, median #N.solver.median_runtime_s s per scenario, all within #pc(N.solver.max_gap, d: 1)). Re-solving #N.crosscheck.n_scenarios scenarios without the boundary term in R with #N.crosscheck.versions.at(1) (via the `highs` package) gives identical objectives and zonings (relative differences below 10#super[#str(calc.ceil(calc.log(N.crosscheck.max_rel_diff)))]). Unit tests also check the solver against brute-force enumeration on small instances.

== Scenarios
#N.n_scenarios scenarios form a full factorial: biodiversity target (30–70 % of each feature) × carbon target (30–90 % of AGC, #N.carbon_total_Mt Mt C in total) × agroforestry compatibility κ (low/central/high) × connectivity penalty (off/on). Metrics per scenario are attainment per feature, carbon secured, livelihood opportunity kept, zone areas and network connectivity (patches, largest-patch share, edge length).

#colbreak() // start the results on page 2
== Results (connectivity on)
The reserve alone secures #pc(N.core_share.bearded_pig)–#pc(N.core_share.helmeted_hornbill) of each species' habitat and #pc(N.core_share.forest_montane) of montane forest. It secures only #pc(N.core_share.forest_lowland) of lowland and #pc(N.core_share.forest_riparian) of riparian forest, and these two features drive most of the zoning outside it, as is typical of upland-biased reserves. Livelihood opportunity kept falls from #pc(N.baseline_livelihood) (reserve only) to #pc(ex("b50_c60_central_k10").livelihood_retained_share) at 50 %/60 % targets and #pc(ex("b70_c90_central_k10").livelihood_retained_share) at 70 %/90 % (@fig-zones, @fig-tradeoff).

#place(top, float: true, scope: "parent", clearance: 0.8em)[
  #figure(image("figures/zoning_examples.png", width: 96%),
    caption: [Optimal zonings at three ambition levels (central agroforestry compatibility, connectivity on). Dashed: nature reserve, locked to protection.]) <fig-zones>
]
#place(top, float: true, scope: "parent", clearance: 0.8em)[
  #figure(image("figures/tradeoff.png", width: 88%),
    caption: [Livelihood opportunity kept for every combination of biodiversity and carbon targets (connectivity on). Each cell is one optimised plan.]) <fig-tradeoff>
]
 A 90 % carbon target is the most costly constraint. At that level agroforestry compatibility is decisive: livelihood kept is #pc(ex("b70_c90_low_k10").livelihood_retained_share) with low κ and #pc(ex("b70_c90_high_k10").livelihood_retained_share) with high κ, where #kha(ex("b70_c90_high_k10").area_A_ha) is zoned for agroforestry. How much biodiversity agroforests retain is therefore the key empirical question for camera-trap and acoustic surveys. The connectivity penalty cuts zone edge length by #pc(N.edge_reduction_connectivity) on average.

== Limitations
Two limitations matter most. The seven species layers share their inputs, so their per-hectare values correlate at r ≥ #str(calc.floor(N.limitations.species_corr_min * 100) / 100) across units, and no species target binds in any of the #N.limitations.central_plans central plans with connectivity on: lowland forest, riparian forest and carbon drive the zoning. The model also has no threat or counterfactual, so protection goes to low-pressure land. In the 50 %/60 % plan, #pc(N.limitations.recent_loss_new_protection, d: 1) of newly protected land was cleared in 2015–24, against #pc(N.limitations.recent_loss_community_use, d: 1) of community-use land. "Carbon secured" is therefore stock, not avoided emissions, and hunting pressure does not respond to zoning. Beyond these, the species layers are rule-based habitat models, not fitted occupancy models. The livelihood index is a biophysical proxy. It does not measure income, tenure or customary use, and village boundaries and permits are not represented. CCI biomass carries large per-pixel uncertainty and over-estimates low biomass. Hansen loss conflates rotation with clearing. Results are conditional on targets and κ values that communities and data should set.

== Supporting, not replacing, co-production
The tool is designed for workshops. Communities and partners set targets and zone rules, see the consequences immediately on a map and on trade-off charts, and can discuss the "protection frequency" map of robust versus contested areas. Any real zoning would need free, prior and informed consent and participatory mapping of customary land and resource use, with community-defined targets. The pipeline is modular: the PhD's validated camera-trap and acoustic occupancy layers, SMART patrol threat maps and village boundaries can replace the placeholder layers without changes to the solver or the app.

== Reproducibility
One command (`make all`, or `uv run zx all`) downloads the clipped inputs (about 55 MB, logged in `data/manifest.json`). It then derives the layers, solves all scenarios (about 2 min on 5 cores) and rebuilds the app data, the figures and this note. The environment is locked (`uv.lock`). GitHub Actions runs lint, a prioritizr cross-check job and tests: the solver against brute force, travel-time geometry, flow routing, habitat-rule bounds, a re-solve of committed scenarios, and app-data consistency.

== Next steps within the PhD
+ Replace the rule-based layers with occupancy layers built from AI-classified, human-validated camera-trap and acoustic detections, and carry their uncertainty into the targets.
+ Estimate κ empirically by sampling agroforests (tembawang, rubber) against forest.
+ Add SMART patrol encounter rates as a threat layer and as a management cost.
+ Use village boundaries for equity constraints, e.g. each village keeps at least a set share of its livelihood opportunity. This is straightforward in the MILP.
+ Add a participatory "serious-game" mode, and couple the zonings to an agent-based model of village forest use.

#text(size: 7.4pt)[
*References.* Barnes et al. 2014 _Comput. Geosci._ 62:117 · Brooks et al. 2019 _TREE_ 34:977 · Hanson et al. 2025 _Conserv. Biol._ 39:e14376 · Hansen et al. 2013 _Science_ 342:850 · Huangfu & Hall 2018 _Math. Prog. Comp._ 10:119 · Hughes et al. 2026 _J. Appl. Ecol._ 63:e70518 · Newbold et al. 2016 _Science_ 353:288 · Santoro & Cartus, ESA Biomass CCI v7.0 (CEDA) · Struebig et al. 2026 _Research Square_ doi:10.21203/rs.3.rs-10818958/v1 · Tobler 1993 NCGIA TR 93-1 · Watts et al. 2009 _Environ. Model. Softw._ 24:1513 · Zanaga et al. 2022 ESA WorldCover v200.
]
]
