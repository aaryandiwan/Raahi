# Raahi
## Multi-Agent Travel Planning Assistant

*Many agents. One journey.*

A one-way travel request often means comparing fares and journey times across several transport modes. Raahi turns an Indian travel request into a comparison that honors any budget you provide and pauses for human approval before simulating a booking.

This portfolio proof of concept uses **synthetic fares and illustrative schedules**. The requested date is recorded for the itinerary. Fares and availability are independent of that date. Tickets and payments are outside the scope.

### How it works

```mermaid
flowchart LR
    A[Streamlit request] --> S[Gemini supervisor or offline parser]
    S -->|Invalid or incomplete| E[Show feedback]
    S -->|Requested modes| F[Flight search]
    S -->|Requested modes| T[Train search]
    S -->|Requested modes| B[Bus search]
    F --> C[Compare affordable results]
    T --> C
    B --> C
    C -->|No options| E
    C -->|Results| H[Booking interrupt]
    H -->|Select and approve| R[Simulated reference]
    H -->|Decline| X[End]
```

- **Supervisor** extracts route, date, INR budget, transport modes, and ranking preference. Validation controls which workers run.
- **Flight, Train, and Bus** run dedicated LangChain tools over local JSON. Selected workers can run in parallel. LangGraph combines their results and execution events.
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

Start with a route, a destination, or a longer request. Raahi asks only for missing cities. A date and budget are optional for browsing. If you simulate a booking without a date, the approval form asks for one.

- “Patna to Delhi”
- “Train to Delhi under ₹3,000”
- “To Delhi from Patna on 25th December 2027, budget 3000 rupees”
- “Travel from New Delhi to Bangalore on 2027-12-25 with a budget of INR 3000. Cheapest train only.”
- “Travel from Mumbai to Bengaluru on 2027-12-25 with a budget of INR 5000. Fastest option.”

Sample directions are Delhi → Mumbai, Bengaluru, Hyderabad, Kolkata, and Patna, plus Mumbai → Bengaluru and Patna → Delhi. Some transport modes have no schedules for a supported route.

### Demo screenshot

![Raahi showing the actual agent trace, Patna to Delhi comparison, and booking approval form](docs/demo.png)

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

The catalogs cover seven directed city pairs. Each request covers one traveler and a one-way journey. The ranker considers fare, duration, and transport mode. The offline parser recognizes common phrasing and a limited set of travel preferences. The in-memory checkpointer is scoped to the active search and is lost when the Streamlit session ends. Future work could expand route coverage, add more preference fields, evaluate natural-language extraction against a fixed dataset, and add durable checkpoints for a deployed demo.
