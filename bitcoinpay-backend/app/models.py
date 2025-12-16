from pydantic import BaseModel, Field
from enum import Enum
from datetime import datetime
from typing import Optional
import uuid


class NetworkType(str, Enum):
    SOLANA = "solana"
    POLYGON = "polygon"


class InvoiceStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    EXPIRED = "expired"


class InvoiceCreate(BaseModel):
    creator_id: str
    recipient_name: str
    description: str
    amount: float = Field(gt=0, description="Amount in USDC")
    network: NetworkType
    receiving_address: str


class Invoice(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    creator_id: str
    recipient_name: str
    description: str
    amount: float
    network: NetworkType
    receiving_address: str
    status: InvoiceStatus = InvoiceStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    paid_at: Optional[datetime] = None
    transaction_hash: Optional[str] = None
    solana_owner_address: Optional[str] = None
    created_at_block: Optional[str] = None
    invoice_index: Optional[int] = None


class InvoiceResponse(BaseModel):
    id: str
    creator_id: str
    recipient_name: str
    description: str
    amount: float
    network: NetworkType
    receiving_address: str
    status: InvoiceStatus
    created_at: datetime
    paid_at: Optional[datetime]
    transaction_hash: Optional[str]
    solana_owner_address: Optional[str] = None
    created_at_block: Optional[str] = None
    invoice_index: Optional[int] = None


class PaymentUpdate(BaseModel):
    transaction_hash: str


class HistoryItem(BaseModel):
    recipient_name: str
    description: str
    network: NetworkType
    receiving_address: str
