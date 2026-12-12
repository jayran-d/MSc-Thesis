from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


# Allow both Python field names and NoctHost API aliases.
class NoctHostModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ServerStatus(str, Enum):
    PROVISIONING = "PROVISIONING"
    ACTIVE = "ACTIVE"
    STOPPED = "STOPPED"
    SUSPENDED = "SUSPENDED"
    ARCHIVED = "ARCHIVED"
    DESTROYING = "DESTROYING"
    DESTROYED = "DESTROYED"
    ERROR = "ERROR"


class BillingCycle(str, Enum):
    HOURLY = "hourly"
    MONTHLY = "monthly"


class DepositStatus(str, Enum):
    PENDING = "PENDING"
    CREDITED = "CREDITED"
    EXPIRED = "EXPIRED"


class TokenScope(str, Enum):
    READ = "read"
    DEPLOY = "deploy"
    DESTROY = "destroy"
    SUPPORT = "support"
    BILLING = "billing"
    TOKENS = "tokens"


# --------------------------------------------------
# Onboarding
# --------------------------------------------------

class RegistrationRequest(NoctHostModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128, repr=False)
    marketing_consent: bool = Field(default=False, alias="marketingConsent")


class LoginRequest(NoctHostModel):
    email: str = Field(max_length=254)
    password: str = Field(repr=False, max_length=128)


class User(NoctHostModel):
    id: str
    email: str
    balance: Decimal


class AuthResponse(NoctHostModel):
    # NoctHost JWT access tokens expire after 15 minutes.
    access_token: str = Field(alias="accessToken", repr=False)
    user: User


class APIKeyRequest(NoctHostModel):
    name: str = Field(min_length=1, max_length=60)
    scopes: list[TokenScope] = Field(min_length=1, max_length=6)

    # Optional provider-enforced restrictions.
    max_hourly_usd: Decimal | None = Field(default=None, alias="maxHourlyUsd", gt=0, le=100000)
    max_servers: int | None = Field(default=None, alias="maxServers", ge=1, le=10000)
    expires_at: datetime | None = Field(default=None, alias="expiresAt")


class APIKeyMetadata(NoctHostModel):
    id: str
    name: str
    prefix: str
    scopes: list[TokenScope]
    server_tag: str | None = Field(default=None, alias="serverTag")
    max_hourly_usd: Decimal | None = Field(default=None, alias="maxHourlyUsd")
    max_servers: int | None = Field(default=None, alias="maxServers")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    created_at: datetime = Field(alias="createdAt")


class APIKeyResponse(NoctHostModel):
    # Full API key is returned only once.
    token: str = Field(repr=False)
    meta: APIKeyMetadata


# --------------------------------------------------
# Billing and payments
# --------------------------------------------------

class PartnerTerms(NoctHostModel):
    discount_pct: Decimal = Field(alias="discountPct")
    min_usd: Decimal = Field(alias="minUsd")
    credit_limit_usd: Decimal = Field(alias="creditLimitUsd")


class Billing(NoctHostModel):
    # Balance and hourly spend are USD decimal strings.
    balance: Decimal
    hourly_spend: Decimal = Field(alias="hourlySpend")

    partner: PartnerTerms | None

    spendable_usd: Decimal = Field(alias="spendableUsd")
    credit_limit_usd: Decimal = Field(alias="creditLimitUsd")
    credit_used_usd: Decimal = Field(alias="creditUsedUsd")

    # Includes servers, backups, volumes and load balancers.
    hourly_burn_usd: Decimal = Field(alias="hourlyBurnUsd")

    # Null when there are no running costs.
    runway_hours: Decimal | None = Field(alias="runwayHours")


class Currency(NoctHostModel):
    id: str
    name: str
    network: str


class CurrenciesResponse(NoctHostModel):
    currencies: list[Currency]

    # Minimum deposit can differ by cryptocurrency.
    min_usd: Decimal = Field(alias="minUsd")
    coin_min_usd: dict[str, Decimal] = Field(alias="coinMinUsd")

    card_enabled: bool = Field(alias="cardEnabled")
    card_min_usd: Decimal | None = Field(default=None, alias="cardMinUsd")

    sanctions_attested_at: datetime | None = Field(default=None, alias="sanctionsAttestedAt")


class DepositRequest(NoctHostModel):
    amount_usd: Decimal = Field(alias="amountUsd", ge=5, le=100000)

    # NoctHost uses currency identifiers such as btc and usdttrc20.
    pay_currency: str = Field(alias="payCurrency", pattern=r"^[a-z0-9]{2,24}$")

    method: str = "crypto"

    # Must be explicitly provided if the account requires attestation.
    sanctions_attested: bool | None = Field(default=None, alias="sanctionsAttested")

class DepositExchange(NoctHostModel):
    trade_id: str = Field(alias="tradeId")
    provider: str
    source: str
    coin: str
    amount_from: Decimal = Field(alias="amountFrom", gt=0)
    address: str
    network: str
    network_foreign: bool = Field(alias="networkForeign")
    memo: str | None = None
    qr: str | None = None
    status: str
    created_at: datetime = Field(alias="createdAt")
    expires_at: datetime = Field(alias="expiresAt")
    can_requote: bool = Field(alias="canRequote")

class Deposit(NoctHostModel):
    id: str
    status: DepositStatus
    coin: str | None = None
    address: str | None = None
    amount_crypto: Decimal | None = Field(default=None, alias="amountCrypto")
    amount_usd: Decimal | None = Field(default=None, alias="amountUsd")
    price_usd: Decimal | None = Field(default=None, alias="priceUsd")
    invoice_url: str | None = Field(default=None, alias="invoiceUrl")
    created_at: datetime | None = Field(default=None, alias="createdAt")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")

    provider: str | None = None
    via: str | None = None
    exchange: DepositExchange | None = None
    vat_rate: Decimal | None = Field(default=None, alias="vatRate")
    vat_mode: str | None = Field(default=None, alias="vatMode")


class DepositResponse(NoctHostModel):
    deposit: Deposit


# --------------------------------------------------
# Compute discovery
# --------------------------------------------------

class Provider(NoctHostModel):
    id: str
    label: str
    available: bool


class ProvidersResponse(NoctHostModel):
    providers: list[Provider]
    outages: dict[str, dict[str, str]]


class Plan(NoctHostModel):
    provider_id: str = Field(alias="providerId")
    plan_id: str = Field(alias="planId")
    region_id: str = Field(alias="regionId")

    name: str
    kind: str

    vcpu: int
    ram_gb: Decimal = Field(alias="ramGb")
    disk_gb: int = Field(alias="diskGb")
    traffic_gb: Decimal | None = Field(default=None, alias="trafficGb")

    # NoctHost pricing catalogue uses USD, not cents.
    hourly_price: Decimal = Field(alias="hourlyPrice")
    monthly_price: Decimal = Field(alias="monthlyPrice")

    # Account-specific prices, including applicable discounts.
    your_hourly_price: Decimal = Field(alias="yourHourlyPrice")
    your_monthly_price: Decimal = Field(alias="yourMonthlyPrice")

    public_ipv4: bool | None = Field(default=None, alias="publicIpv4")


class PricingResponse(NoctHostModel):
    currency: str
    partner: bool
    count: int
    offers: list[Plan]


# --------------------------------------------------
# Server provisioning
# --------------------------------------------------

class ServerLaunchRequest(NoctHostModel):
    label: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")

    plan_id: str = Field(alias="planId", min_length=1)
    region_id: str = Field(alias="regionId", min_length=1)
    provider_id: str = Field(alias="providerId", min_length=1)

    os_id: int | None = Field(default=None, alias="osId", gt=0)

    # NoctHost requires a root password for Linux servers.
    password: str = Field(min_length=12, max_length=72, pattern=r"^[\x21-\x7E]+$", repr=False)

    ssh_key: str = Field(alias="sshKey", min_length=60, max_length=4096)
    ssh_password_login: bool = Field(default=False, alias="sshPasswordLogin")

    billing_cycle: BillingCycle = Field(default=BillingCycle.HOURLY, alias="billingCycle")

    auto_backup: bool = Field(default=False, alias="autoBackup")

    expected_monthly_usd: Decimal | None = Field(default=None, alias="expectedMonthlyUsd", gt=0, le=100000)


class Quote(NoctHostModel):
    provider_id: str = Field(alias="providerId")
    plan_id: str = Field(alias="planId")
    region_id: str = Field(alias="regionId")

    billing_cycle: BillingCycle = Field(alias="billingCycle")

    hourly_price: Decimal = Field(alias="hourlyPrice")
    monthly_price: Decimal = Field(alias="monthlyPrice")

    backup_hourly_price: Decimal = Field(alias="backupHourlyPrice")
    first_charge_usd: Decimal = Field(alias="firstChargeUsd")

    traffic_gb: Decimal | None = Field(alias="trafficGb")
    public_ipv4: bool = Field(alias="publicIpv4")

    # May be null when using a server-tag-restricted API key.
    spendable_usd: Decimal | None = Field(alias="spendableUsd")
    fleet_hourly_after: Decimal | None = Field(alias="fleetHourlyAfter")

    covers: bool

    # Null when the requested server can be provisioned.
    refusal: str | None
    refusal_status: int | None = Field(alias="refusalStatus")


# --------------------------------------------------
# Server management
# --------------------------------------------------

class NAT(NoctHostModel):
    ipv4: str
    ssh_port: int = Field(alias="sshPort")
    port_start: int = Field(alias="portStart")
    port_count: int = Field(alias="portCount")


class Server(NoctHostModel):
    id: str
    label: str
    status: ServerStatus

    provider: str
    region: str
    plan: str

    # Human-readable OS name, not necessarily its numeric ID.
    image: str

    ipv4: str | None
    ipv6: str | None = None

    # NAT-based servers may use a nonstandard SSH port.
    nat: NAT | None = None

    hourly_price: Decimal = Field(alias="hourlyPrice")
    access_type: str = Field(alias="accessType")

    failure_reason: str | None = Field(alias="failureReason")

    auto_backup: bool = Field(alias="autoBackup")
    auto_backup_hourly: Decimal = Field(alias="autoBackupHourly")

    billing_cycle: str | None = Field(default=None, alias="billingCycle")
    monthly_price: Decimal | None = Field(default=None, alias="monthlyPrice")

    # End of the prepaid period, not necessarily server expiration.
    paid_until: datetime | None = Field(default=None, alias="paidUntil")
    autorenew: bool | None = Field(default=None, alias="autoRenew")

    # ISO 8601 timestamp, unlike SporeStack's Unix timestamps.
    created_at: datetime = Field(alias="createdAt")