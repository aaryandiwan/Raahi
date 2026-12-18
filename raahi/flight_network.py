"""Search the bundled directional airport-route reference."""

import gzip
import json
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from raahi.locations import Place, airport_city_labels

DATA = Path(__file__).resolve().parent.parent / "data"


@dataclass(frozen=True)
class AirPath:
    airports: tuple[str, ...]
    distance: int


@cache
def _network() -> tuple[dict, dict, dict, dict]:
    with gzip.open(DATA / "flight_network.json.gz", "rt", encoding="utf-8") as file:
        content = json.load(file)
    labels = airport_city_labels()
    cities = defaultdict(set)
    for code, (city, country) in content["airports"].items():
        if label := labels.get(code):
            cities[label].add(code)
        cities[(city.casefold(), country)].add(code)

    outgoing = defaultdict(dict)
    incoming = defaultdict(dict)
    for origin, destination, distance in content["routes"]:
        outgoing[origin][destination] = distance
        incoming[destination][origin] = distance
    return cities, outgoing, incoming, content["airports"]


def _cities_airports(place: Place, cities: dict) -> set[str]:
    return cities.get(place.label, set()) | cities.get((place.name.casefold(), place.country_code), set())


def find_air_path(source: Place, destination: Place) -> AirPath | None:
    cities, outgoing, incoming, _ = _network()
    origins = _cities_airports(source, cities)
    destinations = _cities_airports(destination, cities)
    direct = [
        AirPath((start, end), outgoing[start][end]) for start in origins
        for end in destinations & outgoing.get(start, {}).keys()
    ]
    if direct:
        return min(direct, key=lambda path: (path.distance, path.airports))

    one_stop = [
        AirPath((start, hub, end), outgoing[start][hub] + incoming[end][hub])
        for start in origins for end in destinations
        for hub in outgoing.get(start, {}).keys() & incoming.get(end, {}).keys()
    ]
    if one_stop:
        return min(one_stop, key=lambda path: (path.distance, path.airports))

    two_stops = [
        AirPath((start, first, second, end), first_distance + outgoing[first][second] + incoming[end][second])
        for start in origins for end in destinations
        for first, first_distance in outgoing.get(start, {}).items()
        for second in outgoing.get(first, {}).keys() & incoming.get(end, {}).keys()
    ]
    return min(two_stops, key=lambda path: (path.distance, path.airports), default=None)


@cache
def airport_city(code: str) -> str:
    return _network()[3][code][0]


@cache
def _carrier_routes() -> list[dict]:
    return json.loads((DATA / "carrier_routes.json").read_text(encoding="utf-8"))


def india_route_carriers(source: Place, destination: Place) -> list[str]:
    """Use named airline examples on sourced India-linked nonstop corridors."""
    if "IN" not in {source.country_code, destination.country_code}:
        return []
    domestic = source.country_code == destination.country_code
    cities, outgoing, _, _ = _network()
    origins, destinations = _cities_airports(source, cities), _cities_airports(destination, cities)
    carriers = []
    for group in _carrier_routes():
        if group.get("domestic", False) != domestic:
            continue
        hub, gateways = group["hub"], set(group["india"])
        leaves_hub = hub in origins and bool(destinations & gateways & outgoing.get(hub, {}).keys())
        arrives_at_hub = hub in destinations and any(hub in outgoing.get(start, {}) for start in origins & gateways)
        if leaves_hub or arrives_at_hub:
            carriers.append(group["airline"])
    return list(dict.fromkeys(carriers))
