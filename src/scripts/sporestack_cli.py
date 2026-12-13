import os

from decimal import Decimal, InvalidOperation
from time import time
from getpass import getpass
from pathlib import Path

import config
from compute.providers.sporestack.client import SporeStackClient, SporeStackError
from compute.providers.sporestack.models import Invoice, Provider, ServerLaunchRequest
from bitcoinlib.wallets import wallet_exists
from wallet.service import WalletService
from wallet.payment_uri import parse_bitcoin_payment_uri
from debugging.wallet_debug import print_transaction


# Prevent repeat payment attempts during this CLI session.
attempted_invoices: set[str] = set()


# ============================================================
# CLI helpers
# ============================================================

def print_header(title: str) -> None:
    print(f"\n=== {title} ===")


def confirm(message: str) -> bool:
    return input(f"{message} [y/N]: ").strip().lower() == "y"


def select_option(options: list, formatter=str):
    if not options:
        raise ValueError("No available options.")

    for index, option in enumerate(options, start=1):
        print(f"{index}. {formatter(option)}")

    selection = int(input("\nSelect option: "))

    if not 1 <= selection <= len(options):
        raise ValueError("Invalid selection.")

    return options[selection - 1]


def select_provider(client: SporeStackClient, *, launchable: bool = False) -> Provider:
    flavors = client.get_flavors()

    providers = {flavor.provider for flavor in flavors}
    if launchable:
        providers = {flavor.provider for flavor in flavors if flavor.type == "vps" and flavor.price > 0 and flavor.provider not in (Provider.DUMMY, Provider.SPORESTACK_EU)}
    providers = sorted(providers, key=lambda provider: provider.value)

    return select_option(providers, lambda provider: provider.value)


# ============================================================
# Resource discovery
# ============================================================

def list_providers(client: SporeStackClient) -> None:
    print_header("Available Providers")

    flavors = client.get_flavors()

    providers = sorted({flavor.provider.value for flavor in flavors})

    for provider in providers:
        print(provider)


def list_flavors(client: SporeStackClient) -> None:
    print_header("Select Provider")

    provider = select_provider(client)

    flavors = client.get_flavors(provider)

    print_header(f"Available Flavors - {provider.value}")

    for flavor in flavors:
        print(f"\nSlug:          {flavor.slug}")
        print(f"CPU cores:     {flavor.cores}")
        print(f"Memory:        {flavor.memory}")
        print(f"Disk:          {flavor.disk}")
        print(f"Bandwidth:     {flavor.bandwidth_per_month}")
        print(f"Architecture:  {flavor.architecture}")
        print(f"Daily price:   ${Decimal(flavor.price) / 100:.2f}")
        print(f"Monthly price: ${flavor.monthly_price:.2f}")
        print(f"Annual price:  ${flavor.annual_price:.2f}")


def list_operating_systems(client: SporeStackClient) -> None:
    print_header("Select Provider")

    provider = select_provider(client)

    operating_systems = client.get_operating_systems(provider)

    print_header(f"Operating Systems - {provider.value}")

    for operating_system in operating_systems:
        print(f"{operating_system.slug:<30} {operating_system.name}")


def list_regions(client: SporeStackClient) -> None:
    print_header("Select Provider")

    provider = select_provider(client)

    print_header("Select Flavor")

    flavors = client.get_flavors(provider)

    flavor = select_option(flavors, lambda flavor: flavor.slug)

    regions = client.get_available_regions(provider, flavor.slug)

    print_header("Available Regions")

    for region in regions:
        print(region)


# ============================================================
# Token and invoice management
# ============================================================

def print_invoice(invoice: Invoice) -> None:
    print(f"Invoice ID:  {invoice.id}")
    print(f"Payment URI: {invoice.payment_uri}")
    print(f"Amount:      ${Decimal(invoice.amount) / 100:.2f}")
    print(f"Currency:    {invoice.cryptocurrency.value}")
    print(f"Paid:        {invoice.is_paid}")
    print(f"Expired:     {invoice.expired}")
    print(f"Expires:     {invoice.expires}")
    print(f"TXID:        {invoice.txid}")


def set_token(client: SporeStackClient) -> None:
    print_header("Set Token")

    token = getpass("SporeStack token: ").strip()

    if not token:
        raise ValueError("Token cannot be empty.")

    client.set_token(token)

    print("Token configured.")


def create_token(client: SporeStackClient) -> None:
    print_header("Create Token")

    dollars = int(input("Funding amount (USD): "))

    if dollars < 10:
        raise ValueError("Funding amount must be at least $10.")

    code = getpass("Access code (optional): ").strip() or None

    print(f"\nRequested funding: ${dollars:.2f}")

    if not confirm("Create funding invoice?"):
        print("Operation cancelled.")
        return

    invoice = client.create_token(dollars=dollars, code=code)

    client.set_token(invoice.token)

    print_header("Token Invoice")

    print_invoice(invoice)

    print("\nNew token configured for this session.")
    print("No Bitcoin payment has been made.")

    if confirm("Display new token for secure local backup (visible in terminal)?"):
        print(invoice.token)


def get_invoice(client: SporeStackClient) -> None:
    print_header("Get Invoice")

    invoice_id = input("Invoice ID: ").strip()

    invoice = client.get_invoice(invoice_id)

    print_invoice(invoice)


def top_up_token(client: SporeStackClient) -> None:
    print_header("Top Up Existing Token")
    print(f"Current balance: {client.get_balance().usd}")
    if not confirm("Create $5 BTC top-up invoice (no payment yet)?"):
        return
    invoice = client.top_up_token(5)
    print_invoice(invoice)
    print("No BTC sent. Save the invoice ID for option 14.")


def validate_invoice(invoice: Invoice, invoice_id: str) -> None:
    if invoice.id != invoice_id or invoice.cryptocurrency.value != "btc" or invoice.amount != 500:
        raise ValueError("Expected a $5 BTC invoice.")

    if invoice.paid != 0 or invoice.expired or invoice.expires is None or invoice.expires <= time() + 120:
        raise ValueError("Invoice paid, expired or too close to expiry.")


def pay_invoice(client: SporeStackClient) -> None:
    print_header("Pay Invoice")

    if os.getenv("ALLOW_MAINNET_PAYMENTS", "false").lower() != "true":
        raise ValueError("Mainnet payments disabled in .env.")

    invoice_id = input("Existing $5 top-up invoice ID: ").strip()
    if not invoice_id or invoice_id in attempted_invoices:
        raise ValueError("Missing invoice ID or payment already attempted. Check invoice and transaction status.")

    invoice = client.get_invoice(invoice_id)
    validate_invoice(invoice, invoice_id)
    payment = parse_bitcoin_payment_uri(invoice.payment_uri)

    max_fee = int(os.getenv("MAX_MAINNET_FEE_SATS", "1000"))
    max_total = int(os.getenv("MAX_MAINNET_TOTAL_SATS", "0"))
    if max_fee < 0 or max_total < payment.amount_sats:
        raise ValueError("Set valid mainnet spending limits in .env.")

    wallet_name = os.getenv("MAINNET_WALLET_NAME", "thesis-mainnet-wallet")
    if not wallet_exists(wallet_name):
        raise ValueError("Create and back up your mainnet wallet first.")
    wallet = WalletService(wallet_name, "bitcoin", allow_mainnet=True)
    tx = wallet.prepare_payment(payment.address, payment.amount_sats)
    fee = sum(i.value for i in tx.inputs) - sum(o.value for o in tx.outputs)

    owned = set(wallet.wallet.addresslist())
    external = [o for o in tx.outputs if o.address not in owned]
    if len(external) != 1 or external[0].address != payment.address or external[0].value != payment.amount_sats:
        raise ValueError("Transaction outputs do not match invoice.")

    if not 0 <= fee <= max_fee or payment.amount_sats + fee > max_total:
        raise ValueError("Transaction exceeds configured limits.")

    print_transaction(tx, payment.address)
    print("Do not pay an invoice again if you previously attempted payment, even in another session.")
    if input("Type PAY to approve this real Bitcoin transaction: ").strip() != "PAY":
        return

    current = client.get_invoice(invoice_id)
    validate_invoice(current, invoice_id)
    if current.payment_uri != invoice.payment_uri:
        raise ValueError("Invoice payment instructions changed.")

    attempted_invoices.add(invoice_id)
    txid = wallet.execute_payment(tx, payment=payment, approved=True, max_fee_sats=max_fee, max_total_sats=max_total)
    print(f"Transaction ID: {txid}")
    print("Save the TXID. Check invoice status and balance before attempting any further payment.")


def get_balance(client: SporeStackClient) -> None:
    print_header("Account Balance")

    balance = client.get_balance()

    print(f"Balance: {balance.usd}")


# ============================================================
# Server management
# ============================================================

def launch_server(client: SporeStackClient) -> None:
    print_header("Select Provider")

    provider = select_provider(client, launchable=True)

    print_header("Select Flavor")

    flavors = [
        flavor
        for flavor in client.get_flavors(provider)
        if flavor.type == "vps" and flavor.price > 0
    ]

    flavor = select_option(
        flavors,
        lambda flavor: (
            f"{flavor.slug} | "
            f"{flavor.cores} CPU | "
            f"RAM: {flavor.memory} | "
            f"Disk: {flavor.disk} | "
            f"${Decimal(flavor.price) / 100:.2f}/day"
        ),
    )

    print_header("Select Operating System")

    operating_systems = client.get_operating_systems(provider)

    operating_system = select_option(
        operating_systems,
        lambda operating_system: operating_system.slug,
    )

    print_header("Select Region")

    regions = client.get_available_regions(provider, flavor.slug)

    region = select_option(regions)

    print_header("Server Configuration")

    hostname = input("Hostname [agent-server]: ").strip() or "agent-server"

    days = int(input("Rental duration in days [1]: ").strip() or "1")

    if not 1 <= days <= 90:
        raise ValueError("Rental duration must be between 1 and 90 days.")

    default_key = os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/id_ed25519.pub")
    ssh_key_path = Path(input(f"SSH public key path [{default_key}]: ").strip() or default_key).expanduser()

    ssh_key = ssh_key_path.read_text().strip()

    if not ssh_key.startswith(("ssh-ed25519 ", "ssh-rsa ", "ecdsa-sha2-")):
        raise ValueError("Invalid or unsupported SSH public key.")

    request = ServerLaunchRequest(provider=provider, flavor=flavor.slug, operating_system=operating_system.slug, region=region, ssh_key=ssh_key, days=days, hostname=hostname, autorenew=False)

    expected_cost = Decimal(flavor.price * days) / 100

    balance = client.get_balance()

    balance_usd = Decimal(balance.cents) / 100

    max_cost = Decimal(os.getenv("SPORESTACK_MAX_COST_USD", "1.00"))

    print_header("Provisioning Summary")

    print(f"Provider:           {provider.value}")
    print(f"Flavor:             {flavor.slug}")
    print(f"CPU cores:          {flavor.cores}")
    print(f"Memory:             {flavor.memory}")
    print(f"Disk:               {flavor.disk}")
    print(f"Operating system:   {operating_system.slug}")
    print(f"Region:             {region}")
    print(f"Hostname:           {hostname}")
    print(f"Rental duration:    {days} day(s)")
    print(f"SSH public key:     {ssh_key_path}")
    print(f"Automatic renewal:  Disabled")
    print(f"Estimated cost:     ${expected_cost:.2f}")
    print(f"Current balance:    ${balance_usd:.2f}")
    print(f"Estimated balance:  ${balance_usd - expected_cost:.2f}")
    print(f"Maximum cost:       ${max_cost:.2f}")

    if expected_cost > balance_usd:
        raise ValueError("Insufficient hosting balance.")

    if not max_cost.is_finite() or max_cost <= 0 or expected_cost > max_cost:
        raise ValueError("Estimated cost exceeds the configured spending limit.")

    if os.getenv("SPORESTACK_ALLOW_PROVISIONING", "false").lower() != "true":
        print("\nProvisioning disabled. No server has been created.")
        print("Set SPORESTACK_ALLOW_PROVISIONING=true to enable provisioning.")
        return

    if not confirm("Approve paid server provisioning?"):
        print("Provisioning cancelled.")
        return

    response = client.launch_server(request)

    print_header("Server Launch Result")

    print(f"Machine ID: {response.machine_id}")
    print("Server launch requested.")
    print("Use Get Server Information to check its status.")


def list_servers(client: SporeStackClient) -> None:
    print_header("Existing Servers")

    servers = client.get_servers()

    if not servers:
        print("No servers found.")
        return

    for server in servers:
        print(f"\nMachine ID:       {server.machine_id}")
        print(f"Hostname:         {server.hostname}")
        print(f"Provider:         {server.provider.value}")
        print(f"Flavor:           {server.flavor_slug}")
        print(f"Operating system: {server.operating_system}")
        print(f"Region:           {server.region}")
        print(f"IPv4:             {server.ipv4}")
        print(f"IPv6:             {server.ipv6}")
        print(f"Running:          {server.running}")
        print(f"Expiration:       {server.expiration}")


def get_server(client: SporeStackClient) -> None:
    print_header("Get Server Information")

    machine_id = input("Machine ID: ").strip()

    if not machine_id:
        raise ValueError("Machine ID cannot be empty.")

    server = client.get_server(machine_id)

    print(server.model_dump_json(indent=4))

    if server.ipv4 and server.running:
        print("\nPossible SSH connection:")
        print(f"ssh root@{server.ipv4}")
        print("Verify the correct SSH username and host key before connecting.")


def delete_server(client: SporeStackClient) -> None:
    print_header("Delete Server")

    machine_id = input("Machine ID: ").strip()

    if not machine_id:
        raise ValueError("Machine ID cannot be empty.")

    server = client.get_server(machine_id)

    print(f"Machine ID: {server.machine_id}")
    print(f"Hostname:   {server.hostname}")
    print(f"IPv4:       {server.ipv4}")

    if not confirm("Permanently delete this server?"):
        print("Deletion cancelled.")
        return

    client.delete_server(machine_id)

    print("Deletion request completed.")
    print("Refresh the server list to verify deletion.")


# ============================================================
# CLI menu
# ============================================================

ACTIONS = {
    "1": ("List providers", list_providers),
    "2": ("List flavors", list_flavors),
    "3": ("List operating systems", list_operating_systems),
    "4": ("List available regions", list_regions),
    "5": ("Set existing token", set_token),
    "6": ("Create token", create_token),
    "7": ("Get invoice", get_invoice),
    "8": ("Get balance", get_balance),
    "9": ("Launch server", launch_server),
    "10": ("List servers", list_servers),
    "11": ("Get server information", get_server),
    "12": ("Delete server", delete_server),
    "13": ("Create $5 top-up invoice", top_up_token),
    "14": ("Pay existing invoice (mainnet)", pay_invoice),
}


def print_menu() -> None:
    print_header("SporeStack CLI")

    for key, (description, _) in ACTIONS.items():
        print(f"{key:>2}. {description}")

    print(" 0. Exit")


def main() -> None:
    token = os.getenv("SPORESTACK_TOKEN")
    debug = os.getenv("SPORESTACK_DEBUG", "false").strip().lower() == "true"
    
    client = SporeStackClient(token=token, debug=debug)

    print("Mode: LIVE SporeStack API")

    try:
        while True:
            print_menu()

            choice = input("\nSelect operation: ").strip()

            if choice == "0":
                break

            action = ACTIONS.get(choice)

            if action is None:
                print("Invalid operation.")
                continue

            _, handler = action

            try:
                handler(client)

            except SporeStackError as error:
                message = str(error)

                if client.token:
                    message = message.replace(client.token, "[REDACTED]")

                print(f"\nSporeStack error: {message}")

            except (ValueError, OSError, RuntimeError, InvalidOperation) as error:
                message = str(error)
                if client.token:
                    message = message.replace(client.token, "[REDACTED]")
                print(f"\nError: {message}")

            except KeyboardInterrupt:
                print("\nOperation interrupted. Check provider state before retrying.")

    except KeyboardInterrupt:
        print("\nExiting...")

    finally:
        client.close()


if __name__ == "__main__":
    main()