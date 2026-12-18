"""Build the offline route-reference snapshot from published CSV files."""

import argparse
import csv
import gzip
import json
from pathlib import Path


def build(source: Path, output: Path) -> None:
    with (source / "wfw-airports.csv").open(encoding="utf-8-sig", newline="") as file:
        airports = {row["iata"]: [row["city"] or row["name"], row["country_code"]] for row in csv.DictReader(file)}
    with (source / "wfw-routes.csv").open(encoding="utf-8-sig", newline="") as file:
        routes = [(row["from_iata"], row["to_iata"], round(float(row["distance_km"])), row["as_of"])
                  for row in csv.DictReader(file)]
    paths = [[origin, destination, distance] for origin, destination, distance, _ in routes
             if origin in airports and destination in airports]
    data = {"as_of": max(row[3] for row in routes), "airports": airports, "routes": sorted(paths)}
    with output.open("wb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    india_count = sum("IN" in {airports[origin][1], airports[destination][1]} for origin, destination, _ in paths)
    print(f"Indexed {len(paths):,} directional routes, including {india_count:,} involving India")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/flight_network.json.gz"))
    args = parser.parse_args()
    build(args.source, args.output)
