from pathlib import Path

import pytest

import ibkr.models.schema as models
from scripts.generate_models import (
    EnumSet,
    collect_enum_sets,
    collect_inline_shapes,
    enum_member_name,
    load_spec,
    merged_spec,
    model_names,
    pascal,
    render_enums,
    render_models,
    snake,
)

SPEC = Path(__file__).resolve().parents[1] / "swagger.json"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("liveOrdersResponse", "LiveOrdersResponse"),
        ("getAccountsInModel", "GetAccountsInModel"),
        ("all-conids", "AllConids"),
        ("accountAttributes", "AccountAttributes"),
    ],
)
def test_pascal(raw, expected):
    assert pascal(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("orderId", "order_id"),
        ("PrepaidCrypto-P", "prepaid_crypto_p"),
        ("accruedcash-c", "accruedcash_c"),
        ("SMA", "sma"),
        ("from", "from_"),
        ("6509", "field_6509"),
        ("_updated", "updated"),
        ("MD_Field", "md_field"),
    ],
)
def test_snake(raw, expected):
    assert snake(raw) == expected


def test_snake_is_deterministic_and_unique_per_class():
    keys = ["accruedcash-c", "accruedcash_s"]
    assert len({snake(k) for k in keys}) == 2


def test_enum_member_name_slugs_values():
    taken: set[str] = set()
    for raw, expected in [
        ("SOW-IND-Allowance", "SOW_IND_ALLOWANCE"),
        ("Mr.", "MR"),
        ("Mobile (work)", "MOBILE_WORK"),
        ("NonUS_NationalId", "NONUS_NATIONALID"),
    ]:
        assert enum_member_name(raw, taken) == expected


def test_enum_member_name_disambiguates_collisions():
    assert enum_member_name("BROKERDEALER", set()) == "BROKERDEALER"
    assert enum_member_name("BROKER_DEALER", set()) == "BROKER_DEALER"
    assert enum_member_name("BROKER_DEALER", {"BROKERDEALER", "BROKER_DEALER"}) == (
        "BROKER_DEALER_2"
    )


def test_load_spec_reads_schema_keys():
    spec = load_spec("swagger.json")
    assert len(spec["components"]["schemas"]) == 453


def test_collect_dedupes_identical_value_sets():
    spec = {
        "components": {
            "schemas": {
                "a": {"properties": {"status": {"type": "string", "enum": ["X", "Y"]}}},
                "b": {"properties": {"state": {"type": "string", "enum": ["Y", "X"]}}},
                "c": {"properties": {"kind": {"type": "string", "enum": ["X"]}}},
            }
        }
    }
    sets = collect_enum_sets(spec)
    assert len(sets) == 2
    assert any(s.is_int for s in sets) is False


def test_collect_marks_integer_sets():
    spec = {
        "components": {
            "schemas": {
                "a": {
                    "properties": {"alertActive": {"type": "integer", "enum": [1, 0]}}
                }
            }
        }
    }
    assert next(iter(collect_enum_sets(spec))).is_int is True


def test_collect_keeps_every_value_of_a_permissive_set():
    spec = {
        "components": {
            "schemas": {
                "a": {
                    "properties": {
                        "gender": {
                            "type": "string",
                            "enum": ["M", "F", "Male", "Female"],
                        }
                    }
                }
            }
        }
    }
    values = next(iter(collect_enum_sets(spec))).values
    assert values == ("M", "F", "Male", "Female")


def test_render_enums_emits_permissive_bases():
    sets = {EnumSet(("X", "Y"), False): "KindEnum", EnumSet((1, 0), True): "FlagEnum"}
    rendered = render_enums(sets)
    assert "class IBKREnum(StrEnum):" in rendered
    assert "class IBKRIntEnum(IntEnum):" in rendered
    assert "class KindEnum(IBKREnum):" in rendered
    assert "class FlagEnum(IBKRIntEnum):" in rendered
    assert 'X = "X"' in rendered


def test_non_object_schemas_become_type_aliases():
    spec = {
        "components": {
            "schemas": {
                "thing": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"conid": {"type": "integer"}},
                    },
                },
                "ledger": {
                    "type": "object",
                    "additionalProperties": {
                        "type": "object",
                        "properties": {"cashbalance": {"type": "number"}},
                    },
                },
                "either": {"oneOf": [{"$ref": "#/components/schemas/thing"}]},
            }
        }
    }
    out = render_models(spec)
    assert "Thing: TypeAlias = list[ThingItem]" in out
    assert "class ThingItem(BaseModel):" in out
    assert "Ledger: TypeAlias = dict[str, LedgerValue]" in out
    assert "class LedgerValue(BaseModel):" in out
    assert "Either: TypeAlias = Thing" in out


def test_inline_property_objects_are_extracted():
    spec = {
        "components": {
            "schemas": {
                "parent": {
                    "properties": {
                        "orders": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"orderId": {"type": "integer"}},
                            },
                        }
                    }
                }
            }
        }
    }
    out = render_models(spec)
    assert "class ParentOrdersItem(BaseModel):" in out
    assert "orders: list[ParentOrdersItem]" in out


def test_all_of_with_leading_ref_becomes_inheritance():
    spec = {
        "components": {
            "schemas": {
                "base": {"properties": {"gender": {"type": "string"}}},
                "child": {
                    "allOf": [
                        {"$ref": "#/components/schemas/base"},
                        {"properties": {"w9": {"type": "string"}}},
                    ]
                },
            }
        }
    }
    out = render_models(spec)
    assert "class Child(Base):" in out


def test_required_only_branches_are_ignored():
    spec = {
        "components": {
            "schemas": {
                "snap": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"conid": {"type": "integer"}},
                        "anyOf": [{"required": ["conid"]}],
                    },
                },
            }
        }
    }
    out = render_models(spec)
    assert "conid: int | None = None" in out


def test_inline_shapes_named_from_operation_id():
    spec = {
        "paths": {
            "/v1/api/fa/model/accounts-details": {
                "post": {
                    "operationId": "getAccountsInModel",
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "properties": {"model": {"type": "string"}}
                                    }
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {"schemas": {}},
    }
    shapes = collect_inline_shapes(spec)
    assert "GetAccountsInModel" in shapes


def test_inline_refs_are_skipped():
    spec = {
        "paths": {
            "/x": {
                "get": {
                    "operationId": "getX",
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/thing"}
                                }
                            }
                        }
                    },
                }
            }
        },
        "components": {"schemas": {"thing": {"properties": {}}}},
    }
    assert collect_inline_shapes(spec) == {}


def test_swagger_check_covers_every_path_response():
    shapes = collect_inline_shapes(load_spec("swagger.json"))
    assert len(shapes) == 25
    assert {"GetAccountsInModel", "GetConidsByExchange", "PostNewWatchlist"} <= set(
        shapes
    )


def test_all_of_sibling_branch_properties_are_merged():
    spec = {
        "components": {
            "schemas": {
                "base": {"properties": {"gender": {"type": "string"}}},
                "child": {
                    "allOf": [
                        {"$ref": "#/components/schemas/base"},
                        {"properties": {"w9": {"type": "string"}}},
                    ]
                },
            }
        }
    }
    out = render_models(spec)
    assert "class Child(Base):" in out
    assert "w9: str | None = None" in out


def test_property_level_all_of_resolves_to_the_referenced_model():
    spec = {
        "components": {
            "schemas": {
                "result": {"properties": {"status": {"type": "string"}}},
                "response": {
                    "properties": {
                        "instructionResult": {
                            "allOf": [{"$ref": "#/components/schemas/result"}]
                        }
                    }
                },
            }
        }
    }
    out = render_models(spec)
    assert (
        "instruction_result: Result | None = Field(default=None, "
        'alias="instructionResult")' in out
    )


def test_one_of_branch_properties_survive():
    spec = {
        "components": {
            "schemas": {
                "instrument": {
                    "required": ["quantity"],
                    "properties": {"quantity": {"type": "number"}},
                    "oneOf": [
                        {
                            "required": ["conid"],
                            "properties": {"conid": {"type": "number"}},
                        },
                        {"properties": {"currency": {"type": "string"}}},
                    ],
                }
            }
        }
    }
    out = render_models(spec)
    assert "quantity: float" in out
    assert "conid: float | None = None" in out
    assert "currency: str | None = None" in out


def test_every_spec_property_survives_into_its_model():
    spec = merged_spec(load_spec(str(SPEC)))
    names = model_names(spec)
    missing = []
    for key, schema in spec["components"]["schemas"].items():
        props = set(schema.get("properties") or {})
        for branch_key in ("allOf", "oneOf", "anyOf"):
            for branch in schema.get(branch_key) or []:
                if "$ref" in branch:
                    continue
                props |= set(branch.get("properties") or {})
        if not props:
            continue
        model = getattr(models, names[key], None)
        if model is None or not hasattr(model, "model_fields"):
            continue
        got = {(f.alias or n) for n, f in model.model_fields.items()}
        if not props <= got:
            missing.append((key, sorted(props - got)[:4]))
    assert missing == []


def test_property_level_all_of_is_typed_not_any():
    annotation = models.PortfolioSummary.model_fields["accountcode"].annotation
    assert "PortfolioSummaryValue" in str(annotation)
