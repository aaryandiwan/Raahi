# Raahi
## Multi-Agent Travel Planning Assistant

*Many agents. One journey.*

Raahi is a one-way and round-trip travel search demo. Choose Flights, Trains, or Buses, then select locations and travel dates to compare simulated services.

Raahi uses **simulated schedules, fares, and seat counts**. The selected agent finds sample services for the requested date. The results show local departure and arrival times, including day changes, fares, classes, journey times, connections, and simulated seat availability. The results and simulated booking flow stay inside the app.

### How it works

```mermaid
flowchart LR
    A[Streamlit request] --> S[Gemini supervisor or offline parser]
    S -->|Missing city, mode, or flight date| Q[Ask a follow-up]
    Q -->|Use saved trip details| S
    S -->|Selected modes| F[Flight search]
    S -->|Requested modes| T[Train search]
    S -->|Requested modes| B[Bus search]
    F --> C[Compare affordable results]
    T --> C
    B --> C
    C --> L[Show sample tickets in Raahi]
    C -->|Sample fares| H[Booking interrupt]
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

The ticket form runs locally without credentials. It passes structured fields directly into the graph. The separate Gemini adapter remains available for graph-level natural-language exercises and comparisons. The public search form uses structured input and runs without an LLM.

Choose **Flights**, **Trains**, or **Buses**. Open the blank **From** and **To** dropdowns or type to filter them by location. Flight searches accept airport codes such as `DEL` and `BLR`. Train searches display common station codes such as `NDLS` and `PNBE`, and bus searches use city names. A country choice prompts you to choose a city. Select a departure date and an optional return date. Flights also let you choose Economy, Premium economy, or Business. Results stay in the app and can be sorted by departure, fare, or journey time. Flight searches can also show only nonstop options.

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
raahi/models.py           Structured input, validated trip, travel option
raahi/providers.py        Gemini adapter and offline parser
raahi/locations.py        Offline city lookup and mode suggestions
raahi/sample_flights.py   Synthetic air schedules and seat counts by date
raahi/journey_times.py    Timezone conversion and return chronology
raahi/flight_network.py   Published route snapshot and carrier examples
raahi/sample_ground.py    Dated train and bus samples on regional corridors
raahi/travel_tools.py     Flight, train, and bus tools
raahi/workflow.py         Agents, graph, and booking interrupt
data/                     Synthetic JSON catalogs
tests/                    Workflow, provider, tool, and UI checks
docs/                     Architecture, development journal, interview guide
```

- [Architecture](docs/ARCHITECTURE.md)
- [Interview guide](docs/INTERVIEW_GUIDE.md)
- [Development journal and verification](docs/DEVELOPMENT_LOG.md)

### Limitations and next steps

City matching is limited to the bundled index. Transport suggestions use geography and distance and do not verify service. Airline names on curated routes provide realistic examples. Departure times, fares, and seat counts are simulated and do not represent live airline inventory. An airport code resolves to its served city. Train and bus coverage is limited to the regional sample rules and named corridors. The route snapshot contains airport pairs and distances. It cannot establish which flight runs on a selected date or which seats are available. Live inventory would require an authorized travel data provider. Searches and simulated bookings are scoped to the active session.
