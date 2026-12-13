from pydantic import TypeAdapter

from ibkr.models.fa import FAModelAccountsDetails, ModelPositionResponse
from ibkr.models.fyi import NotificationItem
from ibkr.models.marketdata import IserverSnapshot
from ibkr.models.orders import LiveOrdersResponse, Order, OrderDetail
from ibkr.models.schema import (
    AccountAttributes,
    IndividualPosition,
    Ledger,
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
        assert response.snapshot is False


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

    def test_order_with_optional_fields(self):
        order_data = {
            "account": "DU123456",
            "avgPrice": "149.50",
            "filledQuantity": "50",
            "remainingQuantity": "50",
            "secType": "STK",
            "timeInForce": "GTC",
            "totalSize": "100",
        }
        order = Order.model_validate(order_data)
        assert order.filled_quantity == "50"
        assert order.time_in_force == "GTC"


class TestIserverSnapshot:
    def test_snapshot_parsing(self):
        snapshot_data = {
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
        snapshot = IserverSnapshot.model_validate(snapshot_data)
        assert snapshot.conid == 123456
        assert snapshot.server_id == "12345"

    def test_empty_snapshot(self):
        snapshot = IserverSnapshot()
        assert snapshot.conid is None


class TestPortfolioSummary:
    def test_from_example(self):
        summary = PortfolioSummary.model_validate(
            {
                "accountcode": "DU123456",
                "accounttype": "CASH",
                "netliquidation": 50000,
                "currency": "USD",
            }
        )
        assert summary.accountcode == "DU123456"
        assert summary.accounttype == "CASH"
        assert summary.netliquidation == 50000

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


class TestOrderDetail:
    def test_order_detail_model_validate(self):
        data = {
            "acct": "U1234567",
            "exchange": "IDEALPRO",
            "conidex": "15016138@IDEALPRO",
            "conid": 15016138,
            "account": "DU4355398",
            "orderId": 1370093238,
            "status": "Filled",
        }
        order = OrderDetail.model_validate(data)
        assert order.acct == "U1234567"
        assert order.conid == 15016138


class TestFAModelAccountsDetails:
    def test_fa_model_accounts_details(self):
        data = {
            "accountInfoList": [
                {
                    "account": "DUN884097",
                    "accountImbalance": "0.904036",
                    "alias": "",
                    "baseCcyAccount": "USD",
                    "costBasis": "0",
                    "exchangeRate": 1.0,
                    "nlv": "0",
                    "numInstrumentsOutsideRange": 2,
                    "unrealizedPnL": "0",
                }
            ],
            "baseCcyMaster": "USD",
            "model": "MCPAPI01",
            "reqID": 131,
        }
        result = FAModelAccountsDetails.model_validate(data)
        assert result.model == "MCPAPI01"
        assert len(result.account_info_list) == 1


class TestModelPositionResponse:
    def test_model_position_response(self):
        data = {
            "cash": [
                {"actual": 0, "ccy": "USD", "exchangeRate": 1, "mv": 0, "target": 0.096}
            ],
            "mismatched": False,
            "model": "MCPAPI01",
            "nlv": 0.0,
            "positionList": [
                {
                    "actual": "0",
                    "ccy": "USD",
                    "conid": 268084,
                    "instrument": "CSCO",
                    "mv": "0",
                    "position": "0",
                    "target": "0.432",
                }
            ],
            "positionTs": 1769614805464,
            "reqID": 540607,
            "stkOnly": True,
            "subscriptionStatus": 1,
            "totalDlv": 0.0,
            "totalMv": 0.0,
        }
        result = ModelPositionResponse.model_validate(data)
        assert result.model == "MCPAPI01"
        assert len(result.position_list) == 1


class TestNotificationItem:
    def test_notification_item(self):
        data = {
            "R": "0",
            "D": "1710847062.0",
            "MS": "FYI: Changes in Analyst Ratings",
            "MD": "<html>Notification content</html>",
            "ID": "2024031947509444",
            "HT": 0,
            "FC": "PF",
        }
        item = NotificationItem.model_validate(data)
        assert item.ms == "FYI: Changes in Analyst Ratings"
        assert item.id == "2024031947509444"
