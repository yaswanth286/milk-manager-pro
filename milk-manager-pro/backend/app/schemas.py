"""
schemas.py
----------
Pydantic schemas — shape of data going IN and OUT of the API.

v3.0 changes:
- ProductOut / ProductCreate / ProductUpdate added
- ProductSaleOut / ProductSaleCreate / ProductSaleUpdate added
- BillOut extended with product_sales list and product_charges_total
- DashboardOut extended with today's + this-month product sales totals
"""

from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field

from app.models import MilkType, Shift, DeliveryStatus, PaymentMethod, BillStatus


# ---------------------------------------------------------------------------
# AUTH
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: Optional[str] = None
    role: str
    customer_id: Optional[int] = None


# ---------------------------------------------------------------------------
# CUSTOMER
# ---------------------------------------------------------------------------

class CustomerBase(BaseModel):
    name: str
    mobile: Optional[str] = None
    address: Optional[str] = None
    milk_type: MilkType = MilkType.BUFFALO
    price_per_litre: float = 0.0
    start_date: Optional[date] = None
    morning_enabled: bool = False
    morning_default_qty: float = 0.0
    evening_enabled: bool = False
    evening_default_qty: float = 0.0
    previous_balance: float = 0.0
    advance_amount: float = 0.0
    is_active: bool = True
    notes: Optional[str] = None


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    mobile: Optional[str] = None
    address: Optional[str] = None
    milk_type: Optional[MilkType] = None
    price_per_litre: Optional[float] = None
    start_date: Optional[date] = None
    morning_enabled: Optional[bool] = None
    morning_default_qty: Optional[float] = None
    evening_enabled: Optional[bool] = None
    evening_default_qty: Optional[float] = None
    previous_balance: Optional[float] = None
    advance_amount: Optional[float] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class CustomerOut(CustomerBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_code: Optional[str] = None
    created_at: datetime
    current_balance: Optional[float] = None


class CustomerListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_code: Optional[str] = None
    name: str
    mobile: Optional[str] = None
    milk_type: MilkType
    morning_enabled: bool
    evening_enabled: bool
    is_active: bool
    current_balance: Optional[float] = None


# ---------------------------------------------------------------------------
# DELIVERY
# ---------------------------------------------------------------------------

class DeliveryBase(BaseModel):
    customer_id: int
    date: date
    shift: Shift
    planned_quantity: float = 0.0
    actual_quantity: float = 0.0
    status: DeliveryStatus = DeliveryStatus.DELIVERED
    notes: Optional[str] = None


class DeliveryCreate(DeliveryBase):
    pass


class DeliveryUpdate(BaseModel):
    actual_quantity: Optional[float] = None
    status: Optional[DeliveryStatus] = None
    notes: Optional[str] = None


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    customer_name: Optional[str] = None
    date: date
    shift: Shift
    planned_quantity: float
    actual_quantity: float
    extra_quantity: float
    status: DeliveryStatus
    rate_applied: float
    notes: Optional[str] = None


class DeliveryMarkRequest(BaseModel):
    customer_id: int
    date: date
    shift: Shift
    status: DeliveryStatus
    actual_quantity: float
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# PAYMENT
# ---------------------------------------------------------------------------

class PaymentBase(BaseModel):
    customer_id: int
    date: date
    amount: float
    method: PaymentMethod = PaymentMethod.CASH
    notes: Optional[str] = None


class PaymentCreate(PaymentBase):
    pass


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    customer_name: Optional[str] = None
    date: date
    amount: float
    method: PaymentMethod
    notes: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# PRODUCTS
# ---------------------------------------------------------------------------

class ProductCreate(BaseModel):
    name: str
    unit: str = "kg"
    is_active: bool = True
    notes: Optional[str] = None


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    unit: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_code: Optional[str] = None
    name: str
    unit: str
    is_active: bool
    notes: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# PRODUCT SALES
# ---------------------------------------------------------------------------

class ProductSaleCreate(BaseModel):
    customer_id: int
    product_id: int
    sale_date: date
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str
    price_per_unit: float = Field(ge=0, allow_inf_nan=False)
    is_paid: bool = False
    remarks: Optional[str] = None


class ProductSaleUpdate(BaseModel):
    sale_date: Optional[date] = None
    quantity: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    unit: Optional[str] = None
    price_per_unit: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    is_paid: Optional[bool] = None
    remarks: Optional[str] = None


class ProductSaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    customer_name: Optional[str] = None
    product_id: int
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    sale_date: date
    quantity: float
    unit: str
    price_per_unit: float
    total_amount: float
    is_paid: bool = False
    remarks: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# BILLS
# ---------------------------------------------------------------------------

class DailyConsumptionRow(BaseModel):
    date: date
    morning: float
    evening: float
    total: float
    status_morning: Optional[str] = None
    status_evening: Optional[str] = None
    extra: float


class ProductSaleBillRow(BaseModel):
    """One product-sale line inside a monthly bill."""
    id: int
    sale_date: date
    product_name: str
    product_code: Optional[str] = None
    quantity: float
    unit: str
    price_per_unit: float
    total_amount: float
    remarks: Optional[str] = None


class BillOut(BaseModel):
    customer_id: int
    customer_name: str
    customer_code: Optional[str] = None
    mobile: Optional[str] = None
    year: int
    month: int
    morning_total: float
    evening_total: float
    extra_total: float
    total_litres: float
    rate_applied: float
    milk_charges: float
    # ── Other product purchases this month ──────────────────────────────
    product_sales: List[ProductSaleBillRow] = []
    product_charges_total: float = 0.0          # Σ total_amount of all sales
    # ── Balance / payments ───────────────────────────────────────────────
    opening_balance: float
    payments_during_month: float
    closing_balance: float                       # includes product charges
    days_delivered: int
    days_not_taken: int
    daily_rows: List[DailyConsumptionRow]
    status: Optional[str] = None
    finalized_at: Optional[datetime] = None


class BillReopenRequest(BaseModel):
    reason: str


# ---------------------------------------------------------------------------
# DASHBOARD
# ---------------------------------------------------------------------------

class ShiftSummary(BaseModel):
    delivered: int
    not_taken: int
    pending: int
    total_litres: float


class DashboardOut(BaseModel):
    date: date
    morning: ShiftSummary
    evening: ShiftSummary
    active_customers: int
    todays_total_litres: float
    todays_collection: float
    outstanding_balance: float
    # ── Other-product sales ──────────────────────────────────────────────
    todays_product_sales: float = 0.0
    this_month_product_sales: float = 0.0


# ---------------------------------------------------------------------------
# MILK RATE HISTORY
# ---------------------------------------------------------------------------

class DefaultMilkRateCreate(BaseModel):
    rate_per_litre: float = Field(gt=0, allow_inf_nan=False)
    effective_from: date


class CustomerMilkRateCreate(BaseModel):
    # None means use the default rate from this date onward.
    rate_per_litre: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    effective_from: date


class MilkRateHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    rate_per_litre: float
    effective_from: date
    created_at: datetime


class CustomerMilkRateHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    rate_per_litre: Optional[float] = None
    effective_from: date
    created_at: datetime


class ProductRateCreate(BaseModel):
    price_per_unit: float = Field(ge=0, allow_inf_nan=False)
    effective_from: date


class ProductRateHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int
    price_per_unit: float
    effective_from: date
    created_at: datetime
