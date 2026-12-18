# Raahi
## Multi-Agent Travel Planning Assistant

*Many agents. One journey.*

**Standard search** sends structured fields to LangGraph and queries configured live providers. **AI-assisted** sends a natural-language request to Gemini for structured intent, then uses the same graph. Choose **Sample** for simulated inventory or **Live** for provider results. Configure `GEMINI_API_KEY` in the local `.env` for AI-assisted search. Live flight and Indian rail searches use `SERPAPI_API_KEY` and `RAILRADAR_API_KEY`. Indian bus search uses Yaanmitra, with an explicitly labeled sample fallback when external departures are unavailable.

Python validates routes and dispatches deterministic workers with LangChain `tool.invoke`. Gemini can recommend an existing eligible ID from retrieved results. Python validates that ID, applies budget constraints, and writes the explanation from retrieved facts. The Agent execution panel shows actual node events. LangGraph pauses simulated booking with `interrupt()` and resumes the same thread with `Command(resume=...)` after explicit approval. Model-selected tool calls are deferred.

Raahi compares one-way and round-trip departures in the app, with local times, fares and availability when the provider supplies them. Sample schedules, fares, and seat counts are simulated.

### Explore and plan

Raahi opens on a photo-led homepage. **Explore destinations** jumps to Manali, Goa, Jaipur, and Kerala. **Plan my journey** opens the existing search form. Destination cards prefill a supported city or ask you to choose an arrival city for the area. Travel mood cards open AI-assisted search with an editable prompt and ask for an arrival city before searching. Browsing does not call Gemini or any inventory provider.

[View the homepage screenshot](docs/homepage.webp). The five local WebP photographs depict Leh, Solang Valley, Palolem, Hawa Mahal, and the Alappuzha backwaters. The homepage's **Image credits** footer link links to the Wikimedia Commons originals, creators, and individual licenses. Resized copies retain their source licenses.

### Journey planner

Open **Plan my journey** for the general planner, or choose a discovery card to open a destination-themed version. The hero reuses the homepage photos and switches to a matching scene when you edit the arrival city. Other destinations use the Leh panorama. Regional cards still ask for a supported arrival city. Choose **Find my journey** to submit the standard form.

[View the journey planner screenshot](docs/planner.webp). The planner uses the same Standard and AI-assisted searches, inventory labels, agent traces, and simulated booking approval.


### How it works

```mermaid
flowchart LR
    A[Standard search] --> S[Supervisor validates structured intent]
    G[AI-assisted request] --> E[Gemini structured extraction] --> S
    S -->|Missing city, mode, or flight date| Q[Ask a follow-up]
    Q -->|Use saved trip details| S
    S -->|Selected modes| F["Flight worker · search_flight"]
    S -->|Requested modes| T["Train worker · search_train"]
    S -->|Requested modes| B["Bus worker · Yaanmitra or sample fallback"]
    F --> C["Comparison · compare / compare_live"]
    T --> C
    B --> C
    C --> L[Show provider or sample results and trace]
    C -->|Eligible fares| H["Booking agent · book"]
    H -->|Select and approve| R[Simulated reference]
    H -->|Decline| X[End]
```

- **Supervisor** validates the ticket search form and asks about unclear cities. The underlying graph also supports natural-language intent and conditional dispatch to other travel modes.
- **Flight, Train, and Bus** run dedicated local tools. Flight search uses an offline route snapshot, curated airline examples, and simulated schedules. Train and bus use local fixtures and regional corridors. Only the selected workers run, in parallel when multiple modes are selected.
- **Comparison** ranks retrieved options. For balanced journeys, Gemini can select an ID from a shortlist. Python writes the explanation using catalog values and falls back to deterministic scoring if the model fails.
- **Booking** pauses the graph via an interrupt and resumes only when the user submits a booking decision. An approved, valid selection generates one simulated reference in that search session.

Built with Python 3.12, LangGraph, LangChain Core, Google Gemini, Streamlit, Pydantic, python-dotenv, JSON, and pytest.

### Run locally

From PowerShell in the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The standard form runs without Gemini credentials. Live results require credentials for the selected travel provider.

Click **Plan my journey**, then choose **Flights**, **Trains**, or **Buses**. Open the blank **From** and **To** dropdowns or type to filter them by location. Flight searches accept airport codes such as `DEL` and `BLR`. Train searches display common station codes such as `NDLS` and `PNBE`, and bus searches use city names. A country choice prompts you to choose a city. Select a departure date and an optional return date. Flights also let you choose Economy, Premium economy, or Business. Results stay in the app and can be sorted by departure, fare, or journey time. Flight searches can also show only nonstop options.

- Patna → Bengaluru
- Patna → London
- Patna → Italy, then select Rome or another city

The offline [GeoNames](https://www.geonames.org/export/) index covers 36,343 places across the six inhabited continents, with smaller places included for India. Use state or country qualifiers for names such as Springfield, Illinois. The [WhatFliesWhere flight-route snapshot](https://whatflieswhere.com/data/routes) includes 51,189 directional airport pairs, of which 1,765 involve India. The Flight Agent uses it to look up direct routes and up to two connections. Curated airlines include SpiceJet, Star Air, Singapore Airlines, British Airways, Lufthansa, Cathay Pacific and more. Rail and bus have Indian sample services and regional examples across the six inhabited continents. A mode with no matching sample returns an empty result.

### Demo screenshot

![Raahi showing airport dropdown selections, flight cabin, optional return date, and the outbound round-trip results](docs/demo.png)

### Test

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
```

Tests exercise routing, tool filtering, comparison, validation, provider failures, approval, and the Streamlit flow. The suite uses a mocked Gemini adapter and can run offline.

### Repository

```text
app.py                    Streamlit ticket search and booking simulation
ui.css                    Responsive booking and results layout
core/models.py           Structured input, validated trip, travel option
core/providers.py        Gemini adapter and offline parser
core/locations.py        Offline city lookup and mode suggestions
core/sample_flights.py   Synthetic air schedules and seat counts by date
core/journey_times.py    Timezone conversion and return chronology
core/flight_network.py   Published route snapshot and carrier examples
core/sample_ground.py    Dated train and bus samples on regional corridors
core/travel_tools.py     Flight, train, and bus tools
core/live_inventory.py   SerpApi, RailRadar, and Yaanmitra adapters
core/workflow.py         Graph registration, routing, and checkpointing
core/state.py            Shared state, list reducers, and trace events
agents/
  supervisor.py           Intent extraction and validation
  flight_agent.py         Flight search and cabin filters
  train_agent.py          Train search
  bus_agent.py            Bus sample search and live availability feedback
  _search.py              Shared tool calls, return searches, and traces
  comparison_agent.py     Deterministic ranking and optional Gemini selection
  booking_agent.py        Human approval and simulated booking
data/                     Synthetic JSON catalogs
tests/                    Workflow, provider, tool, and UI checks
docs/                     Architecture, development journal, interview guide
```

- [Architecture](docs/ARCHITECTURE.md)
- [Interview guide](docs/INTERVIEW_GUIDE.md)
- [Development journal and verification](docs/DEVELOPMENT_LOG.md)

### Limitations and next steps

City matching is limited to the bundled index. Transport suggestions use geography and distance and do not verify service. Airline names on curated routes provide realistic examples. Sample departure times, fares, and seat counts are simulated. An airport code resolves to its served city. Train and bus coverage is limited to the regional sample rules and named corridors. The route snapshot contains airport pairs and distances. It cannot establish which flight runs on a selected date or which seats are available. Live coverage depends on the configured providers. Rail fares and availability require a separate class quote. Searches and simulated bookings are scoped to the active session.

### Provider results and fallback

- **Flights** use SerpApi. **Indian rail** uses RailRadar with the local `RAILRADAR_API_KEY` sent in an `X-Api-Key` header. Route search lists schedules. The Train Agent's on-demand tool checks `/v1/trains/{number}/fare` and `/v1/trains/{number}/seats` using the actual boarding and destination station codes, date, coach class, and General quota. Fare and dated availability are independent. Successful responses are cached in bounded two-minute buckets. [RailRadar fare](https://railradar.in/docs/train-fare) and [seat availability](https://railradar.in/docs/seat-availability).
- **Indian buses** use Yaanmitra's keyless `GET /api/public/v1/routes/{from}/{to}` with date and one passenger. The Bus Agent calls the LangChain tool and reads the bus group's options. The app labels listed and estimated prices, shows the source and read time, and includes provider-supplied links. Repeated successful route requests share a bounded five-minute cache. Errors and empty routes can fall back to explicitly illustrative sample data. [Yaanmitra developer docs](https://yaanmitra.in/developers).
- **Comparison** uses eligible priced results for a recommendation. Displayed estimates and fallback samples stay outside live recommendations and simulated booking. Missing seat counts remain unknown. Sample search still supports simulated booking with explicit human approval.
- **Verification on 18 December 2026** confirmed 14 Patna to Delhi schedules. RailRadar returned HTTP 403 `PLAN_UPGRADE_REQUIRED` for both fare and seat availability using a known train and actual station codes. No paid subscription was added. Yaanmitra returned nine usable options each for Delhi to Jaipur, Mumbai to Pune, and Delhi to Lucknow for 24 December. Delhi to Lucknow initially returned a transient HTTP 503. The observed fares were estimates.

### Destination carousel and navigation

The discovery track includes Manali, Goa, Jaipur, Kerala, Udaipur, Varanasi, Kashmir, and Japan. Native overflow and scroll snapping support touch and trackpad scrolling, with lightweight arrow, keyboard, and mouse-drag handlers. The planner uses one stable page replacement container to prevent retained homepage content during navigation. Japan and Kashmir require a supported arrival city. Browsing does not submit a search. Four added Commons photos are resized locally, with source and license links in Photography credits.

### Demonstrating the agent workflow

Use AI-assisted search with Sample inventory and a request such as "Compare flights and trains from Patna to Delhi on 25 December 2026 under 9000 INR." The Supervisor validates the extracted intent, requested workers invoke tools, and reducers combine the results before comparison. The recommendation is tied to a retrieved option ID. The expanded Behind your journey panel derives all six roles from the current trace and checkpoint. Unexecuted nodes appear as Skipped. A pending interrupt appears as Awaiting approval. No model reasoning text is shown.

Without a Gemini key, Sample search explicitly uses the deterministic parser. Configured Gemini extraction failures remain visible and stop dispatch. Recommendation failures retain the validated deterministic choice. Workers remain programmatic tool invocations. Checkpoints are in memory, and references represent simulated bookings. No real reservation or payment occurs. Provider failures and missing fares can limit comparison.

### Strict train fare validation

RailRadar schedules remain available, while the configured account returns PLAN_UPGRADE_REQUIRED for reservation fares. No alternative free provider has been verified to provide authorized, current train/date/class-specific fares. IRCTC API access uses partner arrangements. Yaanmitra documents stored and estimated data, so it is not used as a verified train fare substitute.

Numeric RailRadar quotes now require matching train, stations, journey date, class, quota, INR currency, positive finite totalFare, and a provider generation timestamp within two minutes. Incomplete responses show Fare unavailable. Fare calls bypass the successful-response cache. A five-minute account cooldown suppresses repeated subscription-restricted requests. Sample mode remains explicitly simulated. No live numeric fare has been verified with the configured account.

### Official railway booking

Train cards link to https://www.irctc.co.in/nget/train-search in a new tab. Expand Train details for booking and use Copy train details for the train, stations, date, and class reference. Live train booking is handed to IRCTC. Demo inventory retains explicit simulated approval. No train-specific deep link or fare estimate is generated.
