import pytest

from scripts.generate_models import enum_member_name, load_spec, pascal, snake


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
