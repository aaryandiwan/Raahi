"""Build the offline airport and subdivision code index from open data files."""

import argparse
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from raahi.locations import Place, _key, _places, route_distance

# Map airports in outlying municipalities to the city market commonly searched.
CITY_MARKETS = {
    "DEL": "Delhi", "BLR": "Bengaluru", "BOM": "Mumbai", "PAT": "Patna",
    "LHR": "London", "LGW": "London", "STN": "London", "LTN": "London", "LCY": "London",
    "JFK": "New York City", "LGA": "New York City",
    "CDG": "Paris", "ORY": "Paris", "FCO": "Rome", "CIA": "Rome",
    "MXP": "Milan", "LIN": "Milan", "NRT": "Tokyo", "HND": "Tokyo",
    "SFO": "San Francisco", "LAX": "Los Angeles", "DXB": "Dubai",
}


def build(source: Path, output: Path) -> None:
    country_codes = {}
    for line in (source / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            alpha2, alpha3, *_ = line.split("\t")
            country_codes[alpha3] = alpha2
    with (source / "ourairports-regions.csv").open(encoding="utf-8-sig", newline="") as stream:
        regions = {row["code"]: row["name"] for row in csv.DictReader(stream) if row["local_code"] != "U-A"}
    regions.update({"IN-DL": "Delhi", "IN-MH": "Maharashtra", "IN-OD": "Odisha"})

    places_by_country = defaultdict(set)
    names = _places()
    for values in names.values():
        for place in values:
            places_by_country[place.country_code].add(place)

    airports = {}
    priorities = {}
    with (source / "ourairports.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            airport, country = row["iata_code"], row["iso_country"]
            if not airport or row["scheduled_service"] != "yes" or not row["municipality"]:
                continue
            point = Place("", "", "", country, "", float(row["latitude_deg"]), float(row["longitude_deg"]), 0)
            city = CITY_MARKETS.get(airport, row["municipality"])
            named = [place for place in names.get(_key(city), []) if place.country_code == country]
            nearby = [
                place for place in places_by_country[country]
                if abs(place.latitude - point.latitude) < 1.0
                and abs((place.longitude - point.longitude + 180) % 360 - 180) < 2.5
            ]
            candidates = named or nearby
            if not candidates:
                continue
            match = min(candidates, key=lambda place: (route_distance(point, place), -place.population, place.label))
            distance = route_distance(point, match)
            if distance <= 90 and priorities.get(airport, 999) > distance:
                airports[airport] = match.label
                priorities[airport] = distance
    with output.open("wb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as stream:
        stream.write(json.dumps({
            "countries": country_codes, "regions": regions, "airports": airports,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    print(f"Indexed {len(airports):,} airport codes, {len(regions):,} region codes, and {len(country_codes):,} country codes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/place_codes.json.gz"))
    args = parser.parse_args()
    build(args.source, args.output)
