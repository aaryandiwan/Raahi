# Raahi interview guide

**Standard search** sends structured fields to LangGraph and queries configured live providers. **AI-assisted** sends a natural-language request to Gemini for structured intent, then uses the same graph. Choose **Sample** for simulated inventory or **Live** for provider results. Configure `GEMINI_API_KEY` in the local `.env` for AI-assisted search. Live flight and Indian rail searches use `SERPAPI_API_KEY` and `RAILRADAR_API_KEY`. Indian bus search uses Yaanmitra, with an explicitly labeled sample fallback when external departures are unavailable.

Python validates routes and dispatches deterministic workers with LangChain `tool.invoke`. Gemini can recommend an existing eligible ID from retrieved results. Python validates that ID, applies budget constraints, and writes the explanation from retrieved facts. The Agent execution panel shows actual node events. LangGraph pauses simulated booking with `interrupt()` and resumes the same thread with `Command(resume=...)` after explicit approval. Model-selected tool calls are deferred.

## 30-second pitch

Raahi is a multi-agent travel planning proof of concept. I choose flight, train, or bus, select cities and dates, and can request a return. LangGraph validates the request and calls the corresponding agent. The app compares sample fares and durations and requires explicit approval to issue a simulated booking reference. Agent execution events are available in the backend state.

## Two-minute technical walkthrough

The standard form constructs a Pydantic intent directly. In AI-assisted mode, the supervisor uses Gemini through LangChain to produce that intent from free text. Python checks that the fields make sense, standardizes names such as Bombay to Mumbai and asks for a city when given a country. LangGraph uses the validated mode list to choose which workers to run. Each worker invokes a dedicated tool for the selected inventory source. Live flights and Indian rail use HTTPS APIs, while the sample tools use bundled data. The graph uses list reducers to collect search results and trace events from parallel workers.

The comparison stage sorts affordable options using cost and duration. If I ask for the cheapest or fastest, ranking is entirely deterministic. Flight-only searches default to the cheapest available sample flight. For a balanced Gemini search, the model chooses an ID from an existing shortlist. Python rejects unknown IDs and builds the comparison text from the same data shown in the table. The offline demo uses its own parser and deterministic ranking.

Booking illustrates human-in-the-loop. LangGraph pauses while I review the comparison, select a departure for each requested leg, and enable the approval checkbox. Streamlit resumes the same thread with that decision. The booking node validates it and issues a reference for the simulation. In-memory checkpoints and synthetic fixtures keep this a small, reproducible demo.

## File-by-file walkthrough

| File | Entry points, inputs, and outputs |
| --- | --- |
| `app.py` | `main` builds the forms. `start_search` accepts the request and provider, builds the graph, and keeps its result/config in session state. `show_results` presents the trace, table, and approval. `resume_booking` forwards a confirmed decision to the pending thread. |
| `core/models.py` | `Intent` represents extracted fields. `validate_trip` checks and converts them into a `Trip`. `TravelOption` validates each catalog row. `canonical_city` maps case-insensitive names and aliases to catalog names. |
| `core/providers.py` | `gemini_key` loads environment configuration. `gemini_functions` returns two callable adapters for extraction and selection. `_invoke` maps provider failures to safe UI messages. `demo_extract` returns the same intent type from simpler request text. |
| `core/travel_tools.py` | `search_flights`, `search_trains`, and `search_buses` accept two city names and an optional budget. All three accept a date. Flight can use `generated_flights` and the airport route snapshot. Train and bus read fixtures through `load_catalog` or use `generated_ground` for regional samples. |
| `core/workflow.py` | `build_graph` registers nodes and compiles the graph. `route_searches` and `route_to_booking` implement conditional edges. |
| `core/state.py` | `State` and `Event` define shared data and trace entries. |
| `agents/supervisor.py` | `supervise` invokes the configured extractor when given free text, validates the trip, and selects transport modes. |
| `agents/flight_agent.py`, `train_agent.py`, `bus_agent.py` | `search_flight`, `search_train`, and `search_bus` select their respective tools. `_search.py` handles invocation, reverse legs, and trace events. |
| `agents/comparison_agent.py` | `compare` and `compare_live` evaluate retrieved results and can validate a Gemini shortlist selection. |
| `agents/booking_agent.py` | `book` pauses for explicit approval, validates the chosen legs, and issues a simulated reference. |
| `data/` | Flights, trains, and buses are stored in one file each. IDs let ranking, selection, and booking refer to the same rows. |
| `tests/` | Pytest checks each route and failure path with simulated provider responses. Streamlit AppTest submits the real forms programmatically. |

## Walk through the graph-level offline example with a budget

1. Start with “Travel from Delhi to Mumbai on YYYY-MM-DD with a budget of INR 5000. Compare flight, train, and bus.” Use a current or future date. To browse with fewer details, enter only a route.
2. State initially holds `request`. The supervisor builds `trip` and adds its dispatch event. All three travel modes are selected.
3. The workers call `search_flights`, `search_trains`, and `search_buses`. The ₹5,250 flight F12 is over budget. F11, T11, T12, B11, and B12 are collected into `options` with their worker events.
4. `compare` creates `ranked` and `recommendation`. In the offline example, F11 is the balanced leader at ₹4,600 and 130 minutes. The explanation also gives the difference from the lowest fare, ₹950 for T12.
5. `book` interrupts. Choose any returned option, check approval, and click **Confirm simulation**. Streamlit resumes the same thread. State gets `booking` and a confirmation event, and the graph reaches `END`.

## Interview questions

1. **What problem does Raahi solve?** It turns a travel request into a comparison constrained by route, budget, date validity, and mode preference.
2. **What is an AI agent here?** The supervisor turns a request into validated inputs for subsequent actions. The transport agents are specialized deterministic workers.
3. **Why use multiple agents?** Each mode owns its search tool. A request can invoke one worker or several, and the comparison has one place to integrate the results.
4. **Why LangGraph?** It gives us explicit nodes, conditional edges, state reducers, and a checkpoint that can pause for approval.
5. **Why LangChain?** It provides the Gemini chat adapter, schema-controlled responses, and the structured runtime interface for the local tools.
6. **How does Gemini work here?** It extracts intent and can choose one existing ID for a balanced recommendation. A Pydantic schema defines each response.
7. **How are the tools called?** Each worker calls its own decorated tool through `.invoke()` with validated route and budget inputs. The tool reads matching fixtures or generates dated synthetic flights using the local profiles.
8. **How does routing work?** The mode list determines the node names returned by `route_searches`. If a request leaves the mode open, the supervisor asks the user before searching. The suggested modes depend on the cities and journey distance.
9. **How do workers communicate?** Each returns a partial update. LangGraph merges results and trace lists through reducers so the comparison sees all results.
10. **Where does the graph end?** Validation failure terminates after the supervisor, no results terminate after comparison, and a booking decision terminates after the booking node.
11. **How do you avoid fabricated travel options?** All fares and durations originate in JSON; the recommendation ID must be in the shortlist. The explanation reads verified fields from state.
12. **How does booking approval work?** An interrupt stores the workflow position. The UI resumes the same thread with an option ID and Boolean approval. the node checks both.
13. **What prevents a repeat confirmation?** The form disappears after completion, resume requires a pending booking, and the same thread and option yield the same reference.
14. **How are keys managed?** A masked Streamlit input takes priority over the environment. The local environment file is ignored by Git and API error messages are sanitized.
15. **What guardrails exist?** Invalid dates or budgets, unknown cities, identical cities, unsupported directions, unaffordable results, and unapproved or stale selections are handled.
16. **What happens when Gemini fails?** Extraction errors stop with feedback. If balanced selection fails, the graph uses its calculated choice.
17. **How do you verify the project?** Pytest checks actual graph paths and tool output. mocks control model responses. AppTest drives search, selection, approval, and reset.
18. **What would you change before scaling?** Add durable checkpoint storage, measure parsing quality and latency, introduce stronger request limits, and grow the catalog or connect an authorized data source.
19. **What can the current app do?** It compares synthetic one-way and round-trip schedule samples for curated domestic and international routes, simulates dated flight availability worldwide, and issues simulated references.

## Demo script

1. Open the app, choose **Flights**, and type PAT and DEL into the dropdowns. Show their city matches. Choose departure and return dates, and compare cabin fares.
2. Repeat with **Trains** and **Buses**. Change the sort order and show only departures with seats.
3. Click **Confirm simulation** before selecting and approving to show the guard. Then select the recommended option, check approval, and show the reference.
4. Change the destination to Italy. Choose Rome in the city follow-up and show that the chosen departure date was preserved.

## Quick revision

- Start in `app.py`, follow `build_graph`, then revisit the schemas, providers, and tools.
- Supervisor validates. Workers search. Reducers combine lists. Comparison ranks. Booking waits.
- Structured output constrains format. The catalog and deterministic validation constrain facts.
- Booking pauses before issuing a reference and resumes with a human decision on the same thread.
- Practice the walkthrough by explaining which fields each stage adds to state.

### Provider results and fallback

- **Flights** use SerpApi. **Indian rail** uses RailRadar with the local `RAILRADAR_API_KEY` sent in an `X-Api-Key` header. Route search lists schedules. The Train Agent's on-demand tool checks `/v1/trains/{number}/fare` and `/v1/trains/{number}/seats` using the actual boarding and destination station codes, date, coach class, and General quota. Fare and dated availability are independent. Successful responses are cached in bounded two-minute buckets. [RailRadar fare](https://railradar.in/docs/train-fare) and [seat availability](https://railradar.in/docs/seat-availability).
- **Indian buses** use Yaanmitra's keyless `GET /api/public/v1/routes/{from}/{to}` with date and one passenger. The Bus Agent calls the LangChain tool and reads the bus group's options. The app labels listed and estimated prices, shows the source and read time, and includes provider-supplied links. Repeated successful route requests share a bounded five-minute cache. Errors and empty routes can fall back to explicitly illustrative sample data. [Yaanmitra developer docs](https://yaanmitra.in/developers).
- **Comparison** uses eligible priced results for a recommendation. Displayed estimates and fallback samples stay outside live recommendations and simulated booking. Missing seat counts remain unknown. Sample search still supports simulated booking with explicit human approval.
- **Verification on 18 December 2026** confirmed 14 Patna to Delhi schedules. RailRadar returned HTTP 403 `PLAN_UPGRADE_REQUIRED` for both fare and seat availability using a known train and actual station codes. No paid subscription was added. Yaanmitra returned nine usable options each for Delhi to Jaipur, Mumbai to Pune, and Delhi to Lucknow for 24 December. Delhi to Lucknow initially returned a transient HTTP 503. The observed fares were estimates.

### Demonstrating the agent workflow

Use AI-assisted search with Sample inventory and a request such as "Compare flights and trains from Patna to Delhi on 25 December 2026 under 9000 INR." The Supervisor validates the extracted intent, requested workers invoke tools, and reducers combine the results before comparison. The recommendation is tied to a retrieved option ID. The expanded Behind your journey panel derives all six roles from the current trace and checkpoint. Unexecuted nodes appear as Skipped. A pending interrupt appears as Awaiting approval. No model reasoning text is shown.

Without a Gemini key, Sample search explicitly uses the deterministic parser. Configured Gemini extraction failures remain visible and stop dispatch. Recommendation failures retain the validated deterministic choice. Workers remain programmatic tool invocations. Checkpoints are in memory, and references represent simulated bookings. No real reservation or payment occurs. Provider failures and missing fares can limit comparison.
