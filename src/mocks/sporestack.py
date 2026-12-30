import secrets
import time
from decimal import Decimal

from compute.providers.sporestack.client import SporeStackError
from compute.providers.sporestack.models import (
    BillingCycle,
    Currency,
    Flavor,
    Invoice,
    OperatingSystem,
    Provider,
    Server,
    ServerLaunchRequest,
    ServerLaunchResponse,
    TokenBalance,
    TokenInvoice,
)


class MockSporeStackClient:
    def __init__(self, payment_address: str) -> None:
        self.payment_address = payment_address
        self.token = None

        self._balances: dict[str, int] = {}
        self._invoices: dict[str, TokenInvoice] = {}
        self._servers: dict[str, Server] = {}
        self._server_owners: dict[str, str] = {}

    # ========================================================
    # Internal helpers
    # ========================================================

    def _require_token(self) -> str:
        if not self.token or self.token not in self._balances:
            raise SporeStackError("Invalid or missing token.")

        return self.token

    def set_token(self, token: str) -> None:
        self.token = token

    def close(self) -> None:
        pass

    # ========================================================
    # Resource discovery
    # ========================================================

    def get_flavors(self, provider: Provider | None = None) -> list[Flavor]:
        flavors = [
            Flavor(
                slug="mock-vps-small",
                provider=Provider.DUMMY,
                cores=1,
                memory=1024,
                disk=25,
                price=25,
                ipv4="/32",
                ipv6="/64",
                bandwidth_per_month=1.0,
            ),
            Flavor(
                slug="mock-vps-medium",
                provider=Provider.DUMMY,
                cores=2,
                memory=4096,
                disk=50,
                price=50,
                ipv4="/32",
                ipv6="/64",
                bandwidth_per_month=2.0,
            ),
        ]

        return [f for f in flavors if provider is None or f.provider == provider]

    def get_operating_systems(
        self, provider: Provider | None = None
    ) -> list[OperatingSystem]:
        operating_systems = [
            OperatingSystem(
                slug="debian-12", name="Debian 12", provider=Provider.DUMMY
            ),
            OperatingSystem(
                slug="ubuntu-24.04", name="Ubuntu 24.04", provider=Provider.DUMMY
            ),
        ]

        return [
            os
            for os in operating_systems
            if provider is None or os.provider == provider
        ]

    def get_available_regions(self, provider: Provider, flavor: str) -> list[str]:
        if not any(f.slug == flavor for f in self.get_flavors(provider)):
            raise SporeStackError("Unknown flavor.")

        return ["ams", "fra", "lon"]

    # ========================================================
    # Token and payment management
    # ========================================================

    def create_token(self, dollars: int, code: str | None = None) -> TokenInvoice:
        if dollars < 10:
            raise SporeStackError("Minimum initial funding is $10.")

        token = f"ss_t_{secrets.token_hex(16)}"
        invoice_id = secrets.token_hex(8)

        now = int(time.time())

        # Artificial exchange rate for inexpensive Testnet4 experiments.
        fiat_per_coin = Decimal(1000000)
        amount_btc = Decimal(dollars) / fiat_per_coin

        invoice = TokenInvoice(
            id=invoice_id,
            token=token,
            cryptocurrency=Currency.BTC,
            payment_uri=f"bitcoin:{self.payment_address}?amount={amount_btc:.8f}",
            amount=dollars * 100,
            fiat_per_coin=fiat_per_coin,
            created=now,
            expires=now + 3600,
            paid=0,
            expired=False,
        )

        self._balances[token] = 0
        self._invoices[invoice_id] = invoice

        return invoice.model_copy(deep=True)

    def get_invoice(self, invoice_id: str) -> Invoice:
        token = self._require_token()
        invoice = self._invoices.get(invoice_id)

        if invoice is None or invoice.token != token:
            raise SporeStackError("Invoice not found.")

        if not invoice.is_paid and invoice.expires is not None:
            invoice.expired = time.time() >= invoice.expires

        return Invoice.model_validate(invoice.model_dump(exclude={"token"}))

    def get_balance(self) -> TokenBalance:
        token = self._require_token()
        cents = self._balances[token]

        return TokenBalance(cents=cents, usd=f"${cents / 100:.2f}")

    # ========================================================
    # Mock-specific payment simulation
    # ========================================================

    def simulate_payment(self, invoice_id: str, txid: str) -> None:
        invoice = self.get_invoice(invoice_id)

        if invoice.is_paid:
            raise SporeStackError("Invoice has already been paid.")

        if invoice.expired:
            raise SporeStackError("Invoice has expired.")

        stored_invoice = self._invoices[invoice_id]

        stored_invoice.paid = int(time.time())
        stored_invoice.txid = txid

        self._balances[stored_invoice.token] += stored_invoice.amount

    # ========================================================
    # Server management
    # ========================================================

    def launch_server(self, request: ServerLaunchRequest) -> ServerLaunchResponse:
        token = self._require_token()

        flavor = next(
            (f for f in self.get_flavors(request.provider) if f.slug == request.flavor),
            None,
        )

        if flavor is None:
            raise SporeStackError("Unknown flavor.")

        if request.region not in self.get_available_regions(
            request.provider, request.flavor
        ):
            raise SporeStackError("Region unavailable.")

        if not any(
            os.slug == request.operating_system
            for os in self.get_operating_systems(request.provider)
        ):
            raise SporeStackError("Operating system unavailable.")

        if request.autorenew or request.billing_cycle != BillingCycle.DAILY:
            raise SporeStackError("Mock only supports fixed daily rentals.")

        cost = flavor.price * request.days

        if self._balances[token] < cost:
            raise SporeStackError("Insufficient token balance.")

        machine_id = f"ss_m_{secrets.token_hex(16)}"
        now = int(time.time())

        server = Server(
            machine_id=machine_id,
            provider=request.provider,
            flavor_slug=request.flavor,
            operating_system=request.operating_system,
            hostname=request.hostname,
            region=request.region,
            ipv4="192.0.2.10",
            running=True,
            created_at=now,
            expiration=now + request.days * 86400,
            autorenew=False,
        )

        self._balances[token] -= cost
        self._servers[machine_id] = server
        self._server_owners[machine_id] = token

        return ServerLaunchResponse(machine_id=machine_id)

    def get_server(self, machine_id: str) -> Server:
        token = self._require_token()

        if machine_id not in self._servers or self._server_owners[machine_id] != token:
            raise SporeStackError("Server not found.")

        return self._servers[machine_id].model_copy(deep=True)

    def get_servers(self) -> list[Server]:
        token = self._require_token()

        return [
            server.model_copy(deep=True)
            for machine_id, server in self._servers.items()
            if self._server_owners[machine_id] == token
        ]

    def delete_server(self, machine_id: str) -> None:
        server = self.get_server(machine_id)

        if server.deleted_at != 0:
            raise SporeStackError("Server already deleted.")

        self._servers[machine_id].running = False
        self._servers[machine_id].deleted_at = int(time.time())
