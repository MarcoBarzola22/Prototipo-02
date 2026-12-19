"""Modelos de entrada (Pydantic v2). Montos en Decimal: el JSON se parsea con parse_float=Decimal, nunca float."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.validators import is_valid_cbu, is_valid_cuit, normalize

Money = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]
Fee = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
Currency = Literal["ARS", "USD"]
Digits11 = Annotated[str, BeforeValidator(normalize), Field(pattern=r"^[0-9]{11}$")]
Digits22 = Annotated[str, BeforeValidator(normalize), Field(pattern=r"^[0-9]{22}$")]


def _checked_cuit(value: str) -> str:
    if not is_valid_cuit(value):
        raise ValueError("CUIT/CUIL con prefijo o dígito verificador inválido")
    return value


def _checked_cbu(value: str) -> str:
    if not is_valid_cbu(value):
        raise ValueError("CBU/CVU con dígito verificador inválido")
    return value


CheckedCuit = Annotated[Digits11, AfterValidator(_checked_cuit)]
CheckedCbu = Annotated[Digits22, AfterValidator(_checked_cbu)]


class Payer(BaseModel):
    cuit: Digits11 | None = None  # el dígito verificador lo revisa el motor (paso 2)
    cbu: Digits22 | None = None
    alias: str | None = Field(None, max_length=20)
    name: str | None = Field(None, max_length=200)


class WebhookPayment(BaseModel):
    """Evento del simulador con estructura tipo Mercado Pago."""

    model_config = ConfigDict(extra="ignore")

    event_id: str = Field(min_length=1, max_length=128)
    payment_id: str = Field(min_length=1, max_length=128)
    status: str = Field(min_length=1, max_length=32)  # solo 'approved' genera un pago
    coelsa_id: str | None = Field(None, max_length=64)
    reference: str | None = Field(None, max_length=128)
    amount: Money  # neto acreditado
    fee_amount: Fee = Decimal("0.00")  # comisión descontada en la liquidación
    currency: Currency
    operation_at: AwareDatetime
    accredited_at: AwareDatetime | None = None
    payer: Payer = Payer()


class InvoiceIn(BaseModel):
    customer_cuit: CheckedCuit
    customer_name: str = Field(min_length=1, max_length=200)
    invoice_number: str = Field(min_length=1, max_length=64)
    reference: str | None = Field(None, max_length=128)
    issue_date: date
    due_date: date | None = None
    amount: Money
    currency: Currency


class CustomerPayerIn(BaseModel):
    """Tercero autorizado a pagar por un cliente (paso 7 del motor). Al menos CUIT o CBU."""

    customer_cuit: CheckedCuit
    payer_cuit: CheckedCuit | None = None
    payer_cbu: CheckedCbu | None = None
    payer_name: str | None = Field(None, max_length=200)

    @model_validator(mode="after")
    def _one_identifier(self) -> "CustomerPayerIn":
        if not (self.payer_cuit or self.payer_cbu):
            raise ValueError("Indicá el CUIT o el CBU del pagador")
        return self


class WithholdingCertificateIn(BaseModel):
    """Certificado de retención (paso 5). invoice_number vincula la factura del mismo cliente."""

    customer_cuit: CheckedCuit
    certificate_number: str = Field(min_length=1, max_length=64)
    tax_type: str = Field(min_length=1, max_length=64)  # texto libre: el criterio fiscal es del estudio contable
    amount: Money
    currency: Currency
    issue_date: date
    invoice_number: str | None = Field(None, max_length=64)


class AllocationIn(BaseModel):
    invoice_id: int
    applied: Money


class ApproveIn(BaseModel):
    actor: str = Field(min_length=1, max_length=120)
    allocations: list[AllocationIn] | None = None  # sin esto se aprueba la propuesta del motor


class ReverseIn(BaseModel):
    actor: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=500)
