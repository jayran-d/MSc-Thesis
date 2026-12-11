from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field


# ============================================================
# Enums
# ============================================================

class Provider(str, Enum):
    DUMMY = "dummy"
    DIGITALOCEAN = "digitalocean"
    VULTR = "vultr"
    SLOWSERVERS = "slowservers"
    SPORESTACK_EU = "sporestack_eu"


class Currency(str, Enum):
    BTC = "btc"
    XMR = "xmr"
    BCH = "bch"
    USDT = "usdt"


class BillingCycle(str, Enum):
    DAILY = "daily"
    MONTHLY = "monthly"
    ANNUALLY = "annually"


# ============================================================
# Resource discovery models
# ============================================================

class Flavor(BaseModel):
    slug: str
    provider: Provider

    cores: int = 1
    memory: int
    disk: int

    # USD cents per day
    price: int = 0

    # USD
    monthly_price: Decimal = Decimal("0")
    annual_price: Decimal = Decimal("0")

    ipv4: str
    ipv6: str
    bandwidth_per_month: float

    type: str = "vps"
    architecture: str = "x86_64"

    features: list[str] = []


class OperatingSystem(BaseModel):
    slug: str
    provider: Provider

    provider_slug: str | int = ""
    name: str = ""
    minimum_disk: int = 0


# ============================================================
# Token and invoice models
# ============================================================

class TokenCreateRequest(BaseModel):
    currency: Currency = Currency.BTC
    dollars: int
    code: str | None = None

class TokenTopUpRequest(BaseModel):
    currency: Currency = Currency.BTC
    dollars: int = Field(ge=5)


class Invoice(BaseModel):
    id: str
    payment_uri: str
    cryptocurrency: Currency

    # Hosting credit in USD cents, not satoshis
    amount: int

    fiat_per_coin: Decimal

    created: int | None = None
    expires: int | None = None

    paid: int = 0
    expired: bool

    txid: str | None = None
    affiliate_token: str | None = None

    @property
    def is_paid(self) -> bool:
        return self.paid > 0


class TokenInvoice(Invoice):
    token: str


class TokenBalance(BaseModel):
    cents: int
    usd: str

# ============================================================
# Server models
# ============================================================

class ServerLaunchRequest(BaseModel):
    provider: Provider
    flavor: str
    operating_system: str
    region: str | None
    ssh_key: str

    days: int = Field(ge=1, le=90)
    
    hostname: str = ""
    autorenew: bool = False
    billing_cycle: BillingCycle = BillingCycle.DAILY


class ServerLaunchResponse(BaseModel):
    machine_id: str


class Server(BaseModel):
    machine_id: str | None = None

    provider: Provider = Provider.DUMMY
    flavor_slug: str = ""
    operating_system: str = ""

    hostname: str = ""
    region: str = ""

    ipv4: str = ""
    ipv6: str = ""

    running: bool = True
    autorenew: bool = False

    billing_cycle: BillingCycle = BillingCycle.DAILY

    created_at: int | None = None
    expiration: int

    deleted_at: int = 0
    suspended_at: str | None = None


class ServerList(BaseModel):
    servers: list[Server]
