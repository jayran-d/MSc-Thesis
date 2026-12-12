import os
import config

from decimal import Decimal
from pathlib import Path

from compute.provider import ComputeProvider
from compute.models import ComputeOffer, ComputeServer, ServerRequest, BillingPeriod

from compute.providers.sporestack.client import SporeStackClient
from compute.providers.sporestack.provider import SporeStackProvider


def select_option(options: list):
    if not options:
        raise ValueError("No available options.")

    choice = int(input("\nSelect option: "))

    if not 1 <= choice <= len(options):
        raise ValueError("Invalid option.")

    return options[choice - 1]


def select_provider(providers: list[ComputeProvider]) -> ComputeProvider:
    print("\n=== Compute Providers ===")

    for i, provider in enumerate(providers, start=1):
        print(f"{i}. {provider.name}")

    return select_option(providers)


def list_offers(provider: ComputeProvider) -> list[ComputeOffer]:
    offers = provider.get_offers()

    print(f"\n=== Compute Offers ({provider.name}) ===")

    for i, offer in enumerate(offers, start=1):
        prices = " | ".join(
            f"{price.amount} {price.currency}/{price.period.value}"
            for price in offer.prices
        )

        print(
            f"{i:>3}. {offer.name:<30} "
            f"{offer.infrastructure_provider or '-':<15} "
            f"{offer.vcpu} vCPU | "
            f"{offer.memory_mb} MB RAM | "
            f"{offer.disk_gb} GB Disk | "
            f"{prices}"
        )

    if not offers:
        print("No offers available.")

    return offers


def select_offer(provider: ComputeProvider) -> ComputeOffer:
    offers = list_offers(provider)
    return select_option(offers)


def list_operating_systems(provider: ComputeProvider, offer: ComputeOffer):
    operating_systems = provider.get_operating_systems(offer)

    print(f"\n=== Operating Systems ({offer.name}) ===")

    for i, operating_system in enumerate(operating_systems, start=1):
        print(f"{i}. {operating_system.name} ({operating_system.id})")

    if not operating_systems:
        print("No operating systems available.")

    return operating_systems


def list_regions(provider: ComputeProvider, offer: ComputeOffer):
    regions = provider.get_regions(offer)

    print(f"\n=== Available Regions ({offer.name}) ===")

    for i, region in enumerate(regions, start=1):
        print(f"{i}. {region.name} ({region.id})")

    if not regions:
        print("No selectable regions.")

    return regions


def print_server(server: ComputeServer) -> None:
    print(server.model_dump_json(indent=4))

    if server.ssh_host:
        print("\nSSH connection:")

        key_path = Path(
            os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/thesis_sporestack.pub")
        ).expanduser()

        private_key_path = key_path.with_suffix("")

        host = server.ssh_host

        if server.ssh_username:
            host = f"{server.ssh_username}@{host}"

        print(f"ssh -i {private_key_path} -p {server.ssh_port} {host}")


def provision_server(provider: ComputeProvider) -> None:
    offer = select_offer(provider)

    operating_systems = list_operating_systems(provider, offer)
    operating_system = select_option(operating_systems)

    regions = list_regions(provider, offer)
    region = select_option(regions) if regions else None

    hostname = input("\nHostname: ").strip()

    if not hostname:
        raise ValueError("Hostname cannot be empty.")

    # Only fixed-duration daily rentals are supported for now.
    price = next(
        (price for price in offer.prices if price.period == BillingPeriod.DAILY),
        None
    )

    if price is None:
        raise ValueError("This offer does not support daily billing.")

    duration = int(input("Rental duration (days): "))

    if duration <= 0:
        raise ValueError("Duration must be positive.")

    key_path = Path(
        os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/thesis_sporestack.pub")
    ).expanduser()

    ssh_public_key = key_path.read_text().strip()

    if not ssh_public_key:
        raise ValueError("SSH public key is empty.")

    request = ServerRequest(
        offer=offer,
        operating_system_id=operating_system.id,
        region_id=region.id if region else None,
        hostname=hostname,
        ssh_public_key=ssh_public_key,
        billing_period=BillingPeriod.DAILY,
        duration=duration
    )

    estimated_cost = price.amount * duration

    print("\n=== Provisioning Summary ===")
    print(f"Provider:        {provider.name}")
    print(f"Infrastructure:  {offer.infrastructure_provider}")
    print(f"Offer:           {offer.name}")
    print(f"CPU:             {offer.vcpu} vCPU")
    print(f"Memory:          {offer.memory_mb} MB")
    print(f"Disk:            {offer.disk_gb} GB")
    print(f"OS:              {operating_system.name}")
    print(f"Region:          {region.name if region else 'Automatic'}")
    print(f"Hostname:        {hostname}")
    print(f"Duration:        {duration} days")
    print(f"SSH key:         {key_path}")
    print(f"Estimated cost:  {estimated_cost:.2f} {price.currency}")

    # Reuse the existing provisioning safeguards during migration.
    allow_provisioning = os.getenv(
        "SPORESTACK_ALLOW_PROVISIONING", "false"
    ).strip().lower() == "true"

    max_cost = Decimal(os.getenv("SPORESTACK_MAX_COST_USD", "1.00"))

    if price.currency != "USD":
        raise ValueError("Only USD pricing is currently supported.")

    if not estimated_cost.is_finite() or estimated_cost <= 0:
        raise ValueError("Invalid estimated cost.")

    if not max_cost.is_finite() or max_cost <= 0:
        raise ValueError("Invalid maximum provisioning cost.")

    if estimated_cost > max_cost:
        raise ValueError(f"Estimated cost exceeds the ${max_cost} spending limit.")

    if not allow_provisioning:
        print("\nProvisioning is disabled. No server was purchased.")
        return

    confirmation = input("\nConfirm provisioning (yes/no): ").strip().lower()

    if confirmation != "yes":
        print("Provisioning cancelled.")
        return

    server = provider.provision_server(request)

    print("\nProvisioning request submitted.")
    print_server(server)


def list_servers(provider: ComputeProvider) -> list[ComputeServer]:
    servers = provider.get_servers()

    print(f"\n=== Servers ({provider.name}) ===")

    for i, server in enumerate(servers, start=1):
        print(
            f"{i}. {server.hostname or '-'} | "
            f"{server.id} | "
            f"{server.status.value} | "
            f"{server.ipv4 or server.ipv6 or '-'}"
        )

    if not servers:
        print("No servers found.")

    return servers


def get_server(provider: ComputeProvider) -> None:
    server_id = input("\nServer ID: ").strip()

    server = provider.get_server(server_id)

    print("\n=== Server Details ===")
    print_server(server)


def terminate_server(provider: ComputeProvider) -> None:
    server_id = input("\nServer ID: ").strip()

    server = provider.get_server(server_id)

    print("\n=== Server Selected for Termination ===")
    print_server(server)

    confirmation = input(
        "\nThis may permanently delete the server. Type DELETE to confirm: "
    ).strip()

    if confirmation != "DELETE":
        print("Termination cancelled.")
        return

    provider.terminate_server(server_id)

    # A successful request does not necessarily mean deletion is complete.
    print("\nTermination request submitted.")


def print_menu(provider: ComputeProvider) -> None:
    print("\n========== Compute CLI ==========")
    print(f"Active provider: {provider.name}")
    print("---------------------------------")
    print("1. Select provider")
    print("2. List compute offers")
    print("3. List operating systems")
    print("4. List available regions")
    print("5. Provision server")
    print("6. List servers")
    print("7. Get server details")
    print("8. Terminate server")
    print("0. Exit")
    print("=================================")


def main():
    # Provider-specific initialization.
    token = os.getenv("SPORESTACK_TOKEN")

    debug = os.getenv("SPORESTACK_DEBUG", "false").strip().lower() == "true"

    sporestack_client = SporeStackClient(token=token, debug=debug)

    # Register all available provider implementations.
    providers: list[ComputeProvider] = [
        SporeStackProvider(sporestack_client)
    ]

    provider = providers[0]

    try:
        while True:
            print_menu(provider)

            try:
                choice = input("Select option: ").strip()

                match choice:
                    case "1":
                        provider = select_provider(providers)

                    case "2":
                        list_offers(provider)

                    case "3":
                        offer = select_offer(provider)
                        list_operating_systems(provider, offer)

                    case "4":
                        offer = select_offer(provider)
                        list_regions(provider, offer)

                    case "5":
                        provision_server(provider)

                    case "6":
                        list_servers(provider)

                    case "7":
                        get_server(provider)

                    case "8":
                        terminate_server(provider)

                    case "0":
                        break

                    case _:
                        print("Invalid option.")

            except Exception as e:
                print(f"\nError: {e}")

    except KeyboardInterrupt:
        print("\nExiting...")

    finally:
        sporestack_client.close()


if __name__ == "__main__":
    main()