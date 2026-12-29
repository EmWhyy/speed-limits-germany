import io
from zipfile import ZipFile

import pytest

from speed_limits.datasets.unfallatlas import download

CSV = b"UJAHR;UMONAT;UKATEGORIE;LINREFX;LINREFY\n2025;05;3;578658,6;5975441,5\n"


@pytest.mark.parametrize("suffix", ["csv", "txt"])
def test_download_and_reuse(tmp_path, monkeypatch, suffix):
    archive = io.BytesIO()
    with ZipFile(archive, "w") as handle:
        handle.writestr(f"csv/source.{suffix}", CSV)
    monkeypatch.setattr(download, "urlopen", lambda *a, **k: io.BytesIO(archive.getvalue()))
    output = tmp_path / "raw" / "unfallatlas"
    path = download.download_year(2025, output)
    assert path.read_bytes() == CSV
    assert list(output.iterdir()) == [path]
    monkeypatch.setattr(download, "urlopen", lambda *a, **k: pytest.fail("download repeated"))
    assert download.download_year(2025, output) == path


def test_wrong_year_is_not_saved(tmp_path, monkeypatch):
    archive = io.BytesIO()
    with ZipFile(archive, "w") as handle:
        handle.writestr("source.csv", CSV)
    monkeypatch.setattr(download, "urlopen", lambda *a, **k: io.BytesIO(archive.getvalue()))
    with pytest.raises(ValueError, match="unexpected year"):
        download.download_year(2024, tmp_path)
    assert not list(tmp_path.iterdir())
