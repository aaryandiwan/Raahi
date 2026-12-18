"""Create the bundled location index from locally downloaded GeoNames inputs."""

import argparse
import csv
import gzip
import io
from pathlib import Path
from zipfile import ZipFile


def generate(source: Path, output: Path) -> int:
    countries = {
        parts[0]: (parts[4], parts[8])
        for line in (source / "countryInfo.txt").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#") and len(parts := line.split("\t")) > 8
    }
    regions = {
        parts[0]: parts[1] for line in (source / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines()
        if len(parts := line.split("\t")) > 1
    }
    count = 0
    with ZipFile(source / "cities500.zip") as archive, archive.open("cities500.txt") as raw, output.open("wb") as target:
        with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                for line in io.TextIOWrapper(raw, encoding="utf-8"):
                    data = line.rstrip("\n").split("\t")
                    code, region = data[8], data[10]
                    population = int(data[14])
                    if data[7] in {"PPLX", "PPLH", "PPLQ", "PPLW"} or code not in countries:
                        continue
                    if population < (1000 if code == "IN" else 15000) and data[7] not in {"PPLC", "PPLA", "PPLG"}:
                        continue
                    country, continent = countries[code]
                    writer.writerow([
                        data[1], data[2], regions.get(f"{code}.{region}", ""), country, code, continent,
                        data[4], data[5], population, data[17],
                    ])
                    count += 1
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/cities.csv.gz"))
    args = parser.parse_args()
    print(f"Indexed {generate(args.source, args.output):,} places")
