"""Generate Pydantic models and enums from the IBKR OpenAPI spec.

Dev tool, not part of the published SDK. See
docs/superpowers/specs/2026-12-13-unified-model-schema-design.md.
"""

import argparse
import ast
import json
import keyword
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

ENUMS_PATH = Path(__file__).resolve().parent.parent / "ibkr" / "models" / "enums.py"

ENUM_BASES = {"StrEnum", "IntEnum", "IBKREnum", "IBKRIntEnum", "Enum"}

# Hand-curated renames. Kept here so `--check` stays reproducible.
RENAMES = {
    "LiveOrdersResponseOrdersItem": "Order",
    "NotificationsItem": "NotificationItem",
}


def final_name(name: str) -> str:
    return RENAMES.get(name, name)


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


def normalize(path: str) -> None:
    """Apply the repo's ruff fixes so generated output is lint-clean."""
    ruff = shutil.which("ruff")
    if not ruff:
        return
    for args in (["check", "--fix", "--quiet"], ["format", "--quiet"]):
        subprocess.run([ruff, *args, path], check=False, capture_output=True)
    target = Path(path)
    lines = target.read_text().splitlines()
    patched = [
        line if len(line) <= 88 or "noqa" in line else f"{line}  # noqa: E501"
        for line in lines
    ]
    if patched != lines:
        target.write_text("\n".join(patched) + "\n")


def write_enums(spec: dict, out: str) -> None:
    sets = collect_enum_sets(spec)
    names = assign_enum_names(sets, _seed_names(), _name_candidates(spec))
    Path(out).write_text(render_enums(sets, names))
    normalize(out)


def _enum_items(spec: dict) -> list[tuple[dict, str, str, tuple]]:
    found: list[tuple[dict, str, str, tuple]] = []
    _collect_enum_nodes(spec, found)
    return found


def _collect_enum_nodes(spec: dict, found: list) -> None:
    for name in sorted(spec["components"]["schemas"]):
        _walk_nodes(spec["components"]["schemas"][name], name, "", found)


def _walk_nodes(node, parent: str, prop: str, found: list) -> None:
    if isinstance(node, dict):
        values = node.get("enum")
        if isinstance(values, list) and values:
            found.append((node, parent, prop, tuple(values)))
        props = node.get("properties")
        if isinstance(props, dict):
            for name, sub in props.items():
                _walk_nodes(sub, parent, name, found)
        for key in ("items", "additionalProperties"):
            if key in node:
                _walk_nodes(node[key], parent, prop, found)
        for key in ("allOf", "oneOf", "anyOf"):
            if isinstance(node.get(key), list):
                for sub in node[key]:
                    _walk_nodes(sub, parent, prop, found)


class RenderCtx:
    def __init__(self, spec: dict, all_optional: bool = False) -> None:
        self.spec = spec
        self.all_optional = all_optional
        self.models: dict[str, dict] = {}
        self.key_names: dict[str, str] = {}
        self.bases: dict[str, str] = {}
        self.extracted: set[str] = set()
        self.enums: dict[int, str] = {}
        self.used_enums: set[str] = set()
        self.deps: dict[str, set[str]] = {}
        self.current: str = ""
        self._extract_cache: dict[int, str] = {}

    def add_dep(self, name: str) -> None:
        if self.current and name in self.models:
            self.deps.setdefault(self.current, set()).add(name)

    def extract(self, node: dict, parent: str, prop: str) -> str:
        key = id(node)
        if key in self._extract_cache:
            return self._extract_cache[key]
        suffix = pascal(prop) if prop else "Item"
        name = f"{parent}{suffix}" if parent else suffix
        base = 2
        unique = final_name(name)
        while unique in self.models or unique in self.extracted:
            unique = f"{name}{base}"
            base += 1
        self._extract_cache[key] = unique
        self.extracted.add(unique)
        self.models[unique] = node
        self.bases.pop(unique, None)
        return unique


def _enum_lookup(ctx: RenderCtx) -> dict[int, str]:
    sets = collect_enum_sets(ctx.spec)
    names = assign_enum_names(sets, _seed_names(), _name_candidates(ctx.spec))
    lookup: dict[int, str] = {}
    for node, parent, prop, values in _enum_items(ctx.spec):
        enum_set = EnumSet(values, _is_int(values))
        if enum_set in names:
            lookup[id(node)] = names[enum_set]
    return lookup


def _is_int(values: tuple) -> bool:
    return all(isinstance(v, int) and not isinstance(v, bool) for v in values)


def _has_shape(branch: dict) -> bool:
    if "$ref" in branch or "enum" in branch or "properties" in branch:
        return True
    if "additionalProperties" in branch:
        return True
    return branch.get("type") not in (None, "object")


def _branch_properties(schema: dict) -> tuple[dict, set[str]]:
    """Properties and required names declared in allOf/oneOf/anyOf branches."""
    props: dict = {}
    required: set[str] = set()
    for key in ("allOf", "oneOf", "anyOf"):
        for branch in schema.get(key) or []:
            if "$ref" in branch:
                continue
            branch_props = branch.get("properties")
            if not isinstance(branch_props, dict) or not branch_props:
                continue
            props.update(branch_props)
            if key == "allOf":
                required.update(branch.get("required") or [])
    return props, required


def py_type(  # noqa: PLR0911, PLR0912
    schema: dict, ctx: RenderCtx, class_name: str, prop_name: str
) -> str:
    if "$ref" in schema:
        target = schema["$ref"].split("/")[-1]
        name = final_name(ctx.key_names.get(target, pascal(target)))
        ctx.add_dep(name)
        return name
    if id(schema) in ctx.enums:
        name = ctx.enums[id(schema)]
        ctx.used_enums.add(name)
        return name
    kind = schema.get("type")
    if kind == "array":
        items = schema.get("items") or {}
        item_prop = f"{prop_name}Item" if prop_name else "Item"
        return f"list[{py_type(items, ctx, class_name, item_prop)}]"
    if kind == "boolean":
        return "bool"
    if kind == "integer":
        return "int"
    if kind == "number":
        return "float"
    if kind == "string":
        return "str"
    all_of = schema.get("allOf")
    if isinstance(all_of, list):
        meaningful = [b for b in all_of if _has_shape(b)]
        if len(meaningful) == 1 and not schema.get("properties"):
            return py_type(meaningful[0], ctx, class_name, prop_name)
        props, required = _branch_properties(schema)
        props.update(schema.get("properties") or {})
        if props:
            merged = {
                "type": "object",
                "properties": props,
                "required": sorted(required),
            }
            name = ctx.extract(merged, class_name, prop_name)
            ctx.add_dep(name)
            return name
        types = [py_type(branch, ctx, class_name, prop_name) for branch in meaningful]
        return " | ".join(dict.fromkeys(types)) if types else "Any"
    props = schema.get("properties")
    if isinstance(props, dict) and props:
        merged_schema = schema
        branch_props, branch_required = _branch_properties(schema)
        if branch_props:
            merged_schema = {
                "type": "object",
                "properties": {**branch_props, **props},
                "required": sorted({*(schema.get("required") or []), *branch_required}),
            }
        name = ctx.extract(merged_schema, class_name, prop_name)
        ctx.add_dep(name)
        return name
    branches = schema.get("oneOf") or schema.get("anyOf")
    if isinstance(branches, list):
        types: list[str] = []
        for branch in branches:
            if set(branch) <= {"required"}:
                continue
            rendered = py_type(branch, ctx, class_name, prop_name)
            if rendered not in types:
                types.append(rendered)
        return " | ".join(types) if types else "Any"
    if kind == "object":
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict) and additional:
            value_prop = f"{prop_name}Value" if prop_name else "Value"
            return f"dict[str, {py_type(additional, ctx, class_name, value_prop)}]"
        return "dict[str, Any]"
    return "Any"


def _emit(name: str, type_str: str, tail: str) -> str:
    line = f"    {name}: {type_str}{tail}"
    if len(line) <= 88 and name not in {"l", "I", "O"}:
        return line
    if len(line) <= 84 and name in {"l", "I", "O"}:
        return f"{line}  # noqa: E741"
    wrapped = f"    {name}: (\n        {type_str}\n    ){tail}"
    if any(len(part) > 88 for part in wrapped.splitlines()):
        wrapped = f"{wrapped}  # noqa: E501"
    return wrapped


def _field_line(ctx: RenderCtx, prop: str, schema: dict, required: bool) -> str:
    name = snake(prop)
    alias = "" if name == prop else f', alias="{prop}"'
    type_str = py_type(schema, ctx, ctx.current, prop)
    if type_str.startswith("list["):
        return _emit(name, type_str, f" = Field(default_factory=list{alias})")
    if type_str.startswith("dict["):
        return _emit(name, type_str, f" = Field(default_factory=dict{alias})")
    if required and not ctx.all_optional:
        if alias:
            return _emit(name, type_str, f' = Field(alias="{prop}")')
        return _emit(name, type_str, "")
    if alias:
        return _emit(name, type_str, f" | None = Field(default=None{alias})")
    return _emit(name, type_str, " | None = None")


def model_names(spec: dict) -> dict[str, str]:
    """Map every schema key to the model/alias name the generator emits."""
    ctx = RenderCtx(spec)
    _prepare(ctx)
    return dict(ctx.key_names)


def _render_class(ctx: RenderCtx, name: str, schema: dict) -> str | None:
    base = ctx.bases.get(name)
    if base:
        ctx.add_dep(base)
    props, required = _branch_properties(schema)
    body_props = schema.get("properties")
    if isinstance(body_props, dict):
        props.update(body_props)
    if not props and base is None and schema.get("type") != "object":
        return None
    required.update(schema.get("required") or [])
    lines = []
    if base is None:
        lines.append('    model_config = {"populate_by_name": True}')
    for prop, sub in props.items():
        line = _field_line(ctx, prop, sub, prop in required)
        if lines:
            lines.append("")
        lines.append(line)
    head = f"class {name}({base}):" if base else f"class {name}(BaseModel):"
    if not lines:
        lines = ['    model_config = {"populate_by_name": True}']
    return head + "\n" + "\n".join(lines) + "\n"


def _render_alias(ctx: RenderCtx, name: str, schema: dict) -> str:
    type_str = py_type(schema, ctx, name, "")
    return f"{name}: TypeAlias = {type_str}\n"


def _prepare(ctx: RenderCtx) -> list[str]:
    schemas = ctx.spec["components"]["schemas"]
    for key in sorted(schemas):
        name = final_name(pascal(key))
        suffix = 2
        while name in ctx.models:
            name = f"{final_name(pascal(key))}{suffix}"
            suffix += 1
        ctx.key_names[key] = name
        ctx.models[name] = schemas[key]
    for key in sorted(schemas):
        name = ctx.key_names[key]
        all_of = schemas[key].get("allOf")
        if isinstance(all_of, list) and all_of and "$ref" in all_of[0]:
            base_key = all_of[0]["$ref"].split("/")[-1]
            base = ctx.key_names.get(base_key, pascal(base_key))
            if base != name:
                ctx.bases[name] = base
    return list(ctx.models)


def _topo_order(ctx: RenderCtx, names: list[str]) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        if name in seen:
            return
        seen.add(name)
        for dep in sorted(ctx.deps.get(name, ())):
            if dep != name:
                visit(dep)
        order.append(name)

    for name in sorted(names):
        visit(name)
    return order


def render_models(spec: dict, all_optional: bool = False) -> str:
    ctx = RenderCtx(spec, all_optional)
    ctx.enums = _enum_lookup(ctx)
    _prepare(ctx)
    bodies: dict[str, str] = {}
    while True:
        pending = [name for name in ctx.models if name not in bodies]
        if not pending:
            break
        for name in pending:
            ctx.current = name
            schema = ctx.models[name]
            if isinstance(schema.get("allOf"), list) and not schema.get("properties"):
                body = _render_class(ctx, name, schema)
                body = body or _render_alias(ctx, name, schema)
            elif isinstance(schema.get("properties"), dict) or (
                schema.get("type") == "object"
                and "additionalProperties" not in schema
                and not schema.get("enum")
            ):
                body = _render_class(ctx, name, schema) or _render_alias(
                    ctx, name, schema
                )
            else:
                body = _render_alias(ctx, name, schema)
            bodies[name] = body
    ordered = _topo_order(ctx, list(bodies))
    rendered = "".join(f"\n\n{bodies[name]}" for name in ordered)
    imports = ", ".join(sorted(ctx.used_enums))
    enum_import = (
        f"\nfrom ibkr.models.enums import (\n    {imports},\n)\n" if imports else ""
    )
    exports = ", ".join(json.dumps(name) for name in sorted(bodies, key=_natural_key))
    return (
        "# Generated by scripts/generate_models.py. Do not edit by hand.\n"
        "from __future__ import annotations\n\n"
        "from typing import Any, TypeAlias\n\n"
        "from pydantic import BaseModel, Field\n"
        f"{enum_import}"
        f"{rendered}\n\n__all__ = [{exports}]\n"
    )


def write_schema(spec: dict, out: str, all_optional: bool = False) -> None:
    Path(out).write_text(render_models(spec, all_optional))
    normalize(out)


def collect_inline_shapes(spec: dict) -> dict[str, dict]:
    shapes: dict[str, dict] = {}
    for path in sorted(spec.get("paths") or {}):
        for method in sorted(spec["paths"][path], key=str):
            method_name = str(method)
            operation = spec["paths"][path][method]
            if not isinstance(operation, dict):
                continue
            for code in sorted(operation.get("responses") or {}, key=str):
                if not str(code).startswith("2"):
                    continue
                for media in (
                    operation["responses"][code].get("content") or {}
                ).values():
                    schema = media.get("schema") or {}
                    if "$ref" in schema:
                        continue
                    if not _needs_model(schema):
                        continue
                    name = pascal(
                        operation.get("operationId")
                        or f"{method} {path.replace('/', ' ')}"
                    )
                    if name in shapes:
                        name = f"{name}{pascal(method_name)}"
                    shapes[name] = schema
    return shapes


def _needs_model(schema: dict) -> bool:
    if isinstance(schema.get("properties"), dict) and schema["properties"]:
        return True
    items = schema.get("items")
    return (
        schema.get("type") == "array"
        and isinstance(items, dict)
        and "$ref" not in items
        and isinstance(items.get("properties"), dict)
        and bool(items["properties"])
    )


def merged_spec(spec: dict) -> dict:
    merged = json.loads(json.dumps(spec))
    for name, schema in collect_inline_shapes(spec).items():
        merged["components"]["schemas"].setdefault(name, schema)
    return merged


def _render_pair(spec_path: str, all_optional: bool) -> tuple[str, str]:
    merged = merged_spec(load_spec(spec_path))
    sets = collect_enum_sets(merged)
    names = assign_enum_names(sets, _seed_names(), _name_candidates(merged))
    return render_enums(sets, names), render_models(merged, all_optional)


def _normalized_copy(text: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as handle:
        handle.write(text)
        temp = handle.name
    try:
        normalize(temp)
        return Path(temp).read_text()
    finally:
        Path(temp).unlink(missing_ok=True)


def write_all(
    spec_path: str,
    enums_out: str,
    schema_out: str,
    all_optional: bool = False,
) -> None:
    enums_text, schema_text = _render_pair(spec_path, all_optional)
    Path(enums_out).write_text(enums_text)
    normalize(enums_out)
    Path(schema_out).write_text(schema_text)
    normalize(schema_out)


def check_all(
    spec_path: str,
    enums_out: str,
    schema_out: str,
    all_optional: bool = False,
) -> bool:
    enums_text, schema_text = _render_pair(spec_path, all_optional)
    return _normalized_copy(enums_text) == Path(enums_out).read_text() and (
        _normalized_copy(schema_text) == Path(schema_out).read_text()
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", default="swagger.json")
    parser.add_argument("--enums-out", default="ibkr/models/enums.py")
    parser.add_argument("--schema-out", default="ibkr/models/schema.py")
    parser.add_argument("--all-optional", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        ok = check_all(args.spec, args.enums_out, args.schema_out, args.all_optional)
        print("models up to date" if ok else "models out of date")
        return 0 if ok else 1
    write_all(args.spec, args.enums_out, args.schema_out, args.all_optional)
    print(f"wrote {args.enums_out} and {args.schema_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
