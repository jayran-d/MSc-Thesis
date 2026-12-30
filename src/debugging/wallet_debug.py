from decimal import Decimal

from bitcoinlib.wallets import WalletTransaction

from wallet.payment_uri import SATOSHIS_PER_BTC


def print_utxo_stats(utxos: list[dict]) -> None:
    print("\n=== UTXO Statistics ===")
    print(f"Number of UTXOs: {len(utxos)}")

    for i, utxo in enumerate(utxos, start=1):
        print(f"\nUTXO {i}:")
        print(f"  Transaction ID: {utxo['txid']}")
        print(f"  Output index:   {utxo['output_n']}")
        print(f"  Address:        {utxo['address']}")
        print(f"  Value:          {utxo['value']:,} sats")
        print(f"  Confirmations:  {utxo['confirmations']}")

    total = sum(u["value"] for u in utxos)
    confirmed = sum(u["value"] for u in utxos if u["confirmations"] > 0)

    print("\n=== UTXO Summary ===")
    print(f"  Confirmed:   {confirmed:,} sats")
    print(f"  Unconfirmed: {total - confirmed:,} sats")
    print(f"  Total value: {total:,} sats")
    print(f"  Total BTC:   {Decimal(total) / SATOSHIS_PER_BTC:.8f}")


def print_transaction(transaction: WalletTransaction, recipient_address: str) -> None:
    wallet_addresses = set(transaction.hdwallet.addresslist())

    print("\n=== Transaction Details ===")
    print("\nTransaction inputs:")

    for i, tx_input in enumerate(transaction.inputs, start=1):
        print(f"\nInput {i}:")
        print(f"  Previous TXID: {tx_input.prev_txid.hex()}")
        print(f"  Output index:  {tx_input.output_n_int}")
        print(f"  Address:       {tx_input.address}")
        print(f"  Value:         {tx_input.value:,} sats")

    print("\nTransaction outputs:")

    payment = 0
    change = 0
    other = 0

    for i, output in enumerate(transaction.outputs, start=1):
        if output.address == recipient_address:
            output_type = "Recipient"
            payment += output.value
        elif output.address in wallet_addresses:
            output_type = "Change"
            change += output.value
        else:
            output_type = "Unknown"
            other += output.value

        print(f"\nOutput {i}:")
        print(f"  Type:    {output_type}")
        print(f"  Address: {output.address}")
        print(f"  Value:   {output.value:,} sats")

    total_inputs = sum(i.value for i in transaction.inputs)
    total_outputs = sum(o.value for o in transaction.outputs)
    fee = total_inputs - total_outputs

    print("\n=== Transaction Summary ===")
    print(f"  Total inputs:  {total_inputs:,} sats")
    print(f"  Total outputs: {total_outputs:,} sats")
    print(f"  Payment:       {payment:,} sats")
    print(f"  Change:        {change:,} sats")

    if other:
        print(f"  Other outputs: {other:,} sats")

    print(f"  Network fee:   {fee:,} sats")
    print(f"  Total cost:    {payment + other + fee:,} sats")
