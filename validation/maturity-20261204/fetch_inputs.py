"""Fetch the pinned UCI and NYC Open Data files without committing source records."""

from __future__ import annotations

import argparse
import json
import shutil
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from prepare_inputs import sha256

NYC = "https://data.cityofnewyork.us/resource/uvpi-gqnh.csv"
RETAIL = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
FIELDS = "tree_id,created_at,tree_dbh,borocode,spc_latin,status"
DATES = {"train": "2015-06-01", "calibration": "2015-09-01", "holdout": "2016-05-01"}
DIGESTS = {
    "retail.zip": "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b",
    "trees_train.csv": "62d437a2257385a37ea941f343aca57c5b1e8cf22b50bdbf09e7ecfa527c3c1d",
    "trees_calibration.csv": "18ead69079c527355299ca02bf1d2b9184b6ef2d87dc89b8b336b8b9fbf6f64d",
    "trees_holdout.csv": "2c69769d3dc465d5e2b26810aa9e89ef76dcdf33220b2103ba7ec18a33b8f7b3",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.mkdir(exist_ok=False)
    sources = {"retail.zip": RETAIL}
    for part, date in DATES.items():
        query = urllib.parse.urlencode(
            {
                "$select": FIELDS,
                "$where": f"created_at >= '{date}T00:00:00'",
                "$order": "created_at,tree_id",
                "$limit": 12000,
            }
        )
        sources[f"trees_{part}.csv"] = f"{NYC}?{query}"
    manifest = {}
    for name, source in sources.items():
        path = output / name
        with urllib.request.urlopen(source, timeout=60) as response, path.open("xb") as stream:
            shutil.copyfileobj(response, stream)
        digest = sha256(path)
        if digest != DIGESTS[name]:
            raise ValueError(f"{name} differs from the bytes registered in this benchmark")
        manifest[name] = {"sha256": digest, "bytes": path.stat().st_size, "url": source}
    with zipfile.ZipFile(output / "retail.zip") as archive:
        (member,) = (item for item in archive.namelist() if item.lower().endswith(".xlsx"))
        with archive.open(member) as source, (output / "retail.xlsx").open("xb") as stream:
            shutil.copyfileobj(source, stream)
    (output / "sources.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
