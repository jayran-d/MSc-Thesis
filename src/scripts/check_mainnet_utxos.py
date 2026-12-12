import os

# Disable BitcoinLib caching before importing the library.
os.environ["SERVICE_CACHING_ENABLED"] = "False"

from bitcoinlib.services.services import Service

addresses = [
    "bc1q4mrg2v3eu5gta04wdlxdhtw9229hfc02rmhg60",
    "bc1qlyr3squxg7ay2tun3v8k96g90x5s5y9x0mxquz"
]

# providers = ["blockstream", "blockbook", "blockchaininfo", "bitaps"]
providers = ["mempool"]


for provider in providers:
    print(f"\n========== {provider} ==========")

    service = Service(network="bitcoin", providers=[provider])

    for address in addresses:
        print(f"\nAddress: {address}")

        try:
            utxos = service.getutxos(address)

            if utxos is False:
                print("Failed to retrieve UTXOs.")
                continue

            for utxo in utxos:
                print(f"Transaction:   {utxo['txid']}")
                print(f"Value:         {utxo['value']} sats")
                print(f"Confirmations: {utxo['confirmations']}")
                print()

            print(f"Total: {sum(utxo['value'] for utxo in utxos)} sats")

        except Exception as e:
            print(f"Error: {e}")