import requests


class MempoolClient:
    def __init__(self):
        self.base_url = "https://mempool.space/api"

    def _get(self, endpoint: str) -> requests.Response:
        response = requests.get(f"{self.base_url}{endpoint}", timeout=15)
        response.raise_for_status()
        return response

    def get_block_height(self) -> int:
        return int(self._get("/blocks/tip/height").text)

    def get_address_utxos(self, address: str) -> list[dict]:
        return self._get(f"/address/{address}/utxo").json()

    def get_utxos(self, addresses: list[str]) -> list[dict]:
        block_height = self.get_block_height()
        utxos = []

        for address in addresses:
            for utxo in self.get_address_utxos(address):
                status = utxo["status"]
                confirmations = 0

                if status["confirmed"]:
                    confirmations = block_height - status["block_height"] + 1

                    if confirmations < 1:
                        raise RuntimeError(
                            "Inconsistent block height. Synchronize again."
                        )

                # Convert to BitcoinLib's UTXO format.
                utxos.append(
                    {
                        "address": address,
                        "txid": utxo["txid"],
                        "output_n": utxo["vout"],
                        "value": utxo["value"],
                        "confirmations": confirmations,
                        "script": "",
                    }
                )

        return utxos
