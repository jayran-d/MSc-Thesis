# MSc Thesis

This repository contains the prototype for my MSc thesis at TU Delft. The goal is to explore how autonomous agents can fund themselves and acquire the computing resources they need to keep running.

The current focus is on renting VPS servers from different providers using a common interface and funding provider accounts with Bitcoin. Eventually, this will be integrated into Superorganism so agents can use their own funds to buy compute.

## Compute providers

| Provider | Rental model |
| --- | --- |
| [SporeStack](https://sporestack.com) | Fixed daily rentals |
| [NoctHost](https://nocthost.com) | Ongoing hourly rentals |
| [EQVPS](https://eqvps.com) | Monthly prepaid rentals, with NAT or dedicated IP options |

Providers have their own APIs, payment flows and billing models. EQVPS has been tested with a NAT VPS; the dedicated IPv4 flow still needs testing. The common compute interface makes it possible to work with them without having to deal with all those differences in the rest of the application.

## Project structure

```text
src/
├── agent/          # Initial agent implementation
├── compute/        # Common compute models and provider interface
│   └── providers/  # SporeStack, NoctHost and EQVPS integrations
├── wallet/         # Bitcoin wallet and transaction handling
├── scripts/        # Interactive CLIs
├── debugging/      # Debugging and output helpers
├── demos/          # Small experiments
└── mocks/          # Mock implementations
```

## Getting started

Create a Python virtual environment and install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the root of the project and configure the providers you want to use.

```env
# Provider credentials
SPORESTACK_TOKEN=
NOCTHOST_API_KEY=
EQVPS_API_TOKEN=

# SSH
SSH_PUBLIC_KEY_PATH=~/.ssh/thesis_compute.pub

# Wallet
MAINNET_WALLET_NAME=thesis-mainnet-wallet
WALLET_ALLOW_MAINNET_PAYMENTS=false
WALLET_MAX_FEE_SATS=1000
WALLET_MAX_TOTAL_SATS=20000

# Compute
COMPUTE_ALLOW_PROVISIONING=false
COMPUTE_MAX_FIXED_COST_USD=1.00
COMPUTE_MAX_HOURLY_COST_USD=0.05
COMPUTE_MAX_MONTHLY_COST_USD=3.00
```

Use an existing SSH key or generate one if you don't have one yet:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/thesis_compute
```

## Usage

| Command | Description |
| --- | --- |
| `make compute` | Discover, rent and manage servers across providers |
| `make sporestack` | Work directly with SporeStack |
| `make nocthost` | Work directly with NoctHost |
| `make eqvps` | Work directly with EQVPS |
| `make mainnet-wallet` | Set up or inspect the Bitcoin wallet |

### Compute CLI

The common compute CLI is currently only responsible for compute-related operations. It provides a provider-independent way to browse offers, rent servers, list running servers, get server details and terminate them.

### Provider CLIs

The individual provider CLIs are used to set up accounts, handle authentication, check balances and fund accounts using Bitcoin. They also allow us to test each provider directly, including its compute and payment functionality.

For now, we set up and fund an account through its provider CLI, then use the common compute CLI to rent and manage servers. Account setup and payments are not yet part of the common interface.

### Wallet and payments

The wallet uses BitcoinLib for wallet and transaction management, and Mempool.space to retrieve mainnet UTXOs.

The general payment flow is:

1. Create a top-up invoice or deposit with a provider.
2. Retrieve its Bitcoin payment address and amount.
3. Review and approve the transaction.
4. Wait for the provider to confirm the payment and credit the account.
5. Use the account balance to rent compute.

Real payments and provisioning are disabled by default. Enable them in the `.env` file when needed. The spending limits help prevent accidental purchases and excessive fees, but ongoing rentals can continue to cost money until cancelled or terminated. If a payment is interrupted, check the transaction and provider status before trying again.

See [TODO.md](TODO.md) for smaller tasks and things that still need to be looked at.
