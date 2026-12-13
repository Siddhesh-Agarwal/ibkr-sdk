"""Generate Pydantic models and enums from the IBKR OpenAPI spec.

Dev tool, not part of the published SDK. See
docs/superpowers/specs/2026-12-13-unified-model-schema-design.md.
"""

import json
import keyword
import re


def load_spec(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def pascal(name: str) -> str:
    tokens = [t for t in re.split(r"[^0-9A-Za-z]+", name) if t]
    return "".join(t[0].upper() + t[1:] for t in tokens)


def snake(name: str) -> str:
    out = re.sub(r"[^0-9A-Za-z]+", "_", name)
    out = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", out).lower()
    out = re.sub(r"_+", "_", out).strip("_")
    if not out or out[0].isdigit():
        out = f"field_{out}"
    if keyword.iskeyword(out):
        out = f"{out}_"
    return out


def enum_member_name(value: str, taken: set[str]) -> str:
    name = re.sub(r"[^0-9A-Za-z]+", "_", value).strip("_").upper()
    if not name:
        name = "EMPTY"
    elif name[0].isdigit():
        name = f"V{name}"
    base = name
    suffix = 2
    while name in taken:
        name = f"{base}_{suffix}"
        suffix += 1
    taken.add(name)
    return name
