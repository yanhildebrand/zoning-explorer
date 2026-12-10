"""Static figures for the README and methods note (``docs/figures``)."""

from __future__ import annotations

import json
import logging

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from . import aoi, config, layers, metrics, problem, scenarios  # noqa: E402
from .export import forest_change_rgba, hillshade  # noqa: E402
from .grid import Grid  # noqa: E402

log = logging.getLogger(__name__)

INK, INK2, GRID = "#1b1b19", "#52514e", "#dcd8cc"
SEQ = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]  # carbon target ramp
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
        "figure.facecolor": "white",
    }
)


def _zone_cmap(prob):
    cols = [prob.zones["zones"][z]["color"] for z in ("C", "A", "P")]
    return ListedColormap(cols)


def _outline(ax, grid: Grid, extent):
    from shapely.geometry import MultiPolygon

    for name, kw in (
        ("aoi", {"lw": 1.0, "color": INK}),
        ("core", {"lw": 0.8, "color": INK, "ls": (0, (3, 2))}),
    ):
        g = aoi.load_geom(name, grid.crs)
        for poly in g.geoms if isinstance(g, MultiPolygon) else [g]:
            x, y = poly.exterior.xy
            ax.plot(x, y, **kw)
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_aspect("equal")
    ax.axis("off")


def study_area_figure(out):
    meta = aoi.build()
    grid = Grid.from_json(meta["grid"])
    L = layers.load()
    mask = L["aoi"] > 0
    b = grid.bounds
    ext = (b[0], b[2], b[1], b[3])
    fig, axs = plt.subplots(1, 4, figsize=(11, 2.9))
    panels = [
        ("Forest change 2000–2024", forest_change_rgba(L, mask), None),
        ("Above-ground carbon (tC/ha)", np.where(mask, L["agc"], np.nan), ("YlGn", 0, 200)),
        (
            "Travel time from settlements (h)",
            np.where(mask, L["travel_time"], np.nan),
            ("magma_r", 0, 8),
        ),
        (
            "Livelihood opportunity index",
            np.where(mask, L["livelihood"], np.nan),
            ("YlOrBr", 0, 0.8),
        ),
    ]
    hs = hillshade(L["elev"], grid.res)
    for ax, (title, a, cm) in zip(axs, panels, strict=True):
        ax.imshow(np.where(mask, np.nan, hs), cmap="Greys_r", extent=ext, alpha=0.25)
        if cm is None:
            ax.imshow(a, extent=ext, interpolation="nearest")
        else:
            im = ax.imshow(a, cmap=cm[0], vmin=cm[1], vmax=cm[2], extent=ext)
            # an inset axis takes no space from the map, so all four maps stay aligned
            cb = fig.colorbar(im, cax=ax.inset_axes([0, -0.09, 1, 0.055]), orientation="horizontal")
            cb.outline.set_visible(False)
        _outline(ax, grid, ext)
        ax.set_title(title, fontsize=9, color=INK, loc="left")
    handles = [
        Patch(color=c, label=n)
        for n, c in (
            ("Forest 2024", "#226e34"),
            ("Lost 2001–14", "#f0a03c"),
            ("Lost 2015–24", "#d62728"),
            ("Non-forest 2000", "#e6dcbe"),
        )
    ]
    axs[0].legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0, -0.03),
        borderaxespad=0,
        borderpad=0,
        handlelength=1.2,
        columnspacing=1.2,
        ncol=2,
        frameon=False,
        fontsize=7,
    )
    fig.savefig(out)
    plt.close(fig)


def zoning_figure(out, prob, zones: pd.DataFrame, picks: list[tuple[str, str]]):
    pug = Grid.from_json(prob.meta["pu_grid"])
    b = pug.bounds
    ext = (b[0], b[2], b[1], b[3])
    summary = pd.read_csv(scenarios.SUMMARY).set_index("id")
    fig, axs = plt.subplots(1, len(picks), figsize=(3.7 * len(picks), 3.1))
    for ax, (sid, label) in zip(np.atleast_1d(axs), picks, strict=True):
        r = metrics.zone_raster(prob, zones[sid].to_numpy()).astype(float)
        r[r == 255] = np.nan
        ax.imshow(r, cmap=_zone_cmap(prob), vmin=0, vmax=2, extent=ext, interpolation="nearest")
        _outline(ax, pug, ext)
        s = summary.loc[sid]
        ax.set_title(label, fontsize=9, color=INK, loc="left", fontweight="bold")
        ax.text(
            0,
            -0.02,
            f"livelihood kept {s.livelihood_retained_share:.0%}\n"
            f"carbon secured {s.carbon_secured_share:.0%} · biodiversity "
            f"{s.biodiversity_secured_mean:.0%}",
            transform=ax.transAxes,
            va="top",
            fontsize=7.5,
            color=INK2,
        )
    handles = [
        Patch(color=prob.zones["zones"][z]["color"], label=prob.zones["zones"][z]["name"])
        for z in ("P", "A", "C")
    ]
    handles.append(Line2D([], [], color=INK, ls=(0, (3, 2)), lw=0.8, label="Nature reserve"))
    fig.legend(
        handles=handles, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.04)
    )
    fig.savefig(out)
    plt.close(fig)


def tradeoff_figure(out, df: pd.DataFrame, baseline: dict):
    """Livelihood opportunity kept across the target grid, one panel per compatibility level."""
    from matplotlib.colors import LinearSegmentedColormap

    cmap = LinearSegmentedColormap.from_list("seq", ["#cde2fb", *SEQ, "#0d366b"])
    bio = sorted(df["biodiversity_target"].unique())
    carbon = sorted(df["carbon_target"].unique())
    fig, axs = plt.subplots(1, 3, figsize=(10, 3.3), sharey=True)
    vmin, vmax = df["livelihood_retained_share"].min(), baseline["liv"]
    for ax, comp in zip(axs, ["low", "central", "high"], strict=True):
        d = df[(df.compat == comp) & (df.connectivity > 0)]
        m = d.pivot(
            index="carbon_target", columns="biodiversity_target", values="livelihood_retained_share"
        ).loc[carbon, bio]
        im = ax.imshow(
            m.to_numpy(), cmap=cmap.reversed(), vmin=vmin, vmax=vmax, origin="lower", aspect="auto"
        )
        for (r, c), v in np.ndenumerate(m.to_numpy()):
            ax.text(
                c,
                r,
                f"{v:.0%}",
                ha="center",
                va="center",
                fontsize=7.5,
                color="white" if v < (vmin + vmax) / 2 else INK,
            )
        ax.set_xticks(range(len(bio)), [f"{b:.0%}" for b in bio])
        ax.set_yticks(range(len(carbon)), [f"{c:.0%}" for c in carbon])
        ax.set_xlabel("Biodiversity target")
        ax.set_title(f"Agroforestry compatibility: {comp}", fontsize=9, color=INK, loc="left")
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(length=0)
    axs[0].set_ylabel("Carbon target")
    cb = fig.colorbar(im, ax=axs, fraction=0.025, pad=0.02)
    cb.outline.set_visible(False)
    cb.ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    cb.set_label(f"Livelihood opportunity kept (reserve alone: {baseline['liv']:.0%})")
    fig.savefig(out)
    plt.close(fig)


def frequency_figure(out, prob, zones: pd.DataFrame):
    pug = Grid.from_json(prob.meta["pu_grid"])
    b = pug.bounds
    ext = (b[0], b[2], b[1], b[3])
    z = zones.drop(columns="pu").to_numpy()
    freq = (z == metrics.P).mean(axis=1)
    r = metrics.zone_raster(prob, np.zeros(prob.n, dtype="uint8")).astype(float)
    r[prob.pu["row"], prob.pu["col"]] = freq
    r[r == 255] = np.nan
    fig, ax = plt.subplots(figsize=(4.2, 3.3))
    im = ax.imshow(r, cmap="Greens", vmin=0, vmax=1, extent=ext, interpolation="nearest")
    _outline(ax, pug, ext)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.outline.set_visible(False)
    cb.ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_title(
        f"Share of all {z.shape[1]} plans that protect each unit", fontsize=9, color=INK, loc="left"
    )
    fig.savefig(out)
    plt.close(fig)


def build(force: bool = False) -> None:
    out = config.FIGURES
    out.mkdir(parents=True, exist_ok=True)
    prob = problem.load()
    zones = pd.read_parquet(scenarios.ZONES)
    df = pd.read_csv(scenarios.SUMMARY)
    meta = json.loads((config.APP_DATA / "meta.json").read_text(encoding="utf-8"))
    bfeat = [v for k, v in meta["baseline"]["features"].items() if k != "carbon"]
    baseline = {"bio": float(np.mean(bfeat)), "liv": meta["baseline"]["livelihood_retained_share"]}
    study_area_figure(out / "study_area.png")
    zoning_figure(
        out / "zoning_examples.png",
        prob,
        zones,
        [
            ("b30_c30_central_k10", "Low: biodiversity 30%, carbon 30%"),
            ("b50_c60_central_k10", "Medium: biodiversity 50%, carbon 60%"),
            ("b70_c90_central_k10", "High: biodiversity 70%, carbon 90%"),
        ],
    )
    zoning_figure(
        out / "compatibility.png",
        prob,
        zones,
        [
            ("b60_c75_low_k10", "Low agroforestry compatibility"),
            ("b60_c75_high_k10", "High agroforestry compatibility"),
        ],
    )
    tradeoff_figure(out / "tradeoff.png", df, baseline)
    frequency_figure(out / "selection_frequency.png", prob, zones)
    numbers(prob, df, meta, baseline, zones)
    log.info("figures written to %s", out)


# Shares are rounded only where they are displayed. Rounding them here too would round twice
# (0.6247 -> 0.625 -> 63% instead of 62%).
SHARE_DIGITS = 6
# Plan used to show where new protection falls relative to recent forest loss.
THREAT_PLAN = "b50_c60_central_k10"


def limitation_evidence(prob, df: pd.DataFrame, zones: pd.DataFrame) -> dict:
    """Evidence for the two main limitations stated in the README and methods note."""
    pu = prob.pu
    sp = [f["id"] for f in prob.features if f["group"] == "species"]
    per_ha = pu[sp].div(pu["area_ha"], axis=0).to_numpy()
    r = np.corrcoef(per_ha.T)[np.triu_indices(len(sp), 1)]
    central = df[(df.connectivity > 0) & (df.compat == "central")]
    # a target "binds" when the plan secures no more than 1 percentage point above it
    binding = {
        f["id"]: int(((central[f"secured_{f['id']}"] - central[f"target_{f['id']}"]) < 0.01).sum())
        for f in prob.features
    }
    z = zones[THREAT_PLAN].to_numpy()
    new_p = (z == metrics.P) & (pu["lock"].to_numpy() != "P")
    comm = z == metrics.C

    def mean(col, mask):
        return round(float(pu[col][mask].mean()), SHARE_DIGITS)

    return {
        "species_corr_min": round(float(r.min()), SHARE_DIGITS),
        "species_corr_mean": round(float(r.mean()), SHARE_DIGITS),
        "central_plans": int(len(central)),
        "binding_plans": binding,
        "species_binding_plans": int(sum(binding[f] for f in sp)),
        "threat_plan": THREAT_PLAN,
        "recent_loss_new_protection": mean("loss_2015_2024", new_p),
        "recent_loss_community_use": mean("loss_2015_2024", comm),
        "travel_time_new_protection_h": mean("travel_time", new_p),
        "travel_time_community_use_h": mean("travel_time", comm),
    }


def numbers(prob, df: pd.DataFrame, meta: dict, baseline: dict, zones: pd.DataFrame) -> dict:
    """Key numbers quoted in the methods note and README (``docs/numbers.json``)."""
    L = layers.load(["aoi", "forest2000", "loss_2001_2024"])
    m = L["aoi"] > 0
    run = json.loads(scenarios.RUN_INFO.read_text(encoding="utf-8"))
    core = (prob.pu["lock"] == "P").to_numpy()
    a = prob.amounts()
    core_share = dict(zip([f["id"] for f in prob.features], a[core].sum(0) / a.sum(0), strict=True))
    on = df[df.connectivity > 0]

    def row(sid):
        r = df.set_index("id").loc[sid]
        return {
            k: round(float(r[k]), SHARE_DIGITS)
            for k in (
                "livelihood_retained_share",
                "carbon_secured_share",
                "biodiversity_secured_mean",
                "area_P_ha",
                "area_A_ha",
                "secured_largest_patch_share",
            )
        }

    gb = pd.read_csv(config.RESULTS / "gbif_check.csv")
    out = {
        "region_area_ha": meta["study_area"]["region_area_ha"],
        "core_area_ha": meta["study_area"]["core_area_ha"],
        "regencies": meta["study_area"]["regencies"],
        "n_pu": int(prob.n),
        "n_locked_P": int(core.sum()),
        "n_edges": int(len(prob.edges)),
        "n_scenarios": int(len(df)),
        "n_bio_features": int(sum(f["group"] != "carbon" for f in prob.features)),
        "carbon_total_Mt": round(float(prob.pu["carbon"].sum()) / 1e6, 1),
        "forest_loss_share_2001_2024": round(
            float(np.nansum(L["loss_2001_2024"][m]) / np.nansum(L["forest2000"][m])), SHARE_DIGITS
        ),
        "core_share": {k: round(float(v), SHARE_DIGITS) for k, v in core_share.items()},
        "baseline_livelihood": round(baseline["liv"], SHARE_DIGITS),
        "livelihood_range": [
            round(float(on.livelihood_retained_share.min()), SHARE_DIGITS),
            round(float(on.livelihood_retained_share.max()), SHARE_DIGITS),
        ],
        "examples": {
            s: row(s)
            for s in (
                "b30_c30_central_k10",
                "b50_c60_central_k10",
                "b70_c90_central_k10",
                "b70_c90_low_k10",
                "b70_c90_high_k10",
            )
        },
        "edge_reduction_connectivity": round(
            float(
                1
                - df[df.connectivity > 0].secured_edge_km.mean()
                / df[df.connectivity == 0].secured_edge_km.mean()
            ),
            SHARE_DIGITS,
        ),
        "solver": {
            "highs": run["highs_version"],
            "max_gap": round(run["max_gap"], 4),
            "total_runtime_s": round(run["total_runtime_s"]),
            "median_runtime_s": round(float(df.runtime_s.median()), 1),
        },
        "limitations": limitation_evidence(prob, df, zones),
        "gbif": gb[
            ["species", "gbif_records_borneo", "records_within_100km", "nearest_record_km"]
        ].to_dict(orient="records"),
    }
    cc = config.RESULTS / "prioritizr_crosscheck.json"
    if cc.exists():
        out["crosscheck"] = json.loads(cc.read_text(encoding="utf-8"))
    (config.ROOT / "docs" / "numbers.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out
