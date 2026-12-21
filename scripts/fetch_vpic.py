"""Download the models of the configured makes from the NHTSA vPIC API into cache/vpic/.

Run scripts/build_reference.py afterwards to write the CSV files.
"""

import argparse

from common import CACHE_DIR, fetch_json, load_makes

API = "https://vpic.nhtsa.dot.gov/api/vehicles"
VEHICLE_TYPES = ("car", "mpv", "truck", "bus")  # leaves out trailers and motorcycles
PAUSE = 0.5


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="ignore cached responses")
    refresh = parser.parse_args().refresh
    folder = CACHE_DIR / "vpic"
    makes = load_makes()
    for vehicle_type in VEHICLE_TYPES:
        url = f"{API}/GetMakesForVehicleType/{vehicle_type}"
        data = fetch_json(
            url, {"format": "json"}, folder / f"makes_{vehicle_type}.json", PAUSE, refresh
        )
        available = {row["MakeName"].casefold() for row in data["Results"]}
        for make in makes:
            if make.casefold() not in available:
                continue
            url = f"{API}/GetModelsForMakeYear/make/{make}/vehicletype/{vehicle_type}"
            cache_file = folder / f"models_{make}_{vehicle_type}.json"
            data = fetch_json(url, {"format": "json"}, cache_file, PAUSE, refresh)
            print(f"{make} ({vehicle_type}): {data['Count']}", flush=True)


if __name__ == "__main__":
    main()
