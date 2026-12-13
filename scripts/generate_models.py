"""Generate Pydantic models and enums from the IBKR OpenAPI spec.

Dev tool, not part of the published SDK. See
docs/superpowers/specs/2026-12-13-unified-model-schema-design.md.
"""

import ast
import json
import keyword
import re
from dataclasses import dataclass
from pathlib import Path

ENUMS_PATH = Path(__file__).resolve().parent.parent / "ibkr" / "models" / "enums.py"

ENUM_BASES = {"StrEnum", "IntEnum", "IBKREnum", "IBKRIntEnum", "Enum"}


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


@dataclass(frozen=True, eq=False)
class EnumSet:
    values: tuple
    is_int: bool

    def _key(self) -> tuple:
        return (frozenset(self.values), self.is_int, len(self.values))

    def __hash__(self) -> int:
        return hash(self._key())

    def __eq__(self, other: object) -> bool:
        return isinstance(other, EnumSet) and self._key() == other._key()


def _walk_enums(node, parent: str, prop: str, found: list) -> None:
    if isinstance(node, dict):
        values = node.get("enum")
        if isinstance(values, list) and values:
            found.append((parent, prop, tuple(values)))
        for key, value in node.items():
            if key in {"properties"} and isinstance(value, dict):
                for name, sub in value.items():
                    _walk_enums(sub, parent, name, found)
            elif key in {"items", "additionalProperties"}:
                _walk_enums(value, parent, prop, found)
            elif key in {"allOf", "oneOf", "anyOf"} and isinstance(value, list):
                for sub in value:
                    _walk_enums(sub, parent, prop, found)
    elif isinstance(node, list):
        for sub in node:
            _walk_enums(sub, parent, prop, found)


def _seed_names() -> dict[EnumSet, str]:
    if not ENUMS_PATH.exists():
        return {}
    tree = ast.parse(ENUMS_PATH.read_text())
    seeds: dict[EnumSet, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(isinstance(b, ast.Name) and b.id in ENUM_BASES for b in node.bases):
            continue
        values = []
        for stmt in node.body:
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                try:
                    values.append(ast.literal_eval(stmt.value))
                except ValueError:
                    continue
        if not values:
            continue
        is_int = all(isinstance(v, int) and not isinstance(v, bool) for v in values)
        seeds.setdefault(EnumSet(tuple(values), is_int), node.name)
    return seeds


def collect_enum_sets(spec: dict) -> dict[EnumSet, str]:
    seeds = _seed_names()
    found: list = []
    for name in sorted(spec["components"]["schemas"]):
        _walk_enums(spec["components"]["schemas"][name], name, "", found)
    sets: dict[EnumSet, str] = {}
    for _, _, values in found:
        is_int = all(isinstance(v, int) and not isinstance(v, bool) for v in values)
        enum_set = EnumSet(values, is_int)
        if enum_set not in sets:
            sets[enum_set] = seeds.get(enum_set, "")
    return sets


def _name_candidates(spec: dict) -> dict[EnumSet, str]:
    found: list = []
    for name in sorted(spec["components"]["schemas"]):
        _walk_enums(spec["components"]["schemas"][name], name, "", found)
    candidates: dict[EnumSet, list[str]] = {}
    for parent, prop, values in found:
        is_int = all(isinstance(v, int) and not isinstance(v, bool) for v in values)
        enum_set = EnumSet(values, is_int)
        candidate = f"{pascal(prop)}Enum" if prop else f"{pascal(parent)}Enum"
        qualified = f"{pascal(parent)}{pascal(prop)}Enum"
        candidates.setdefault(enum_set, [candidate, qualified])
    shared: dict[str, int] = {}
    for options in candidates.values():
        shared[options[0]] = shared.get(options[0], 0) + 1
    return {
        enum_set: options[1] if shared[options[0]] > 1 else options[0]
        for enum_set, options in candidates.items()
    }


def assign_enum_names(
    sets: dict[EnumSet, str],
    seed: dict[EnumSet, str],
    property_names: dict[EnumSet, str],
) -> dict[EnumSet, str]:
    names: dict[EnumSet, str] = {}
    used: set[str] = set()
    for enum_set, seeded in sets.items():
        name = seeded or seed.get(enum_set) or property_names.get(enum_set) or "Enum"
        base = name
        suffix = 2
        while name in used:
            name = f"{base}{suffix}"
            suffix += 1
        used.add(name)
        names[enum_set] = name
    return names


BASE_CLASSES = '''class IBKREnum(StrEnum):
    """StrEnum that accepts values the spec does not enumerate."""

    @classmethod
    def _missing_(cls, value: object) -> "IBKREnum | None":
        if not isinstance(value, str):
            return None
        member = str.__new__(cls, value)
        member._name_ = value
        member._value_ = value
        cls._value2member_map_[value] = member
        return member


class IBKRIntEnum(IntEnum):
    """IntEnum that accepts values the spec does not enumerate."""

    @classmethod
    def _missing_(cls, value: object) -> "IBKRIntEnum | None":
        if not isinstance(value, int) or isinstance(value, bool):
            return None
        member = int.__new__(cls, value)
        member._name_ = str(value)
        member._value_ = value
        cls._value2member_map_[value] = member
        return member
'''


def _natural_key(name: str) -> tuple:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in re.split(r"(\d+)", name)
    )


def render_enums(
    sets: dict[EnumSet, str], names: dict[EnumSet, str] | None = None
) -> str:
    resolved = names or sets
    rendered: dict[str, str] = {}
    for enum_set, name in resolved.items():
        base = "IBKRIntEnum" if enum_set.is_int else "IBKREnum"
        taken: set[str] = set()
        members = []
        for value in enum_set.values:
            if enum_set.is_int:
                label = f"NEG_{abs(value)}" if value < 0 else f"V{value}"
                member = enum_member_name(label, taken)
            else:
                member = enum_member_name(value, taken)
            literal = str(value) if enum_set.is_int else json.dumps(value)
            noqa = "  # noqa: E741" if member in {"I", "O", "l"} else ""
            members.append(f"    {member} = {literal}{noqa}")
        rendered[name] = f"class {name}({base}):\n" + "\n".join(members) + "\n"
    exports = ["IBKREnum", "IBKRIntEnum", *rendered]
    body = "".join(f"\n\n{rendered[name]}" for name in sorted(rendered))
    all_names = ", ".join(
        json.dumps(name) for name in sorted(exports, key=_natural_key)
    )
    return (
        "# Generated by scripts/generate_models.py. Do not edit by hand.\n\n"
        "from enum import IntEnum, StrEnum\n\n"
        f"{BASE_CLASSES}"
        f"{body}\n\n__all__ = [{all_names}]\n"
    )


def write_enums(spec: dict, out: str) -> None:
    sets = collect_enum_sets(spec)
    names = assign_enum_names(sets, _seed_names(), _name_candidates(spec))
    Path(out).write_text(render_enums(sets, names))
