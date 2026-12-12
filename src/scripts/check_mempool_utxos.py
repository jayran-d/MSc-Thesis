import requests

BASE_URL = "https://mempool.space/api"

addresses = [
    "bc1q4mrg2v3eu5gta04wdlxdhtw9229hfc02rmhg60",
    "bc1qlyr3squxg7ay2tun3v8k96g90x5s5y9x0mxquz"
]

response = requests.get(f"{BASE_URL}/blocks/tip/height", timeout=15)
response.raise_for_status()

block_height = int(response.text)

confirmed_total = 0
unconfirmed_total = 0

for address in addresses:
    print(f"\n=== {address} ===")

    response = requests.get(f"{BASE_URL}/address/{address}/utxo", timeout=15)
    response.raise_for_status()

    for utxo in response.json():
        status = utxo["status"]

        confirmations = 0

        if status["confirmed"]:
            confirmations = block_height - status["block_height"] + 1
            confirmed_total += utxo["value"]
        else:
            unconfirmed_total += utxo["value"]

        print(f"Transaction:   {utxo['txid']}")
        print(f"Output index:  {utxo['vout']}")
        print(f"Value:         {utxo['value']} sats")
        print(f"Confirmations: {confirmations}")
        print()

print("\n=== Balance ===")
print(f"Confirmed:   {confirmed_total:,} sats")
print(f"Unconfirmed: {unconfirmed_total:,} sats")
print(f"Total:       {confirmed_total + unconfirmed_total:,} sats")