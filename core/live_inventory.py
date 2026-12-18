"""Read-only provider integrations for the public ticket search."""

import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from core.train_fares import validate_fare
from functools import lru_cache
from time import monotonic
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from dotenv import dotenv_values
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from core.journey_times import city_timezone
from core.locations import RAIL_CODES, airport_city_labels, find_places, route_distance, Place
from core.models import Cabin, Mode

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
FLIGHT_ENDPOINT = "https://serpapi.com/search.json"
RAIL_ENDPOINT = "https://api.railradar.in/v1"
CABIN_CODES = {"Economy": 1, "Premium economy": 2, "Business": 3}
RAIL_CLASSES = {"SL": "Sleeper", "3A": "AC 3-tier", "2A": "AC 2-tier", "1A": "First AC",
                "CC": "AC Chair Car", "2S": "Second Sitting", "EC": "Executive Chair Car", "3E": "AC 3-tier Economy"}


class LiveInventoryError(Exception):
    """A user-safe provider error with no credentials or raw response detail."""


class LiveDeparture(BaseModel):
    option_id: str
    mode: Mode
    operator: str
    service_number: str
    source: str
    destination: str
    departure: str
    departure_at: datetime
    arrival_at: datetime
    duration_minutes: int = Field(gt=0)
    service_date: date
    price: float | None = Field(default=None, ge=0)
    available_seats: int | None = Field(default=None, ge=0)
    category: str
    itinerary: str | None = None
    departure_code: str
    arrival_code: str
    provider: str
    fare_kind: str | None = None
    data_kind: str | None = None
    read_at: str | None = None
    source_name: str | None = None
    fare_note: str | None = None
    booking_links: list[dict[str, str]] = Field(default_factory=list)
    travel_classes: list[str] = Field(default_factory=list)


def _key(name: str, label: str) -> str:
    key = (os.environ.get(name) or dotenv_values(ENV_PATH).get(name) or "").strip()
    if not key:
        raise LiveInventoryError(f"Live {label} search needs {name} in Raahi’s local .env file.")
    return key


def get_json(url: str, params: dict, provider: str, *, headers: dict | None = None) -> dict:
    """Limit provider latency and report only predefined errors."""
    req = Request(f"{url}?{urlencode(params)}", headers={"Accept": "application/json", **(headers or {})})
    try:
        with urlopen(req, timeout=25) as response:
            data = json.load(response)
    except HTTPError as exc:
        code = None
        if provider == "RailRadar" and exc.code == 403:
            try:
                code = json.loads(exc.read(4096))["error"]["code"]
            except (ValueError, KeyError, TypeError, OSError):
                pass
        if code == "PLAN_UPGRADE_REQUIRED":
            message = "restricts fares and seat availability to an active paid plan"
        elif exc.code in {401, 403}:
            message = "rejected the API key or permissions"
        elif exc.code == 400:
            message = "rejected the requested route, date, or class"
        elif exc.code == 429:
            message = "reached its request limit"
        elif exc.code == 404:
            message = "did not recognize this route or station"
        elif exc.code >= 500:
            message = "is temporarily unavailable"
        else:
            message = "could not complete the search"
        raise LiveInventoryError(f"{provider} {message}.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise LiveInventoryError(f"{provider} is unavailable or returned an unreadable response.") from None
    if not isinstance(data, dict):
        raise LiveInventoryError(f"{provider} returned an unexpected response.")
    return data


def _place(label: str) -> Place:
    places = find_places(label)
    if len(places) != 1:
        raise LiveInventoryError("Select a specific departure and destination city.")
    return places[0]


def _airport_ids(label: str) -> str:
    codes = sorted(code for code, city in airport_city_labels().items() if city == label)
    if not codes:
        raise LiveInventoryError(f"Choose an airport city for {label}.")
    return ",".join(codes)


def _local_at(value: str, label: str, *, airport: str | None = None) -> datetime:
    point = datetime.fromisoformat(value)
    airport_label = airport_city_labels().get(airport, label) if airport else label
    return point if point.tzinfo else point.replace(tzinfo=city_timezone(airport_label))


def parse_flight_results(payload: dict, source: str, destination: str, day: date) -> list[dict]:
    metadata = payload.get("search_metadata") or {}
    status = metadata.get("status") if isinstance(metadata, dict) else None
    error = payload.get("error")
    if isinstance(error, str) and "hasn't returned any results" in error.lower() and status == "Success":
        return []
    if error or status != "Success":
        raise LiveInventoryError("SerpApi could not complete the live flight search.")
    unique: dict[str, LiveDeparture] = {}
    groups = [payload.get("best_flights") or [], payload.get("other_flights") or []]
    if not all(isinstance(group, list) for group in groups):
        raise LiveInventoryError("SerpApi returned an unexpected flight list.")
    entries = groups[0] + groups[1]
    for quote in entries:
        try:
            segments = quote["flights"]
            start, end = segments[0]["departure_airport"], segments[-1]["arrival_airport"]
            departure = _local_at(start["time"], source, airport=start["id"])
            arrival = _local_at(end["time"], destination, airport=end["id"])
            if departure.date() != day:
                continue
            numbers = [segment["flight_number"] for segment in segments]
            fingerprint = [(segment["flight_number"], segment["departure_airport"]["id"],
                            segment["departure_airport"]["time"]) for segment in segments]
            option_id = sha256(repr(fingerprint).encode()).hexdigest()[:18]
            stops = len(segments) - 1
            row = LiveDeparture(
                option_id=option_id, mode="flight",
                operator=" / ".join(dict.fromkeys(segment["airline"] for segment in segments)),
                service_number=" / ".join(numbers), source=start["id"], destination=end["id"],
                departure=departure.strftime("%H:%M"), departure_at=departure, arrival_at=arrival,
                duration_minutes=quote["total_duration"], service_date=day, price=quote.get("price"),
                category="/".join(dict.fromkeys(segment.get("travel_class") or "Cabin unreported" for segment in segments)),
                itinerary="Nonstop" if not stops else f"{stops} stop{'s' if stops > 1 else ''}",
                departure_code=start["id"], arrival_code=end["id"], provider="SerpApi · Google Flights",
            )
            previous = unique.get(option_id)
            if previous is None or (row.price is not None and (previous.price is None or row.price < previous.price)):
                unique[option_id] = row
        except (AttributeError, KeyError, TypeError, IndexError, ValueError):
            continue
    if entries and not unique:
        raise LiveInventoryError("The provider did not return usable flights for the selected date.")
    return [row.model_dump(mode="json") for row in unique.values()]


@tool
def search_live_flights(
    source: str, destination: str, travel_date: date, cabin: Cabin = "Economy",
) -> list[dict]:
    """Read fresh Google Flights search results through the SerpApi flight endpoint."""
    key = _key("SERPAPI_API_KEY", "flight")
    payload = get_json(FLIGHT_ENDPOINT, {
        "engine": "google_flights", "departure_id": _airport_ids(source), "arrival_id": _airport_ids(destination),
        "type": 2, "outbound_date": travel_date.isoformat(), "adults": 1, "gl": "in", "hl": "en",
        "currency": "INR", "travel_class": CABIN_CODES[cabin], "no_cache": "true",
        "deep_search": "true", "show_hidden": "true", "api_key": key,
    }, "SerpApi")
    return parse_flight_results(payload, source, destination, travel_date)


def _rail(path: str, params: dict, key: str) -> dict | list:
    payload = get_json(f"{RAIL_ENDPOINT}/{path}", params, "RailRadar", headers={"X-Api-Key": key})
    if payload.get("success") is not True or "data" not in payload:
        raise LiveInventoryError("RailRadar could not confirm this train request.")
    return payload["data"]


def _station_code(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z0-9]{1,10}", value):
        raise LiveInventoryError("RailRadar returned an invalid station code.")
    return value


def _station(place: Place, key: str) -> str:
    if codes := RAIL_CODES.get(place.name):
        return _station_code(codes.split(" / ")[0])
    candidates = []
    for row in _rail("lookup/search/stations", {"q": place.name, "limit": 10}, key):
        try:
            point = Place("", "", "", "IN", "", float(row["lat"]), float(row["lng"]), 0)
            distance = route_distance(place, point)
            if distance <= 35 and row.get("isActive") is True:
                candidates.append((distance, -int(row.get("popularity") or 0), _station_code(row["code"])))
        except (TypeError, ValueError, KeyError, LiveInventoryError):
            continue
    if not candidates:
        raise LiveInventoryError(f"No nearby RailRadar station matched {place.name}.")
    return min(candidates)[2]


def parse_train_results(payload: dict, day: date) -> list[dict]:
    rows = []
    entries = payload.get("trains") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise LiveInventoryError("RailRadar did not return a train list.")
    for item in entries:
        try:
            train, origin, target = item["train"], item["from"], item["to"]
            departure_code, arrival_code = _station_code(origin["code"]), _station_code(target["code"])
            departure = datetime.combine(day, time.fromisoformat(origin["departure"]), tzinfo=city_timezone("Delhi, India"))
            arrival_day = day + timedelta(days=target["day"] - origin["day"])
            arrival = datetime.combine(arrival_day, time.fromisoformat(target["arrival"]), tzinfo=departure.tzinfo)
            row = LiveDeparture(
                option_id=f"{train['number']}-{departure_code}-{arrival_code}",
                mode="train", operator=train["name"], service_number=train["number"],
                source=origin["name"], destination=target["name"], departure=departure.strftime("%H:%M"),
                departure_at=departure, arrival_at=arrival, duration_minutes=item["duration"],
                service_date=day, category=train.get("type") or "Indian Railways",
                departure_code=departure_code, arrival_code=arrival_code, provider="RailRadar",
                travel_classes=[code for code in (train.get("classes") or []) if isinstance(code, str) and code in RAIL_CLASSES]
                if isinstance(train.get("classes"), list) else [],
            )
            rows.append(row.model_dump(mode="json"))
        except (AttributeError, KeyError, TypeError, ValueError, LiveInventoryError):
            continue
    if entries and not rows:
        raise LiveInventoryError("RailRadar did not return usable train times for this route.")
    return rows


@tool
def search_live_trains(source: str, destination: str, travel_date: date) -> list[dict]:
    """Read dated Indian rail departures from RailRadar."""
    first, last = _place(source), _place(destination)
    if first.country_code != "IN" or last.country_code != "IN":
        raise LiveInventoryError("The configured train integration covers Indian Railways. This route needs a regional rail provider.")
    key = _key("RAILRADAR_API_KEY", "train")
    origin, target = _station(first, key), _station(last, key)
    details = _rail(f"trains/between/{origin}/{target}", {
        "date": travel_date.isoformat(), "byCity": "true", "live": "true",
    }, key)
    return parse_train_results(details, travel_date)


@lru_cache(maxsize=256)
def _rail_quote_part(path: str, params: tuple, key: str, bucket: int, transport) -> dict:
    result = _rail(path, dict(params), key)
    if not isinstance(result, dict):
        raise LiveInventoryError("RailRadar returned an unexpected reservation response.")
    return result


_RAIL_RESTRICTIONS = {}

def train_quote(row: dict, travel_class: str) -> dict:
    """Check the fare and forecast independently for one train and class."""
    key = _key("RAILRADAR_API_KEY", "train")
    number = row["service_number"]
    if (not re.fullmatch(r"\d{4,6}", number) or travel_class not in RAIL_CLASSES
            or (row.get("travel_classes") and travel_class not in row["travel_classes"])):
        raise LiveInventoryError("Select a valid train and supported travel class.")
    params = tuple({
        "source": _station_code(row["departure_code"]), "destination": _station_code(row["arrival_code"]),
        "journeyDate": row["service_date"], "classCode": travel_class, "quotaCode": "GN",
    }.items())
    restricted = _RAIL_RESTRICTIONS.get(key)
    if restricted and monotonic() - restricted < 300:
        return {"price": None, "status": None, "seats": None,
                "errors": {"fare": "RailRadar fare access is restricted for this account.",
                           "seats": "RailRadar seat access is restricted for this account."}}
    parts, errors = {}, {}
    for kind in ("fare", "seats"):
        try:
            if kind == "fare":
                parts[kind] = _rail(f"trains/{number}/fare", dict(params), key)
            else:
                parts[kind] = _rail_quote_part(f"trains/{number}/{kind}", params, key, int(monotonic() // 120), get_json)
        except LiveInventoryError as exc:
            errors[kind] = str(exc)
            if "active paid plan" in str(exc):
                _RAIL_RESTRICTIONS[key] = monotonic()
                errors.update(fare=str(exc), seats=str(exc))
                break
    calendar = parts.get("seats", {}).get("calendar")
    entry = next((item for item in calendar if isinstance(item, dict)
                  and item.get("date") == row["service_date"]), {}) if isinstance(calendar, list) else {}
    checked_at = datetime.now(timezone.utc)
    verified = validate_fare(parts.get("fare", {}), {
        "trainNumber": number, **dict(params),
    }, checked_at)
    total = verified["price"] if verified else None
    result = {"price": total, "status": entry.get("status") or entry.get("statusCode"),
              "seats": entry.get("availableSeats")}
    if verified:
        result["verified_fare"] = verified
    if errors:
        result["errors"] = errors
    return result


def parse_bus_results(payload: dict, first: Place, last: Place, day: date) -> list[dict]:
    grouped = payload.get("modes")
    if not isinstance(grouped, list):
        raise LiveInventoryError("Yaanmitra returned an unexpected route response.")
    rows = {}
    for group in grouped:
        if not isinstance(group, dict) or group.get("mode") != "bus":
            continue
        options = group.get("options")
        if not isinstance(options, list):
            raise LiveInventoryError("Yaanmitra returned an unexpected bus response.")
        for option in options:
            try:
                if option.get("flexibleTime"):
                    continue
                departure = _local_at(option["depart"], first.label)
                arrival = _local_at(option["arrive"], last.label)
                if departure.date() != day or arrival <= departure:
                    continue
                fare_kind = option.get("fare")
                identity = json.dumps([first.label,last.label,option["title"],option["depart"],
                                       option["arrive"],option.get("subtitle"),option.get("source")], sort_keys=True)
                links = [link for link in (option.get("bookingLinks") or [])
                         if isinstance(link, dict) and isinstance(link.get("label"), str)
                         and isinstance(link.get("url"), str) and urlsplit(link["url"]).scheme == "https"
                         and urlsplit(link["url"]).hostname]
                row = LiveDeparture(
                    option_id="BUS-" + sha256(identity.encode()).hexdigest()[:20],
                    mode="bus", operator=option.get("operator") or option["title"],
                    service_number="", source=option.get("boardingPoint") or first.name,
                    destination=option.get("droppingPoint") or last.name,
                    departure=departure.strftime("%H:%M"), departure_at=departure, arrival_at=arrival,
                    duration_minutes=option["durationMin"], service_date=day,
                    category=option.get("subtitle") or "Bus", itinerary=option["title"],
                    price=option.get("price") if fare_kind in {"listed", "estimated"} else None,
                    available_seats=option.get("availableSeats"), fare_kind=fare_kind,
                    departure_code="", arrival_code="", provider="Yaanmitra",
                    source_name=(option.get("source") or {}).get("name"),
                    read_at=option.get("readAt") or payload.get("readAt"),
                    data_kind=payload.get("data"), fare_note=option.get("priceNote"),
                    booking_links=[{"label": link["label"], "url": link["url"]} for link in links],
                )
                rows[row.option_id] = row.model_dump(mode="json")
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
    return list(rows.values())


@lru_cache(maxsize=128)
def _bus_route(origin: str, target: str, day: date, bucket: int, transport) -> dict:
    return transport(f"https://yaanmitra.in/api/public/v1/routes/{origin}/{target}",
                     {"date": day.isoformat(), "passengers": 1}, "Yaanmitra",
                     headers={"User-Agent": "Raahi portfolio search"})


@tool
def search_live_buses(source: str, destination: str, travel_date: date) -> list[dict]:
    """Read documented Yaanmitra intercity bus results for an Indian route."""
    first, last = _place(source), _place(destination)
    if first.country_code != "IN" or last.country_code != "IN":
        raise LiveInventoryError("Yaanmitra covers Indian intercity routes.")
    origin, target = (quote(place.name.lower().replace(" ", "-"), safe="") for place in (first, last))
    payload = _bus_route(origin, target, travel_date, int(monotonic() // 300), get_json)
    return parse_bus_results(payload, first, last, travel_date)
