"""
models.py
---------
This file defines the database TABLES as Python classes (SQLAlchemy ORM).
Each class = one table. Each class attribute = one column.

IMPORTANT DESIGN DECISION (read this - it matters for your business rules):
----------------------------------------------------------------------------
Rule: "Changing a customer's current rate/quantity must not modify old
records" and "Historical bills must remain accurate."

To guarantee this, we NEVER calculate old bills by looking at the
customer's *current* rate. Instead:

1. Every `Delivery` row stores its own `rate_applied` - a snapshot of the
   customer's price-per-litre AT THE TIME that delivery was recorded.
2. Every generated `MonthlyBill` stores its own frozen numbers
   (totals, charges, balances) - a snapshot of the bill AT THE TIME it was
   generated.

So even if you go into Settings tomorrow and change Ramesh's rate from
₹80 to ₹85, every Delivery row and every MonthlyBill row created before
that change keeps its old ₹80 value forever. Only NEW deliveries use the
new rate.
"""

import enum
from datetime import datetime, date

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, Date, DateTime,
    ForeignKey, Enum, Text, UniqueConstraint
)
from sqlalchemy.orm import relationship

from app.database import Base


# ---------------------------------------------------------------------------
# ENUMS - fixed sets of allowed values. Using enums instead of free-text
# strings prevents typos like "Delivered " vs "delivered" from breaking
# reports later.
# ---------------------------------------------------------------------------

class MilkType(str, enum.Enum):
    BUFFALO = "buffalo"
    COW = "cow"


class Shift(str, enum.Enum):
    MORNING = "morning"
    EVENING = "evening"


class DeliveryStatus(str, enum.Enum):
    DELIVERED = "delivered"
    NOT_TAKEN = "not_taken"      # customer chose not to take it that day
    NOT_DELIVERED = "not_delivered"  # scheduled but missed for other reasons
    HOLIDAY = "holiday"          # e.g. milkman's off day


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    UPI = "upi"
    BANK_TRANSFER = "bank_transfer"
    OTHER = "other"


class UserRole(str, enum.Enum):
    OWNER = "owner"
    STAFF = "staff"
    CUSTOMER = "customer"


class BillStatus(str, enum.Enum):
    DRAFT = "draft"
    FINALIZED = "finalized"
    REOPENED = "reopened"


# ---------------------------------------------------------------------------
# USERS - people who can log into the app (you, and later maybe helpers)
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=True)
    role = Column(Enum(UserRole), default=UserRole.OWNER, nullable=False)
    is_active = Column(Boolean, default=True)
    # Set only for customer logins — they can see this one customer row.
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), unique=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    customer = relationship("Customer", back_populates="login_user")


# ---------------------------------------------------------------------------
# CUSTOMERS
# ---------------------------------------------------------------------------

class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    # Auto-generated unique identifier, e.g. "CUS-0001".
    customer_code = Column(String(20), nullable=True, unique=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    # Phone is intentionally optional — not every customer provides one.
    mobile = Column(String(20), nullable=True, index=True)
    address = Column(Text, nullable=True)

    milk_type = Column(Enum(MilkType), default=MilkType.BUFFALO, nullable=False)
    price_per_litre = Column(Float, nullable=False, default=0.0)

    start_date = Column(Date, default=date.today)

    morning_enabled = Column(Boolean, default=False)
    morning_default_qty = Column(Float, default=0.0)

    evening_enabled = Column(Boolean, default=False)
    evening_default_qty = Column(Float, default=0.0)

    # Balances carried at the customer level.
    # `previous_balance` = balance owed BEFORE this system was started
    #   (i.e. the number you type in once, from your notebook).
    # `advance_amount` = money the customer has pre-paid, reduces what they owe.
    previous_balance = Column(Float, default=0.0)
    advance_amount = Column(Float, default=0.0)

    is_active = Column(Boolean, default=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    deliveries = relationship("Delivery", back_populates="customer", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="customer", cascade="all, delete-orphan")
    bills = relationship("MonthlyBill", back_populates="customer", cascade="all, delete-orphan")
    login_user = relationship("User", back_populates="customer", uselist=False)


# ---------------------------------------------------------------------------
# DELIVERIES - one row per customer, per date, per shift
# ---------------------------------------------------------------------------

class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        # A customer can only have ONE morning record and ONE evening
        # record per date - prevents accidental duplicate entries.
        UniqueConstraint("customer_id", "date", "shift", name="uq_customer_date_shift"),
    )

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)

    date = Column(Date, nullable=False, index=True)
    shift = Column(Enum(Shift), nullable=False)

    planned_quantity = Column(Float, default=0.0)   # copied from customer default at creation time
    actual_quantity = Column(Float, default=0.0)    # what was really delivered

    status = Column(Enum(DeliveryStatus), default=DeliveryStatus.DELIVERED)

    # extra_quantity is simply max(actual - planned, 0). Stored explicitly
    # (rather than only computed) so reports can query/sum it directly.
    extra_quantity = Column(Float, default=0.0)

    # Snapshot of the customer's rate at the moment of delivery - see the
    # big comment at the top of this file for why this matters.
    rate_applied = Column(Float, nullable=False, default=0.0)

    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = relationship("Customer", back_populates="deliveries")


# ---------------------------------------------------------------------------
# PAYMENTS
# ---------------------------------------------------------------------------

class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)

    date = Column(Date, default=date.today, nullable=False)
    amount = Column(Float, nullable=False)
    method = Column(Enum(PaymentMethod), default=PaymentMethod.CASH)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)

    customer = relationship("Customer", back_populates="payments")


# ---------------------------------------------------------------------------
# MONTHLY BILLS - a frozen snapshot generated at month-end (or on demand)
# ---------------------------------------------------------------------------

class MonthlyBill(Base):
    __tablename__ = "monthly_bills"
    __table_args__ = (
        UniqueConstraint("customer_id", "year", "month", name="uq_customer_year_month"),
    )

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)

    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)  # 1-12

    morning_total = Column(Float, default=0.0)
    evening_total = Column(Float, default=0.0)
    extra_total = Column(Float, default=0.0)
    total_litres = Column(Float, default=0.0)

    rate_applied = Column(Float, default=0.0)
    milk_charges = Column(Float, default=0.0)

    opening_balance = Column(Float, default=0.0)
    payments_during_month = Column(Float, default=0.0)
    closing_balance = Column(Float, default=0.0)

    days_delivered = Column(Integer, default=0)
    days_not_taken = Column(Integer, default=0)

    # Bill lifecycle: draft -> finalized (immutable) -> reopened (editable again)
    status = Column(Enum(BillStatus), default=BillStatus.DRAFT, nullable=False)
    finalized_at = Column(DateTime, nullable=True)
    reopen_reason = Column(Text, nullable=True)

    generated_at = Column(DateTime, default=datetime.utcnow)

    customer = relationship("Customer", back_populates="bills")


# ---------------------------------------------------------------------------
# PRODUCTS  — flexible product catalogue (Paneer, Cream, etc.)
# ---------------------------------------------------------------------------

class Product(Base):
    __tablename__ = "products"

    id           = Column(Integer, primary_key=True, index=True)
    # Auto-generated code e.g. "PRD-0001"
    product_code = Column(String(20), nullable=True, unique=True, index=True)
    name         = Column(String(120), nullable=False, index=True)
    # Unit shown to the user — "g", "kg", "ml", "litre", "piece", etc.
    unit         = Column(String(20), nullable=False, default="kg")
    is_active    = Column(Boolean, default=True, nullable=False)
    notes        = Column(Text, nullable=True)

    created_at   = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    sales = relationship("ProductSale", back_populates="product", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# PRODUCT SALES  — one row per customer purchase of a non-milk product
# ---------------------------------------------------------------------------

class ProductSale(Base):
    __tablename__ = "product_sales"

    id          = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    product_id  = Column(Integer, ForeignKey("products.id"),  nullable=False)

    sale_date   = Column(Date, default=date.today, nullable=False, index=True)

    # Quantity in the product's unit (grams, kg, ml, …).
    # Stored as float for flexibility; the UI enforces non-negative values.
    quantity    = Column(Float, nullable=False)
    unit        = Column(String(20), nullable=False)  # snapshot of unit at sale time

    # Common product price per unit at the time of sale. Stored as a snapshot
    # so historical bills stay accurate when the shared price changes later.
    price_per_unit = Column(Float, nullable=False)

    # Pre-computed total = quantity × price_per_unit (stored for fast queries).
    total_amount   = Column(Float, nullable=False)

    is_paid = Column(Boolean, nullable=False, default=False, server_default="false")

    remarks     = Column(Text, nullable=True)

    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    customer = relationship("Customer", backref="product_sales")
    product  = relationship("Product",  back_populates="sales")


# ---------------------------------------------------------------------------
# MILK RATE HISTORY
# ---------------------------------------------------------------------------

class MilkRateHistory(Base):
    """Default milk rate timeline. Applies to customers without an override."""

    __tablename__ = "milk_rate_history"
    __table_args__ = (
        UniqueConstraint("effective_from", name="uq_milk_rate_effective_from"),
    )

    id = Column(Integer, primary_key=True, index=True)
    rate_per_litre = Column(Float, nullable=False)
    effective_from = Column(Date, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CustomerRateHistory(Base):
    """
    Customer-specific rate timeline.

    A NULL rate_per_litre means the customer switches back to the default
    milk rate from effective_from onward.
    """

    __tablename__ = "customer_rate_history"
    __table_args__ = (
        UniqueConstraint(
            "customer_id", "effective_from",
            name="uq_customer_rate_effective_from",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(
        Integer, ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    rate_per_litre = Column(Float, nullable=True)
    effective_from = Column(Date, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ProductRateHistory(Base):
    """One shared selling-price timeline for each product."""

    __tablename__ = "product_rate_history"
    __table_args__ = (
        UniqueConstraint(
            "product_id", "effective_from",
            name="uq_product_rate_effective_from",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    price_per_unit = Column(Float, nullable=False)
    effective_from = Column(Date, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
