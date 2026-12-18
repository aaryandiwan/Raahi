from core.execution import execution_rows


def test_execution_marks_only_observed_nodes_completed():
    result = {"trace": [{"agent": "Supervisor", "status": "Completed", "detail": "Routed flight."},
                        {"agent": "Flight", "status": "Failed", "detail": "Provider timed out."}]}
    rows = {row["agent"]: row for row in execution_rows(result)}
    assert rows["Flight"]["status"] == "Failed"
    assert rows["Train"]["status"] == "Skipped"
    assert rows["Booking"]["status"] == "Skipped"


def test_execution_uses_real_interrupt_for_approval():
    rows = execution_rows({"trace": [], "__interrupt__": [{"value": {"option_ids": ["one"]}}]})
    assert next(row for row in rows if row["agent"] == "Booking")["status"] == "Awaiting approval"


def test_execution_does_not_mutate_or_duplicate_events():
    result = {"trace": [{"agent": "Bus", "status": "Fallback", "detail": "Sample search."}]}
    assert execution_rows(result) == execution_rows(result)
    assert len(result["trace"]) == 1
