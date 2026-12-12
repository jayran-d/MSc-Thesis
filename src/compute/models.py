from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field


class BillingPeriod(str, Enum):
    HOURLY = "hourly"
    DAILY = "daily"
    MONTHLY = "monthly"
    ANNUALLY = "annually"


class ServerStatus(str, Enum):
    PROVISIONING = "provisioning"
    RUNNING = "running"
    STOPPED = "stopped"
    FAILED = "failed"
    TERMINATING = "terminating"
    TERMINATED = "terminated"
    UNKNOWN = "unknown"


class Price(BaseModel):
    amount: Decimal = Field(gt=0)
    currency: str = "USD"
    period: BillingPeriod


class ComputeOffer(BaseModel):
    id: str
    name: str
    provider: str
    infrastructure_provider: str | None = None

    vcpu: int
    memory_mb: int
    disk_gb: int

    architecture: str | None = None
    bandwidth_gb: float | None = None

    prices: list[Price]
    region_id: str | None = None


class OperatingSystem(BaseModel):
    id: str
    name: str


class Region(BaseModel):
    id: str
    name: str


class ServerRequest(BaseModel):
    offer: ComputeOffer
    operating_system_id: str
    region_id: str | None = None

    hostname: str
    ssh_public_key: str

    billing_period: BillingPeriod
    duration: int = Field(default=1, gt=0)


class ComputeServer(BaseModel):
    id: str
    provider: str
    infrastructure_provider: str | None = None

    hostname: str | None = None
    status: ServerStatus

    offer_id: str | None = None
    operating_system_id: str | None = None
    region_id: str | None = None

    ipv4: str | None = None
    ipv6: str | None = None

    ssh_host: str | None = None
    ssh_port: int = 22
    ssh_username: str | None = None

    created_at: int | None = None
    expires_at: int | None = None

    autorenew: bool | None = None