import json
import os
from decimal import Decimal
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from dotenv import set_key
from pydantic import BaseModel, ValidationError

import config
from compute.providers.eqvps.client import EQVPSClient, EQVPSError
from compute.providers.eqvps.models import (
    AuthResponse,
    CancellationRequest,
    CancellationType,
    OrderRequest,
    PaymentIntent,
)
from compute.providers.eqvps.payments import (
    extract_checkout_token,
    intent_to_bitcoin_payment,
    verify_intent,
)
from scripts.utils import confirm_payment, prepare_mainnet_payment

# Multiple payment intents can belong to the same checkout.
attempted_checkouts: set[str] = set()


def print_header(title: str):
    print(f"\n========== {title} ==========")


def print_json(data):
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    elif isinstance(data, list):
        data = [
            item.model_dump(mode="json") if isinstance(item, BaseModel) else item
            for item in data
        ]

    print(json.dumps(data, indent=4))


def save_token(token: str):
    env_path = config.ROOT / ".env"
    set_key(str(env_path), "EQVPS_API_TOKEN", token)

    print("API token saved to .env.")


def configure_token(client: EQVPSClient, response: AuthResponse):
    client.set_token(response.token)

    print("API token received.")
    print(f"Token type:    {response.token_type}")
    print(f"Token length:  {len(response.token)}")
    print(f"Expires at:    {response.token_expires_at}")

    if input("Save token to .env? [y/N]: ").strip().lower() == "y":
        save_token(response.token)


def register_account(client: EQVPSClient):
    print_header("Register Account")

    email = input("Email: ").strip()

    if not email:
        raise ValueError("Email cannot be empty.")

    print("Registration creates a new EQVPS account.")
    print("Use a real email address that you control.")

    if input("Register new account? [y/N]: ").strip().lower() != "y":
        return

    response = client.register(email)

    configure_token(client, response)


def login(client: EQVPSClient):
    print_header("Login")

    email = input("Email: ").strip()
    password = getpass("Password: ")

    if not email or not password:
        raise ValueError("Email and password are required.")

    response = client.login(email, password)

    configure_token(client, response)


def set_token(client: EQVPSClient):
    print_header("Set API Token")

    token = getpass("API token: ").strip()

    client.set_token(token)

    print("API token configured.")

    if input("Save token to .env? [y/N]: ").strip().lower() == "y":
        save_token(token)


def get_balance(client: EQVPSClient):
    print_header("Account Balance")

    balance = client.get_balance()

    print(f"Total balance: ${balance.balance:.2f}")
    print(f"Real balance:  ${balance.real_balance:.2f}")
    print(f"Promo balance: ${balance.promo_balance:.2f}")
    print(f"Promo scope:   {balance.promo_scope}")


def top_up_balance(client: EQVPSClient):
    print_header("Top Up Balance")

    amount = Decimal(input("Amount in USD [3]: ").strip() or "3")

    if not amount.is_finite() or amount < 3:
        raise ValueError("Minimum top-up is $3.")

    print(f"\nTop-up amount: ${amount:.2f}")

    if input("Create top-up invoice? [y/N]: ").strip().lower() != "y":
        return

    response = client.top_up_balance(amount)
    print(response.model_dump_json(indent=4))
    print("\nNo Bitcoin has been sent.")


def print_payment_intent(intent: PaymentIntent):
    print(intent.model_dump_json(indent=4))


def create_payment_intent(client: EQVPSClient):
    print_header("Create Bitcoin Payment Intent")

    checkout_url = getpass("Checkout URL: ").strip()
    checkout_token = extract_checkout_token(checkout_url)

    if input("Request Bitcoin payment instructions? [y/N]: ").strip().lower() != "y":
        return

    intent = client.create_payment_intent(checkout_token)

    print_payment_intent(intent)
    print("\nNo Bitcoin has been sent.")


def pay_intent(client: EQVPSClient):
    print_header("Pay Bitcoin Payment Intent")

    checkout_url = getpass("Checkout URL: ").strip()
    checkout_token = extract_checkout_token(checkout_url)
    intent_id = input("Intent ID: ").strip()

    if not intent_id:
        raise ValueError("Intent ID is required.")

    if checkout_token in attempted_checkouts:
        raise ValueError("Payment already attempted for this checkout.")

    intent = client.get_payment_intent(checkout_token, intent_id)

    if intent.id != intent_id:
        raise ValueError("Payment intent ID mismatch.")

    payment = intent_to_bitcoin_payment(intent)

    print("\nPayment details:")
    print(f"Intent ID: {intent.id}")
    print(f"Invoice amount: ${intent.amount}")
    print(f"Bitcoin amount: {intent.coin_amount} BTC")
    print(f"Amount: {payment.amount_sats} sats")
    print(f"Recipient: {payment.address}")
    print(f"Expires at: {intent.expires_at}")

    wallet, transaction, max_fee_sats, max_total_sats = prepare_mainnet_payment(payment)

    if not confirm_payment():
        print("Payment cancelled.")
        return

    verify_intent(client, checkout_token, intent)

    # Track before broadcasting because the broadcast outcome may be uncertain.
    attempted_checkouts.add(checkout_token)

    txid = wallet.execute_payment(
        transaction,
        payment=payment,
        approved=True,
        max_fee_sats=max_fee_sats,
        max_total_sats=max_total_sats,
    )

    print(f"\nTransaction ID: {txid}")
    print(f"Explorer: https://mempool.space/tx/{txid}")
    print("Check payment intent status and account balance to confirm settlement.")


def get_payment_intent(client: EQVPSClient):
    print_header("Get Payment Intent")

    checkout_url = getpass("Checkout URL: ").strip()
    checkout_token = extract_checkout_token(checkout_url)
    intent_id = input("Intent ID: ").strip()

    if not intent_id:
        raise ValueError("Intent ID is required.")

    intent = client.get_payment_intent(checkout_token, intent_id)

    print_payment_intent(intent)


def get_checkout(client: EQVPSClient):
    print_header("Get Checkout")

    checkout_url = getpass("Checkout URL: ").strip()
    checkout_token = extract_checkout_token(checkout_url)

    checkout = client.get_checkout(checkout_token)

    print(checkout.model_dump_json(indent=4))


def list_products(client: EQVPSClient):
    print_header("Available Products")

    products = client.get_products()

    for product in products:
        specs = product.specs

        print(f"\n{product.name} ({product.slug})")
        print(f"  CPU:     {specs.vcpu} vCPU")
        print(f"  RAM:     {specs.memory_mb} MB")
        print(f"  Disk:    {specs.disk_gb} GB")
        print(f"  Network: {specs.network.value}")
        print(f"  IPv4:    {specs.ipv4}")

        for plan in product.plans:
            print(f"  Price:   ${plan.amount:.2f}/{plan.period.value}")

    print(f"\nTotal products: {len(products)}")


def list_operating_systems(client: EQVPSClient):
    print_header("Available Operating Systems")

    slug = input("Product slug: ").strip()

    product = next((p for p in client.get_products() if p.slug == slug), None)

    if product is None:
        raise ValueError("Unknown product.")

    print(f"\nOperating systems for {product.name}:")

    for operating_system in product.available_os:
        print(f"  {operating_system.id}: {operating_system.name}")


def get_order_limits(client: EQVPSClient):
    print_header("Order Pricing and Limits")

    product = input("Product slug: ").strip()
    months = int(input("Months [1]: ").strip() or "1")
    location = input("Location (de/fi, optional): ").strip() or None

    if not product:
        raise ValueError("Product slug is required.")

    if not 1 <= months <= 36:
        raise ValueError("Months must be between 1 and 36.")

    if location not in (None, "de", "fi"):
        raise ValueError("Invalid location.")

    limits = client.get_order_limits(product, months, location)
    print(limits.model_dump_json(indent=4))


def create_order(client: EQVPSClient):
    print_header("Order VPS")

    if os.getenv("COMPUTE_ALLOW_PROVISIONING", "false").lower() != "true":
        raise RuntimeError("Compute provisioning is disabled.")

    product_slug = input("Product slug: ").strip()
    os_id = int(input("Operating system ID: ").strip())
    hostname = input("Hostname: ").strip()
    location = input("Location [de/fi, blank=automatic]: ").strip() or None
    months = int(input("Months [1]: ").strip() or "1")

    ssh_key_path = Path(os.environ["SSH_PUBLIC_KEY_PATH"]).expanduser()
    ssh_key = ssh_key_path.read_text().strip()

    request = OrderRequest(
        product=product_slug,
        os_id=os_id,
        hostname=hostname,
        ssh_key=ssh_key,
        location=location,
        months=months,
        idempotency_key=uuid4().hex,
    )

    products = client.get_products()
    product = next((p for p in products if p.slug == product_slug), None)

    if product is None:
        raise ValueError("Unknown product.")

    operating_system = next((o for o in product.available_os if o.id == os_id), None)

    if operating_system is None:
        raise ValueError("Operating system not available for this product.")

    limits = client.get_order_limits(product_slug, months, location)
    balance = client.get_balance()

    max_cost = Decimal(os.getenv("COMPUTE_MAX_FIXED_COST_USD", "0"))

    if not max_cost.is_finite() or max_cost <= 0:
        raise ValueError("Invalid maximum provisioning cost.")

    if limits.currency != "USD" or balance.currency != "USD":
        raise ValueError("Unsupported currency.")

    if not limits.term_price.is_finite() or limits.term_price <= 0:
        raise ValueError("Invalid order price.")

    if limits.max_quantity < 1:
        raise ValueError("Product cannot currently be ordered.")

    if limits.term_price > max_cost:
        raise ValueError("Order exceeds maximum provisioning cost.")

    # Promo balance cannot be used for VPS orders.
    if balance.real_balance < limits.term_price:
        raise ValueError("Insufficient real account balance.")

    print("\nOrder details:")
    print(f"Product: {product.name}")
    print(f"Network: {product.specs.network.value}")
    print(f"Operating system: {operating_system.name}")
    print(f"Hostname: {hostname}")
    print(f"Location: {location or 'Automatic'}")
    print(f"CPU: {product.specs.vcpu} vCPU")
    print(f"Memory: {product.specs.memory_mb} MB")
    print(f"Disk: {product.specs.disk_gb} GB")
    print(f"Prepaid duration: {months} month(s)")
    print(f"Total cost: ${limits.term_price:.2f}")
    print(f"Available balance: ${balance.real_balance:.2f}")
    print(f"Maximum allowed cost: ${max_cost:.2f}")

    # EQVPS renews monthly after the prepaid term.
    print("Renewal: Automatic monthly renewal after prepaid term")

    if input("\nType ORDER to approve this VPS purchase: ").strip() != "ORDER":
        print("Order cancelled.")
        return

    current_limits = client.get_order_limits(product_slug, months, location)

    if (
        current_limits.term_price != limits.term_price
        or current_limits.currency != limits.currency
    ):
        raise ValueError("Order price has changed.")

    if current_limits.max_quantity < 1:
        raise ValueError("Product cannot currently be ordered.")

    if client.get_balance().real_balance < limits.term_price:
        raise ValueError("Insufficient real account balance.")

    print(f"Idempotency key: {request.idempotency_key}")

    result = client.create_order(request)

    print_json(result)


def list_orders(client: EQVPSClient):
    print_header("List Orders")

    print_json(client.get_orders())


def list_services(client: EQVPSClient):
    print_header("List Services")

    print_json(client.get_services())


def get_service(client: EQVPSClient):
    print_header("Get Service")

    service_id = input("Service ID: ").strip()

    if not service_id:
        raise ValueError("Service ID is required.")

    print_json(client.get_service(service_id))


def cancel_service(client: EQVPSClient):
    print_header("Cancel Service")

    service_id = input("Service ID: ").strip()

    if not service_id:
        raise ValueError("Service ID is required.")

    print_json(client.get_service(service_id))

    print("\n1. End of period")
    print("2. Immediate cancellation")

    choice = input("Cancellation type: ").strip()

    if choice == "1":
        cancellation_type = CancellationType.END_OF_PERIOD
    elif choice == "2":
        cancellation_type = CancellationType.IMMEDIATE
    else:
        raise ValueError("Invalid cancellation type.")

    reason = input("Reason: ").strip()
    confirm = None

    if cancellation_type == CancellationType.IMMEDIATE:
        print("This permanently destroys the VPS and its data.")

        confirm = input("Type DELETE to approve immediate cancellation: ").strip()

        if confirm != "DELETE":
            print("Cancellation aborted.")
            return
    else:
        if input("Type CANCEL to disable renewal: ").strip() != "CANCEL":
            return

    request = CancellationRequest(
        type=cancellation_type, reason=reason, confirm=confirm
    )

    print_json(client.cancel_service(service_id, request))


ACTIONS = {
    "1": ("Register account", register_account),
    "2": ("Login", login),
    "3": ("Set API token", set_token),
    "4": ("Get balance", get_balance),
    "5": ("Top up balance", top_up_balance),
    "6": ("Get checkout", get_checkout),
    "7": ("Create Bitcoin payment intent", create_payment_intent),
    "8": ("Get payment intent", get_payment_intent),
    "9": ("Pay Bitcoin payment intent", pay_intent),
    "10": ("List products", list_products),
    "11": ("List operating systems", list_operating_systems),
    "12": ("Get order pricing and limits", get_order_limits),
    "13": ("Order VPS", create_order),
    "14": ("List orders", list_orders),
    "15": ("List services", list_services),
    "16": ("Get service", get_service),
    "17": ("Cancel service", cancel_service),
}


def print_menu(client: EQVPSClient):
    print_header("EQVPS CLI")

    print(f"API token: {'Configured' if client.token else 'Not configured'}")

    print("\n--- Authentication ---")
    print("1. Register account")
    print("2. Login")
    print("3. Set API token")

    print("\n--- Account and Payments ---")
    print("4. Get balance")
    print("5. Top up balance")
    print("6. Get checkout")
    print("7. Create Bitcoin payment intent")
    print("8. Get payment intent")
    print("9. Pay Bitcoin payment intent")

    print("\n--- Compute Discovery ---")
    print("10. List products")
    print("11. List operating systems")
    print("12. Get order pricing and limits")

    print("\n--- Orders ---")
    print("13. Order VPS")
    print("14. List orders")

    print("\n--- Service Management ---")
    print("15. List services")
    print("16. Get service")
    print("17. Cancel service")

    print("\n0. Exit")


def main():
    token = os.getenv("EQVPS_API_TOKEN", "").strip() or None
    debug = os.getenv("EQVPS_DEBUG", "false").strip().lower() == "true"

    client = EQVPSClient(token=token, debug=debug)

    try:
        while True:
            print_menu(client)

            choice = input("\nSelect option: ").strip()

            if choice == "0":
                break

            action = ACTIONS.get(choice)

            if action is None:
                print("Invalid option.")
                continue

            try:
                action[1](client)
            except ValidationError:
                print("Error: Data does not match the expected model.")
            except (EQVPSError, ValueError, OSError) as exc:
                print(f"Error: {exc}")

    except KeyboardInterrupt:
        print("\nExiting.")

    finally:
        client.close()


if __name__ == "__main__":
    main()
