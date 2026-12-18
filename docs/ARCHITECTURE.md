# Raahi architecture

**Standard search** sends structured fields to LangGraph and queries configured live providers. **AI-assisted** sends a natural-language request to Gemini for structured intent, then uses the same graph. Choose **Sample** for simulated inventory or **Live** for provider results. Configure `GEMINI_API_KEY` in the local `.env` for AI-assisted search. Live flight and Indian rail searches use `SERPAPI_API_KEY` and `RAILRADAR_API_KEY`. Indian bus search uses Yaanmitra, with an explicitly labeled sample fallback when external departures are unavailable.

Python validates routes and dispatches deterministic workers with LangChain `tool.invoke`. Gemini can recommend an existing eligible ID from retrieved results. Python validates that ID, applies budget constraints, and writes the explanation from retrieved facts. The Agent execution panel shows actual node events. LangGraph pauses simulated booking with `interrupt()` and resumes the same thread with `Command(resume=...)` after explicit approval. Model-selected tool calls are deferred.

Raahi's ticket form supplies a structured intent and the selected transport mode to the graph. The graph also supports a provider-backed language entry point. Python applies route validation, budget constraints, and booking approval. The graph makes each stage observable, while local fixtures and a lightweight checkpointer keep setup reproducible.

```mermaid
flowchart TD
    standard[Standard search] --> START([START])
    ai[AI-assisted request] --> START
    START --> supervisor[agents.supervisor.supervise validates intent and invokes Gemini for AI requests]
    supervisor -->|needs city, transport, or flight date| question[Show follow-up]
    question -->|saved intent plus answer| supervisor
    supervisor -->|validation or provider failure| END([END])
    supervisor -->|flight selected| flight["agents.flight_agent.search_flight"]
    supervisor -->|train selected| train["agents.train_agent.search_train"]
    supervisor -->|bus selected| bus["agents.bus_agent.search_bus: Yaanmitra or labeled sample fallback"]
    flight --> comparison["agents.comparison_agent.compare / compare_live"]
    train --> comparison
    bus --> comparison
    comparison -->|no eligible fares| END
    comparison -->|ranked choices| booking["agents.booking_agent.book"]
    booking --> pause[interrupt: selection and approval]
    pause --> command[Same thread: Command resume]
    command -->|approved valid option| reference[Simulated reference]
    command -->|declined or invalid| END
    reference --> END
```

## Graph and state

`core/workflow.py` registers the six nodes, defines conditional routing, and compiles the graph. `core/state.py` defines `State`, `Event`, and the shared trace builder. The three deterministic search nodes select their mode-specific tools and delegate invocation and return-leg handling to `agents/_search.py`. Gemini callbacks belong to the supervisor and comparison stages. Booking uses deterministic validation and LangGraph interrupts.

| Node | Behavior | Shared state updates |
| --- | --- | --- |
| `supervisor` | Extracts intent, resolves cities using GeoNames, checks filters, and asks about transport when needed. | `trip`, `trace`, `error`, or saved `intent` with `city_questions` or `transport_choices` |
| `flight`, `train`, `bus` | Flight combines a static airport route snapshot with sample schedules and seats. Train uses RailRadar and bus uses Yaanmitra in live mode. Sample tools use dated fixtures and regional examples. | `options`, `return_options`, `trace` |
| `comparison` | Ranks returned rows and optionally asks Gemini to select a shortlist ID. | `ranked`, `recommendation`, `trace`, or `error` |
| `booking` | Interrupts until the user decides. Revalidates approval, selected departures, and return chronology after resume. | `booking`, `trace`, or `error` |

`State` starts with the user's `request`. `route_searches` returns the requested node names or `END`. Once modes are supplied or explicitly compared, the selected workers run in one graph superstep. A follow-up runs only the supervisor before the user responds. Additive reducers append options and events from workers to shared state. Comparison runs in the following superstep with the combined results. The UI renders those events and reads the actual interrupt payload for pending approval.

## Providers and grounding

`gemini_functions` wraps `ChatGoogleGenerativeAI` with Pydantic schemas for intent and shortlist selection. The supervisor accepts a natural-language request and Python validates the returned values. If a city is missing, the graph stops and Streamlit asks for the missing field. The next search uses the saved intent with the city answer and preserves the original filters. Route tools are called by graph workers through `tool.invoke`, so Gemini does not generate search arguments directly or execute those tools. `demo_extract` supports short routes, destination-first wording, common date formats and relative dates, INR budgets, mode keywords, and a limited ranking vocabulary. A flight search requires a departure date before dispatch. For country-level requests such as Italy the supervisor asks the user to choose a city.

A cheapest or fastest request uses the matching metric, with a deterministic tie break. For balanced requests the default score is fare divided by the minimum fare plus duration divided by the minimum duration. Lower is better. The shortlist includes this balanced candidate, the lowest fare, and the shortest journey. Gemini can return one listed ID. If it fails or returns an unknown ID, the graph keeps the deterministic choice. Explanations use catalog facts and observed differences. The comparison state records the cheapest eligible fare. The interface shows provider or sample services in departure order by default. The user can change the order, filter for seats, and restrict flight results to nonstop services. Agent trace events remain in the graph state. Only options with simulated seats enter the ranking or booking interrupt.

## Approval and failures

Streamlit creates one graph/checkpointer and a unique thread ID per search. The booking interrupt saves the checkpoint before any approval-sensitive work. The UI requires a selected option and an approval checkbox. If the request had no date, the form also requires a date. Streamlit passes that decision through `Command(resume=...)` using the same thread. The node restarts and receives the decision at `interrupt`. It requires Boolean `True` and a current option ID for each leg. Round trips reverse the route for the return tool invocation and require a return departure after the outbound arrival. Arrival is calculated in UTC from the sample duration and converted to the destination timezone. The reference is derived from the thread and selected IDs. The app removes the form after completion and checks that booking is pending before resuming.

A malformed or failed supervisor response stops before dispatch. A worker catalog error appears in the trace and successful workers remain usable. Gemini error messages are mapped to safe, actionable messages for authentication, rate limiting, model selection, network failures, and malformed output. Booking selections and approvals remain in the session. No payment or external booking service is integrated.

Dated searches derive simulated seat counts from the route, service ID, and date. Sample flight profiles and generated coach and rail services can vary by weekday. The published route snapshot supports direct air routes and up to two connection points. None of the local samples represent live inventory. The standard deployment starts with no user accounts or durable checkpoints. A session reset clears results and booking state.

### Provider results and fallback

- **Flights** use SerpApi. **Indian rail** uses RailRadar with the local `RAILRADAR_API_KEY` sent in an `X-Api-Key` header. Route search lists schedules. The Train Agent's on-demand tool checks `/v1/trains/{number}/fare` and `/v1/trains/{number}/seats` using the actual boarding and destination station codes, date, coach class, and General quota. Fare and dated availability are independent. Successful responses are cached in bounded two-minute buckets. [RailRadar fare](https://railradar.in/docs/train-fare) and [seat availability](https://railradar.in/docs/seat-availability).
- **Indian buses** use Yaanmitra's keyless `GET /api/public/v1/routes/{from}/{to}` with date and one passenger. The Bus Agent calls the LangChain tool and reads the bus group's options. The app labels listed and estimated prices, shows the source and read time, and includes provider-supplied links. Repeated successful route requests share a bounded five-minute cache. Errors and empty routes can fall back to explicitly illustrative sample data. [Yaanmitra developer docs](https://yaanmitra.in/developers).
- **Comparison** uses eligible priced results for a recommendation. Displayed estimates and fallback samples stay outside live recommendations and simulated booking. Missing seat counts remain unknown. Sample search still supports simulated booking with explicit human approval.
- **Verification on 18 December 2026** confirmed 14 Patna to Delhi schedules. RailRadar returned HTTP 403 `PLAN_UPGRADE_REQUIRED` for both fare and seat availability using a known train and actual station codes. No paid subscription was added. Yaanmitra returned nine usable options each for Delhi to Jaipur, Mumbai to Pune, and Delhi to Lucknow for 24 December. Delhi to Lucknow initially returned a transient HTTP 503. The observed fares were estimates.
