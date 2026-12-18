# Data sources

`cities.csv.gz` is derived from [GeoNames](https://www.geonames.org/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The snapshot was downloaded on 18 December 2026. Raahi filters the GeoNames `cities500.zip` dataset by population and feature type, joins country and first-level region names, and stores selected columns in compressed CSV. The snapshot contains 36,343 populated places, with a lower population cutoff for India. It does not contain airports, trip schedules, fares, or availability.

To regenerate, download [cities500.zip](https://download.geonames.org/export/dump/cities500.zip), [countryInfo.txt](https://download.geonames.org/export/dump/countryInfo.txt), and [admin1CodesASCII.txt](https://download.geonames.org/export/dump/admin1CodesASCII.txt) into one folder, then run `python scripts/build_city_index.py <download-folder>` from the repository root.

`flights.json`, `trains.json`, and `buses.json` contain synthetic schedule and fare fixtures for nine route directions in India. `sample_flight_profiles.json` describes synthetic weekday schedules, fare multipliers, and minimum simulated inventory for worldwide flight examples. These sources contain no live ticket inventory.
