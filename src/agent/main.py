from agent.agent import Agent


agent = Agent("1")

address = agent.wallet.get_receiving_address()

print(f"Agent ID: {agent.agent_id}")
print(f"Network: {agent.network}")
print(f"Receiving address: {address}")

agent.wallet.synchronize()

print(f"Wallet balance: {agent.wallet.get_balance()} sats")