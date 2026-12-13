from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class BillingPeriod(str, Enum):
    HOURLY = "hourly"
    DAILY = "daily"
    MONTHLY = "monthly"
    ANNUALLY = "annually"


class RentalMode(str, Enum):
    FIXED = "fixed"
    ONGOING = "ongoing"
    
    
class NetworkType(str, Enum):
    NAT = "nat"
    DEDICATED = "dedicated"
    UNKNOWN = "unknown"


class ServerStatus(str, Enum):
    PROVISIONING = "provisioning"
    RUNNING = "running"
    STOPPED = "stopped"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"
    FAILED = "failed"
    TERMINATING = "terminating"
    TERMINATED = "terminated"
    UNKNOWN = "unknown"


class Price(BaseModel):
    amount: Decimal = Field(gt=0)
    currency: str = "USD"
    period: BillingPeriod
    rental_mode: RentalMode | None = None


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
    
    network_type: NetworkType = NetworkType.UNKNOWN
    public_ipv4: bool | None = None
    public_ipv6: bool | None = None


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
    rental_mode: RentalMode
    duration: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_duration(self):
        if self.rental_mode == RentalMode.FIXED and self.duration is None:
            raise ValueError("Fixed rentals require a duration.")

        if self.rental_mode == RentalMode.ONGOING and self.duration is not None:
            raise ValueError("Ongoing rentals cannot have a fixed duration.")

        return self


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
    
    network_type: NetworkType = NetworkType.UNKNOWN