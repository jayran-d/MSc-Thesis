PYTHON := python3
SRC := src

.DEFAULT_GOAL := help

.PHONY: help compute sporestack nocthost eqvps mainnet-wallet testnet-payment agent

help:
	@echo "Available commands:"
	@echo "  make compute          - Common compute CLI"
	@echo "  make sporestack       - SporeStack testing CLI"
	@echo "  make nocthost         - NoctHost testing CLI"
	@echo "  make eqvps            - EQVPS testing CLI"
	@echo "  make mainnet-wallet   - Setup and inspect mainnet wallet"
	@echo "  make testnet-payment  - Testnet4 payment demonstration"
	@echo "  make agent            - Run agent demonstration"

compute:
	cd $(SRC) && $(PYTHON) -m scripts.compute_cli

sporestack:
	cd $(SRC) && $(PYTHON) -m scripts.sporestack_cli

nocthost:
	cd $(SRC) && $(PYTHON) -m scripts.nocthost_cli

eqvps:
	cd $(SRC) && $(PYTHON) -m scripts.eqvps_cli

mainnet-wallet:
	cd $(SRC) && $(PYTHON) -m scripts.setup_mainnet_wallet

testnet-payment:
	cd $(SRC) && $(PYTHON) -m demos.transaction_demo

agent:
	cd $(SRC) && $(PYTHON) -m agent.main