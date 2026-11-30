import re

from decimal import Decimal
from urllib.parse import urlparse, parse_qs

from .models import BitcoinPayment


SATOSHIS_PER_BTC = 100_000_000


def parse_bitcoin_payment_uri(payment_uri: str) -> BitcoinPayment:
    parsed = urlparse(payment_uri)

    params = parse_qs(parsed.query, keep_blank_values=True)

    amounts = params.get("amount", [])

    amount_btc = Decimal(amounts[0])
    
    amount_sats = int(amount_btc * SATOSHIS_PER_BTC)

    return BitcoinPayment(address=parsed.path, amount_sats=amount_sats)