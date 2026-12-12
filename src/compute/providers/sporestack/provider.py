from decimal import Decimal

from compute.provider import ComputeProvider
from compute.models import ComputeOffer, Price, BillingPeriod, OperatingSystem, Region, ServerRequest, ComputeServer, ServerStatus, RentalMode

from .client import SporeStackClient
from .models import Provider, Flavor, Server, ServerLaunchRequest, BillingCycle


class SporeStackProvider(ComputeProvider):

    def __init__(self, client: SporeStackClient):
        self.client = client

    @property
    def name(self) -> str:
        return "sporestack"

    def get_offers(self) -> list[ComputeOffer]:
        flavors = self.client.get_flavors()

        # Only paid VPS offers, excluding dummy and deprecated providers.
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

        # Only include operating systems that fit on the selected VPS.
        return [
            OperatingSystem(id=os.slug, name=os.name or os.slug)
            for os in operating_systems
            if os.minimum_disk <= offer.disk_gb
        ]

    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        provider = Provider(offer.infrastructure_provider)
        regions = self.client.get_available_regions(provider, offer.id)

        # SporeStack returns region slugs rather than display names.
        return [Region(id=region, name=region) for region in regions]

    def provision_server(self, request: ServerRequest) -> ComputeServer:
        if request.rental_mode != RentalMode.FIXED:
            raise ValueError("SporeStack only supports fixed rentals in this implementation.")

        if request.billing_period != BillingPeriod.DAILY:
            raise ValueError("Only daily SporeStack provisioning is supported for now.")

        if request.duration is None:
            raise ValueError("SporeStack requires a rental duration.")
        
        # Convert the generic request into SporeStack's launch request.
        launch_request = ServerLaunchRequest(
            provider=Provider(request.offer.infrastructure_provider),
            flavor=request.offer.id,
            operating_system=request.operating_system_id,
            region=request.region_id,
            ssh_key=request.ssh_public_key,
            days=request.duration,
            hostname=request.hostname,
            autorenew=False,  # Prevent automatic rental charges.
            billing_cycle=BillingCycle.DAILY
        )

        response = self.client.launch_server(launch_request)

        # SporeStack's launch response only contains the machine ID.
        # Full server details can be retrieved through get_server().
        return ComputeServer(
            id=response.machine_id,
            provider=self.name,
            infrastructure_provider=request.offer.infrastructure_provider,
            hostname=request.hostname,
            offer_id=request.offer.id,
            operating_system_id=request.operating_system_id,
            region_id=request.region_id,
            status=ServerStatus.PROVISIONING,
            autorenew=False
        )

    def get_servers(self) -> list[ComputeServer]:
        return [self._to_compute_server(server) for server in self.client.get_servers()]

    def get_server(self, server_id: str) -> ComputeServer:
        return self._to_compute_server(self.client.get_server(server_id))

    def terminate_server(self, server_id: str) -> None:
        self.client.delete_server(server_id)

    def _to_compute_offer(self, flavor: Flavor) -> ComputeOffer:

        # SporeStack uses daily prices in USD cents so we divide by 100
        prices = [
            Price(
                amount=Decimal(flavor.price) / 100,
                period=BillingPeriod.DAILY,
                rental_mode=RentalMode.FIXED # We only support fixed for now
            )
        ]

        # Monthly and annual prices are already expressed in USD.
        if flavor.monthly_price > 0:
            prices.append(Price(amount=flavor.monthly_price, period=BillingPeriod.MONTHLY))

        if flavor.annual_price > 0:
            prices.append(Price(amount=flavor.annual_price, period=BillingPeriod.ANNUALLY))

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
            prices=prices
        )

    def _to_compute_server(self, server: Server) -> ComputeServer:
        if not server.machine_id:
            raise ValueError("Server has no machine ID.")

        if server.deleted_at:
            status = ServerStatus.TERMINATED
        elif server.suspended_at:
            status = ServerStatus.UNKNOWN
        elif server.running and (server.ipv4 or server.ipv6):
            status = ServerStatus.RUNNING
        elif server.running:
            # SporeStack may report running before assigning an IP.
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

            # Normalize SporeStack's empty address strings to None.
            ipv4=server.ipv4 or None,
            ipv6=server.ipv6 or None,
            ssh_host=server.ipv4 or server.ipv6 or None,

            # SporeStack returns Unix timestamps in seconds.
            created_at=server.created_at,
            expires_at=server.expiration,
            autorenew=server.autorenew
        )