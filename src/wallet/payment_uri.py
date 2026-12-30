from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from .models import BitcoinPayment

SATOSHIS_PER_BTC = 100_000_000


def btc_to_sats(amount: Decimal) -> int:
    sats = amount * SATOSHIS_PER_BTC

    if not sats.is_finite() or sats <= 0 or sats != sats.to_integral_value():
        raise ValueError("Invalid Bitcoin payment amount.")

    return int(sats)


def parse_bitcoin_payment_uri(payment_uri: str) -> BitcoinPayment:
    parsed = urlparse(payment_uri)
    params = parse_qs(parsed.query, keep_blank_values=True)
    amounts = params.get("amount", [])

    if parsed.scheme != "bitcoin" or not parsed.path or len(amounts) != 1:
        raise ValueError("Invalid Bitcoin payment URI.")

    if any(key.startswith("req-") for key in params):
        raise ValueError("Unsupported payment requirement.")

    return BitcoinPayment(
        address=parsed.path, amount_sats=btc_to_sats(Decimal(amounts[0]))
    )
