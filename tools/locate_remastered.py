"""Locate Tachyon Remastered ship references without modifying the checkout."""

import argparse
import json
import os
from pathlib import Path
import sys
from typing import NamedTuple


REPO_ROOT = Path(__file__).resolve().parents[1]


class Ship(NamedTuple):
    id: int
    name: str
    slug: str
    pak: str
    faction: str


# Ship IDs are the inventory indices in tools/glide/pillars.h, not pillars[] indices.
SHIP_MANIFEST = (
    Ship(0, "Orion", "kite", "ORN_VC.PAK", "GalSpan"),
    Ship(1, "Mako", "sable", "WASPCPIT.PAK", "Mercenary"),
    Ship(2, "Phoenix", "phoenix", "PHOXCPIT.PAK", "GalSpan"),
    Ship(3, "Mace", "mace", "MACECPIT.PAK", "Bora"),
    Ship(4, "Warhammer", "warhammer", "WHCPIT.PAK", "Bora"),
    Ship(5, "Poseidon", "poseidon", "CLAW_VC.PAK", "GalSpan"),
    Ship(6, "Pegasus", "pegasus", "BL_CPIT.PAK", "GalSpan"),
    Ship(7, "Archangel", "archangel", "PEGAS_VC.PAK", "GalSpan"),
    Ship(8, "Cutlass", "cutlass", "CUT_CAN.PAK", "Bora"),
    Ship(9, "Battleaxe", "battleaxe", "MHCPIT.PAK", "Bora"),
    Ship(10, "Claymore", "claymore", "SCB_C.PAK", "Bora"),
)


def find_remastered_root() -> Path:
    """Return the first checkout containing assets/studies, or raise FileNotFoundError."""
    override = os.environ.get("TACHYON_REMASTERED_ROOT")
    sibling = REPO_ROOT.parent / "tachyon-remastered"
    candidates = [Path(override).expanduser(), sibling] if override else [sibling]
    for path in candidates:
        if (path / "assets/studies").is_dir():
            return path.resolve()

    config = REPO_ROOT / ".vr-config.json"
    if config.is_file():
        values = json.loads(config.read_text(encoding="utf-8-sig"))
        key = "tachyon_remastered_root"
        if not isinstance(values, dict) or not isinstance(values.get(key), str) or not values[key]:
            raise ValueError(f"{config} must contain a non-empty string for {key}")
        path = REPO_ROOT / Path(values[key]).expanduser()
        if (path / "assets/studies").is_dir():
            return path.resolve()
    raise FileNotFoundError(
        "Cannot find assets/studies. Set TACHYON_REMASTERED_ROOT to the Remastered checkout."
    )


def get_ship_refs(ship_id_or_slug: int | str, root: Path | None = None) -> dict:
    """Return ship metadata, absolute Path objects, and any missing references."""
    key = str(ship_id_or_slug).casefold()
    for ship in SHIP_MANIFEST:
        if key in (str(ship.id), ship.slug, ship.name.casefold()):
            break
    else:
        raise ValueError(f"Unknown ship {ship_id_or_slug!r}. Use an ID from 0 to 10 or a slug.")

    root = root.resolve() if root is not None else find_remastered_root()
    studies = root / "assets/studies"
    exterior = studies / ship.slug / "r01"
    cabin = studies / "cabin/r01" if ship.id == 0 else exterior / "cabin"
    paths = {
        "cabin_blend": cabin / "source.blend",
        "exterior_dir": exterior,
        "art_json": root / "art" / f"{ship.slug}.json",
    }
    missing = [
        name for name, path in paths.items()
        if not (path.is_dir() if name == "exterior_dir" else path.is_file())
    ]
    return {**ship._asdict(), **paths, "ok": not missing, "missing": missing}


def verify_all_ships(root: Path | None = None) -> list[dict]:
    """Return one checked reference record per ship in inventory order."""
    root = root or find_remastered_root()
    return [get_ship_refs(ship.id, root) for ship in SHIP_MANIFEST]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ship", help="limit output to a slug or inventory ID")
    parser.add_argument("--verify", action="store_true", help="fail if any reference is missing")
    parser.add_argument("--json", action="store_true", help="emit root and ship records as JSON")
    args = parser.parse_args()
    try:
        root = find_remastered_root()
        ships = verify_all_ships(root) if args.ship is None else [get_ship_refs(args.ship, root)]
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"root": root, "ships": ships}, default=str, indent=2))
    else:
        print(root)
        if args.verify or args.ship:
            for ship in ships:
                status = "OK" if ship["ok"] else "MISSING"
                label = f"{ship['id']:2} {ship['name']} ({ship['slug']}) {status}"
                if not args.ship and ship["ok"]:
                    print(f"{label}  cabin .blend  exterior r01/  art/{ship['slug']}.json")
                    continue
                print(label)
                for name in ("cabin_blend", "exterior_dir", "art_json"):
                    status = "MISSING" if name in ship["missing"] else "OK"
                    print(f"   {status} {ship[name].relative_to(root).as_posix()}")
    return int(args.verify and any(not ship["ok"] for ship in ships))


if __name__ == "__main__":
    sys.exit(main())
