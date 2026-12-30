from bitcoinlib.transactions import Output
from bitcoinlib.wallets import Wallet, WalletTransaction, wallet_create_or_open

from .mempool import MempoolClient
from .models import BitcoinPayment


class WalletService:
    def __init__(
        self,
        wallet_name: str,
        network: str,
        allow_mainnet: bool = False,
        keys: str = "",
    ):
        if network not in ("bitcoin", "testnet4"):
            raise ValueError("Unsupported wallet network.")

        self.wallet_name = wallet_name
        self.network = network
        self.allow_mainnet = allow_mainnet

        # Mainnet wallets must be created deliberately with backed-up keys.
        if network == "bitcoin" and not keys:
            self.wallet = Wallet(wallet_name)
        else:
            self.wallet = wallet_create_or_open(
                wallet_name, keys=keys, network=network, witness_type="segwit"
            )

        if self.wallet.network.name != self.network:
            raise RuntimeError("Wallet network mismatch.")

    def get_receiving_address(self) -> str:
        return self.wallet.get_key().address

    def synchronize(self) -> None:
        if self.network == "bitcoin":
            self._synchronize_mainnet()
        else:
            self.wallet.scan()
            self.wallet.utxos_update()

    def get_utxos(self, min_confirms: int = 0) -> list[dict]:
        return self.wallet.utxos(min_confirms=min_confirms)

    def get_balance(self, refresh: bool = False) -> int:
        if refresh:
            self.synchronize()

        return sum(utxo["value"] for utxo in self.get_utxos())

    def prepare_payment(
        self, recipient_address: str, amount_sats: int
    ) -> WalletTransaction:
        if type(amount_sats) is not int or amount_sats <= 0:
            raise ValueError("Payment amount must be a positive integer.")

        self.synchronize()

        return self.wallet.transaction_create(
            output_arr=[(recipient_address, amount_sats)],
            network=self.network,
            min_confirms=1,
        )

    def validate_payment(
        self,
        transaction: WalletTransaction,
        payment: BitcoinPayment,
        max_fee_sats: int = 1000,
        max_total_sats: int | None = None,
    ) -> None:
        if (
            transaction.hdwallet is not self.wallet
            or transaction.network.name != self.network
        ):
            raise ValueError("Transaction wallet or network mismatch.")

        wallet_addresses = set(self.wallet.addresslist())

        recipient_amount = sum(
            o.value for o in transaction.outputs if o.address == payment.address
        )

        if recipient_amount != payment.amount_sats:
            raise ValueError("Transaction payment amount mismatch.")

        for output in transaction.outputs:
            if (
                output.address != payment.address
                and output.address not in wallet_addresses
            ):
                raise ValueError("Unexpected transaction output.")

            expected = Output(
                output.value, address=output.address, network=self.network
            )

            if output.value <= 0 or output.lock_script != expected.lock_script:
                raise ValueError("Invalid transaction output.")

        # Verify that inputs are still confirmed and available.
        available = {
            (u["txid"], u["output_n"]): u["value"]
            for u in self.get_utxos(min_confirms=1)
        }

        for tx_input in transaction.inputs:
            if (
                available.pop((tx_input.prev_txid.hex(), tx_input.output_n_int), None)
                != tx_input.value
            ):
                raise ValueError("Transaction input is unavailable or invalid.")

        fee = sum(i.value for i in transaction.inputs) - sum(
            o.value for o in transaction.outputs
        )

        if not 0 <= fee <= max_fee_sats:
            raise ValueError("Transaction fee exceeds permitted limits.")

        if self.network == "bitcoin":
            if not self.allow_mainnet:
                raise PermissionError("Mainnet payments are disabled.")

            if max_total_sats is None or max_total_sats <= 0:
                raise PermissionError("A positive mainnet spending limit is required.")

            if payment.amount_sats + fee > max_total_sats:
                raise PermissionError("Transaction exceeds permitted spending limit.")

    def execute_payment(
        self,
        transaction: WalletTransaction,
        *,
        payment: BitcoinPayment,
        approved: bool = False,
        max_fee_sats: int = 1000,
        max_total_sats: int | None = None,
    ) -> str:
        if not approved:
            raise PermissionError("Payment has not been approved.")

        if transaction.pushed or getattr(transaction, "_broadcast_attempted", False):
            raise RuntimeError("Broadcast already attempted. Check transaction status.")

        self.synchronize()
        self.validate_payment(transaction, payment, max_fee_sats, max_total_sats)

        transaction.sign()

        if not transaction.verify():
            raise RuntimeError("Transaction verification failed.")

        transaction._broadcast_attempted = True

        try:
            transaction.send(broadcast=True)
        except Exception as exc:
            raise RuntimeError(
                "Broadcast outcome uncertain. Check transaction status before retrying."
            ) from exc

        if not transaction.pushed:
            raise RuntimeError(
                "Broadcast outcome uncertain. Check transaction status before retrying."
            )

        return transaction.txid

    def _synchronize_mainnet(self) -> None:
        client = MempoolClient()

        # Explicit account ID ensures old UTXOs are reconciled.
        account_id = self.wallet.default_account_id
        addresses = self.wallet.addresslist(account_id=account_id)
        utxos = client.get_utxos(addresses)

        self.wallet.utxos_update(
            utxos=utxos, account_id=account_id, networks=self.network, rescan_all=True
        )

        fields = ("txid", "output_n", "value", "address", "confirmations")

        expected = sorted(tuple(u[field] for field in fields) for u in utxos)
        actual = sorted(tuple(u[field] for field in fields) for u in self.get_utxos())

        if actual != expected:
            raise RuntimeError("Local wallet UTXOs do not match Mempool.space.")
