# Place data: credits and licences

Used only to look up the city and state of a saved location. The map is never displayed.

| File | Source | Licence | What we changed |
|---|---|---|---|
| `states.bin` | [State borders by the DataMeet India community](https://projects.datameet.org/maps/states/), through [geoBoundaries](https://www.geoboundaries.org) (IND ADM1, gbOpen) | [CC BY 2.5 IN](https://creativecommons.org/licenses/by/2.5/in/) | Rounded to 0.0001 degree, compressed, two names written in full |
| `towns.tsv` | [GeoNames](https://www.geonames.org), India, 24 December 2026 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Only towns with a known population of 500 or more; some wrong populations and old names corrected; the state is taken from the map above |

geoBoundaries: Runfola, D. et al. (2020), *geoBoundaries: A global database of political administrative boundaries*, PLoS ONE 15(4).

The state map is a community map, not an official one. The files are made by `field_tools/make_places.py`.
