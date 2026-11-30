from pydantic import BaseModel

class BitcoinPayment(BaseModel):
    address: str
    amount_sats: int