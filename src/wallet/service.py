from bitcoinlib.wallets import Wallet, wallet_create_or_open, WalletTransaction
from debugging.wallet_debug import print_transaction, print_utxo_stats

class WalletService:

    def __init__(self, wallet_name: str, network: str):
        self.wallet_name = wallet_name
        self.network = network
        self.wallet: Wallet = wallet_create_or_open(wallet_name, network=network, witness_type="segwit")

    def get_receiving_address(self):
        return self.wallet.get_key().address
        
    def synchronize(self):
        # print("Scanning wallet...")
        self.wallet.scan()
        # print("Wallet scan complete.")

        # print("Updating UTXOs...")
        self.wallet.utxos_update()
        # print("UTXOs updated.")

        print(f"\nWallet balance: {self.wallet.balance(as_string=True)}")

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
            
        transaction = self.wallet.transaction_create(output_arr=[(recipient_address, amount_sats)],network=self.network)
            
        return transaction
    
    def execute_payment(self, transaction: WalletTransaction, *, approved: bool = False):

        # Verify that the payment has been explicitly approved
        if approved is not True:
            raise PermissionError("Payment has not been approved.")

        # Only allow Testnet4 payments for now
        if transaction.network.name != "testnet4":
            raise RuntimeError("Only Testnet4 payments are allowed.")

        # Prevent broadcasting the same transaction object again
        if transaction.pushed:
            raise RuntimeError("Transaction has already been broadcast.")

        # Sign the transaction
        transaction.sign()

        # Verify the transaction signatures
        if not transaction.verify():
            raise RuntimeError("Transaction verification failed.")

        # Broadcast the transaction
        transaction.send(broadcast=True)

        if not transaction.pushed:
            raise RuntimeError(
                f"Broadcast outcome uncertain: {transaction.error}. "
                "Check transaction status before retrying."
            )

        return transaction.txid

