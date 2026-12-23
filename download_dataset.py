"""Download the publicly provided case dataset and safely extract its input files."""

from __future__ import annotations

import urllib.request
import zipfile
from pathlib import Path, PurePosixPath


DATASET_URL = (
    "https://d2ufls9ug2ki79.cloudfront.net/uploaded/"
    "1797833337810-zippto_night_owl_v1.1.zip"
)
EXPECTED_FILES = {
    "orders.csv",
    "customers.csv",
    "stores.csv",
    "riders.csv",
    "experiment_assignment.csv",
    "cost_rider_by_hour.csv",
    "cost_sheet.json",
}


def download_dataset(destination: str | Path) -> Path:
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    archive_path = destination / "zippto_night_owl_v1.1.zip"
    if not archive_path.exists():
        request = urllib.request.Request(
            DATASET_URL,
            headers={"User-Agent": "Zippto-Night-Owl-Analysis/1.0"},
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            with archive_path.open("wb") as target:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)
    if not zipfile.is_zipfile(archive_path):
        archive_path.unlink(missing_ok=True)
        raise ValueError(f"Dataset URL did not return a valid ZIP file: {DATASET_URL}")

    extracted = set()
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if path.name not in EXPECTED_FILES or info.is_dir():
                continue
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unsafe dataset archive member: {info.filename}")
            target = destination / path.name
            with archive.open(info) as source, target.open("wb") as output:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
            extracted.add(path.name)
    missing = EXPECTED_FILES - extracted
    if missing:
        raise ValueError(f"Dataset archive is missing expected files: {sorted(missing)}")
    return destination


if __name__ == "__main__":
    print(download_dataset(Path(__file__).resolve().parent / "data"))
