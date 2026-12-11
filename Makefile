PYTHON := python3
SRC := src

.DEFAULT_GOAL := help

.PHONY: help sporestack mainnet-wallet mock-payment testnet-payment

sporestack:
	cd $(SRC) && $(PYTHON) -m scripts.sporestack_cli

mainnet-wallet:
	cd $(SRC) && $(PYTHON) -m scripts.setup_mainnet_wallet

mock-payment:
	cd $(SRC) && $(PYTHON) -m scripts.mock_payment_demo

testnet-payment:
	cd $(SRC) && $(PYTHON) -m scripts.send_testnet_payment