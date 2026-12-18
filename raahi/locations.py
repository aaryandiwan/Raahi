"""Resolve city names against a bundled GeoNames place index."""

import csv
import gzip
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
CITY_ALIASES = {
    "new delhi": "delhi, india", "bangalore": "bengaluru, india",
    "bombay": "mumbai, india", "calcutta": "kolkata, india",
    "madras": "chennai, india", "nyc": "new york city, united states",
    "new york": "new york city, united states",
}
QUALIFIER_ALIASES = {
    "usa": "united states", "us": "united states", "uk": "united kingdom",
    "uae": "united arab emirates",
}


@dataclass(frozen=True)
class Place:
    name: str
    region: str
    country: str
    country_code: str
    continent: str
    latitude: float
    longitude: float
    population: int

    @property
    def label(self) -> str:
        return ", ".join(dict.fromkeys(part for part in (self.name, self.region, self.country) if part))


def _key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(
        ch if ch.isalnum() else " " if not unicodedata.combining(ch) else ""
        for ch in value
    ).split())


@cache
def _places() -> dict[str, list[Place]]:
    names = defaultdict(list)
    with gzip.open(DATA / "cities.csv.gz", mode="rt", encoding="utf-8", newline="") as source:
        for name, ascii_name, region, country, country_code, continent, lat, lon, population in csv.reader(source):
            # Keep the existing spelling used by Raahi's illustrative catalogs.
            if country_code == "IN" and _key(name) == "bangalore":
                name = "Bengaluru"
            place = Place(name, region, country, country_code, continent, float(lat), float(lon), int(population))
            for name_key in {_key(name), _key(ascii_name)}:
                names[name_key].append(place)
    return names


def find_places(value: str) -> list[Place]:
    """Return plausible matches, with qualified choices when a name is ambiguous."""
    if not value.strip():
        return []
    query = CITY_ALIASES.get(_key(value), value)
    parts = [part.strip() for part in query.split(",") if part.strip()]
    if not parts:
        return []
    names = _places()
    candidates = names.get(_key(parts[0]), [])
    qualifiers = [_key(part) for part in parts[1:]]
    if not candidates and len(parts) == 1:
        # Accept natural qualifiers such as "London UK" or "Austin Texas".
        tokens = parts[0].split()
        for index in range(len(tokens) - 1, 0, -1):
            head = _key(" ".join(tokens[:index]))
            if head in names:
                candidates = names[head]
                qualifiers = [_key(" ".join(tokens[index:]))]
                break
    for qualifier in qualifiers:
        qualifier = QUALIFIER_ALIASES.get(qualifier, qualifier)
        candidates = [
            place for place in candidates if qualifier in {
                _key(place.region), _key(place.country), _key(place.country_code),
            }
        ]
    distinct: dict[str, Place] = {}
    for place in sorted(candidates, key=lambda item: item.population, reverse=True):
        distinct.setdefault(place.label, place)
    matches = list(distinct.values())
    if not qualifiers and len(matches) > 1 and matches[0].population >= 250_000:
        # A dominant match keeps common requests such as "London" short.
        if matches[0].population >= 10 * max(matches[1].population, 1):
            return matches[:1]
    return matches[:12]


@cache
def _countries() -> dict[str, list[Place]]:
    groups = defaultdict(set)
    for places in _places().values():
        for place in places:
            groups[_key(place.country)].add(place)
            groups[_key(place.country_code)].add(place)
    return {country: sorted(places, key=lambda place: (-place.population, place.name, place.label))
            for country, places in groups.items()}


def country_places(value: str) -> list[Place]:
    """Offer a short list of populated places when a country is provided."""
    key = _key(value)
    return _countries().get(QUALIFIER_ALIASES.get(key, key), [])[:8]


def city_near_words(value: str, *, at_end: bool = False) -> str | None:
    """Find a city at the start or end of a phrase, dropping surrounding prose."""
    words = re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*[,]?", value)
    for count in range(min(len(words), 7), 0, -1):
        city = " ".join(words[-count:] if at_end else words[:count]).strip(",")
        if find_places(city):
            return city
    return None


def route_distance(source: Place, destination: Place) -> int:
    lat1, lat2 = radians(source.latitude), radians(destination.latitude)
    delta_lon = radians(destination.longitude - source.longitude)
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    return round(12_742 * asin(sqrt(min(1, a))))


def suggested_transport(source: Place, destination: Place) -> tuple[list[str], str]:
    distance = route_distance(source, destination)
    countries = {source.country_code, destination.country_code}
    regional = (
        source.country_code == destination.country_code
        or (source.continent == destination.continent == "EU" and distance <= 1800)
        or (countries <= {"US", "CA"} and distance <= 1500)
    )
    if not regional or distance > 3000:
        return ["flight"], "Flight is the practical mode to check for this trip."
    if distance >= 950:
        return ["flight", "train", "bus"], "Start with flight for speed or train for a longer ride. A bus may take considerably longer."
    return ["train", "bus", "flight"], "Compare train and bus for this regional trip, or check flights if you prefer."
