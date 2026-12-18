"""Present observed graph execution without manufacturing trace events."""

ROLES = {
    "Supervisor": "Validates the request and routes travel searches.",
    "Flight": "Retrieves flight departures.",
    "Train": "Retrieves train schedules and reservation information.",
    "Bus": "Retrieves bus departures or labeled fallback samples.",
    "Comparison": "Checks retrieved prices and durations.",
    "Booking": "Waits for explicit approval of a simulated booking.",
}


def execution_rows(result: dict) -> list[dict]:
    rows = []
    events = result.get("trace", [])
    for name, responsibility in ROLES.items():
        observed = [event for event in events if event["agent"] == name]
        if observed:
            latest = observed[-1]
            status = latest["status"]
            detail = " ".join(event["detail"] for event in observed)
        else:
            status = "Skipped"
            detail = "This node did not execute in the current journey."
        if name == "Booking" and result.get("__interrupt__"):
            status = "Awaiting approval"
            detail = "The graph is paused at the booking checkpoint."
        rows.append({"agent": name, "responsibility": responsibility, "status": status, "detail": detail})
    return rows
