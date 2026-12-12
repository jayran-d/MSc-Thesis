from nocthost import NoctHost

import secrets

from decimal import Decimal

from compute.provider import ComputeProvider
from compute.models import (
    ComputeOffer,
    Price,
    BillingPeriod,
    OperatingSystem,
    Region,
    ServerRequest,
    ComputeServer,
    ServerStatus,
    RentalMode
)

from .models import (
    Plan,
    PricingResponse,
    Server,
    ServerStatus as NoctHostServerStatus,
    ServerLaunchRequest,
    BillingCycle,
    Quote
)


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
            raise ValueError(f"Unsupported currency: {pricing.currency}")

        return [
            self._to_compute_offer(plan)
            for plan in pricing.offers
            if plan.kind == "vps" and plan.your_hourly_price > 0
        ]

    def get_operating_systems(self, offer: ComputeOffer) -> list[OperatingSystem]:
    # Both Ubuntu LTS versions are supported across providers.
        return [
            OperatingSystem(id="2284", name="Ubuntu 24.04 LTS"),
            OperatingSystem(id="1743", name="Ubuntu 22.04 LTS")
        ]

    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        # Each NoctHost pricing offer already belongs to a specific region.
        if offer.region_id is None:
            raise ValueError("NoctHost offer has no region.")

        return [Region(id=offer.region_id, name=offer.region_id)]

    def provision_server(self, request: ServerRequest) -> ComputeServer:
        if request.rental_mode != RentalMode.ONGOING:
            raise ValueError("NoctHost only supports ongoing rentals in this implementation.")

        if request.billing_period != BillingPeriod.HOURLY:
            raise ValueError("Only hourly NoctHost provisioning is supported for now.")

        if request.duration is not None:
            raise ValueError("NoctHost does not enforce a fixed rental duration.")

        if request.offer.provider != self.name:
            raise ValueError("Offer does not belong to NoctHost.")

        if not request.offer.infrastructure_provider:
            raise ValueError("Infrastructure provider is required.")

        if not request.region_id or request.region_id != request.offer.region_id:
            raise ValueError("Invalid region for the selected offer.")

        price = next(
            (
                price for price in request.offer.prices
                if price.period == request.billing_period
                and price.rental_mode == request.rental_mode
            ),
            None
        )

        if price is None or price.currency != "USD":
            raise ValueError("Invalid price for the selected rental.")

        if not self.max_hourly_usd.is_finite() or self.max_hourly_usd <= 0:
            raise ValueError("Invalid hourly spending limit.")

        # Omit osId when using NoctHost's default operating system.
        os_id = None if request.operating_system_id == "default" else int(request.operating_system_id)

        # Root password is required even when SSH password login is disabled.
        password = secrets.token_urlsafe(24) + "Aa1!"
        
        print("This is the provisioned server password: ", password)

        launch_request = ServerLaunchRequest(
            label=request.hostname,
            plan_id=request.offer.id,
            region_id=request.region_id,
            provider_id=request.offer.infrastructure_provider,
            os_id=os_id,
            password=password,
            ssh_key=request.ssh_public_key,
            ssh_password_login=False,
            billing_cycle=BillingCycle.HOURLY,
            auto_backup=False
        )

        # Request a quote before creating any resources.
        data = self.client.servers.quote(
            plan_id=launch_request.plan_id,
            region_id=launch_request.region_id,
            provider_id=launch_request.provider_id,
            os_id=launch_request.os_id,
            billing_cycle=launch_request.billing_cycle.value,
            auto_backup=launch_request.auto_backup
        )

        quote = Quote.model_validate(data)

        if quote.refusal is not None:
            raise RuntimeError(f"NoctHost refused the request: {quote.refusal}")

        if not quote.covers:
            raise RuntimeError("Insufficient NoctHost balance.")

        if not quote.hourly_price.is_finite() or quote.hourly_price <= 0:
            raise RuntimeError("Invalid hourly price returned by NoctHost.")

        if quote.hourly_price > price.amount:
            raise RuntimeError("Hourly price increased since offer selection.")

        if quote.hourly_price > self.max_hourly_usd:
            raise RuntimeError("Hourly price exceeds the permitted limit.")

        if quote.first_charge_usd != 0 or quote.backup_hourly_price != 0:
            raise RuntimeError("Unexpected additional provisioning charges.")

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
            auto_backup=launch_request.auto_backup
        )

        server = Server.model_validate(data)

        return self._to_compute_server(server)

    def get_servers(self) -> list[ComputeServer]:
        servers = [
            Server.model_validate(data)
            for data in self.client.servers.list()
        ]

        return [self._to_compute_server(server) for server in servers]

    def get_server(self, server_id: str) -> ComputeServer:
        server = Server.model_validate(self.client.servers.get(server_id))

        return self._to_compute_server(server)

    def terminate_server(self, server_id: str) -> None:
        response = self.client.servers.destroy(server_id)

        if response.get("ok") is not True:
            raise RuntimeError("Server termination was not acknowledged.")

    def _to_compute_offer(self, plan: Plan) -> ComputeOffer:
        # NoctHost prices are already in USD.
        prices = [
            Price(
                amount=plan.your_hourly_price,
                period=BillingPeriod.HOURLY,
                rental_mode=RentalMode.ONGOING
            )
        ]

        # Monthly provisioning is not supported by our adapter yet.
        if plan.your_monthly_price > 0:
            prices.append(Price(amount=plan.your_monthly_price, period=BillingPeriod.MONTHLY))

        return ComputeOffer(
            id=plan.plan_id,
            name=plan.name,
            provider=self.name,
            infrastructure_provider=plan.provider_id,
            vcpu=plan.vcpu,
            memory_mb=int(plan.ram_gb * 1024),
            disk_gb=plan.disk_gb,
            bandwidth_gb=float(plan.traffic_gb) if plan.traffic_gb is not None else None,
            prices=prices,
            region_id=plan.region_id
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
            NoctHostServerStatus.ERROR: ServerStatus.FAILED
        }

        status = statuses.get(server.status, ServerStatus.UNKNOWN)

        ssh_host = None
        ssh_port = 22
        ssh_username = None

        if server.access_type == "ssh":
            ssh_username = "root"

            # Older NAT-based servers use a shared IPv4 and assigned SSH port.
            if server.nat is not None:
                ssh_host = server.nat.ipv4
                ssh_port = server.nat.ssh_port
            else:
                ssh_host = server.ipv4 or server.ipv6 or None

        return ComputeServer(
            id=server.id,
            provider=self.name,
            infrastructure_provider=server.provider,
            hostname=server.label,
            status=status,
            offer_id=server.plan,

            # The API returns an OS name rather than its catalogue ID.
            operating_system_id=None,

            region_id=server.region,
            ipv4=server.ipv4 or None,
            ipv6=server.ipv6 or None,
            ssh_host=ssh_host,
            ssh_port=ssh_port,
            ssh_username=ssh_username,

            # Convert ISO 8601 datetime to Unix seconds.
            created_at=int(server.created_at.timestamp()),

            # paidUntil is not a guaranteed server expiration.
            expires_at=None,

            autorenew=server.autorenew
        )