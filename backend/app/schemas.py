from decimal import Decimal
from pydantic import BaseModel, Field, model_validator
from .models import PaymentStatus

class PaymentCreate(BaseModel):
    invoice_id: int
    seller_id: str
    amount: Decimal = Field(gt=0)
    method: str = Field(pattern="^(TRANSFERENCIA|CHEQUE|EFECTIVO)$")
    bank: str | None = None
    receipt_number: str | None = None
    receipt_url: str | None = None
    notes: str | None = None

class PaymentDecision(BaseModel):
    status: PaymentStatus
    reviewer_id: str
    comment: str = Field(min_length=3)

class ClosingCreate(BaseModel):
    seller_id: str
    amount: Decimal = Field(gt=0)
    reported_total: Decimal = Field(gt=0)
    receipt_url: str | None = None
    difference_note: str | None = None
    @model_validator(mode="after")
    def validate_difference(self):
        if self.amount < self.reported_total and not self.difference_note:
            raise ValueError("Un cierre menor al total reportado requiere una observación")
        return self
class ClosingAllocationCreate(BaseModel):
    invoice_id: int
    amount: Decimal = Field(gt=0)
    assigned_by: str
    comment: str = Field(min_length=3)
