"""Match observed hardware facts to documented profiles; never grant write permission."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("model_label", "soc", "wifi", "flash_bytes", "ram_bytes")
TEXT_FIELDS = ("model_label", "pcb_label", "soc", "wifi")
BYTE_FIELDS = ("flash_bytes", "ram_bytes")


def normalize(evidence):
    if not isinstance(evidence, dict):
        raise ValueError("evidence must be an object")
    if set(evidence) - set(TEXT_FIELDS + BYTE_FIELDS):
        raise ValueError("unknown evidence fields")
    result = {}
    for key in TEXT_FIELDS + BYTE_FIELDS:
        value = evidence.get(key)
        if value is None:
            result[key] = None
        elif key in TEXT_FIELDS:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{key} must be a nonempty string or null")
            result[key] = value.strip().upper()
        else:
            if type(value) is not int or value <= 0:
                raise ValueError(f"{key} must be a positive integer byte count or null")
            result[key] = value
    return result


def identify(evidence, catalog):
    obs = normalize(evidence)
    # PCB labels shared across models are deliberately never identity evidence.
    missing = [f for f in FIELDS if obs[f] is None]
    candidates = []
    excluded = {}
    for profile in catalog["profiles"]:
        expected = {
            "model_label": [profile["model"]],
            "soc": profile["soc"],
            "wifi": profile["wifi"],
            "flash_bytes": [profile["flash_bytes"]],
            "ram_bytes": [profile["ram_bytes"]],
        }
        mismatch = [f for f in FIELDS if obs[f] is not None and obs[f] not in expected[f]]
        if mismatch:
            excluded[profile["id"]] = mismatch
        else:
            candidates.append(profile["id"])
    if not candidates:
        state = "conflict_or_unknown_variant"
    elif len(candidates) > 1:
        state = "ambiguous"
    elif missing:
        state = "partial_match"
    else:
        state = "documented_profile_match"
    return {
        "state": state,
        "candidate_profiles": candidates,
        "excluded_profiles": excluded,
        "missing_observations": missing,
        "profile_match": not missing and len(candidates) == 1,
        "board_verified": False,
        "flash_allowed": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, nargs="?", default=ROOT / "hardware/observed_board.json")
    args = parser.parse_args(argv)
    try:
        evidence = json.loads(args.evidence.read_text())
        catalog = json.loads((ROOT / "hardware/board_profiles.json").read_text())
        result = identify(evidence, catalog)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["state"] != "conflict_or_unknown_variant" else 1


if __name__ == "__main__":
    raise SystemExit(main())
