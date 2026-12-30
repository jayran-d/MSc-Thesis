from debugging.wallet_debug import print_transaction
from wallet.models import BitcoinPayment
from wallet.service import WalletService

NETWORK = "testnet4"
AMOUNT_SATS = 1000
MAX_FEE_SATS = 1000


def main():
    sender = WalletService("thesis-test-wallet", NETWORK)
    recipient = WalletService("thesis-recipient-wallet", NETWORK)

    payment = BitcoinPayment(
        address=recipient.get_receiving_address(), amount_sats=AMOUNT_SATS
    )

    print(f"Sender balance: {sender.get_balance(refresh=True):,} sats")
    print(f"Recipient: {payment.address}")

    tx = sender.prepare_payment(payment.address, payment.amount_sats)
    sender.validate_payment(tx, payment, max_fee_sats=MAX_FEE_SATS)

    print_transaction(tx, payment.address)

    if input("Type PAY to broadcast this Testnet4 transaction: ").strip() != "PAY":
        print("Payment cancelled.")
        return

    txid = sender.execute_payment(
        tx, payment=payment, approved=True, max_fee_sats=MAX_FEE_SATS
    )

    print(f"Transaction ID: {txid}")
    print(f"Explorer: https://mempool.space/testnet4/tx/{txid}")


if __name__ == "__main__":
    main()
