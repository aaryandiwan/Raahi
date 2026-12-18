# Raahi
**Multi-Agent Travel Planning Assistant**
Many agents. One journey.

Search flights, trains, and buses with a form or a natural-language request. Gemini interprets requests and helps select from retrieved options. LangGraph routes the work and pauses demo bookings for approval.

[Open Demo]([http://localhost:8501](https://raahi-multiagent-platform.streamlit.app/)) | [Architecture](docs/ARCHITECTURE.md)

The localhost link opens the app on your own computer. Start Raahi first.

## Screenshots

![Homepage with destination carousel and travel moods](docs/homepage.webp)

![Journey planner with transport selection and travel dates](docs/planner.webp)

## Run

Requires Python 3.12. From the project root in PowerShell:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Copy the template only during initial setup. Keep credentials in the ignored local .env file.

| Key | Used for |
| --- | --- |
| GEMINI_API_KEY | AI request parsing and shortlist selection |
| SERPAPI_API_KEY | Flight search |
| RAILRADAR_API_KEY | Indian train schedules |

Yaanmitra bus search requires no key. Choose Sample in AI-assisted mode for a demonstration. Without a Gemini key, sample requests use the deterministic parser with an explicit fallback message.

## Features

- Eight destination cards, arrival-city selection, and editable travel moods.
- One-way and return search, cabin selection, sorting, and availability filters.
- SerpApi flights, RailRadar schedules, and Yaanmitra buses with source labels.
- Recommendations grounded in retrieved option IDs and budget checks.
- Official IRCTC links and copyable train details.
- Demo booking with explicit approval through LangGraph interrupt and resume.

## Workflow

~~~mermaid
flowchart LR
    Request --> Supervisor
    Supervisor --> Flight
    Supervisor --> Train
    Supervisor --> Bus
    Flight --> Comparison
    Train --> Comparison
    Bus --> Comparison
    Comparison --> Results
    Results --> Approval[Demo approval]
    Approval --> Booking[Simulated reference]
    Results --> IRCTC[Live trains: official IRCTC search]
~~~

Gemini extracts free-text intent and can select an existing shortlist ID. Travel workers invoke tools programmatically. Python validates results and prices. Shared state combines worker output. Execution traces remain in the backend.

## Limits

RailRadar restricts train fares and seats on the configured plan. Check current railway fares and book on IRCTC. Missing fares are never replaced with invented prices.

Bus fares can be listed, estimated, or cached and are labeled accordingly. Failed bus searches may return clearly labeled samples. Sample inventory and booking references are simulated. Checkpoints last for the active process.

## Code

| Location | Responsibility |
| --- | --- |
| agents/ | Six specialized graph nodes |
| core/ | Graph, state, models, providers, tools, and data loading |
| app.py | Search, results, and booking UI |
| homepage.py, planner_ui.py | Discovery and planner presentation |
| tests/ | Workflow, provider, validation, and UI regressions |

## Test

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
~~~

[Image credits](docs/IMAGE_CREDITS.md) | [Development journal](docs/DEVELOPMENT_LOG.md)
