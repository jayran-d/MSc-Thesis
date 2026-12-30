import os
from decimal import Decimal
from pathlib import Path

from nocthost import NoctHost

from compute.models import (
    BillingPeriod,
    ComputeOffer,
    ComputeServer,
    Price,
    RentalMode,
    ServerRequest,
)
from compute.provider import ComputeProvider
from compute.providers.eqvps.client import EQVPSClient
from compute.providers.eqvps.provider import EQVPSProvider
from compute.providers.nocthost.provider import NoctHostProvider
from compute.providers.sporestack.client import SporeStackClient
from compute.providers.sporestack.provider import SporeStackProvider


def select_option(options: list):
    if not options:
        raise ValueError("No options available.")

    choice = int(input("Select option: "))

    if not 1 <= choice <= len(options):
        raise ValueError("Invalid option.")

    return options[choice - 1]


def select_provider(providers: list[ComputeProvider]) -> ComputeProvider:
    print("\n=== Providers ===")

    for i, provider in enumerate(providers, start=1):
        print(f"{i}. {provider.name}")

    return select_option(providers)


def list_offers(provider: ComputeProvider) -> list[ComputeOffer]:
    offers = provider.get_offers()

    print(f"\n=== Compute Offers ({provider.name}) ===")

    for i, offer in enumerate(offers, start=1):
        prices = ", ".join(
            f"${price.amount}/{price.period.value}"
            + (" (informational)" if price.rental_mode is None else "")
            for price in offer.prices
        )

        region = offer.region_id or "multiple regions"

        print(
            f"{i}. {offer.name} | "
            f"{offer.infrastructure_provider} | "
            f"{region} | "
            f"{offer.vcpu} vCPU | "
            f"{offer.memory_mb} MB RAM | "
            f"{offer.disk_gb} GB Disk | "
            f"{offer.network_type.value} | "
            f"{prices}"
        )

    print(f"\nTotal offers: {len(offers)}")

    return offers


def select_offer(provider: ComputeProvider) -> ComputeOffer:
    offers = list_offers(provider)

    return select_option(offers)


def list_operating_systems(provider: ComputeProvider, offer: ComputeOffer):
    operating_systems = provider.get_operating_systems(offer)

    print("\n=== Operating Systems ===")

    for i, operating_system in enumerate(operating_systems, start=1):
        print(f"{i}. {operating_system.name}")

    return operating_systems


def list_regions(provider: ComputeProvider, offer: ComputeOffer):
    regions = provider.get_regions(offer)

    print("\n=== Regions ===")

    for i, region in enumerate(regions, start=1):
        print(f"{i}. {region.name}")

    return regions


def select_price(offer: ComputeOffer):
    # Only include rental options implemented by the provider adapter.
    prices = [price for price in offer.prices if price.rental_mode is not None]

    print("\n=== Billing Options ===")

    for i, price in enumerate(prices, start=1):
        print(f"{i}. ${price.amount}/{price.period.value} ({price.rental_mode.value})")

    return select_option(prices)


def print_server(server: ComputeServer) -> None:
    print(server.model_dump_json(indent=4))

    if server.ssh_host:
        public_key_path = Path(
            os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/thesis_compute.pub")
        ).expanduser()
        private_key_path = public_key_path.with_suffix("")

        destination = server.ssh_host

        if server.ssh_username:
            destination = f"{server.ssh_username}@{destination}"

        print(f"\nSSH: ssh -i {private_key_path} -p {server.ssh_port} {destination}")


def check_rental_cost(price: Price, duration: int | None) -> None:
    if price.currency != "USD" or not price.amount.is_finite() or price.amount <= 0:
        raise ValueError("Invalid USD price.")

    if price.rental_mode == RentalMode.FIXED:
        if duration is None or duration <= 0:
            raise ValueError("Fixed rental requires a positive duration.")

        cost = price.amount * duration
        limit = Decimal(os.getenv("COMPUTE_MAX_FIXED_COST_USD", "1.00"))

        print(f"Duration:       {duration} {price.period.value} periods")
        print(f"Estimated cost: ${cost:.4f}")
        print(f"Maximum cost:   ${limit}")

    elif price.rental_mode == RentalMode.ONGOING:
        cost = price.amount

        if price.period == BillingPeriod.HOURLY:
            limit = Decimal(os.getenv("COMPUTE_MAX_HOURLY_COST_USD", "0.05"))

            print(f"Hourly cost:    ${cost}")
            print(f"Daily estimate: ${cost * 24:.4f}")
            print(f"Hourly limit:   ${limit}")
            print("Billing continues until the server is terminated.")

        elif price.period == BillingPeriod.MONTHLY:
            limit = Decimal(os.getenv("COMPUTE_MAX_MONTHLY_COST_USD", "0"))

            print(f"Monthly cost:   ${cost}")
            print(f"Monthly limit:  ${limit}")
            print("One month is charged upfront.")
            print("The rental automatically renews monthly unless cancelled.")

        else:
            raise ValueError("Unsupported ongoing billing period.")

    else:
        raise ValueError("Unsupported rental mode.")

    if not limit.is_finite() or limit <= 0 or cost > limit:
        raise PermissionError(
            "Rental exceeds the spending limit or the limit is invalid."
        )


def provision_server(provider: ComputeProvider) -> None:
    offer = select_offer(provider)

    operating_system = select_option(list_operating_systems(provider, offer))

    regions = list_regions(provider, offer)
    region = select_option(regions) if regions else None

    price = select_price(offer)

    hostname = input("Hostname: ").strip()

    if not hostname:
        raise ValueError("Hostname cannot be empty.")

    duration = None

    if price.rental_mode == RentalMode.FIXED:
        duration = int(input(f"Duration ({price.period.value} periods): "))

    ssh_key_path = Path(
        os.getenv("SSH_PUBLIC_KEY_PATH", "~/.ssh/thesis_compute.pub")
    ).expanduser()
    ssh_public_key = ssh_key_path.read_text().strip()

    if not ssh_public_key:
        raise ValueError("SSH public key is empty.")

    request = ServerRequest(
        offer=offer,
        operating_system_id=operating_system.id,
        region_id=region.id if region else None,
        hostname=hostname,
        ssh_public_key=ssh_public_key,
        billing_period=price.period,
        rental_mode=price.rental_mode,
        duration=duration,
    )

    print("\n=== Provisioning Request ===")
    print(f"Provider:       {provider.name}")
    print(f"Infrastructure: {offer.infrastructure_provider}")
    print(f"Offer:          {offer.name}")
    print(f"OS:             {operating_system.name}")
    print(f"Region:         {request.region_id}")
    print(f"Hostname:       {hostname}")
    print(f"Network:        {offer.network_type.value}")
    print(f"Billing period: {price.period.value}")
    print(f"Rental mode:    {price.rental_mode.value}")

    check_rental_cost(price, duration)

    allow_provisioning = (
        os.getenv("COMPUTE_ALLOW_PROVISIONING", "false").strip().lower() == "true"
    )

    if not allow_provisioning:
        print("\nLive provisioning is disabled. No server was created.")
        return

    # Require explicit approval for every paid provisioning operation.
    if input("\nType 'yes' to provision this server: ").strip() != "yes":
        print("Provisioning cancelled.")
        return

    server = provider.provision_server(request)

    print("\n=== Provisioning Accepted ===")
    print_server(server)


def list_servers(provider: ComputeProvider) -> None:
    servers = provider.get_servers()

    print(f"\n=== Servers ({provider.name}) ===")

    if not servers:
        print("No servers found.")
        return

    for server in servers:
        ssh_endpoint = (
            f"{server.ssh_host}:{server.ssh_port}"
            if server.ssh_host
            else "No SSH endpoint"
        )

        print(
            f"{server.id} | "
            f"{server.hostname} | "
            f"{server.status.value} | "
            f"{server.network_type.value} | "
            f"{server.ipv4 or server.ipv6 or 'No IP'} | "
            f"{ssh_endpoint}"
        )


def get_server(provider: ComputeProvider) -> None:
    server_id = input("Server ID: ").strip()

    server = provider.get_server(server_id)

    print_server(server)


def terminate_server(provider: ComputeProvider) -> None:
    server_id = input("Server ID: ").strip()

    server = provider.get_server(server_id)

    print_server(server)

    if input("\nType 'DELETE' to terminate this server: ").strip() != "DELETE":
        print("Termination cancelled.")
        return

    provider.terminate_server(server_id)

    print("Termination request accepted.")


def print_menu(provider: ComputeProvider) -> None:
    print("\n========== Compute CLI ==========")
    print(f"Active provider: {provider.name}")

    print("\n1. Select provider")
    print("2. List compute offers")
    print("3. List operating systems")
    print("4. List regions")
    print("5. Provision server")
    print("6. List servers")
    print("7. Get server details")
    print("8. Terminate server")
    print("0. Exit")
    print("=================================")


def main():
    sporestack_client = SporeStackClient(
        token=os.getenv("SPORESTACK_TOKEN"),
        debug=os.getenv("SPORESTACK_DEBUG", "false").strip().lower() == "true",
    )

    nocthost_client = NoctHost(api_key=os.getenv("NOCTHOST_API_KEY"))

    eqvps_client = EQVPSClient(
        token=os.getenv("EQVPS_API_TOKEN"),
        debug=os.getenv("EQVPS_DEBUG", "false").strip().lower() == "true",
    )

    providers: list[ComputeProvider] = [
        SporeStackProvider(
            sporestack_client,
            max_fixed_usd=Decimal(os.getenv("COMPUTE_MAX_FIXED_COST_USD", "1.00")),
        ),
        NoctHostProvider(
            nocthost_client,
            max_hourly_usd=Decimal(os.getenv("COMPUTE_MAX_HOURLY_COST_USD", "0.05")),
        ),
        EQVPSProvider(
            eqvps_client,
            max_monthly_usd=Decimal(os.getenv("COMPUTE_MAX_MONTHLY_COST_USD", "0")),
        ),
    ]

    try:
        provider = select_provider(providers)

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
        print("\nOperation interrupted.")

    finally:
        sporestack_client.close()
        eqvps_client.close()


if __name__ == "__main__":
    main()
