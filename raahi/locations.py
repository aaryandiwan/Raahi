"""Resolve city names against a bundled GeoNames place index."""

import csv
import gzip
import json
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
    timezone: str = "UTC"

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
        for name, ascii_name, region, country, country_code, continent, lat, lon, population, tz in csv.reader(source):
            # Keep the existing spelling used by Raahi's illustrative catalogs.
            if country_code == "IN" and _key(name) == "bangalore":
                name = "Bengaluru"
            place = Place(name, region, country, country_code, continent, float(lat), float(lon), int(population), tz or "UTC")
            for name_key in {_key(name), _key(ascii_name)}:
                names[name_key].append(place)
    return names


@cache
def _codes() -> dict:
    with gzip.open(DATA / "place_codes.json.gz", mode="rt", encoding="utf-8") as source:
        return json.load(source)


def airport_city_labels() -> dict[str, str]:
    return _codes()["airports"]


POPULAR = ("Patna", "Delhi", "Bengaluru", "Mumbai", "Kolkata", "Hyderabad", "Chennai", "London", "Dubai", "Singapore")
RAIL_CODES = {
    "Delhi": "NDLS / NZM", "Patna": "PNBE", "Bengaluru": "SBC / YPR",
    "Mumbai": "CSMT / MMCT", "Kolkata": "HWH / SDAH", "Chennai": "MAS",
    "Hyderabad": "HYB / SC", "Pune": "PUNE", "Jaipur": "JP",
}


@cache
def location_choices(mode: str) -> dict[str, str]:
    """Build searchable display labels and their canonical trip input."""
    unique = {place for matches in _places().values() for place in matches}
    codes = defaultdict(list)
    if mode == "flight":
        for code, city in airport_city_labels().items():
            codes[city].append(code)
    positions = {name: index for index, name in enumerate(POPULAR)}
    choices = {}
    for place in sorted(unique, key=lambda p: (positions.get(p.name, len(POPULAR)), p.label.casefold())):
        label = place.label
        aliases = sorted(codes[label]) if mode == "flight" else []
        if mode == "train" and place.country_code == "IN":
            aliases = RAIL_CODES.get(place.name, "").split(" / ") if place.name in RAIL_CODES else []
        primary = {"London": "LHR", "Paris": "CDG", "New York City": "JFK"}.get(place.name)
        if primary in aliases:
            aliases.remove(primary)
            aliases.insert(0, primary)
        if aliases:
            label = f"{aliases[0]} · {label}"
            aliases = aliases[1:]
        if place.name == "Bengaluru" and place.country_code == "IN":
            aliases.append("Bangalore")
        if aliases:
            label += " · " + " / ".join(aliases)
        choices[label] = place.label
    alpha3 = {alpha2: alpha3 for alpha3, alpha2 in _codes()["countries"].items()}
    for country, code in sorted({(place.country, place.country_code) for place in unique}):
        alias = {"GB": "UK", "AE": "UAE"}.get(code, "")
        qualifiers = " / ".join(part for part in (code, alpha3.get(code), alias) if part)
        choices[f"{country} · Country · {qualifiers}"] = country
    return choices


def _short_code(value: str) -> str:
    compact = re.sub(r"[ .-]", "", value.strip())
    return compact.upper() if re.fullmatch(r"[A-Za-z]{2,3}", compact) else ""


def _country_key(value: str) -> str:
    key = _key(value)
    code = _short_code(value)
    return (QUALIFIER_ALIASES.get(key) or QUALIFIER_ALIASES.get(code.lower())
            or _codes()["countries"].get(code, code).lower() or key)


@cache
def _region_codes() -> dict[tuple[str, str], set[str]]:
    aliases = defaultdict(set)
    for code, name in _codes()["regions"].items():
        country, _, local = code.partition("-")
        aliases[(country, _key(name))].update((_key(code), _key(local)))
    return aliases


def _region_keys(country_code: str, region: str) -> set[str]:
    name = _key(region)
    return {name} | _region_codes().get((country_code, name), set())


def _matches_qualifier(place: Place, value: str) -> bool:
    return (
        _country_key(value) in {_key(place.country), _key(place.country_code)}
        or _key(value) in _region_keys(place.country_code, place.region)
    )


def _city_matches(city: str) -> list[Place]:
    names = _places()
    city_key = _key(city)
    code = _short_code(city)
    if airport := _codes()["airports"].get(code):
        if city.isupper() or city_key not in names:
            name, *qualifiers = airport.split(", ")
            return [place for place in names.get(_key(name), [])
                    if all(_matches_qualifier(place, qualifier) for qualifier in qualifiers)]
    alias = CITY_ALIASES.get(city_key)
    if alias:
        name, qualifier = alias.split(", ", 1)
        return [place for place in names.get(_key(name), []) if _matches_qualifier(place, qualifier)]
    return names.get(city_key, [])


def find_places(value: str) -> list[Place]:
    """Accept names, aliases, airport codes, and qualified city names."""
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if not parts:
        return []
    candidates = _city_matches(parts[0])
    qualifiers = parts[1:]
    if not candidates and not qualifiers:
        tokens = parts[0].split()
        for index in range(len(tokens) - 1, 0, -1):
            candidates = _city_matches(" ".join(tokens[:index]))
            if candidates:
                qualifier = " ".join(tokens[index:])
                qualifiers = [qualifier]
                # Accept both "Austin Texas" and compact "Austin TX USA".
                if len(tokens[index:]) > 1 and all(_short_code(token) for token in tokens[index:]):
                    qualifiers = tokens[index:]
                break
    for qualifier in qualifiers:
        candidates = [place for place in candidates if _matches_qualifier(place, qualifier)]

    distinct: dict[str, Place] = {}
    for place in sorted(candidates, key=lambda item: item.population, reverse=True):
        distinct.setdefault(place.label, place)
    matches = list(distinct.values())
    if not qualifiers and len(matches) > 1 and matches[0].population >= 250_000:
        if matches[0].population >= 10 * max(matches[1].population, 1):
            return matches[:1]
    return matches[:12]


@cache
def _regions_and_countries() -> tuple[dict[str, list[Place]], dict[tuple[str, str], list[Place]]]:
    countries = defaultdict(set)
    regions = defaultdict(set)
    for places in _places().values():
        for place in places:
            countries[_key(place.country)].add(place)
            countries[_key(place.country_code)].add(place)
            regions[(place.country_code, _key(place.region))].add(place)
    order = lambda place: (-place.population, place.name, place.label)
    return (
        {area: sorted(places, key=order) for area, places in countries.items()},
        {area: sorted(places, key=order) for area, places in regions.items()},
    )


def area_places(value: str) -> list[Place]:
    """Offer city choices when a state or country is entered on its own."""
    countries, regions = _regions_and_countries()
    if not value.strip():
        return []
    if country := countries.get(_country_key(value)):
        return country[:8]

    name, _, country_hint = value.partition(",")
    key = _key(name)
    hint = countries.get(_country_key(country_hint)) if country_hint.strip() else None
    if country_hint.strip() and not hint:
        return []
    matches = {
        place for (country, region), places in regions.items()
        if (not hint or hint[0].country_code == country)
        and key in _region_keys(country, region)
        for place in places[:8]
    }
    return sorted(matches, key=lambda place: (-place.population, place.name, place.label))[:8]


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
