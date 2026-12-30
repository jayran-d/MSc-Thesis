from decimal import Decimal
from ipaddress import ip_address
from uuid import uuid4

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

from .client import EQVPSClient
from .models import (
    CancellationRequest,
    CancellationType,
    OrderRequest,
    Product,
    Service,
)


class EQVPSProvider(ComputeProvider):
    def __init__(self, client: EQVPSClient, max_monthly_usd: Decimal = Decimal("3.00")):
        self.client = client
        self.max_monthly_usd = max_monthly_usd

    @property
    def name(self) -> str:
        return "eqvps"

    def get_offers(self) -> list[ComputeOffer]:
        products = self.client.get_products()

        # Only support Linux VPS products for now.
        return [
            self._to_compute_offer(product)
            for product in products
            if not product.slug.startswith("windows")
        ]

    def get_operating_systems(self, offer: ComputeOffer) -> list[OperatingSystem]:
        product = self._get_product(offer)

        return [
            OperatingSystem(id=str(os.id), name=os.name) for os in product.available_os
        ]

    def get_regions(self, offer: ComputeOffer) -> list[Region]:
        return [Region(id="de", name="Germany"), Region(id="fi", name="Finland")]

    def provision_server(self, request: ServerRequest) -> ComputeServer:
        if request.billing_period != BillingPeriod.MONTHLY:
            raise ValueError("EQVPS currently supports monthly rentals only.")

        if request.rental_mode != RentalMode.ONGOING:
            raise ValueError("EQVPS currently supports ongoing rentals only.")

        product = self._get_product(request.offer)

        os_id = int(request.operating_system_id)

        if not any(os.id == os_id for os in product.available_os):
            raise ValueError("Operating system not available for this product.")

        if request.region_id not in (None, "de", "fi"):
            raise ValueError("Unsupported EQVPS location.")

        price = next(
            (
                p
                for p in request.offer.prices
                if p.period == BillingPeriod.MONTHLY
                and p.rental_mode == RentalMode.ONGOING
            ),
            None,
        )

        if price is None or price.currency != "USD":
            raise ValueError("Invalid monthly price.")

        # EQVPS charges one month upfront.
        limits = self.client.get_order_limits(product.slug, 1, request.region_id)

        if (
            limits.currency != "USD"
            or not limits.term_price.is_finite()
            or limits.term_price <= 0
        ):
            raise ValueError("Invalid order price.")

        if limits.max_quantity < 1:
            raise ValueError("Product cannot currently be ordered.")

        if limits.term_price > price.amount:
            raise ValueError("Order price exceeds the selected offer price.")

        if (
            not self.max_monthly_usd.is_finite()
            or self.max_monthly_usd <= 0
            or limits.term_price > self.max_monthly_usd
        ):
            raise PermissionError("Order exceeds the monthly spending limit.")

        balance = self.client.get_balance()

        # Promo balance is restricted to sandboxes.
        if balance.currency != "USD" or balance.real_balance < limits.term_price:
            raise ValueError("Insufficient real account balance.")

        order_request = OrderRequest(
            product=product.slug,
            os_id=os_id,
            hostname=request.hostname,
            ssh_key=request.ssh_public_key,
            months=1,
            location=request.region_id,
            idempotency_key=uuid4().hex,
        )

        order = self.client.create_order(order_request)

        if not order.paid_from_balance or order.invoice.status != "paid":
            raise RuntimeError(f"Order {order.order_id} was created but not paid.")

        if not order.service_id:
            raise RuntimeError(f"Order {order.order_id} has no service ID.")

        return ComputeServer(
            id=order.service_id,
            provider=self.name,
            infrastructure_provider=self.name,
            hostname=request.hostname,
            status=ServerStatus.PROVISIONING,
            offer_id=product.slug,
            operating_system_id=request.operating_system_id,
            region_id=order.location or request.region_id,
            network_type=NetworkType(product.specs.network.value),
            autorenew=True,
        )

    def get_servers(self) -> list[ComputeServer]:
        services = self.client.get_services()

        return [self._to_compute_server(service) for service in services]

    def get_server(self, server_id: str) -> ComputeServer:
        service = self.client.get_service(server_id)

        return self._to_compute_server(service)

    def terminate_server(self, server_id: str) -> None:
        request = CancellationRequest(
            type=CancellationType.IMMEDIATE,
            reason="Server termination requested",
            confirm="DELETE",
        )

        self.client.cancel_service(server_id, request)

    def _get_product(self, offer: ComputeOffer) -> Product:
        if offer.provider != self.name:
            raise ValueError("Offer does not belong to EQVPS.")

        products = self.client.get_products()
        product = next((p for p in products if p.slug == offer.id), None)

        if product is None:
            raise ValueError("Unknown EQVPS product.")

        return product

    def _to_server_status(self, service: Service) -> ServerStatus:
        status = service.status.lower()

        if status in ("cancelled", "terminated"):
            return ServerStatus.TERMINATED

        if status in ("cancelling", "terminating"):
            return ServerStatus.TERMINATING

        if status in ("failed", "error"):
            return ServerStatus.FAILED

        if status == "archived":
            return ServerStatus.ARCHIVED

        if status == "suspended" or service.frozen:
            return ServerStatus.SUSPENDED

        if service.queued or service.provisioning:
            return ServerStatus.PROVISIONING

        if service.vm:
            state = service.vm.state.lower()

            if state == "running":
                return ServerStatus.RUNNING

            if state == "stopped":
                return ServerStatus.STOPPED

        return ServerStatus.UNKNOWN

    def _to_compute_offer(self, product: Product) -> ComputeOffer:
        prices = []

        for plan in product.plans:
            if plan.period.value == "month":
                prices.append(
                    Price(
                        amount=plan.amount,
                        currency=plan.currency,
                        period=BillingPeriod.MONTHLY,
                        rental_mode=RentalMode.ONGOING,
                    )
                )

            elif plan.period.value == "year":
                prices.append(
                    Price(
                        amount=plan.amount,
                        currency=plan.currency,
                        period=BillingPeriod.ANNUALLY,
                    )
                )

        return ComputeOffer(
            id=product.slug,
            name=product.name,
            provider=self.name,
            infrastructure_provider=self.name,
            vcpu=product.specs.vcpu,
            memory_mb=product.specs.memory_mb,
            disk_gb=product.specs.disk_gb,
            prices=prices,
            network_type=NetworkType(product.specs.network.value),
            public_ipv4=product.specs.ipv4
            > 0,  # This is usually either 1 or 0. (True or false) as returned by the api
        )

    def _to_compute_server(self, service: Service) -> ComputeServer:
        network_type = NetworkType.UNKNOWN

        ipv4 = None
        ipv6 = None

        ssh_host = None
        ssh_port = 22
        ssh_username = None

        if service.access:
            access = service.access

            if access.nat is not None:
                network_type = NetworkType.NAT if access.nat else NetworkType.DEDICATED

            ipv6 = access.ipv6

            # The NAT gateway is not the VPS's own public IPv4.
            if network_type == NetworkType.DEDICATED and access.host:
                try:
                    address = ip_address(access.host)

                    if address.version == 4 and address.is_global:
                        ipv4 = access.host
                except ValueError:
                    pass

            if access.method == "ssh" and access.ssh_ready:
                ssh_host = access.host
                ssh_port = access.port or 22
                ssh_username = access.user

        return ComputeServer(
            id=service.id,
            provider=self.name,
            infrastructure_provider=self.name,
            hostname=service.hostname,
            status=self._to_server_status(service),
            offer_id=service.product.slug,
            ipv4=ipv4,
            ipv6=ipv6,
            ssh_host=ssh_host,
            ssh_port=ssh_port,
            ssh_username=ssh_username,
            created_at=int(service.created_at.timestamp()),
            expires_at=int(service.expires_at.timestamp())
            if service.expires_at
            else None,
            autorenew=(
                False
                if service.cancellation
                or self._to_server_status(service)
                in (ServerStatus.TERMINATING, ServerStatus.TERMINATED)
                else None
            ),
            network_type=network_type,
        )
