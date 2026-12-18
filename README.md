# Raahi
## Multi-Agent Travel Planning Assistant

*Many agents. One journey.*

Raahi is a one-way flight search demo. Enter your departure city, destination city, and travel date to see every scheduled sample flight in departure order.

Raahi uses **simulated schedules, fares, and seat counts**. The Flight Agent finds sample services for the selected date. The results show fares, departure times, connections, journey times, and simulated seat availability. The results and simulated booking flow stay inside the app.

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

- **Supervisor** validates the flight form and asks about unclear cities. The underlying graph also supports natural-language intent and conditional dispatch to other travel modes.
- **Flight, Train, and Bus** run dedicated local tools. Flight searches use published sample profiles to simulate service by date. Train and bus use local sample catalogs. Only the selected workers run, in parallel when multiple modes are selected.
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

The flight form runs locally without credentials. It passes structured fields directly into the graph. The separate Gemini adapter remains available for graph-level natural-language exercises and comparisons. It is not called by the flight form.

Fill in **From**, **To**, and **Departure date**, then select **Show flights**. Use city names or airport codes such as `DEL`, `BLR`, `PAT`, or `LHR`. State and country qualifiers can also use codes, as in `Mumbai, MH, IND` or `Austin, TX, USA`. The compact route examples are there for inspiration. A country or an ambiguous name in either city field prompts for a city while preserving your date.

- Patna → Bengaluru
- Patna → London
- Patna → Italy, then select Rome or another city

The offline [GeoNames](https://www.geonames.org/export/) index covers 36,343 places across the six inhabited continents, with smaller places included for India. Use state or country qualifiers for names such as Springfield, Illinois. The flight catalog has 118 sample services across 21 route directions, including Delhi ↔ Bengaluru, Patna ↔ Delhi, Mumbai ↔ Delhi, and Mumbai ↔ Patna. The Flight Agent uses synthetic service profiles for city pairs beyond the catalog.

### Demo screenshot

![Raahi showing the compact header, DEL to BLR airport-code search, and the sample airline schedule](docs/demo.png)

### Test

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
```

Tests exercise routing, tool filtering, comparison, validation, provider failures, approval, and the Streamlit flow. The suite uses a mocked Gemini adapter and can run offline.

### Repository

```text
app.py                    Streamlit flight interface and search session
ui.css                    Responsive booking and results layout
raahi/models.py           Structured input, validated trip, travel option
raahi/providers.py        Gemini adapter and offline parser
raahi/locations.py        Offline city lookup and mode suggestions
raahi/sample_flights.py   Synthetic schedules and seat counts by travel date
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

City matching is limited to the bundled index. Transport suggestions use geography and distance and do not verify service. Airline names on curated routes provide realistic examples. Departure times, fares, and seat counts are simulated and do not represent live airline inventory. An airport code resolves to its served city. Train and bus fixtures are illustrative and date-independent. Live inventory would require an authorized travel data provider. One-way searches and simulated bookings are scoped to the active session.
