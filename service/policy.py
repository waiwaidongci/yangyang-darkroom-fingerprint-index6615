"""Find physical negatives through contiguous, masked crop fingerprints."""
from fractions import Fraction
import re


HEX = re.compile(r"[0-9a-fA-F]{16}\Z")
KEY = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}\Z")
FULL_MASK = "ffffffffffffffff"


def _key(value, field):
    if not isinstance(value, str) or KEY.fullmatch(value) is None:
        raise ValueError(f"invalid {field}")
    return value


def _integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be an integer between {minimum} and {maximum}")
    return value


def _hex(value, field):
    if not isinstance(value, str) or HEX.fullmatch(value) is None:
        raise ValueError(f"{field} must contain sixteen hexadecimal characters")
    return value.lower()


def _tiles(values, limit):
    if not isinstance(values, list) or not 2 <= len(values) <= limit:
        raise ValueError(f"tiles must contain 2 to {limit} contiguous fingerprints")
    result = []
    for tile in values:
        if not isinstance(tile, dict):
            raise ValueError("invalid fingerprint tile")
        digest = _hex(tile.get("hash"), "hash")
        reliable = _hex(tile.get("mask", FULL_MASK), "mask")
        result.append({"hash": digest, "mask": reliable})
    return result


def validate(row):
    file = _key(row.get("scan_file"), "scan file")
    if not file.endswith((".tif", ".tiff")):
        raise ValueError("scan file must be a TIFF source label")
    return {
        "id": _key(row.get("id"), "id"),
        "roll": _key(row.get("roll"), "roll"),
        "frame": _integer(row.get("frame"), "frame", 1, 256),
        "revision": _integer(row.get("revision"), "revision", 1, 999),
        "scan_file": file,
        "tiles": _tiles(row.get("tiles"), 40),
    }


def query(body):
    roll = body.get("roll")
    frame_hint = body.get("frame_hint")
    frame_tolerance = _integer(body.get("frame_tolerance", 0), "frame_tolerance", 0, 6)
    if frame_hint is not None:
        if roll is None:
            raise ValueError("frame_hint requires an explicit roll")
        frame_hint = _integer(frame_hint, "frame_hint", 1, 256)
    elif frame_tolerance:
        raise ValueError("frame_tolerance requires frame_hint")
    allow_reverse = body.get("allow_reverse", False)
    if type(allow_reverse) is not bool:
        raise ValueError("allow_reverse must be a boolean")
    return {
        "tiles": _tiles(body.get("tiles"), 12),
        "roll": _key(roll, "roll") if roll is not None else None,
        "frame_hint": frame_hint,
        "frame_tolerance": frame_tolerance,
        "visible_bits": _integer(body.get("visible_bits", 48), "visible_bits", 16, 64),
        "max_error_percent": _integer(body.get("max_error_percent", 12), "max_error_percent", 0, 35),
        "allow_reverse": allow_reverse,
    }


def _score(reference, crop, min_bits, max_error):
    flips = 0
    compared = 0
    for recorded, observed in zip(reference, crop):
        joint_mask = int(recorded["mask"], 16) & int(observed["mask"], 16)
        available = joint_mask.bit_count()
        if available < min_bits:
            return None
        delta = int(recorded["hash"], 16) ^ int(observed["hash"], 16)
        errors = (delta & joint_mask).bit_count()
        if 100 * errors > max_error * available:
            return None
        flips += errors
        compared += available
    return flips, compared


def _windows(row, request):
    crop = request["tiles"]
    length = len(crop)
    for start in range(len(row["tiles"]) - length + 1):
        forward = row["tiles"][start:start + length]
        directions = [("forward", forward)]
        if request["allow_reverse"]:
            directions.append(("reverse", list(reversed(forward))))
        for direction, reference in directions:
            match = _score(reference, crop, request["visible_bits"], request["max_error_percent"])
            if match is None:
                continue
            flips, compared = match
            similarity = (Fraction(flips, compared), -compared)
            evidence = {"offset": start, "direction": direction, "flipped_bits": flips,
                        "compared_bits": compared, "tiles": length}
            yield similarity, evidence


def _shortlist(rows, request):
    frames = {}
    for row in rows:
        if request["roll"] is not None and request["roll"] != row["roll"]:
            continue
        hint = request["frame_hint"]
        if hint is not None and abs(row["frame"] - hint) > request["frame_tolerance"]:
            continue
        match = min(_windows(row, request), default=None,
                    key=lambda entry: (entry[0], entry[1]["offset"], entry[1]["direction"]))
        if match is None:
            continue
        physical = (row["roll"], row["frame"])
        score, evidence = match
        entry = (score, -row["revision"], row["id"], row, evidence)
        if physical not in frames or entry[:3] < frames[physical][:3]:
            frames[physical] = entry
    if not frames:
        return []
    top = min(item[0] for item in frames.values())
    return [entry for _, entry in sorted(frames.items()) if entry[0] == top]


def decide(rows, request):
    options = _shortlist(rows, request)
    matches = [{"scan": row["scan_file"], "roll": row["roll"], "frame": row["frame"],
                "revision": row["revision"], **evidence} for _, _, _, row, evidence in options]
    return {
        "verification": "located" if len(matches) == 1 else "ambiguous" if matches else "unmatched",
        "scan": matches[0]["scan"] if len(matches) == 1 else None,
        "matches": matches,
        "used": [identifier for _, _, identifier, _, _ in options],
    }
