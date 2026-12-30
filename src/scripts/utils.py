import os

from bitcoinlib.wallets import WalletTransaction

from debugging.wallet_debug import print_transaction
from wallet.models import BitcoinPayment
from wallet.service import WalletService


def prepare_mainnet_payment(
    payment: BitcoinPayment,
) -> tuple[WalletService, WalletTransaction, int, int]:
    if os.getenv("WALLET_ALLOW_MAINNET_PAYMENTS", "false").strip().lower() != "true":
        raise PermissionError("Mainnet payments are disabled.")

    wallet_name = os.getenv("MAINNET_WALLET_NAME", "thesis-mainnet-wallet")
    max_fee = int(os.getenv("WALLET_MAX_FEE_SATS", "1000"))
    max_total = int(os.getenv("WALLET_MAX_TOTAL_SATS", "0"))

    wallet = WalletService(wallet_name, "bitcoin", allow_mainnet=True)

    tx = wallet.prepare_payment(payment.address, payment.amount_sats)
    wallet.validate_payment(tx, payment, max_fee, max_total)

    print_transaction(tx, payment.address)
    print(f"Maximum fee:   {max_fee:,} sats")
    print(f"Maximum total: {max_total:,} sats")

    return wallet, tx, max_fee, max_total


def confirm_payment() -> bool:
    print("\nDo not repeat a previously attempted payment.")
    return input("Type PAY to approve this real Bitcoin payment: ").strip() == "PAY"
