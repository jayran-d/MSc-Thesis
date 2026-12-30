from decimal import Decimal

from compute.models import (
    BillingPeriod,
    ComputeOffer,
    ComputeServer,
    NetworkType,
    OperatingSystem,
    Price,
    Region,
    RentalMode,
    ServerRequest,
    ServerStatus,
)
from compute.provider import ComputeProvider

from .client import SporeStackClient
from .models import BillingCycle, Flavor, Provider, Server, ServerLaunchRequest


class SporeStackProvider(ComputeProvider):
    def __init__(
        self, client: SporeStackClient, max_fixed_usd: Decimal = Decimal("1.00")
    ):
        self.client = client
        self.max_fixed_usd = max_fixed_usd

    @property
    def name(self) -> str:
        return "sporestack"

    def get_offers(self) -> list[ComputeOffer]:
        flavors = self.client.get_flavors()

        # Exclude free, dummy and deprecated offers.
        return [
            self._to_compute_offer(flavor)
            for flavor in flavors
            if flavor.type == "vps"
            and flavor.price > 0
            and flavor.provider not in (Provider.DUMMY, Provider.SPORESTACK_EU)
        ]

    def get_operating_systems(self, offer: ComputeOffer) -> list[OperatingSystem]:
        provider = Provider(offer.infrastructure_provider)
        operating_systems = self.client.get_operating_systems(provider)

        return [
            OperatingSystem(id=os.slug, name=os.name or os.slug)
            for os in operating_systems
            if os.minimum_disk <= offer.disk_gb
        ]

    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        provider = Provider(offer.infrastructure_provider)
        regions = self.client.get_available_regions(provider, offer.id)

        return [Region(id=region, name=region) for region in regions]

    def provision_server(self, request: ServerRequest) -> ComputeServer:
        if request.offer.provider != self.name:
            raise ValueError("Offer does not belong to SporeStack.")

        if (
            request.rental_mode != RentalMode.FIXED
            or request.billing_period != BillingPeriod.DAILY
            or request.duration is None
        ):
            raise ValueError("SporeStack currently supports fixed daily rentals only.")

        provider = Provider(request.offer.infrastructure_provider)

        launch_request = ServerLaunchRequest(
            provider=provider,
            flavor=request.offer.id,
            operating_system=request.operating_system_id,
            region=request.region_id,
            ssh_key=request.ssh_public_key,
            days=request.duration,
            hostname=request.hostname,
            autorenew=False,
            billing_cycle=BillingCycle.DAILY,
        )

        price = next(
            (
                p
                for p in request.offer.prices
                if p.period == BillingPeriod.DAILY
                and p.rental_mode == RentalMode.FIXED
                and p.currency == "USD"
            ),
            None,
        )

        if price is None:
            raise ValueError("Offer has no supported daily price.")

        total_cost_cents = price.amount * 100 * request.duration

        if total_cost_cents > self.max_fixed_usd:
            raise PermissionError("Order exceeds the fixed spending limit.")

        if self.client.get_balance().cents < total_cost_cents:
            raise ValueError("Insufficient SporeStack balance.")

        response = self.client.launch_server(launch_request)

        return ComputeServer(
            id=response.machine_id,
            provider=self.name,
            infrastructure_provider=request.offer.infrastructure_provider,
            hostname=request.hostname,
            offer_id=request.offer.id,
            operating_system_id=request.operating_system_id,
            region_id=request.region_id,
            status=ServerStatus.PROVISIONING,
            autorenew=False,
        )

    def get_servers(self) -> list[ComputeServer]:
        return [self._to_compute_server(server) for server in self.client.get_servers()]

    def get_server(self, server_id: str) -> ComputeServer:
        return self._to_compute_server(self.client.get_server(server_id))

    def terminate_server(self, server_id: str) -> None:
        self.client.delete_server(server_id)

    def _to_compute_offer(self, flavor: Flavor) -> ComputeOffer:
        # Daily prices are USD cents; monthly and annual prices are USD.
        prices = [
            Price(
                amount=Decimal(flavor.price) / 100,
                period=BillingPeriod.DAILY,
                rental_mode=RentalMode.FIXED,
            )
        ]

        if flavor.monthly_price > 0:
            prices.append(
                Price(amount=flavor.monthly_price, period=BillingPeriod.MONTHLY)
            )

        if flavor.annual_price > 0:
            prices.append(
                Price(amount=flavor.annual_price, period=BillingPeriod.ANNUALLY)
            )

        return ComputeOffer(
            id=flavor.slug,
            name=flavor.slug,
            provider=self.name,
            infrastructure_provider=flavor.provider.value,
            vcpu=flavor.cores,
            memory_mb=flavor.memory,
            disk_gb=flavor.disk,
            architecture=flavor.architecture,
            bandwidth_gb=flavor.bandwidth_per_month,
            prices=prices,
        )

    def _to_compute_server(self, server: Server) -> ComputeServer:
        if not server.machine_id:
            raise ValueError("Server has no machine ID.")

        if server.deleted_at:
            status = ServerStatus.TERMINATED
        elif server.suspended_at:
            status = ServerStatus.SUSPENDED
        elif server.running and (server.ipv4 or server.ipv6):
            status = ServerStatus.RUNNING
        elif server.running:
            # Running may be reported before an IP is assigned.
            status = ServerStatus.PROVISIONING
        else:
            status = ServerStatus.UNKNOWN

        return ComputeServer(
            id=server.machine_id,
            provider=self.name,
            infrastructure_provider=server.provider.value,
            hostname=server.hostname,
            status=status,
            offer_id=server.flavor_slug,
            operating_system_id=server.operating_system,
            region_id=server.region or None,
            ipv4=server.ipv4 or None,
            ipv6=server.ipv6 or None,
            ssh_host=server.ipv4 or server.ipv6 or None,
            created_at=server.created_at,
            expires_at=server.expiration,
            autorenew=server.autorenew,
            network_type=NetworkType.DEDICATED,
        )
