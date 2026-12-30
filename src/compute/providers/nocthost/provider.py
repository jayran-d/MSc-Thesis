import secrets
from decimal import Decimal

from nocthost import NoctHost

from compute.models import (
    BillingPeriod,
    ComputeOffer,
    ComputeServer,
    OperatingSystem,
    Price,
    Region,
    RentalMode,
    ServerRequest,
    ServerStatus,
)
from compute.provider import ComputeProvider

from .models import (
    BillingCycle,
    Plan,
    PricingResponse,
    Quote,
    Server,
    ServerLaunchRequest,
)
from .models import ServerStatus as NoctHostServerStatus


class NoctHostProvider(ComputeProvider):
    def __init__(self, client: NoctHost, max_hourly_usd: Decimal = Decimal("0.05")):
        self.client = client
        self.max_hourly_usd = max_hourly_usd

    @property
    def name(self) -> str:
        return "nocthost"

    def get_offers(self) -> list[ComputeOffer]:
        data = self.client.request("GET", "/pricing", query={"kind": "vps"})
        pricing = PricingResponse.model_validate(data)

        if pricing.currency != "USD":
            raise ValueError("Unsupported currency.")

        return [
            self._to_compute_offer(plan)
            for plan in pricing.offers
            if plan.kind == "vps"
            and plan.your_hourly_price > 0
            and plan.public_ipv4 is not False
        ]

    def get_operating_systems(self, offer: ComputeOffer) -> list[OperatingSystem]:
        return [
            OperatingSystem(id="2284", name="Ubuntu 24.04 LTS"),
            OperatingSystem(id="1743", name="Ubuntu 22.04 LTS"),
        ]

    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        if offer.region_id is None:
            raise ValueError("Offer has no region.")

        return [Region(id=offer.region_id, name=offer.region_id)]

    def get_quote(self, request: ServerRequest) -> Quote:
        if request.offer.provider != self.name:
            raise ValueError("Offer does not belong to NoctHost.")

        if (
            request.rental_mode != RentalMode.ONGOING
            or request.billing_period != BillingPeriod.HOURLY
        ):
            raise ValueError("Only ongoing hourly rentals are supported.")

        if not request.offer.infrastructure_provider:
            raise ValueError("Missing infrastructure provider.")

        if not request.region_id or request.region_id != request.offer.region_id:
            raise ValueError("Invalid region.")

        data = self.client.servers.quote(
            plan_id=request.offer.id,
            region_id=request.region_id,
            provider_id=request.offer.infrastructure_provider,
            os_id=int(request.operating_system_id),
            billing_cycle=BillingCycle.HOURLY.value,
            auto_backup=False,
            public_ipv4=True,
        )

        return Quote.model_validate(data)

    def provision_server(self, request: ServerRequest) -> ComputeServer:
        quote = self.get_quote(request)

        if quote.refusal or not quote.covers:
            raise RuntimeError(quote.refusal or "Insufficient NoctHost balance.")

        if not quote.public_ipv4:
            raise ValueError("Servers without public IPv4 are not supported.")

        if not 0 < quote.hourly_price <= self.max_hourly_usd:
            raise ValueError("Hourly price exceeds the permitted limit.")

        price = next(
            p
            for p in request.offer.prices
            if p.period == BillingPeriod.HOURLY and p.rental_mode == RentalMode.ONGOING
        )

        if quote.hourly_price > price.amount:
            raise ValueError("Hourly price increased. Select the offer again.")

        if quote.first_charge_usd != 0 or quote.backup_hourly_price != 0:
            raise ValueError("Unexpected additional provisioning charges.")

        # Required even when SSH password login is disabled.
        password = secrets.token_urlsafe(24) + "Aa1!"

        launch_request = ServerLaunchRequest(
            label=request.hostname,
            plan_id=request.offer.id,
            region_id=request.region_id,
            provider_id=request.offer.infrastructure_provider,
            os_id=int(request.operating_system_id),
            password=password,
            ssh_key=request.ssh_public_key,
            ssh_password_login=False,
            billing_cycle=BillingCycle.HOURLY,
            auto_backup=False,
        )

        data = self.client.servers.create(
            label=launch_request.label,
            plan_id=launch_request.plan_id,
            region_id=launch_request.region_id,
            provider_id=launch_request.provider_id,
            os_id=launch_request.os_id,
            password=launch_request.password,
            ssh_key=launch_request.ssh_key,
            ssh_password_login=launch_request.ssh_password_login,
            billing_cycle=launch_request.billing_cycle.value,
            auto_backup=launch_request.auto_backup,
            public_ipv4=True,
        )

        return self._to_compute_server(Server.model_validate(data))

    def get_servers(self) -> list[ComputeServer]:
        return [
            self._to_compute_server(Server.model_validate(data))
            for data in self.client.servers.list()
        ]

    def get_server(self, server_id: str) -> ComputeServer:
        return self._to_compute_server(
            Server.model_validate(self.client.servers.get(server_id))
        )

    def terminate_server(self, server_id: str) -> None:
        response = self.client.servers.destroy(server_id)

        if response.get("ok") is not True:
            raise RuntimeError("Server termination was not acknowledged.")

    def _to_compute_offer(self, plan: Plan) -> ComputeOffer:
        prices = [
            Price(
                amount=plan.your_hourly_price,
                period=BillingPeriod.HOURLY,
                rental_mode=RentalMode.ONGOING,
            )
        ]

        if plan.your_monthly_price > 0:
            prices.append(
                Price(amount=plan.your_monthly_price, period=BillingPeriod.MONTHLY)
            )

        return ComputeOffer(
            id=plan.plan_id,
            name=plan.name,
            provider=self.name,
            infrastructure_provider=plan.provider_id,
            vcpu=plan.vcpu,
            memory_mb=int(plan.ram_gb * 1024),
            disk_gb=plan.disk_gb,
            bandwidth_gb=float(plan.traffic_gb)
            if plan.traffic_gb is not None
            else None,
            prices=prices,
            region_id=plan.region_id,
        )

    def _to_compute_server(self, server: Server) -> ComputeServer:
        statuses = {
            NoctHostServerStatus.PROVISIONING: ServerStatus.PROVISIONING,
            NoctHostServerStatus.ACTIVE: ServerStatus.RUNNING,
            NoctHostServerStatus.STOPPED: ServerStatus.STOPPED,
            NoctHostServerStatus.SUSPENDED: ServerStatus.SUSPENDED,
            NoctHostServerStatus.ARCHIVED: ServerStatus.ARCHIVED,
            NoctHostServerStatus.DESTROYING: ServerStatus.TERMINATING,
            NoctHostServerStatus.DESTROYED: ServerStatus.TERMINATED,
            NoctHostServerStatus.ERROR: ServerStatus.FAILED,
        }

        ssh_available = server.access_type == "ssh" and server.nat is None

        return ComputeServer(
            id=server.id,
            provider=self.name,
            infrastructure_provider=server.provider,
            hostname=server.label,
            status=statuses.get(server.status, ServerStatus.UNKNOWN),
            offer_id=server.plan,
            region_id=server.region,
            ipv4=server.ipv4 or None,
            ipv6=server.ipv6 or None,
            ssh_host=(server.ipv4 or server.ipv6 or None) if ssh_available else None,
            ssh_username="root" if ssh_available else None,
            created_at=int(server.created_at.timestamp()),
            autorenew=server.autorenew,
        )
