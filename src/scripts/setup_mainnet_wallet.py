import os

import config
from getpass import getpass
from bitcoinlib.mnemonic import Mnemonic
from bitcoinlib.wallets import wallet_exists
from wallet.service import WalletService
from debugging.wallet_debug import print_utxo_stats

def main():
    name = os.environ.get("MAINNET_WALLET_NAME", "thesis-mainnet-wallet")

    keys = ""

    if not wallet_exists(name):

        if input("Create mainnet wallet? [y/N]: ").strip().lower() != "y":
            return

        keys = Mnemonic().generate(strength=256)

        print("\nWrite down this recovery phrase offline:")
        print(keys)

        if getpass("\nRetype recovery phrase: ").strip() != keys:
            raise RuntimeError("Backup confirmation failed.")

    wallet = WalletService(name, "bitcoin", keys=keys)

    print("\n=== Mainnet Wallet ===")
    print(f"Wallet name: {name}")
    print(f"Receiving address: {wallet.get_receiving_address()}")
    print(f"Balance: {wallet.get_balance(refresh=True):,} sats")
    
    print("\n=== Wallet Addresses ===")

    for address in wallet.wallet.addresslist():
        print(address)

    print("\n=== Wallet UTXOs ===")

    print_utxo_stats(wallet.get_utxos())


if __name__ == "__main__":
    main()