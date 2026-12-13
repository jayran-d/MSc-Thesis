# MSc Thesis

Research prototype for economically autonomous software agents and machine-to-machine compute acquisition.

The project currently focuses on programmatic compute acquisition across heterogeneous providers using Bitcoin-funded accounts.

## Current functionality

- Bitcoin mainnet and Testnet4 wallet management.
- Blockchain synchronization using Mempool.space for mainnet.
- Bitcoin transaction preparation, signing and broadcasting.
- Provider-specific Bitcoin payment workflows.
- Common compute provider interface.
- Compute discovery, provisioning and termination.
- Provider-specific integration testing tools.

## Supported providers

| Provider | Payment | Supported rental model |
|---|---|---|
| SporeStack | Bitcoin | Fixed daily rentals |
| NoctHost | Bitcoin, including exchange-mediated deposits | Ongoing hourly rentals |

Additional monthly and annual pricing may be displayed for informational purposes.

## Project structure

```text
src/
├── agent/                  # Agent prototype
├── compute/
│   ├── models.py           # Common compute models
│   ├── provider.py         # Common provider interface
│   └── providers/
│       ├── sporestack/      # SporeStack integration
│       └── nocthost/        # NoctHost integration
├── wallet/                 # Bitcoin wallet and blockchain communication
├── debugging/              # API and transaction display utilities
├── scripts/                # Interactive CLI tools
├── mocks/                  # Simulated provider implementations
├── demos/                  # Experimental demonstrations
└── config.py               # Environment configuration

docs/
└── api-specs/              # Provider API specifications
```

## Setup

Python 3.10 or later is required.

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create the environment configuration:

```bash
cp .env.example .env
```

Configure provider credentials and the SSH public key path in `.env`.

Generate an SSH key pair if needed:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/thesis_compute -C "thesis-compute"
```

## Usage

Run `make help` to display available commands.

| Command | Description |
|---|---|
| `make compute` | Common compute management CLI |
| `make sporestack` | Direct SporeStack integration testing |
| `make nocthost` | Direct NoctHost integration testing |
| `make mainnet-wallet` | Mainnet wallet setup and inspection |
| `make testnet-payment` | Testnet4 payment demonstration |
| `make agent` | Minimal agent demonstration |

The common compute CLI is the primary interface for compute acquisition.

Provider-specific CLIs are intended for development, debugging, account management, funding and direct API integration testing.

## Wallet

BitcoinLib is used for wallet management and transaction construction, signing and broadcasting.

Mainnet UTXO synchronization uses the Mempool.space API to avoid inconsistencies observed with BitcoinLib's blockchain service providers.

Testnet4 currently uses BitcoinLib's existing synchronization functionality.

Payment amounts are represented internally as integer satoshis.

## Financial safeguards

Mainnet payments and live compute provisioning are disabled by default.

The following configuration variables control experimental spending:

| Variable | Description |
|---|---|
| `WALLET_ALLOW_MAINNET_PAYMENTS` | Enable mainnet Bitcoin payments |
| `WALLET_MAX_FEE_SATS` | Maximum Bitcoin transaction fee |
| `WALLET_MAX_TOTAL_SATS` | Maximum transaction expenditure, including fees |
| `COMPUTE_ALLOW_PROVISIONING` | Enable real compute provisioning |
| `COMPUTE_MAX_FIXED_COST_USD` | Maximum estimated fixed rental cost |
| `COMPUTE_MAX_HOURLY_COST_USD` | Maximum permitted hourly rental rate |

Real payments and provisioning through the CLIs require explicit human approval.

An hourly spending limit does not cap the total accumulated cost of an ongoing rental. Provider prices may also change between cost estimation and provisioning.

Payment attempt tracking is currently session-based. Previously attempted payments must be reconciled manually before retrying.
