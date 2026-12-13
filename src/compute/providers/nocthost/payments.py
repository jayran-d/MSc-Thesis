from datetime import datetime, timezone

from nocthost import NoctHost

from wallet.models import BitcoinPayment
from wallet.payment_uri import btc_to_sats

from .models import Deposit, DepositResponse, DepositStatus


def fetch_deposit(client: NoctHost, deposit_id: str) -> Deposit:
    data = client.request("GET", f"/billing/deposits/{deposit_id}")
    return DepositResponse.model_validate(data).deposit


def fetch_deposits(client: NoctHost) -> list[Deposit]:
    data = client.request("GET", "/billing/deposits")
    return [Deposit.model_validate(item) for item in data["deposits"]]


def payment_expiration(deposit: Deposit) -> datetime:
    if deposit.expires_at is None or deposit.expires_at.tzinfo is None:
        raise ValueError("Invalid deposit expiration.")

    if deposit.exchange is None:
        return deposit.expires_at

    if deposit.exchange.expires_at.tzinfo is None:
        raise ValueError("Invalid exchange expiration.")

    # The exchange quote may expire before the deposit.
    return min(deposit.expires_at, deposit.exchange.expires_at)


def deposit_to_bitcoin_payment(deposit: Deposit) -> BitcoinPayment:
    if deposit.status != DepositStatus.PENDING:
        raise ValueError("Deposit is not pending.")

    remaining = (payment_expiration(deposit) - datetime.now(timezone.utc)).total_seconds()

    if remaining < 600:
        raise ValueError("Payment instructions expire too soon.")

    if deposit.exchange is not None:
        exchange = deposit.exchange

        if exchange.status.lower() != "waiting":
            raise ValueError("Exchange is not waiting for payment.")

        if exchange.coin.lower() != "btc" or exchange.network.lower() != "bitcoin":
            raise ValueError("Exchange does not accept native Bitcoin.")

        if exchange.network_foreign or exchange.memo:
            raise ValueError("Unsupported exchange payment requirements.")

        address = exchange.address
        amount_btc = exchange.amount_from

    else:
        if deposit.coin != "btc":
            raise ValueError("Deposit is not payable in Bitcoin.")

        address = deposit.address
        amount_btc = deposit.amount_crypto

    if not address or amount_btc is None:
        raise ValueError("Missing Bitcoin payment instructions.")

    return BitcoinPayment(address=address, amount_sats=btc_to_sats(amount_btc))


def verify_deposit(client: NoctHost, deposit: Deposit) -> None:
    current = fetch_deposit(client, deposit.id)

    if current.id != deposit.id or current.price_usd != deposit.price_usd:
        raise ValueError("Deposit details changed.")

    if deposit_to_bitcoin_payment(current) != deposit_to_bitcoin_payment(deposit):
        raise ValueError("Bitcoin payment instructions changed.")

    if current.expires_at != deposit.expires_at:
        raise ValueError("Deposit expiration changed.")

    if current.exchange != deposit.exchange:
        raise ValueError("Exchange details changed.")