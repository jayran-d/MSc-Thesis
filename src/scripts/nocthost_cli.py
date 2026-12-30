import json
import os
import secrets
from decimal import Decimal
from getpass import getpass
from pathlib import Path

from nocthost import NoctHost, NoctHostError
from pydantic import BaseModel, ValidationError

from compute.providers.nocthost.models import (
    APIKeyRequest,
    APIKeyResponse,
    AuthResponse,
    Billing,
    BillingCycle,
    CurrenciesResponse,
    Deposit,
    DepositRequest,
    DepositResponse,
    LoginRequest,
    PricingResponse,
    ProvidersResponse,
    Quote,
    RegistrationRequest,
    Server,
    ServerLaunchRequest,
    TokenScope,
    User,
)
from compute.providers.nocthost.payments import (
    deposit_to_bitcoin_payment,
    fetch_deposit,
    fetch_deposits,
    payment_expiration,
    verify_deposit,
)
from scripts.utils import confirm_payment, prepare_mainnet_payment


def print_response(data) -> None:
    if isinstance(data, BaseModel):
        print(data.model_dump_json(indent=4))
    else:
        print(json.dumps(data, indent=4))


# Onboarding and authentication


def register(client: NoctHost) -> NoctHost:
    email = input("Email: ").strip()
    password = getpass("Password: ")

    request = RegistrationRequest(email=email, password=password)

    if input("Confirm registration (yes/no): ").strip().lower() != "yes":
        return client

    data = client.request(
        "POST",
        "/auth/register",
        body=request.model_dump(by_alias=True, mode="json"),
        auth=False,
    )

    response = AuthResponse.model_validate(data)

    print("\nRegistration successful.")
    print_response(response.user)

    return NoctHost(api_key=response.access_token)


def login(client: NoctHost) -> NoctHost:
    email = input("Email: ").strip()
    password = getpass("Password: ")

    request = LoginRequest(email=email, password=password)

    data = client.request(
        "POST",
        "/auth/login",
        body=request.model_dump(by_alias=True, mode="json"),
        auth=False,
    )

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
            TokenScope.BILLING,
        ],
        max_servers=1,
    )

    print("\n=== API Key Configuration ===")
    print_response(request)

    if input("\nConfirm API key creation (yes/no): ").strip().lower() != "yes":
        return client

    # NoctHost requires a login session to create account-wide API keys.
    data = client.request(
        "POST",
        "/account/api-tokens",
        body=request.model_dump(by_alias=True, exclude_none=True, mode="json"),
    )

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


# Billing and payments


def get_billing(client: NoctHost) -> None:
    billing = Billing.model_validate(client.billing.get())

    print_response(billing)


def get_currencies(client: NoctHost) -> None:
    data = client.request("GET", "/billing/currencies")

    currencies = CurrenciesResponse.model_validate(data)

    print_response(currencies)


def get_deposit(client: NoctHost) -> None:
    deposit_id = input("Deposit ID: ").strip()

    deposit = fetch_deposit(client, deposit_id)

    print_response(deposit)


def list_deposits(client: NoctHost) -> None:
    deposits = fetch_deposits(client)

    if not deposits:
        print("No deposits found.")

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

    amount_usd = Decimal(input("Deposit amount in whole USD [5]: ").strip() or "5")

    if not amount_usd.is_finite() or amount_usd != amount_usd.to_integral_value():
        raise ValueError("Enter a whole USD amount.")

    if amount_usd < minimum:
        raise ValueError(f"Minimum Bitcoin deposit is ${minimum}.")

    tax = client.request("GET", "/billing/tax")

    print("\n=== Tax Information ===")
    print_response(tax)

    if tax.get("needsCountry"):
        raise RuntimeError(
            "Complete your billing country information before depositing."
        )

    sanctions_attested = None

    if currencies.sanctions_attested_at is None:
        print("\nNoctHost requires a sanctions declaration.")
        print("Review the declaration in your NoctHost dashboard first.")

        if (
            input("Have you reviewed and agreed to the declaration? (yes/no): ")
            .strip()
            .lower()
            != "yes"
        ):
            return None

        sanctions_attested = True

    request = DepositRequest(
        amount_usd=amount_usd, pay_currency="btc", sanctions_attested=sanctions_attested
    )

    print("\n=== Deposit Request ===")
    print_response(request)

    if input("\nCreate deposit request (yes/no): ").strip().lower() != "yes":
        return None

    body = request.model_dump(by_alias=True, exclude_none=True, mode="json")
    body["amountUsd"] = int(amount_usd)

    data = client.request("POST", "/billing/deposit", body=body)

    deposit = DepositResponse.model_validate(data).deposit

    print("\n=== Deposit Created ===")
    print_response(deposit)
    print("\nNo Bitcoin has been sent.")

    payment = deposit_to_bitcoin_payment(deposit)
    print("\n=== Bitcoin Payment Instructions ===")
    print_response(payment)

    return deposit


def pay_deposit(client: NoctHost, attempted_deposits: set[str]) -> None:
    deposit_id = input("Deposit ID: ").strip()

    if not deposit_id or deposit_id in attempted_deposits:
        raise ValueError("Missing deposit ID or payment already attempted.")

    deposit = fetch_deposit(client, deposit_id)
    if deposit.id != deposit_id:
        raise ValueError("Deposit ID mismatch.")

    payment = deposit_to_bitcoin_payment(deposit)
    print_response(deposit)
    print(f"Payment expires: {payment_expiration(deposit)}")
    wallet, tx, max_fee, max_total = prepare_mainnet_payment(payment)

    if not confirm_payment():
        return

    verify_deposit(client, deposit)
    attempted_deposits.add(deposit_id)
    txid = wallet.execute_payment(
        tx,
        payment=payment,
        approved=True,
        max_fee_sats=max_fee,
        max_total_sats=max_total,
    )
    print(f"Transaction ID: {txid}")
    print(f"Explorer: https://mempool.space/tx/{txid}")
    print("Check deposit status before making another payment.")


# Compute discovery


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


def select_quote(client: NoctHost) -> tuple[Quote, int]:
    provider_id = input("Infrastructure provider ID: ").strip()
    plan_id = input("Plan ID: ").strip()
    region_id = input("Region ID: ").strip()
    os_id = int(input("OS ID [2284 - Ubuntu 24.04]: ").strip() or "2284")

    if not provider_id or not plan_id or not region_id or os_id <= 0:
        raise ValueError("Provider, plan, region and valid OS ID are required.")

    return fetch_quote(client, provider_id, plan_id, region_id, os_id), os_id


def fetch_quote(
    client: NoctHost, provider_id: str, plan_id: str, region_id: str, os_id: int
) -> Quote:
    data = client.servers.quote(
        plan_id=plan_id,
        region_id=region_id,
        provider_id=provider_id,
        os_id=os_id,
        billing_cycle=BillingCycle.HOURLY.value,
        auto_backup=False,
        public_ipv4=True,
    )
    return Quote.model_validate(data)


def get_provisioning_quote(client: NoctHost) -> None:
    quote, _ = select_quote(client)
    print_response(quote)
    print("Quote only. No server has been created.")


def get_public_catalogue(client: NoctHost) -> None:
    # Public catalogue does not require authentication.
    # Its full response structure is not formally defined in the OpenAPI schema.
    data = client.public.deployable()

    print_response(data)


# Server management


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


def validate_quote(quote: Quote, max_hourly: Decimal) -> None:
    if quote.refusal or not quote.covers:
        raise ValueError(quote.refusal or "Insufficient account balance.")

    if not quote.public_ipv4 or quote.billing_cycle != BillingCycle.HOURLY:
        raise ValueError("Only hourly rentals with public IPv4 are supported.")

    if not max_hourly.is_finite() or not 0 < quote.hourly_price <= max_hourly:
        raise ValueError("Hourly price exceeds the configured limit.")

    if quote.first_charge_usd != 0 or quote.backup_hourly_price != 0:
        raise ValueError("Unexpected additional provisioning charges.")


def launch_server(client: NoctHost) -> None:
    quote, os_id = select_quote(client)
    print("\n=== Provisioning Quote ===")
    print_response(quote)

    max_hourly = Decimal(os.getenv("COMPUTE_MAX_HOURLY_COST_USD", "0.05"))
    validate_quote(quote, max_hourly)

    hostname = input("Hostname [agent-server]: ").strip() or "agent-server"
    default_key = os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/thesis_compute.pub")
    key_path = Path(
        input(f"SSH public key path [{default_key}]: ").strip() or default_key
    ).expanduser()
    ssh_key = key_path.read_text().strip()

    if not ssh_key.startswith(("ssh-ed25519 ", "ssh-rsa ", "ecdsa-sha2-")):
        raise ValueError("Invalid or unsupported SSH public key.")

    # NoctHost requires a password even with SSH password login disabled.
    request = ServerLaunchRequest(
        label=hostname,
        plan_id=quote.plan_id,
        region_id=quote.region_id,
        provider_id=quote.provider_id,
        os_id=os_id,
        password=secrets.token_urlsafe(24) + "Aa1!",
        ssh_key=ssh_key,
        ssh_password_login=False,
        billing_cycle=BillingCycle.HOURLY,
        auto_backup=False,
    )

    print(f"Hostname: {hostname}")
    print(f"OS ID: {os_id}")
    print(f"SSH public key: {key_path}")
    print(f"Hourly cost: ${quote.hourly_price}")
    print(f"Maximum hourly cost: ${max_hourly}")
    print("Billing continues until termination, even when stopped.")

    if os.getenv("COMPUTE_ALLOW_PROVISIONING", "false").strip().lower() != "true":
        print("Provisioning disabled. No server has been created.")
        return

    if input("Type 'yes' to provision this server: ").strip() != "yes":
        return

    current = fetch_quote(
        client, request.provider_id, request.plan_id, request.region_id, os_id
    )
    validate_quote(current, max_hourly)
    if (
        current.provider_id,
        current.plan_id,
        current.region_id,
        current.hourly_price,
    ) != (quote.provider_id, quote.plan_id, quote.region_id, quote.hourly_price):
        raise ValueError("Quote changed. Request a new quote.")

    data = client.servers.create(
        label=request.label,
        plan_id=request.plan_id,
        region_id=request.region_id,
        provider_id=request.provider_id,
        os_id=request.os_id,
        password=request.password,
        ssh_key=request.ssh_key,
        ssh_password_login=False,
        billing_cycle=request.billing_cycle.value,
        auto_backup=False,
        public_ipv4=True,
    )
    print_response(Server.model_validate(data))
    print("Server launch requested. Check server status before retrying.")


def delete_server(client: NoctHost) -> None:
    server_id = input("Server ID: ").strip()
    if not server_id:
        raise ValueError("Server ID cannot be empty.")

    print_response(Server.model_validate(client.servers.get(server_id)))
    if input("Type DELETE to permanently terminate this server: ").strip() != "DELETE":
        return

    response = client.servers.destroy(server_id)
    if response.get("ok") is not True:
        raise RuntimeError("Server termination was not acknowledged.")
    print("Termination acknowledged. Check server status.")


# CLI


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
    print("17. Get provisioning quote")

    print("\n--- Server Management ---")
    print("12. List servers")
    print("13. Get server details")
    print("18. Launch server")
    print("19. Terminate server")

    print("\n--- Bitcoin Payments ---")
    print("14. Create Bitcoin deposit")
    print("15. Pay Bitcoin deposit")
    print("16. List deposits")

    print("\n0. Exit")
    print("==================================")


def main():
    client = NoctHost(api_key=os.getenv("NOCTHOST_API_KEY"))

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
                    create_deposit(client)

                case "15":
                    pay_deposit(client, attempted_deposits)

                case "16":
                    list_deposits(client)

                case "17":
                    get_provisioning_quote(client)

                case "18":
                    launch_server(client)

                case "19":
                    delete_server(client)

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
