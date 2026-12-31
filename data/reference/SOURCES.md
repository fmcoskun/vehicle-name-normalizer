# Reference data sources

Written by `scripts/build_reference.py`; do not edit by hand.

| Source | Accessed | License | Used for |
|---|---|---|---|
| [NHTSA vPIC API](https://vpic.nhtsa.dot.gov/api/) | 2026-12-21 | US government data | Models sold in the US: cars, MPVs, trucks and buses |
| [Wikidata](https://www.wikidata.org/) | 2026-12-21 | CC0 | Models of other markets, production years |
| `manual.yaml`, `aliases.yaml`, `generations.csv` | | MIT (this repo) | Missing models, aliases, generation codes |

A model found in both sources lists both. Years come from Wikidata and are often missing; an empty year means unknown.

## Models per make

Manual only: Akia, MAN, Setra, Neoplan, Austin, Hitachi, Hidromek.

| Make | Models | NHTSA vPIC | Wikidata | Manual |
|---|---:|---:|---:|---:|
| Volkswagen | 162 | 40 | 142 | 0 |
| Ford | 370 | 144 | 266 | 3 |
| Toyota | 259 | 58 | 237 | 0 |
| Renault | 178 | 5 | 174 | 1 |
| Fiat | 193 | 10 | 190 | 1 |
| Hyundai | 119 | 38 | 107 | 4 |
| Mercedes-Benz | 160 | 55 | 131 | 2 |
| BMW | 114 | 44 | 94 | 0 |
| Audi | 102 | 56 | 88 | 0 |
| Peugeot | 99 | 4 | 98 | 1 |
| Opel | 73 | 5 | 70 | 0 |
| Honda | 118 | 23 | 114 | 1 |
| Chevrolet | 208 | 83 | 163 | 5 |
| Kia | 78 | 25 | 69 | 1 |
| Dacia | 24 | 0 | 24 | 0 |
| Alfa Romeo | 117 | 9 | 114 | 0 |
| Aston Martin | 45 | 18 | 45 | 0 |
| Bentley | 35 | 11 | 32 | 0 |
| Citroën | 99 | 0 | 98 | 1 |
| Cupra | 6 | 0 | 3 | 3 |
| DS | 11 | 0 | 9 | 2 |
| Ferrari | 158 | 65 | 122 | 0 |
| Iveco | 29 | 0 | 29 | 0 |
| Jaguar | 41 | 18 | 36 | 0 |
| Lamborghini | 62 | 10 | 60 | 0 |
| Lancia | 60 | 2 | 60 | 0 |
| Land Rover | 16 | 12 | 9 | 0 |
| Lotus | 60 | 19 | 54 | 0 |
| Maserati | 66 | 15 | 65 | 0 |
| Mini | 10 | 8 | 5 | 0 |
| Porsche | 63 | 15 | 60 | 0 |
| Rolls-Royce | 27 | 14 | 25 | 0 |
| Rover | 25 | 0 | 22 | 3 |
| Saab | 24 | 7 | 21 | 0 |
| Seat | 71 | 0 | 71 | 0 |
| Skoda | 101 | 0 | 101 | 0 |
| Smart | 10 | 2 | 9 | 0 |
| Volvo | 124 | 57 | 94 | 0 |
| Togg | 3 | 0 | 3 | 0 |
| Tofaş | 7 | 0 | 4 | 3 |
| Karsan | 8 | 1 | 4 | 3 |
| Otokar | 10 | 0 | 5 | 5 |
| BMC | 10 | 0 | 3 | 7 |
| Temsa | 14 | 3 | 7 | 5 |
| Akia | 1 | 0 | 0 | 1 |
| BYD | 85 | 21 | 67 | 0 |
| Chery | 43 | 0 | 40 | 3 |
| Daewoo | 7 | 5 | 2 | 0 |
| Daihatsu | 72 | 2 | 72 | 0 |
| Geely | 39 | 0 | 37 | 2 |
| Great Wall | 20 | 0 | 17 | 3 |
| Haval | 15 | 0 | 12 | 3 |
| Infiniti | 39 | 34 | 21 | 0 |
| Isuzu | 74 | 28 | 49 | 5 |
| Lexus | 33 | 18 | 33 | 0 |
| Mazda | 102 | 28 | 96 | 0 |
| MG | 22 | 0 | 15 | 7 |
| Mitsubishi | 112 | 30 | 97 | 3 |
| Nissan | 192 | 43 | 180 | 1 |
| Proton | 24 | 0 | 24 | 0 |
| SsangYong | 15 | 0 | 15 | 0 |
| Subaru | 59 | 26 | 47 | 0 |
| Suzuki | 69 | 18 | 63 | 0 |
| Tata | 40 | 0 | 39 | 1 |
| Cadillac | 86 | 31 | 84 | 0 |
| Chrysler | 64 | 35 | 50 | 0 |
| Dodge | 131 | 47 | 121 | 0 |
| GMC | 47 | 37 | 21 | 0 |
| Jeep | 31 | 24 | 19 | 0 |
| Lincoln | 31 | 17 | 30 | 0 |
| Ram | 14 | 11 | 5 | 0 |
| Tesla | 10 | 8 | 10 | 0 |
| Lada | 41 | 0 | 41 | 0 |
| MAN | 11 | 0 | 0 | 11 |
| Setra | 12 | 0 | 0 | 12 |
| Neoplan | 9 | 0 | 0 | 9 |
| Austin | 8 | 0 | 0 | 8 |
| Hitachi | 1 | 0 | 0 | 1 |
| Hidromek | 2 | 0 | 0 | 2 |
