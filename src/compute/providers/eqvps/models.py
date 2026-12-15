from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from decimal import Decimal
from enum import Enum



class RegisterRequest(BaseModel):
    email: str
    token_ttl_days: int = Field(default=365, ge=1, le=1825)


class LoginRequest(BaseModel):
    email: str
    password: str
    token_ttl_days: int = Field(default=365, ge=1, le=1825)


class AuthResponse(BaseModel):
    token: str = Field(min_length=1, repr=False)
    token_type: Literal["Bearer"]
    token_expires_at: datetime | None = None
    token_length: int | None = None
    

class BillingPeriod(str, Enum):
    MONTH = "month"
    YEAR = "year"


class NetworkType(str, Enum):
    NAT = "nat"
    DEDICATED = "dedicated"


class ProductPrice(BaseModel):
    amount: Decimal
    currency: str
    period: BillingPeriod


class BillingPlan(BaseModel):
    plan_id: int
    period: BillingPeriod
    amount: Decimal
    currency: str
    monthly_equiv: Decimal
    discount_pct: Decimal | None = None


class ProductSpecs(BaseModel):
    vcpu: int
    memory_mb: int
    disk_gb: int
    ipv4: int
    network: NetworkType


class OperatingSystem(BaseModel):
    id: int
    name: str


class Product(BaseModel):
    id: int
    slug: str
    name: str
    price: ProductPrice
    specs: ProductSpecs
    available_os: list[OperatingSystem]
    category: str
    plans: list[BillingPlan]


class ProductsResponse(BaseModel):
    data: list[Product]


class Balance(BaseModel):
    balance: Decimal
    currency: str
    promo_balance: Decimal
    real_balance: Decimal
    promo_scope: str | None = None
    
class TopUpRequest(BaseModel):
    amount: Decimal = Field(ge=3)
    
class AddOn(BaseModel):
    available: bool
    included: bool = False
    price_per_month: Decimal


class AddOns(BaseModel):
    backups: AddOn
    extra_ipv4: AddOn
    
class OrderLimits(BaseModel):
    product: str
    plan_id: int
    period: BillingPeriod
    max_quantity: int
    unit_price: Decimal
    currency: str
    months: int
    term_price: Decimal
    addons: AddOns
    queue_note: str | None = None
    
class TopUpResponse(BaseModel):
    invoice_id: str
    amount: Decimal
    currency: str
    gateway: str
    checkout_url: str
    message: str
    
class PaymentIntent(BaseModel):
    id: str
    purpose: str
    status: str
    network: str
    blockchain: str
    currency: str
    native: bool
    address: str
    amount: Decimal
    remaining: Decimal
    coin_amount: Decimal
    rate_usd: Decimal
    invoice_status: str
    expires_at: datetime
    tx_hash: str | None = None
    tag: str | None = None
    memo: str | None = None


class PaymentIntentResponse(BaseModel):
    data: PaymentIntent
    
class Checkout(BaseModel):
    invoice_id: str
    status: str
    total: Decimal
    remaining: Decimal
    currency: str
    topup: bool
    items: list[str]
    xmr: bool


class CheckoutResponse(BaseModel):
    data: Checkout
    
class OrderRequest(BaseModel):
    product: str = Field(min_length=1)
    os_id: int = Field(gt=0)
    hostname: str = Field(min_length=1, max_length=128)
    ssh_key: str = Field(min_length=1)
    months: int = Field(default=1, ge=1, le=36)
    location: Literal["de", "fi"] | None = None
    quantity: Literal[1] = 1
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    
class CancellationType(str, Enum):
    END_OF_PERIOD = "end_of_period"
    IMMEDIATE = "immediate"


class CancellationRequest(BaseModel):
    type: CancellationType = CancellationType.END_OF_PERIOD
    reason: str = Field(min_length=3)
    confirm: str | None = None
    
class OrderInvoice(BaseModel):
    id: str
    number: str
    status: str
    total: Decimal
    currency: str
    due_at: datetime | None = None


class OrderResponse(BaseModel):
    order_id: str
    service_id: str | None = None
    product: str
    invoice: OrderInvoice
    paid_from_balance: bool
    reused: bool = False
    location: str | None = None
    message: str


class ProductSummary(BaseModel):
    slug: str
    name: str

class Order(BaseModel):
    id: str
    status: str
    product: ProductSummary
    total: Decimal
    currency: str
    created_at: datetime
    invoice_id: str | None = None


class OrdersMeta(BaseModel):
    count: int

class OrdersResponse(BaseModel):
    data: list[Order]
    meta: OrdersMeta


class ServiceVM(BaseModel):
    state: str
    uptime: int | None = None


class ServiceAccess(BaseModel):
    method: str
    host: str | None = None
    port: int | None = None
    internal_port: int | None = None
    nat: bool | None = None
    user: str | None = None
    ipv6: str | None = None
    ssh_ready: bool = False
    command: str | None = None
    command_ipv6: str | None = None


class ServiceSpecs(BaseModel):
    vcpu: int
    memory_mb: int
    disk_gb: int


class Service(BaseModel):
    id: str
    status: str
    label: str
    product: ProductSummary
    created_at: datetime
    expires_at: datetime | None = None
    hostname: str | None = None
    specs: ServiceSpecs | None = None
    vm: ServiceVM | None = None
    access: ServiceAccess | None = None
    queued: bool = False
    provisioning: bool = False
    frozen: bool = False
    access_ready: bool | None = None
    cancellation: dict | None = None


class ServicesResponse(BaseModel):
    data: list[Service]


class ServiceResponse(BaseModel):
    data: Service


class CancellationResponse(BaseModel):
    type: CancellationType
    service_id: str
    scheduled: bool
    cancel_at: datetime | None = None
    refund_amount: Decimal | None = None
    switched_from: str | None = None
    can_undo: bool
    message: str
    warning: str | None = None