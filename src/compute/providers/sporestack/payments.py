from time import time

from wallet.models import BitcoinPayment
from wallet.payment_uri import parse_bitcoin_payment_uri

from .client import SporeStackClient
from .models import Currency, Invoice


def invoice_to_bitcoin_payment(invoice: Invoice) -> BitcoinPayment:
    if invoice.cryptocurrency != Currency.BTC:
        raise ValueError("Invoice is not payable in Bitcoin.")

    if (
        invoice.is_paid
        or invoice.txid
        or invoice.expired
        or invoice.expires is None
        or invoice.expires <= time() + 120
    ):
        raise ValueError(
            "Invoice paid, expired, previously detected or too close to expiry."
        )

    return parse_bitcoin_payment_uri(invoice.payment_uri)


def verify_invoice(client: SporeStackClient, invoice: Invoice) -> None:
    current = client.get_invoice(invoice.id)

    if current.id != invoice.id or current.amount != invoice.amount:
        raise ValueError("Invoice details changed.")

    if invoice_to_bitcoin_payment(current) != invoice_to_bitcoin_payment(invoice):
        raise ValueError("Invoice payment instructions changed.")
