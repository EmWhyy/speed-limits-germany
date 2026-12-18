# Speed Limits and Traffic Accidents in Germany

**Repository:** https://github.com/EmWhyy/speed-limits-germany

## Motivation & Research Question

Speed limit reductions are a frequently discussed topic in German traffic-safety policy and are often justified with the argument of safety. Yet nationwide empirical evidence on how speed limit changes affect road safety remains limited. Therefore, we pose the question:

> **How do speed limit reductions on German roads affect traffic crash counts and injury severity, and how do these effects vary across urban, suburban, and rural areas as well as road types?**

Building on the question explored in [`radverkehr/osm_history_analysis`](https://github.com/radverkehr/osm_history_analysis), we take a different methodological approach to estimate quasi-experimental associations on OSM-detected speed limit reductions across Germany (a selected, mappable subset of real-world changes rather than a representative nationwide census).

## Hypothesis

Speed limit reductions are expected to lower crash counts and injury severity (rate and share of severe/fatal crashes) on affected road segments compared to matched control streets. We also expect effects to vary across urban, suburban, and rural areas as well as road types, though the direction and magnitude of these differences remain to be tested.

## Data Sources

- **Unfallatlas (target 2020–2025, subject to availability):** Published by the *Statistische Ämter des Bundes und der Länder*, providing police-recorded personal-injury crashes in Germany (severity, timing, road-user involvement).
- **Historical OpenStreetMap (OSM):** Road network history and `maxspeed` edits to identify candidate changes and road types. Note that OSM edits can reflect mapping activity or temporary situations rather than permanent signage changes.
- **Eurostat DEGURBA:** Urbanization stratification (urban, suburban, rural).

## Planned Analysis

1. **Detect speed limit changes & snap crashes:** We identify candidate speed limit reductions from historical OSM `maxspeed` edits. We restrict the panel to road segments with cleanly traceable history and apply a buffer around edit dates to reduce tagging-lag bias. Unlike [`radverkehr/osm_history_analysis`](https://github.com/radverkehr/osm_history_analysis), which aggregates to 1 km² grids, we snap Unfallatlas crashes directly to individual road segments.
2. **Validate OSM speed-limit data:** We aim to validate our OSM-detected speed limit changes against an external reference dataset (e.g., official municipal speed-limit records for a single city or region) to assess accuracy and tagging lag.
3. **Match treated with control segments:** We match each treated segment to unchanged control segments with the same road type, prior speed limit, and DEGURBA class (excluding immediate neighbors to limit traffic-diversion spillover), and verify parallel crash trends before the change.
4. **Difference-in-Differences analysis:** Rather than a simple before/after comparison (which would mix speed-limit effects with seasonality and nationwide shifts like COVID-19), we compare before/after changes on treated streets against matched control streets. Using models suited to crash counts and injury severity, we estimate how total crashes and the share of severe/fatal injuries change after a reduction, and compare these effects across urbanization levels (DEGURBA) and road types.
5. **Optional analysis:** If time permits, we may also examine whether effects vary by time of day and day of week (including time-restricted limits where tagged), and explore additional factors such as injury severity vs. speed limit, street network complexity, and the influence of nearby police stations.

## What Would Prove Us Wrong

The hypothesis is challenged if, relative to matched controls, speed limit reductions show no statistically significant decrease in crash counts or severe/fatal outcomes (two-sided p ≥ 0.05, or the 95% confidence interval includes no effect), show an increase, or if pre-change trends already diverge.
<!-- The second part is challenged if interaction tests show no statistically significant differences across DEGURBA classes or road types (p ≥ 0.05). -->

---

## Setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run the following commands from the repository root:

```sh
uv sync --locked
uv run --locked pre-commit install
uv run --locked pre-commit run --all-files
```

Run the tests with:

```sh
uv run --locked pytest
```

### Dependency Management

```sh
# Add dependencies
uv add <package>

# Sync after pulling changes
uv sync --locked
```

Always commit both `pyproject.toml` and `uv.lock` when changing dependencies.
