"""Embarque la dernière publication du registre national des gels des avoirs."""

import urllib.request
from pathlib import Path

URL = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-fichier-json"
OUT = Path(__file__).resolve().parents[1] / "data" / "enrichi" / "gels_avoirs.json"


def main() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "hackathon-equipe1/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"{len(data) / 1e6:.1f} Mo -> {OUT}")


if __name__ == "__main__":
    main()
