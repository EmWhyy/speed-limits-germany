import sys
from importlib import import_module


def test_python_version() -> None:
    assert sys.version_info[:3] == (3, 13, 18), f"Expected Python 3.13.18, got {sys.version}"


def test_project_and_runtime_dependencies_import() -> None:
    for module_name in ("speed_limits", "matplotlib", "pandas", "numpy"):
        import_module(module_name)
