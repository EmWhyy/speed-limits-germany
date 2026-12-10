# speed-limits-germany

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