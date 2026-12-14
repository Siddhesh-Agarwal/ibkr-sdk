from pydantic import TypeAdapter

from ibkr.models.enums import IsEventTradingEnum
from ibkr.models.schema import (
    AccountAttributes,
    IndividualPosition,
    IserverSnapshot,
    Ledger,
    LiveOrdersResponse,
    Order,
    OrderStatus,
    PortfolioSummary,
)


class TestAccountAttributes:
    def test_from_example(self):
        account_example = {
            "PrepaidCrypto-Z": False,
            "PrepaidCrypto-P": False,
            "accountAlias": None,
            "accountId": "DU123456",
            "accountTitle": "John Smith, LLC",
            "accountVan": "DU123456",
            "acctCustType": "LLC",
            "brokerageAccess": True,
            "businessType": "IB_SALES",
            "displayName": "John Smith, LLC",
            "currency": "USD",
            "id": "DU123456",
            "type": "DEMO",
        }
        acct = AccountAttributes.model_validate(account_example)
        assert acct.account_id == "DU123456"
        assert acct.currency == "USD"
        assert acct.account_title == "John Smith, LLC"
        assert acct.business_type == "IB_SALES"

    def test_minimal_account(self):
        acct = AccountAttributes(accountId="DU999999")
        assert acct.account_id == "DU999999"
        assert acct.currency is None


class TestIndividualPosition:
    def test_from_example(self):
        position_example = {
            "acctId": "DU123456",
            "assetClass": "STK",
            "avgCost": 150.25,
            "avgPrice": 150.25,
            "conid": 123456,
            "contractDesc": "AAPL US REAL",
            "countryCode": "US",
            "currency": "USD",
            "expiry": None,
            "fullName": "APPLE INC",
            "group": "STOCK",
            "hasOptions": False,
            "isUS": True,
            "listingExchange": "NASDAQ",
            "mktPrice": 155.00,
            "mktValue": 15500.0,
            "model": None,
            "multiplier": None,
            "name": "AAPL",
            "position": 100.0,
            "putOrCall": None,
            "realizedPnl": 0.0,
            "sector": "Technology",
            "strike": None,
            "ticker": "AAPL",
            "type": "AAPL",
            "undConid": None,
            "unrealizedPnl": 475.0,
        }
        pos = IndividualPosition.model_validate(position_example)
        assert pos.conid == 123456
        assert pos.ticker == "AAPL"
        assert pos.position == 100.0
        assert pos.unrealized_pnl == 475.0

    def test_minimal_position(self):
        pos = IndividualPosition(conid=999)
        assert pos.conid == 999


class TestLiveOrdersResponse:
    def test_from_example(self):
        orders_example = {
            "orders": [
                {
                    "account": "DU123456",
                    "acct": "DU123456",
                    "avgPrice": "0.0",
                    "bgColor": "-3816855",
                    "cashCcy": "USD",
                    "companyName": "APPLE INC",
                    "conid": "123456",
                    "conidex": "123456--NASDAQ",
                    "description1": "AAPL",
                    "description2": "NASDAQ",
                    "exchange": "NASDAQ",
                    "fgColor": "-1",
                    "filledQuantity": "0",
                    "isEventTrading": "N",
                    "lastExecutionTime": "",
                    "lastExecutionTime_r": "",
                    "listingExchange": "NASDAQ",
                    "orderDesc": "Buy 100 @ MKT",
                    "orderId": 12345,
                    "orderType": "MKT",
                    "origOrderType": "MKT",
                    "price": "0.0",
                    "remainingQuantity": "100",
                    "secType": "STK",
                    "side": "BUY",
                    "sizeAndFills": "0",
                    "status": "PendingSubmit",
                    "supportsTaxOpt": "N",
                    "taxOptimizerId": None,
                    "ticker": "AAPL",
                    "timeInForce": "DAY",
                    "totalCashSize": "",
                    "totalSize": "100",
                }
            ],
            "snapshot": True,
        }
        response = LiveOrdersResponse.model_validate(orders_example)
        assert len(response.orders) == 1
        assert response.orders[0].ticker == "AAPL"
        assert response.orders[0].order_id == 12345
        assert response.snapshot is True

    def test_empty_orders(self):
        response = LiveOrdersResponse()
        assert response.orders == []
        assert response.snapshot is None


class TestOrder:
    def test_order_parsing(self):
        order_data = {
            "account": "DU123456",
            "conid": "123456",
            "orderId": 99999,
            "orderType": "LMT",
            "price": "150.00",
            "side": "BUY",
            "status": "Filled",
            "ticker": "AAPL",
        }
        order = Order.model_validate(order_data)
        assert order.conid == "123456"
        assert order.order_type == "LMT"
        assert order.price == "150.00"

    def test_enum_accepts_value_outside_the_spec(self):
        order = Order.model_validate({"isEventTrading": "N", "supportsTaxOpt": "N"})
        assert order.is_event_trading == "N"
        assert isinstance(order.is_event_trading, IsEventTradingEnum)


class TestIserverSnapshot:
    def test_snapshot_parsing(self):
        snapshot_data = [
            {
                "conidEx": "123456--NASDAQ",
                "conid": 123456,
                "field_6509": "155.50",
                "_updated": 1234567890,
                "field_6119": "155.50",
                "server_id": "12345",
                "MD_Field": {
                    "31": "155.50",
                    "32": "155.50",
                    "33": "155.50",
                    "34": "155.50",
                },
            }
        ]
        snapshots = TypeAdapter(IserverSnapshot).validate_python(snapshot_data)
        assert len(snapshots) == 1
        assert snapshots[0].conid == 123456
        assert snapshots[0].server_id == "12345"
        assert snapshots[0].updated == 1234567890

    def test_empty_snapshot(self):
        assert TypeAdapter(IserverSnapshot).validate_python([]) == []


class TestPortfolioSummary:
    def test_from_example(self):
        summary = PortfolioSummary.model_validate(
            {
                "accountcode": {"amount": 123456, "isNull": False},
                "netliquidation": {"amount": 50000, "currency": 1},
            }
        )
        accountcode = summary.accountcode
        netliquidation = summary.netliquidation
        assert accountcode is not None
        assert netliquidation is not None
        assert accountcode.amount == 123456
        assert accountcode.is_null is False
        assert netliquidation.amount == 50000

    def test_minimal(self):
        summary = PortfolioSummary()
        assert summary.accountcode is None


class TestLedger:
    def test_currency_keyed_dict_parsing(self):
        data = {
            "USD": {
                "acctcode": "DU123456",
                "cashbalance": 1000.0,
                "currency": "USD",
                "netliquidationvalue": 50000.0,
            },
            "EUR": {"acctcode": "DU123456", "cashbalance": 5.0, "currency": "EUR"},
        }
        ledger = TypeAdapter(Ledger).validate_python(data)
        assert set(ledger) == {"USD", "EUR"}
        assert ledger["USD"].cashbalance == 1000.0
        assert ledger["EUR"].currency == "EUR"


class TestOrderStatus:
    def test_from_example(self):
        data = {
            "order_id": 1370093238,
            "order_status": "Filled",
            "conid": 15016138,
            "account": "DU4355398",
        }
        order = OrderStatus.model_validate(data)
        assert order.order_id == 1370093238
        assert order.order_status == "Filled"
        assert order.conid == 15016138
