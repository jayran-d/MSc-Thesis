from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from compute.providers.eqvps.client import EQVPSClient
from compute.providers.eqvps.models import PaymentIntent
from wallet.models import BitcoinPayment
from wallet.payment_uri import btc_to_sats


def intent_to_bitcoin_payment(intent: PaymentIntent) -> BitcoinPayment:
    if intent.purpose != "topup":
        raise ValueError("Payment intent is not a balance top-up.")

    if intent.status != "waiting" or intent.invoice_status != "pending":
        raise ValueError("Payment intent is not awaiting payment.")

    if intent.tx_hash:
        raise ValueError("A transaction is already associated with this intent.")

    if (
        intent.network != "btc-btc"
        or intent.blockchain != "BTC"
        or intent.currency != "BTC"
        or not intent.native
    ):
        raise ValueError("Only native Bitcoin payments are supported.")

    if intent.tag or intent.memo:
        raise ValueError("Payments requiring a tag or memo are not supported.")

    if intent.remaining != intent.amount:
        raise ValueError("Partially paid invoices are not supported.")

    if intent.expires_at.utcoffset() is None:
        raise ValueError("Payment expiration has no timezone.")

    if intent.expires_at <= datetime.now(UTC) + timedelta(minutes=10):
        raise ValueError("Payment intent has expired or expires too soon.")

    return BitcoinPayment(
        address=intent.address, amount_sats=btc_to_sats(intent.coin_amount)
    )


def extract_checkout_token(checkout_url: str) -> str:
    parsed = urlparse(checkout_url)

    if parsed.scheme != "https" or parsed.netloc != "eqvps.com":
        raise ValueError("Invalid EQVPS checkout URL.")

    parts = parsed.path.strip("/").split("/")

    # Support checkout URLs with an optional language prefix.
    if len(parts) == 3 and parts[0] == "en":
        parts = parts[1:]

    if len(parts) != 2 or parts[0] != "pay" or not parts[1]:
        raise ValueError("Invalid EQVPS checkout path.")

    return parts[1]


def verify_intent(
    client: EQVPSClient, checkout_token: str, intent: PaymentIntent
) -> None:
    current = client.get_payment_intent(checkout_token, intent.id)

    if current.id != intent.id:
        raise ValueError("Payment intent ID mismatch.")

    if current.amount != intent.amount:
        raise ValueError("Invoice amount has changed.")

    if current.expires_at != intent.expires_at:
        raise ValueError("Payment expiration has changed.")

    if intent_to_bitcoin_payment(current) != intent_to_bitcoin_payment(intent):
        raise ValueError("Bitcoin payment instructions have changed.")
