# Development journal

## 18 December 2026

- At 18:23 IST the designated workspace was empty, with no Git repository, project virtual environment, or application files. The system had Python 3.12.3, pip 26.2.2, Git 2.53.0.windows.1, Streamlit 1.56.0, LangGraph 1.2.17, and pytest 9.1.1.
- Neither Gemini key environment variable was configured. GitHub CLI was absent. Git Credential Manager listed the authorized account and the user approved publishing a public portfolio repository at aaryandiwan/Raahi.
- Created the project directory, ran `git init -b main` and `python -m venv .venv`. The first package resolution failed because the installed system LangChain Core version (1.7.0) was incompatible with the Gemini adapter (requires at least 1.9.2). Removed the conflicting pin and let pip resolve the compatible version in the isolated environment.
- Chose a Gemini-backed supervisor, parallel deterministic searches over local fixtures, constrained model-assisted comparison, and in-memory LangGraph booking approval. The demo provider keeps the whole workflow usable offline.

### Implementation and verification

- Installed requirements into the Python 3.12.3 virtual environment using its Python executable (pip 24.0). Installed LangGraph 1.2.17, LangChain Core 1.9.5, the Gemini adapter 4.6.0, Google Gen AI 3.11.1, Streamlit 1.56.0, Pydantic 2.13.5, python-dotenv 1.2.3, and pytest 9.1.1.
- Built schemas in `raahi/models.py`, provider adapters in `raahi/providers.py`, LangChain tools and 32 catalog entries in `raahi/travel_tools.py` and `data/`, and the graph and approval interrupt in `raahi/workflow.py`. Added Streamlit forms and trace output in `app.py`.
- Ran `python -m pip check` in the virtual environment. No broken requirements were found.
- Ran `python -m pytest -q`. Initially 29 passed and the Streamlit check found stale form widgets after confirmation. Moved booking and reset transitions into Streamlit button callbacks. Retested with 30 passing tests in 10.33 seconds.
- Launched `python -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8501` with the virtual environment interpreter. The Streamlit health endpoint returned `ok`. Chrome DevTools automation ran the default search, checked the unapproved submission warning, selected F11, explicitly approved the simulation, and verified a simulated reference and form removal. Captured and visually inspected the real results screenshot at `docs/demo.png`. The Chrome script and profile stayed in the ignored virtual environment.
- Initialized the Gemini client and both structured schema adapters locally. Automated tests exercise mocked results and sanitized errors. A live request requires a valid Gemini key, which was unavailable.
- Verified Git ignore rules for `.env`, Streamlit secrets, virtual environments, and caches. Created and checked the approved public [aaryandiwan/Raahi](https://github.com/aaryandiwan/Raahi) repository through the GitHub API using Git Credential Manager. A Git remote check showed the new repository was empty before publishing.
- The README describes the setup and the offline demonstration. The architecture guide documents the graph and state. The interview guide walks through the actual code, the default search, and nineteen interview questions.
- Known limitations include date-independent fixtures, six sample route directions, an offline parser designed for the supplied format, session-scoped checkpoints, and a pending live Gemini smoke test. No public application deployment was attempted.
- At 18:35 IST, pushed the implementation and documentation commits with git push -u origin main. Verified that the public GitHub API and git ls-remote returned the same main commit as the local repository. The working tree was clean.

### Simpler trip entry

- Changed the default prompt to a short route. The supervisor now keeps dates and budgets optional during browsing, saves extracted intent for a missing-city follow-up, and preserves date, mode, and price preferences through clarification.
- Expanded offline parsing for destination-first requests, common written dates and month typos, relative dates, and budget shorthand. Added six synthetic Patna-to-Delhi options.
- Added date selection to booking approval for searches with no date. The booking node validates the final date before issuing a simulated reference.
- Ran the full suite with 33 passing tests. Chrome verified the original Patna-to-Delhi phrasing, the extracted 25 December 2026 date and ₹3,000 budget, and the rendered comparison. Updated the README screenshot with that run.

### Guided transport and worldwide destination lookup

- Added a 36,343-place offline index from the GeoNames city, country, and administrative-region datasets. Recorded the CC BY 4.0 attribution and added a reproducible index builder in `scripts/build_city_index.py`.
- Added city disambiguation and a transport follow-up. The supervisor preserves city and date while waiting for the user. The workers only start after the user specifies a mode or explicitly asks for comparison.
- Added Patna–Bengaluru sample flights, trains, and buses in both directions. International and other routes get public ticket links even if there are no sample rows. Those links include the date when provided. No live fares or seat counts are ingested by Raahi.
- Ran `python -m pytest -q --tb=short` with 35 passes in 5.42 seconds. Chrome verified the transport prompt, train-only Patna-to-Bengaluru results and links, then the flight-only suggestion and dated Google Flights link for Patna to London. Updated the demo screenshot from the real domestic flow.

### In-app sample flight inventory

- Replaced the external ticket links with date-specific sample flights in the Flight Agent. Added country-to-city clarification and an inline departure-date prompt. The sample simulator uses local weekday profiles, distance-based fares, and stable per-date seat counts.
- Comparison highlights the cheapest available sample flight and displays sold-out rows in the table while excluding them from booking. Gemini remains optional for interpreting natural language and balanced comparisons.
- Ran 39 passing tests in 7.48 seconds. Chrome verified Patna to Italy, selecting Rome, and viewing the January 15, 2027 fares and seat counts in Raahi. The cheapest displayed sample was ₹37,950 at 06:45 local via Delhi. Captured the updated real screenshot.

### Compact flight search interface

- Replaced the free-text entry area and settings sidebar with a centered Raahi header and blank From, To, and Departure date fields. Kept route examples as a small text-only section. Reviewed the booking flows from [ixigo](https://www.ixigo.com/flights), [MakeMyTrip](https://www.makemytrip.com/flights/), [IndiGo](https://www.goindigo.in/flights.eu), and [Emirates](https://www.emirates.com/english/book/) for general layout cues.
- The public form now sends structured inputs directly to the existing graph. It asks for a city only when a location is unresolved and keeps the selected departure date.
- Rendered each scheduled flight chronologically with its departure time, service name, duration, route details, fare, and simulated availability. Preserved the approval form and moved execution details into Agent activity.
- Ran all 39 tests successfully. In Chrome, checked the 1440-pixel and 390-pixel layouts and searched Patna to London on 15 January 2027. All three sample departures appeared at 06:45, 11:20, and 19:10. Saved the real desktop result to `docs/demo.png`.

### Compact masthead and expanded sample airline departures

- Replaced the large color banner with a low-profile centered wordmark and retained both subtitle lines.
- Added 3,258 airport codes using [OurAirports open data](https://ourairports.com/data/), plus subdivision aliases and GeoNames ISO country codes. Airport codes resolve to city-level sample results. Region-only requests offer a city choice.
- Expanded to 118 flight fixtures over 21 route directions. Confirmed route examples from [IndiGo](https://www.goindigo.in/domestic-flights/delhi-to-bengaluru-flights.html), [Air India](https://www.airindia.com/en-in/book-flights/delhi-to-bangalore-flights), [Akasa Air](https://www.akasaair.com/flight-booking/new-delhi-to-bengaluru), [Air India Express](https://www.airindiaexpress.com/en-in/book-flights/delhi-to-bengaluru-flights), and [Emirates](https://www.emirates.com/in/english/destinations/dxb/blr/flights-from-dubai-to-bengaluru/). Emirates examples cover Dubai-linked routes. Sample IDs, fare amounts, schedules, and seats are simulated.
- Ran 59 tests successfully. In Chrome, checked desktop and phone widths and verified that DEL to BLR on 23 December 2026 renders all 16 departures from 04:55 to 23:10 local time. Updated the real README screenshot with those results.

### Compact multimode search and global route coverage

- Added Flights, Trains, and Buses to a shared search form with the existing city and date fields. Results can be sorted by departure, fare, or journey time and filtered for simulated seats. Removed the agent activity panel. LangGraph still records its execution trace in backend state.
- Downloaded and indexed the 18 December 2026 open WhatFliesWhere route snapshot. The compressed artifact includes 51,189 directed routes, 1,765 involving India. It supports route and connection lookup. It does not contain dated inventory.
- Expanded Indian and international airline examples against published carrier corridors, including SpiceJet, Star Air, and additional international carriers. Added dated rail and bus sample generation with land-region limits and regional corridors across the six inhabited continents.
- Ran 76 tests successfully, covering airline corridor examples, date handling, applicable rail and bus results, sort and seat filters, and simulated approval. In Chrome, searched PAT to DEL for 23 December 2026 and verified nine sample flights, two trains, and two buses. Checked the 390-pixel layout and confirmed the agent trace is absent from the UI. Updated the demo screenshot.

### Searchable location dropdowns and return trips

- Replaced the From and To text fields with initially blank, keyboard-friendly searchable dropdowns. Flight labels include airport codes, train labels include common station codes, and bus labels use cities. Country selections prompt for a city. Reviewed [ixigo](https://www.ixigo.com/flights), [IRCTC](https://contents.irctc.co.in/en/bookEticket.html), [ConfirmTkt](https://www.confirmtkt.com/), and [Goibibo](https://www.goibibo.com/bus/) for interaction patterns.
- Added optional return dates for all three modes and Economy, Premium economy, and Business sample cabins for flights. One booking approval includes both selected legs when a return is requested. It rejects a return departure before the outbound arrival.
- Added local departure and arrival times, arrival day offsets, class and connection labels, fare, and simulated availability. The location index now retains GeoNames IANA timezones, with tzdata available for Windows.
- Dependency validation reported no broken packages. All 81 tests passed. Chrome verified blank dropdowns, matching DEL and BLR, a Business-class round trip, train station-code search, bus city search, and the compact layout at 390 pixels. Updated the README screenshot from the actual flight results.

### AI-assisted search and execution trace

**Standard search** sends structured fields to LangGraph and queries configured live providers. **AI-assisted** sends a natural-language request to Gemini for structured intent, then uses the same graph. Choose **Sample** for simulated inventory or **Live** for provider results. Configure `GEMINI_API_KEY` in the local `.env` for AI-assisted search. Live flight and Indian rail searches use `SERPAPI_API_KEY` and `RAILRADAR_API_KEY`. Live bus inventory is currently unavailable.

Python validates routes and dispatches deterministic workers with LangChain `tool.invoke`. Gemini can recommend an existing eligible ID from retrieved results. Python validates that ID, applies budget constraints, and writes the explanation from retrieved facts. The Agent execution panel shows actual node events. LangGraph pauses simulated booking with `interrupt()` and resumes the same thread with `Command(resume=...)` after explicit approval. Model-selected tool calls are deferred.

### Agent module refactor

Moved the six LangGraph nodes into dedicated modules under `raahi/agents`. The transport modules select mode-specific tools and share invocation and return-leg logic. Moved graph state and trace types into `raahi/state.py`. Workflow registration, conditional routing, and checkpointing stay in `raahi/workflow.py`.

### Provider results and fallback

- **Flights** use SerpApi. **Indian rail** uses RailRadar with the local `RAILRADAR_API_KEY` sent in an `X-Api-Key` header. Route search lists schedules. The Train Agent's on-demand tool checks `/v1/trains/{number}/fare` and `/v1/trains/{number}/seats` using the actual boarding and destination station codes, date, coach class, and General quota. Fare and dated availability are independent. Successful responses are cached in bounded two-minute buckets. [RailRadar fare](https://railradar.in/docs/train-fare) and [seat availability](https://railradar.in/docs/seat-availability).
- **Indian buses** use Yaanmitra's keyless `GET /api/public/v1/routes/{from}/{to}` with date and one passenger. The Bus Agent calls the LangChain tool and reads the bus group's options. The app labels listed and estimated prices, shows the source and read time, and includes provider-supplied links. Repeated successful route requests share a bounded five-minute cache. Errors and empty routes can fall back to explicitly illustrative sample data. [Yaanmitra developer docs](https://yaanmitra.in/developers).
- **Comparison** uses eligible priced results for a recommendation. Displayed estimates and fallback samples stay outside live recommendations and simulated booking. Missing seat counts remain unknown. Sample search still supports simulated booking with explicit human approval.
- **Verification on 18 December 2026** confirmed 14 Patna to Delhi schedules. RailRadar returned HTTP 403 `PLAN_UPGRADE_REQUIRED` for both fare and seat availability using a known train and actual station codes. No paid subscription was added. Yaanmitra returned nine usable options each for Delhi to Jaipur, Mumbai to Pune, and Delhi to Lucknow for 24 December. Delhi to Lucknow initially returned a transient HTTP 503. The observed fares were estimates.

Verification: 95 pytest cases passed. Streamlit startup, real Gemini extraction and recommendation with sample inventory, explicit simulated booking approval, and Streamlit rendering of Yaanmitra bus results were checked independently.

### Root-level project structure

Moved the six agent modules and their shared search helper to root-level `agents/`. Moved graph orchestration, state, models, provider and inventory adapters, travel tools, and supporting utilities into root-level `core/`. Updated application, test, and dataset builder imports. The core modules remain one directory below the project root, so existing relative dataset and environment paths still resolve. Baseline before migration was 95 passing tests.
After migration, all 95 tests passed. A fresh Streamlit process returned a healthy status. Real Gemini extraction and recommendation used sample inventory, exposed the agent trace, and issued a simulated reference only after explicit approval.

### Travel discovery homepage

Added an image-led entry page with destination cards, travel moods, and one-click access to the existing planner. The cards use native Streamlit callbacks, and Explore uses an in-page link. Handoffs preserve editable inputs and never submit a search. The Manali destination asks for a nearby Himachal Pradesh arrival city because the bundled index lacks the intended Manali entry. Photography is optimized locally and credited in the app. The graph, agents, and booking logic were left intact.
Checked the homepage in Chrome at desktop, tablet, and phone widths. Verified the Explore link, planner navigation, Jaipur prefill, and the beach mood handoff in the browser. Verified a real Gemini recommendation and pending approval from the new planner entry using sample inventory.

### Journey planner redesign

Replaced the plain planner header and fixed route suggestions with compact destination-aware photography and welcome copy. Reused the licensed homepage photos. Standard inputs update the scene as the user edits, while search still requires an explicit button press. The region selector, search modes, provider labels, and approval controls continue to use the existing flows. Verified the default and destination-themed planner in Chrome at desktop, tablet, and phone widths. Real Gemini with sample inventory rendered result cards and reached simulated booking approval.

### Stable planner theme and navigation

Set the cream canvas in the native Streamlit theme and removed page-dependent canvas overrides. Each homepage action now creates a new trip context. General entry clears the prior route, dates, region and search or booking results, while destination cards initialize their own arrival context. Edits inside the planner preserve other input fields. All 110 regression tests passed.

### Destination carousel and navigation

The discovery track includes Manali, Goa, Jaipur, Kerala, Udaipur, Varanasi, Kashmir, and Japan. Native overflow and scroll snapping support touch and trackpad scrolling, with lightweight arrow, keyboard, and mouse-drag handlers. The planner uses one stable page replacement container to prevent retained homepage content during navigation. Japan and Kashmir require a supported arrival city. Browsing does not submit a search. Four added Commons photos are resized locally, with source and license links in Photography credits.

### Navigation and image attribution

Moved detailed photo attribution to docs/IMAGE_CREDITS.md with an accessible footer link. Explore now scrolls without setting a URL fragment. Planner clicks clear any legacy fragment and reset the main scroll position, while the page slot is explicitly cleared when the view changes. The carousel retains its scrolling handlers and native destination buttons.

### Demonstrating the agent workflow

Use AI-assisted search with Sample inventory and a request such as "Compare flights and trains from Patna to Delhi on 25 December 2026 under 9000 INR." The Supervisor validates the extracted intent, requested workers invoke tools, and reducers combine the results before comparison. The recommendation is tied to a retrieved option ID. The expanded Behind your journey panel derives all six roles from the current trace and checkpoint. Unexecuted nodes appear as Skipped. A pending interrupt appears as Awaiting approval. No model reasoning text is shown.

Without a Gemini key, Sample search explicitly uses the deterministic parser. Configured Gemini extraction failures remain visible and stop dispatch. Recommendation failures retain the validated deterministic choice. Workers remain programmatic tool invocations. Checkpoints are in memory, and references represent simulated bookings. No real reservation or payment occurs. Provider failures and missing fares can limit comparison.

### Strict train fare validation

RailRadar schedules remain available, while the configured account returns PLAN_UPGRADE_REQUIRED for reservation fares. No alternative free provider has been verified to provide authorized, current train/date/class-specific fares. IRCTC API access uses partner arrangements. Yaanmitra documents stored and estimated data, so it is not used as a verified train fare substitute.

Numeric RailRadar quotes now require matching train, stations, journey date, class, quota, INR currency, positive finite totalFare, and a provider generation timestamp within two minutes. Incomplete responses show Fare unavailable. Fare calls bypass the successful-response cache. A five-minute account cooldown suppresses repeated subscription-restricted requests. Sample mode remains explicitly simulated. No live numeric fare has been verified with the configured account.

### Official railway booking

Train cards link to https://www.irctc.co.in/nget/train-search in a new tab. Expand Train details for booking and use Copy train details for the train, stations, date, and class reference. Live train booking is handed to IRCTC. Demo inventory retains explicit simulated approval. No train-specific deep link or fare estimate is generated.
