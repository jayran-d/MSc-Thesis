from bitcoinlib.wallets import Wallet, wallet_create_or_open, WalletTransaction
from debugging.wallet_debug import print_utxo_stats

import requests

class WalletService:

    def __init__(self, wallet_name: str, network: str, allow_mainnet: bool = False, keys: str = ""):
        self.wallet_name = wallet_name
        self.network = network
        self.allow_mainnet = allow_mainnet

        self.wallet: Wallet = wallet_create_or_open(wallet_name, keys=keys, network=network, witness_type="segwit")

        if self.wallet.network.name != self.network:
            raise RuntimeError("Wallet network mismatch.")

    def get_receiving_address(self):
        return self.wallet.get_key().address

    def synchronize(self) -> None:
        if self.network == "bitcoin":
            self._synchronize_mainnet()
        else:
            self.wallet.scan()
            self.wallet.utxos_update()

        print(f"\nWallet balance: {self.wallet.balance() / 100_000_000:.8f} BTC")

    def get_utxos(self):

        utxos = self.wallet.utxos()

        print_utxo_stats(utxos)

        return utxos

    def get_balance(self, refresh: bool = False) -> int:

        if refresh:
            self.synchronize()

        return self.wallet.balance()

    def prepare_payment(self, recipient_address: str, amount_sats: int):

        if amount_sats <= 0:
            raise ValueError("Payment amount must be positive.")

        self.synchronize()

        transaction = self.wallet.transaction_create(output_arr=[(recipient_address, amount_sats)], network=self.network, min_confirms=1)

        return transaction

    def execute_payment(self, transaction: WalletTransaction, *, approved: bool = False, max_fee_sats: int = 1000, max_total_sats: int | None = None):

        # Verify that the payment has been explicitly approved
        if approved is not True:
            raise PermissionError("Payment has not been approved.")

        # Verify wallet ownership
        if transaction.hdwallet is not self.wallet:
            raise RuntimeError("Transaction does not belong to this wallet.")

        # Verify network
        if transaction.network.name != self.network:
            raise RuntimeError("Transaction network mismatch.")

        if self.network not in ("bitcoin", "testnet4"):
            raise RuntimeError("Unsupported payment network.")

        # Mainnet protection
        if self.network == "bitcoin" and not self.allow_mainnet:
            raise PermissionError("Mainnet payments are disabled.")

        # Prevent broadcasting the same transaction object again
        if transaction.pushed:
            raise RuntimeError("Transaction has already been broadcast.")

        # Calculate transaction fee
        total_inputs = sum(i.value for i in transaction.inputs)
        total_outputs = sum(o.value for o in transaction.outputs)

        fee = total_inputs - total_outputs

        if not 0 <= fee <= max_fee_sats:
            raise RuntimeError("Transaction fee exceeds permitted limits.")

        # Check mainnet spending limit
        if self.network == "bitcoin":

            if max_total_sats is None or max_total_sats <= 0:
                raise PermissionError("A positive mainnet spending limit is required.")

            wallet_addresses = set(self.wallet.addresslist())

            payment_amount = sum(o.value for o in transaction.outputs if o.address not in wallet_addresses)

            if payment_amount + fee > max_total_sats:
                raise PermissionError("Transaction exceeds permitted spending limit.")

        # Sign the transaction
        transaction.sign()

        # Verify the transaction signatures
        if not transaction.verify():
            raise RuntimeError("Transaction verification failed.")

        # Broadcast the transaction
        transaction.send(broadcast=True)

        if not transaction.pushed:
            raise RuntimeError("Broadcast outcome uncertain. Check transaction status before retrying.")

        return transaction.txid
    
    def _synchronize_mainnet(self) -> None:
        base_url = "https://mempool.space/api"

        response = requests.get(f"{base_url}/blocks/tip/height", timeout=15)
        response.raise_for_status()

        block_height = int(response.text)
        utxos = []

        for address in self.wallet.addresslist():
            response = requests.get(f"{base_url}/address/{address}/utxo", timeout=15)
            response.raise_for_status()

            for utxo in response.json():
                status = utxo["status"]

                confirmations = max(1, block_height - status["block_height"] + 1) if status["confirmed"] else 0

                # Convert Mempool.space UTXOs to BitcoinLib's format.
                utxos.append({
                    "address": address,
                    "txid": utxo["txid"],
                    "output_n": utxo["vout"],
                    "value": utxo["value"],
                    "confirmations": confirmations,
                    "script": ""
                })

        self.wallet.utxos_update(utxos=utxos, networks="bitcoin")

        # Verify that BitcoinLib's local UTXOs match the API response.
        expected = {(u["txid"], u["output_n"], u["value"], u["address"]) for u in utxos}
        actual = {(u["txid"], u["output_n"], u["value"], u["address"]) for u in self.wallet.utxos(min_confirms=0)}

        if actual != expected:
            raise RuntimeError("Local wallet UTXOs do not match Mempool.space.")

        expected_confirmed = {(u["txid"], u["output_n"]) for u in utxos if u["confirmations"] >= 1}
        actual_confirmed = {(u["txid"], u["output_n"]) for u in self.wallet.utxos(min_confirms=1)}

        if actual_confirmed != expected_confirmed:
            raise RuntimeError("Local wallet confirmation status does not match Mempool.space.")