# One-command pipeline: `make all`. Stages are cached (outputs are only rebuilt when missing);
# pass FORCE=1 to rebuild. Without make (e.g. on Windows): `uv run zx all`.
UV    ?= uv
FLAGS := $(if $(FORCE),--force,)
ZX     = $(UV) run zx

.PHONY: all setup aoi data layers check problem solve app figures methods crosscheck test lint serve clean distclean

all: setup                ## run the whole pipeline end to end
	$(ZX) all $(FLAGS)

setup:                    ## install the locked environment
	$(UV) sync --locked --all-groups

aoi:     ; $(ZX) aoi $(FLAGS)        ## study area + analysis grid
data:    ; $(ZX) download            ## clipped downloads (cached in data/raw)
layers:  ; $(ZX) layers $(FLAGS)     ## harmonised + derived 100 m layers
check:   ; $(ZX) check               ## GBIF plausibility check
problem: ; $(ZX) problem $(FLAGS)    ## planning units, features, costs
solve:   ; $(ZX) solve $(FLAGS)      ## all scenarios (HiGHS)
app:     ; $(ZX) export $(FLAGS)     ## web-app data in app/data
figures: ; $(ZX) figures             ## docs/figures + docs/numbers.json
methods: ; $(ZX) methods             ## docs/methods.pdf (Typst)
crosscheck: ; $(ZX) crosscheck       ## optional: compare with prioritizr (needs R)

test:                     ## lint + tests
	$(UV) run ruff check src tests
	$(UV) run ruff format --check src tests
	$(UV) run pytest

lint: ; $(UV) run ruff check src tests

serve:                    ## open the explorer at http://localhost:8000
	$(UV) run python -m http.server 8000 --directory app

clean:                    ## remove intermediate rasters (keeps downloads and committed outputs)
	rm -rf data/interim

distclean: clean          ## also remove cached downloads
	rm -rf data/raw
