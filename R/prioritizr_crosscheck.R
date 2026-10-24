# Solve selected zoning scenarios with prioritizr and write zones + objective values.
#
# Usage: Rscript R/prioritizr_crosscheck.R <input_dir> <gap>
# <input_dir> is written by `zx crosscheck` (planning units, features, targets, scenarios).
# This is the reference formulation that src/zoning/solver.py implements in Python: a
# multi-zone minimum-set problem in which zone A contributes kappa_f of each feature and
# planning units not allocated to P or A form the unrestricted community-use zone C.

suppressPackageStartupMessages({
  library(prioritizr)
  library(tibble)
})

args <- commandArgs(trailingOnly = TRUE)
in_dir <- args[[1]]
gap <- if (length(args) > 1) as.numeric(args[[2]]) else 0.001

pu <- read.csv(file.path(in_dir, "pu.csv"), stringsAsFactors = FALSE)
pu$lock[is.na(pu$lock)] <- ""
feats <- read.csv(file.path(in_dir, "features.csv"), stringsAsFactors = FALSE)
scen <- read.csv(file.path(in_dir, "scenarios.csv"), stringsAsFactors = FALSE)
targ <- read.csv(file.path(in_dir, "targets.csv"), stringsAsFactors = FALSE)

zones_out <- data.frame(pu = seq_len(nrow(pu)) - 1L)
summary_out <- list()

for (k in seq_len(nrow(scen))) {
  sc <- scen[k, ]
  x <- data.frame(id = seq_len(nrow(pu)), cost_P = pu$cost_P, cost_A = pu$cost_A)
  kappa <- feats[[paste0("kappa_", sc$compat)]]
  for (f in seq_len(nrow(feats))) {
    id <- feats$id[f]
    x[[paste0(id, "_P")]] <- pu[[id]]
    x[[paste0(id, "_A")]] <- pu[[id]] * kappa[f]
  }
  z <- zones(
    paste0(feats$id, "_P"), paste0(feats$id, "_A"),
    zone_names = c("P", "A"), feature_names = feats$id
  )
  t <- targ[targ$scenario == sc$id, ]
  targets <- tibble(
    feature = t$feature, zone = rep(list(c("P", "A")), nrow(t)),
    sense = ">=", type = "absolute", target = t$target
  )
  locked_in <- cbind(P = pu$lock == "P", A = rep(FALSE, nrow(pu)))
  locked_out <- cbind(P = pu$lock == "C", A = pu$lock %in% c("C", "P"))

  p <- problem(x, z, cost_column = c("cost_P", "cost_A")) |>
    add_min_set_objective() |>
    add_manual_targets(targets) |>
    add_locked_in_constraints(locked_in) |>
    add_locked_out_constraints(locked_out) |>
    add_binary_decisions() |>
    add_highs_solver(gap = gap, verbose = FALSE)

  s <- solve(p, force = TRUE)
  sol <- as.matrix(s[, grep("^solution_1", names(s))])
  zones_out[[sc$id]] <- ifelse(sol[, 1] > 0.5, "P", ifelse(sol[, 2] > 0.5, "A", "C"))
  summary_out[[k]] <- data.frame(
    id = sc$id, objective = attr(s, "objective")[[1]], status = attr(s, "status")[[1]],
    gap = attr(s, "gap")[[1]], runtime_s = attr(s, "runtime")[[1]]
  )
  message(sprintf("%s: objective %.3f (%s)", sc$id, summary_out[[k]]$objective,
                  summary_out[[k]]$status))
}

write.csv(zones_out, file.path(in_dir, "r_zones.csv"), row.names = FALSE)
write.csv(do.call(rbind, summary_out), file.path(in_dir, "r_summary.csv"), row.names = FALSE)
writeLines(c(
  paste("R", paste(R.version$major, R.version$minor, sep = ".")),
  paste("prioritizr", as.character(packageVersion("prioritizr"))),
  paste("highs", as.character(packageVersion("highs")))
), file.path(in_dir, "r_versions.txt"))
