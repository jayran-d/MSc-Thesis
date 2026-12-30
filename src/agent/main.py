from agent.agent import Agent


def main():
    agent = Agent("1")

    print(f"Agent ID: {agent.agent_id}")
    print(f"Network: {agent.network}")
    print(f"Receiving address: {agent.wallet.get_receiving_address()}")
    print(f"Wallet balance: {agent.wallet.get_balance(refresh=True):,} sats")


if __name__ == "__main__":
    main()
