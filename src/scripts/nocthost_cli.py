import os
import json
import config

from getpass import getpass

from nocthost import NoctHost, NoctHostError
from pydantic import BaseModel, ValidationError

from compute.providers.nocthost.models import (
    RegistrationRequest,
    LoginRequest,
    AuthResponse,
    APIKeyRequest,
    APIKeyResponse,
    TokenScope,
    User,
    Billing,
    ProvidersResponse,
    PricingResponse,
    CurrenciesResponse,
    DepositResponse,
    Server,
    Deposit,
    DepositRequest,
    DepositStatus
)

from decimal import Decimal
from datetime import datetime, timezone

from wallet.service import WalletService
from wallet.models import BitcoinPayment
from debugging.wallet_debug import print_transaction

def print_response(data) -> None:
    if isinstance(data, BaseModel):
        print(data.model_dump_json(indent=4))
    else:
        print(json.dumps(data, indent=4))


# --------------------------------------------------
# Onboarding and authentication
# --------------------------------------------------

def register(client: NoctHost) -> NoctHost:
    email = input("Email: ").strip()
    password = getpass("Password: ")

    request = RegistrationRequest(email=email, password=password)

    if input("Confirm registration (yes/no): ").strip().lower() != "yes":
        return client

    data = client.request("POST", "/auth/register", body=request.model_dump(by_alias=True, mode="json"), auth=False)

    response = AuthResponse.model_validate(data)

    print("\nRegistration successful.")
    print_response(response.user)

    return NoctHost(api_key=response.access_token)


def login(client: NoctHost) -> NoctHost:
    email = input("Email: ").strip()
    password = getpass("Password: ")

    request = LoginRequest(email=email, password=password)

    data = client.request("POST", "/auth/login", body=request.model_dump(by_alias=True, mode="json"), auth=False)

    # Accounts with 2FA enabled require an additional authentication step.
    if data.get("mfaRequired"):
        raise ValueError("Two-factor login is not implemented yet.")

    response = AuthResponse.model_validate(data)

    print("\nLogin successful.")
    print_response(response.user)

    return NoctHost(api_key=response.access_token)


def set_api_key() -> NoctHost:
    api_key = getpass("NoctHost API key: ").strip()

    if not api_key:
        raise ValueError("API key cannot be empty.")

    client = NoctHost(api_key=api_key)

    # Verify the supplied API key before using it.
    user = User.model_validate(client.me())

    print("\nAPI key authenticated.")
    print_response(user)

    return client


def create_api_key(client: NoctHost) -> NoctHost:
    name = input("API key name: ").strip()

    # Only request permissions relevant to our experiments.
    request = APIKeyRequest(
        name=name,
        scopes=[
            TokenScope.READ,
            TokenScope.DEPLOY,
            TokenScope.DESTROY,
            TokenScope.BILLING
        ],
        max_servers=1
    )

    print("\n=== API Key Configuration ===")
    print_response(request)

    if input("\nConfirm API key creation (yes/no): ").strip().lower() != "yes":
        return client

    # NoctHost requires a login session to create account-wide API keys.
    data = client.request("POST", "/account/api-tokens", body=request.model_dump(by_alias=True, exclude_none=True, mode="json"))

    response = APIKeyResponse.model_validate(data)

    print("\nAPI key created successfully.")
    print_response(response.meta)

    # The full key is only returned once.
    print(f"\nAPI key: {response.token}")
    print("Store this securely in your .env file.")

    authenticated_client = NoctHost(api_key=response.token)

    # Verify the newly created API key.
    User.model_validate(authenticated_client.me())

    return authenticated_client


def get_account(client: NoctHost) -> None:
    user = User.model_validate(client.me())

    print_response(user)


# --------------------------------------------------
# Billing and payments
# --------------------------------------------------

def get_billing(client: NoctHost) -> None:
    billing = Billing.model_validate(client.billing.get())

    print_response(billing)


def get_currencies(client: NoctHost) -> None:
    data = client.request("GET", "/billing/currencies")

    currencies = CurrenciesResponse.model_validate(data)

    print_response(currencies)


def fetch_deposit(client: NoctHost, deposit_id: str) -> Deposit:
    data = client.request("GET", f"/billing/deposits/{deposit_id}")

    return DepositResponse.model_validate(data).deposit


def get_deposit(client: NoctHost) -> None:
    deposit_id = input("Deposit ID: ").strip()

    deposit = fetch_deposit(client, deposit_id)

    print_response(deposit)


def list_deposits(client: NoctHost) -> None:
    data = client.request("GET", "/billing/deposits")

    deposits = [Deposit.model_validate(item) for item in data["deposits"]]

    if not deposits:
        print("No deposits found.")
        return

    for deposit in deposits:
        print_response(deposit)


def create_deposit(client: NoctHost) -> Deposit | None:
    data = client.request("GET", "/billing/currencies")

    currencies = CurrenciesResponse.model_validate(data)

    if not any(currency.id == "btc" for currency in currencies.currencies):
        raise RuntimeError("Bitcoin deposits are not available.")

    # Coin-specific minimum overrides the general deposit minimum.
    minimum = currencies.coin_min_usd.get("btc", currencies.min_usd)

    print(f"\nMinimum Bitcoin deposit: ${minimum}")

    amount_usd = Decimal("5")

    if amount_usd < minimum:
        raise ValueError(f"Minimum Bitcoin deposit is ${minimum}.")

    tax = client.request("GET", "/billing/tax")

    print("\n=== Tax Information ===")
    print_response(tax)

    if tax.get("needsCountry"):
        raise RuntimeError("Complete your billing country information before depositing.")

    sanctions_attested = None

    if currencies.sanctions_attested_at is None:
        print("\nNoctHost requires a sanctions declaration.")
        print("Review the declaration in your NoctHost dashboard first.")

        if input("Have you reviewed and agreed to the declaration? (yes/no): ").strip().lower() != "yes":
            return None

        sanctions_attested = True

    request = DepositRequest(
        amount_usd=amount_usd,
        pay_currency="btc",
        sanctions_attested=sanctions_attested
    )

    print("\n=== Deposit Request ===")
    print_response(request)

    if input("\nCreate deposit request (yes/no): ").strip().lower() != "yes":
        return None

    body = request.model_dump(by_alias=True, exclude_none=True, mode="json")
    body["amountUsd"] = int(amount_usd)

    print("\n=== Raw API Request ===")
    print_response(body)

    data = client.request("POST", "/billing/deposit", body=body)

    print("\n=== Raw API Response ===")
    print_response(data)

    deposit = DepositResponse.model_validate(data).deposit

    validate_deposit(deposit)
    payment = deposit_to_bitcoin_payment(deposit)

    print("\n=== Bitcoin Payment Instructions ===")
    print_response(payment)

    print("\n=== Deposit Created ===")
    print_response(deposit)

    print("\nNo Bitcoin has been sent.")

    return deposit


def deposit_to_bitcoin_payment(deposit: Deposit) -> BitcoinPayment:
    if deposit.exchange is not None:
        exchange = deposit.exchange

        if exchange.coin.lower() != "btc" or exchange.network.lower() != "bitcoin":
            raise ValueError("Exchange does not accept native Bitcoin.")

        if exchange.network_foreign or exchange.memo:
            raise ValueError("Unsupported exchange payment requirements.")

        address = exchange.address
        amount_btc = exchange.amount_from

    else:
        if not deposit.coin or deposit.coin.lower() != "btc":
            raise ValueError("Deposit is not a Bitcoin deposit.")

        address = deposit.address
        amount_btc = deposit.amount_crypto

    if not address:
        raise ValueError("Missing Bitcoin address.")

    if amount_btc is None or not amount_btc.is_finite() or amount_btc <= 0:
        raise ValueError("Invalid Bitcoin amount.")

    amount_sats = amount_btc * 100_000_000

    if amount_sats != amount_sats.to_integral_value():
        raise ValueError("Invalid fractional satoshi amount.")

    return BitcoinPayment(address=address, amount_sats=int(amount_sats))


def payment_expiration(deposit: Deposit) -> datetime:
    if deposit.expires_at is None or deposit.expires_at.tzinfo is None:
        raise ValueError("Deposit has no valid expiration time.")

    if deposit.exchange is None:
        return deposit.expires_at

    if deposit.exchange.expires_at.tzinfo is None:
        raise ValueError("Exchange has no valid expiration time.")

    # The exchange quote may expire before the deposit.
    return min(deposit.expires_at, deposit.exchange.expires_at)


def validate_deposit(deposit: Deposit) -> None:
    if deposit.status != DepositStatus.PENDING:
        raise ValueError(f"Deposit is not pending: {deposit.status.value}")

    if deposit.exchange is not None and deposit.exchange.status.lower() != "waiting":
        raise ValueError(f"Exchange is not waiting for payment: {deposit.exchange.status}")

    remaining = (payment_expiration(deposit) - datetime.now(timezone.utc)).total_seconds()

    if remaining < 600:
        raise ValueError("Payment instructions expire too soon.")


def verify_deposit(client: NoctHost, original: Deposit) -> None:
    validate_deposit(original)

    current = fetch_deposit(client, original.id)
    validate_deposit(current)

    if current.id != original.id:
        raise RuntimeError("Deposit ID changed.")

    if current.price_usd != original.price_usd:
        raise RuntimeError("Deposit price changed.")

    if current.expires_at != original.expires_at:
        raise RuntimeError("Deposit expiration changed.")

    if (current.exchange is None) != (original.exchange is None):
        raise RuntimeError("Deposit payment route changed or is missing.")

    if deposit_to_bitcoin_payment(current) != deposit_to_bitcoin_payment(original):
        raise RuntimeError("Bitcoin payment instructions changed.")

    if original.exchange is not None:
        if current.exchange.trade_id != original.exchange.trade_id:
            raise RuntimeError("Exchange trade ID changed.")

        if current.exchange.expires_at != original.exchange.expires_at:
            raise RuntimeError("Exchange expiration changed.")


def pay_deposit(client: NoctHost, deposits: dict[str, Deposit], attempted_deposits: set[str]) -> None:
    allow_mainnet = os.getenv("ALLOW_MAINNET_PAYMENTS", "false").strip().lower() == "true"

    if not allow_mainnet:
        raise PermissionError("Mainnet payments are disabled.")

    deposit_id = input("Deposit ID: ").strip()

    if deposit_id in attempted_deposits:
        raise RuntimeError("Payment already attempted. Check the transaction and deposit status.")

    # Retrieve an existing deposit if it is not stored locally.
    if deposit_id not in deposits:
        deposits[deposit_id] = fetch_deposit(client, deposit_id)

    deposit = deposits[deposit_id]

    verify_deposit(client, deposit)

    payment = deposit_to_bitcoin_payment(deposit)

    max_fee_sats = int(os.getenv("MAX_MAINNET_FEE_SATS", "1000"))
    max_total_sats = int(os.getenv("MAX_MAINNET_TOTAL_SATS", "0"))

    if max_fee_sats <= 0 or max_total_sats <= 0:
        raise ValueError("Invalid mainnet spending limits.")

    if payment.amount_sats >= max_total_sats:
        raise PermissionError("Payment exceeds the spending limit before fees.")

    wallet = WalletService(
        wallet_name=os.getenv("MAINNET_WALLET_NAME", "thesis-mainnet-wallet"),
        network="bitcoin",
        allow_mainnet=True
    )

    print("\n=== Bitcoin Payment ===")
    print(f"Deposit ID: {deposit.id}")
    print(f"Recipient:  {payment.address}")
    print(f"Amount:     {payment.amount_sats:,} sats")
    print(f"Price USD:  {deposit.price_usd}")
    print(f"VAT rate:   {deposit.vat_rate}")
    print(f"VAT mode:   {deposit.vat_mode}")
    print(f"Expires at: {payment_expiration(deposit)}")

    transaction = wallet.prepare_payment(payment.address, payment.amount_sats)

    input_total = sum(tx_input.value for tx_input in transaction.inputs)
    output_total = sum(tx_output.value for tx_output in transaction.outputs)

    fee_sats = input_total - output_total
    total_sats = payment.amount_sats + fee_sats

    # Verify the recipient and ensure all remaining outputs belong to us.
    recipient_total = sum(output.value for output in transaction.outputs if output.address == payment.address)

    if recipient_total != payment.amount_sats:
        raise RuntimeError("Transaction payment amount does not match the deposit.")

    wallet_addresses = set(wallet.wallet.addresslist())

    for output in transaction.outputs:
        if output.address != payment.address and output.address not in wallet_addresses:
            raise RuntimeError("Transaction contains an unexpected output.")

    if fee_sats < 0 or fee_sats > max_fee_sats:
        raise PermissionError("Transaction fee exceeds the permitted limit.")

    if total_sats > max_total_sats:
        raise PermissionError("Transaction exceeds the total spending limit.")

    print_transaction(transaction, payment.address)

    print("\n=== Spending Summary ===")
    print(f"Payment:       {payment.amount_sats:,} sats")
    print(f"Fee:           {fee_sats:,} sats")
    print(f"Total cost:    {total_sats:,} sats")
    print(f"Maximum fee:   {max_fee_sats:,} sats")
    print(f"Maximum total: {max_total_sats:,} sats")

    print("\nWARNING: This is a real, irreversible Bitcoin mainnet payment.")

    if input("Type 'PAY' to broadcast the transaction: ").strip() != "PAY":
        print("Payment cancelled.")
        return

    # Recheck the deposit after human approval.
    verify_deposit(client, deposit)

    # Prevent retries if broadcasting succeeds but the response is lost.
    attempted_deposits.add(deposit.id)

    txid = wallet.execute_payment(
        transaction,
        payment=payment,
        approved=True,
        max_fee_sats=max_fee_sats,
        max_total_sats=max_total_sats
    )

    print("\n=== Payment Broadcast ===")
    print(f"Transaction ID: {txid}")
    print(f"Deposit ID:     {deposit.id}")
    print(f"Explorer:       https://mempool.space/tx/{txid}")

    print("\nPayment broadcast does not mean the deposit has been credited.")
    print("Use Get Deposit to check its status.")


# --------------------------------------------------
# Compute discovery
# --------------------------------------------------

def get_providers(client: NoctHost) -> None:
    data = client.servers.providers()

    response = ProvidersResponse.model_validate(data)

    print_response(response)


def get_pricing(client: NoctHost) -> None:
    provider = input("Infrastructure provider (optional): ").strip()
    region = input("Region (optional): ").strip()

    # Only discover VPS offers for now.
    params = {"kind": "vps"}

    if provider:
        params["provider"] = provider

    if region:
        params["region"] = region

    data = client.request("GET", "/pricing", query=params)

    pricing = PricingResponse.model_validate(data)

    print(f"\n=== Pricing ({pricing.currency}) ===")
    print(f"Number of offers: {pricing.count}\n")

    for plan in pricing.offers:
        print(
            f"{plan.provider_id:<15} "
            f"{plan.plan_id:<30} "
            f"{plan.region_id:<10} "
            f"{plan.vcpu} vCPU | "
            f"{plan.ram_gb} GB RAM | "
            f"{plan.disk_gb} GB Disk | "
            f"${plan.your_hourly_price}/hour | "
            f"${plan.your_monthly_price}/month"
        )


def get_public_catalogue(client: NoctHost) -> None:
    # Public catalogue does not require authentication.
    # Its full response structure is not formally defined in the OpenAPI schema.
    data = client.public.deployable()

    print_response(data)


# --------------------------------------------------
# Server management
# --------------------------------------------------

def list_servers(client: NoctHost) -> None:
    data = client.servers.list()

    # The SDK already unwraps the server list from the response.
    servers = [Server.model_validate(server) for server in data]

    if not servers:
        print("\nNo servers found.")
        return

    for server in servers:
        print_response(server)


def get_server(client: NoctHost) -> None:
    server_id = input("Server ID: ").strip()

    server = Server.model_validate(client.servers.get(server_id))

    print_response(server)


# --------------------------------------------------
# CLI
# --------------------------------------------------

def print_menu() -> None:
    print("\n========== NoctHost CLI ==========")

    print("\n--- Onboarding ---")
    print("1. Register account")
    print("2. Login")
    print("3. Set API key")
    print("4. Create API key")
    print("5. Get account")

    print("\n--- Billing ---")
    print("6. Get billing")
    print("7. Get supported currencies")
    print("8. Get deposit")

    print("\n--- Compute Discovery ---")
    print("9. List infrastructure providers")
    print("10. Get pricing")
    print("11. Get public compute catalogue")

    print("\n--- Server Management ---")
    print("12. List servers")
    print("13. Get server details")

    print("\n--- Bitcoin Payments ---")
    print("14. Create Bitcoin deposit")
    print("15. Pay Bitcoin deposit")
    print("16. List deposits")

    print("\n0. Exit")
    print("==================================")


def main():
    client = NoctHost(api_key=os.getenv("NOCTHOST_API_KEY"))

    deposits: dict[str, Deposit] = {}
    attempted_deposits: set[str] = set()

    while True:
        print_menu()

        try:
            choice = input("Select option: ").strip()

            match choice:
                case "1":
                    client = register(client)

                case "2":
                    client = login(client)

                case "3":
                    client = set_api_key()

                case "4":
                    client = create_api_key(client)

                case "5":
                    get_account(client)

                case "6":
                    get_billing(client)

                case "7":
                    get_currencies(client)

                case "8":
                    get_deposit(client)

                case "9":
                    get_providers(client)

                case "10":
                    get_pricing(client)

                case "11":
                    get_public_catalogue(client)

                case "12":
                    list_servers(client)

                case "13":
                    get_server(client)

                case "14":
                    deposit = create_deposit(client)

                    if deposit is not None:
                        deposits[deposit.id] = deposit

                case "15":
                    pay_deposit(client, deposits, attempted_deposits)

                case "16":
                    list_deposits(client)

                case "0":
                    break

                case _:
                    print("Invalid option.")

        except NoctHostError as e:
            print("\n=== NoctHost API Error ===")
            print(f"Status:     {e.status}")
            print(f"Code:       {e.code}")
            print(f"Message:    {e.message}")
            print(f"Request ID: {e.request_id}")

        except ValidationError as e:
            print("\n=== Model Validation Error ===")

            # Avoid exposing passwords or tokens in validation errors.
            print(e.json(include_input=False, include_context=False))

        except KeyboardInterrupt:
            print("\nExiting...")
            break

        except Exception as e:
            print(f"\nError: {e}")


if __name__ == "__main__":
    main()
