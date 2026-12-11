SATOSHIS_PER_BTC = 100_000_000


# AI generated print functions

def print_utxo_stats(utxos: list[dict]) -> None:
    print("\n=== UTXO Statistics ===")
    print(f"Number of UTXOs: {len(utxos)}")

    if not utxos:
        print("No UTXOs found.")
        return

    for i, utxo in enumerate(utxos, start=1):
        print(f"\nUTXO {i}:")
        print(f"  Transaction ID: {utxo['txid']}")
        print(f"  Output index:   {utxo['output_n']}")
        print(f"  Address:        {utxo['address']}")
        print(f"  Value:          {utxo['value']:,} sats")
        print(f"  Confirmations:  {utxo['confirmations']}")

    total_sats = sum(utxo["value"] for utxo in utxos)

    confirmed_sats = sum(
        utxo["value"]
        for utxo in utxos
        if utxo["confirmations"] > 0
    )

    unconfirmed_sats = total_sats - confirmed_sats

    print("\n=== UTXO Summary ===")
    print(f"  Confirmed:   {confirmed_sats:,} sats")
    print(f"  Unconfirmed: {unconfirmed_sats:,} sats")
    print(f"  Total value: {total_sats:,} sats")
    print(f"  Total BTC:   {total_sats / SATOSHIS_PER_BTC:.8f}")


def print_transaction(transaction, recipient_address: str) -> None:
    print("\n=== Transaction Details ===")

    # Inputs
    print("\nTransaction inputs:")

    for i, tx_input in enumerate(transaction.inputs, start=1):
        print(f"\nInput {i}:")
        print(f"  Previous TXID: {tx_input.prev_txid.hex()}")
        print(f"  Output index:  {tx_input.output_n}")
        print(f"  Address:       {tx_input.address}")
        print(f"  Key path:      {getattr(tx_input, 'key_path', 'Unknown')}")
        print(f"  Value:         {tx_input.value:,} sats")

    # Outputs
    print("\nTransaction outputs:")

    payment_amount = 0
    other_output_amount = 0

    for i, tx_output in enumerate(transaction.outputs, start=1):
        if tx_output.address == recipient_address:
            output_type = "Recipient"
            payment_amount += tx_output.value
        else:
            output_type = "Other (expected change)"
            other_output_amount += tx_output.value

        print(f"\nOutput {i}:")
        print(f"  Type:    {output_type}")
        print(f"  Address: {tx_output.address}")
        print(f"  Value:   {tx_output.value:,} sats")

    # Calculate totals
    total_inputs = sum(i.value for i in transaction.inputs)
    total_outputs = sum(o.value for o in transaction.outputs)

    fee = total_inputs - total_outputs
    total_cost = payment_amount + fee

    # Summary
    print("\n=== Transaction Summary ===")
    print(f"  Number of inputs:  {len(transaction.inputs)}")
    print(f"  Number of outputs: {len(transaction.outputs)}")
    print(f"  Total inputs:      {total_inputs:,} sats")
    print(f"  Total outputs:     {total_outputs:,} sats")
    print(f"  Payment:           {payment_amount:,} sats")
    print(f"  Expected change:   {other_output_amount:,} sats")
    print(f"  Network fee:       {fee:,} sats")
    print(f"  Total cost:        {total_cost:,} sats")