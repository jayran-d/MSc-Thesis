from pydantic import BaseModel, Field


class BitcoinPayment(BaseModel):
    address: str = Field(min_length=1)
    amount_sats: int = Field(gt=0, strict=True)
