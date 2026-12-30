from wallet.service import WalletService


class Agent:
    def __init__(self, agent_id: str, network: str = "testnet4") -> None:
        self.agent_id = agent_id
        self.network = network
        self.wallet = WalletService(
            wallet_name=f"agent_{agent_id}_wallet", network=network
        )
