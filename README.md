# Raahi
## Multi-Agent Travel Planning Assistant

*Many agents. One journey.*

Raahi turns a one-way travel request into a guided search. Describe where you want to go in plain English or common Hinglish, pick a suggested transport mode, and compare sample tickets directly in Raahi.

Raahi uses **simulated schedules, fares, and seat counts**. The Flight Agent finds sample services for the selected date and the Comparison Agent highlights the cheapest sample flight with simulated seats. The results and simulated booking flow stay inside the app.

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

- **Supervisor** resolves cities and asks for unclear locations or a transport choice. Long international trips typically suggest flight. Regional trips can offer rail and bus.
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

Use **Offline demo** to run without credentials. This mode uses a rule-based parser for common route, date, and budget phrasing. For **Google Gemini**, enter a key in the masked sidebar field or copy `.env.example` to `.env` and set `GEMINI_API_KEY`. `GOOGLE_API_KEY` is also supported. Set `GEMINI_MODEL` to override the default. The Gemini mode sends the travel request to Google's API and can send a shortlist of prices and durations for balanced recommendations.

Start with a route, a destination, or a longer request. Raahi asks for missing or ambiguous cities, then asks how you want to travel if you haven’t already said. A flight search asks for its departure date before dispatch. Your budget is optional.

- “Suggest me flight tickets from Patna to Italy”
- “I want to go to Bangalore from Patna on December 25th 2027”
- “Patna se Bangalore jaana hai 25 December 2027 ko”
- “Patna to London on 2027-12-25”
- “Train to Delhi under ₹3,000”
- “To Delhi from Patna on 25th December 2027, budget 3000 rupees”
- “Travel from New Delhi to Bangalore on 2027-12-25 with a budget of INR 3000. Cheapest train only.”
- “Travel from Mumbai to Bengaluru on 2027-12-25 with a budget of INR 5000. Fastest option.”

The offline [GeoNames](https://www.geonames.org/export/) index covers 36,343 places across the six inhabited continents, with smaller places included for India. Use state or country qualifiers for names such as Springfield, Illinois. The fixed domestic catalogs cover nine route directions, including Patna ↔ Bengaluru. The Flight Agent uses synthetic service profiles for city pairs beyond that catalog.

### Demo screenshot

![Raahi showing Patna to Rome sample flights, simulated seats, and the cheapest fare in the results](docs/demo.png)

### Test

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
```

Tests exercise routing, tool filtering, comparison, validation, provider failures, approval, and the Streamlit flow. The suite uses a mocked Gemini adapter and can run offline.

### Repository

```text
app.py                    Streamlit interface and search session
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

City matching is limited to the bundled index. Transport suggestions use geography and distance and do not verify service. Flight names, fares, times, and seat counts are simulations. Train and bus fixtures are illustrative and date-independent. Live inventory would require an authorized travel data provider. One-way searches and simulated bookings are scoped to the active session.
