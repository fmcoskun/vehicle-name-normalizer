"""Download the vehicle models of the configured makes from Wikidata into cache/wikidata/.

Run scripts/build_reference.py afterwards to write the CSV files.
"""

import argparse

from common import CACHE_DIR, fetch_json, load_makes, load_yaml

ENDPOINT = "https://query.wikidata.org/sparql"
PAUSE = 2.0

# Car model, car model series, truck model, bus model, vehicle model, vehicle family,
# light commercial vehicle, van.
MODEL_TYPES = "Q3231690 Q59773381 Q21546143 Q23039057 Q29048322 Q22999537 Q2666883 Q193468".split()

# P176 manufacturer, P1716 brand. Start: P571 inception, P580 start time, P729 service entry.
# End: P2669 discontinued, P576 dissolved, P582 end time, P730 service retirement.
# One row per label or date, in this fixed order: anything smarter makes the server time out.
QUERY = """
SELECT ?item ?label ?property ?date WHERE {
  hint:Query hint:optimizer "None" .
  VALUES ?make { %(makes)s }
  { ?item wdt:P176 ?make } UNION { ?item wdt:P1716 ?make }
  ?item wdt:P31 ?type . FILTER(?type IN (%(types)s))
  { ?item rdfs:label ?label . FILTER(LANG(?label) IN ("en", "mul", "tr", "de")) }
  UNION
  { VALUES ?property { wdt:P571 wdt:P580 wdt:P729 wdt:P2669 wdt:P576 wdt:P582 wdt:P730 }
    ?item ?property ?date }
}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="ignore cached responses")
    refresh = parser.parse_args().refresh
    ids = load_yaml("source_ids.yaml")["wikidata"]
    types = ", ".join(f"wd:{type_id}" for type_id in MODEL_TYPES)
    for make in load_makes():
        if make not in ids:
            print(f"{make}: no Wikidata id in source_ids.yaml, skipped", flush=True)
            continue
        query = QUERY % {"makes": " ".join(f"wd:{i}" for i in ids[make]), "types": types}
        cache_file = CACHE_DIR / "wikidata" / f"{make}.json"
        params = {"query": query, "format": "json"}
        data = fetch_json(ENDPOINT, params, cache_file, PAUSE, refresh)
        print(f"{make}: {len(data['results']['bindings'])} rows", flush=True)


if __name__ == "__main__":
    main()
