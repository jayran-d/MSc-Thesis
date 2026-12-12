from wallet.service import WalletService
from compute.providers.sporestack.client import SporeStackClient

REAL_BITCOIN_NETWORK = "bitcoin"
TEST_BITCOIN_NETWORK = "testnet4"


class Agent:

    def __init__(self, agent_id: str, network: str = TEST_BITCOIN_NETWORK) -> None:
        self.agent_id = agent_id
        self.network = network

        self.wallet = WalletService(wallet_name=f"agent_{agent_id}_wallet", network=network)
        self.sporestack = SporeStackClient()