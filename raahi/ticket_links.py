"""Open public travel search pages without querying or scraping their inventory."""

from urllib.parse import urlencode

from raahi.models import Mode, Trip


def ticket_link(mode: Mode, trip: Trip) -> dict[str, str]:
    origin = trip.source_label
    destination = trip.destination_label
    date = f" on {trip.travel_date}" if trip.travel_date else ""
    query = f"One way {mode} tickets from {origin} to {destination}{date}"
    provider = None
    if mode == "flight":
        label = "Check flights on Google Flights"
        url = "https://www.google.com/travel/flights?" + urlencode({
            "q": f"One way flights from {origin} to {destination}{date}", "hl": "en", "curr": "INR",
        })
    else:
        providers = {
            ("IN", "train"): ("IRCTC", "https://www.irctc.co.in/nget/train-search"),
            ("IN", "bus"): ("redBus", "https://www.redbus.in/"),
            ("GB", "train"): ("National Rail", "https://www.nationalrail.co.uk/"),
            ("US", "train"): ("Amtrak", "https://www.amtrak.com/"),
        }
        provider = providers.get((trip.source_country, mode)) if trip.source_country == trip.destination_country else None
        label = f"Search {mode} tickets" + (f" ({provider[0]})" if provider else "")
        url = "https://www.google.com/search?" + urlencode({"q": query + (f" {provider[0]}" if provider else "")})
    link = {"mode": mode, "label": label, "url": url}
    if provider:
        link["provider_url"] = provider[1]
        link["provider_name"] = provider[0]
    return link
