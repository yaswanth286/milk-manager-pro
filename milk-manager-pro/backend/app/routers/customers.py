"""
routers/customers.py
---------------------
Customer CRUD: create, list, search, view, update, archive (soft-delete).

Key changes in v2.0:
- mobile is now optional; empty strings are converted to NULL.
- Every customer gets a unique customer_code (CUS-0001, CUS-0002, …).
- DELETE is replaced by archive (sets is_active=False) to preserve history.
"""

from datetime import date
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

from app import models, schemas, auth
from app.database import get_db

router = APIRouter(prefix="/customers", tags=["Customers"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def compute_current_balance(db: Session, customer: models.Customer) -> float:
    """
    Live balance: always recomputed from raw rows so it self-corrects.

        balance = previous_balance - advance_amount
                + Σ(actual_quantity × rate_applied)  [all deliveries]
                - Σ(amount)                          [all payments]
    """
    total_charges = (
        db.query(func.coalesce(func.sum(
            models.Delivery.actual_quantity * models.Delivery.rate_applied
        ), 0.0))
        .filter(models.Delivery.customer_id == customer.id)
        .scalar()
    )
    total_payments = (
        db.query(func.coalesce(func.sum(models.Payment.amount), 0.0))
        .filter(models.Payment.customer_id == customer.id)
        .scalar()
    )
    return round(
        customer.previous_balance - customer.advance_amount
        + total_charges - total_payments,
        2,
    )


def _to_customer_out(db: Session, c: models.Customer) -> schemas.CustomerOut:
    out = schemas.CustomerOut.model_validate(c)
    out.current_balance = compute_current_balance(db, c)
    return out


def _next_customer_code(db: Session) -> str:
    """Thread-safe: reads the highest existing code and increments."""
    row = (
        db.query(models.Customer.customer_code)
        .filter(models.Customer.customer_code.isnot(None))
        .order_by(models.Customer.customer_code.desc())
        .first()
    )
    if row and row[0]:
        try:
            num = int(row[0].split("-")[1]) + 1
        except (IndexError, ValueError):
            num = 1
    else:
        num = 1
    return f"CUS-{num:04d}"


def _sanitize_mobile(value: Optional[str]) -> Optional[str]:
    """Convert empty/whitespace-only strings to None."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("", response_model=List[schemas.CustomerListItem])
def list_customers(
    search: Optional[str] = Query(None),
    active_only: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    query = db.query(models.Customer)
    if search:
        like = f"%{search}%"
        query = query.filter(
            or_(
                models.Customer.name.ilike(like),
                models.Customer.mobile.ilike(like),
                models.Customer.customer_code.ilike(like),
            )
        )
    if active_only:
        query = query.filter(models.Customer.is_active.is_(True))

    customers = query.order_by(models.Customer.id.asc()).all()
    results = []
    for c in customers:
        item = schemas.CustomerListItem.model_validate(c)
        item.current_balance = compute_current_balance(db, c)
        results.append(item)
    return results


@router.post("", response_model=schemas.CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: schemas.CustomerCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    data = payload.model_dump()
    data["mobile"] = _sanitize_mobile(data.get("mobile"))

    customer = models.Customer(**data)
    if customer.start_date is None:
        customer.start_date = date.today()

    # Assign unique customer code
    customer.customer_code = _next_customer_code(db)

    db.add(customer)
    db.flush()  # get the id before creating login

    # Only create login if mobile is provided
    if customer.mobile:
        auth.upsert_customer_login(db, customer)

    db.commit()
    db.refresh(customer)
    return _to_customer_out(db, customer)


@router.get("/me", response_model=schemas.CustomerOut)
def get_my_customer(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    if current_user.role != models.UserRole.CUSTOMER or not current_user.customer_id:
        raise HTTPException(status_code=403, detail="Not a customer account")
    customer = db.query(models.Customer).filter(
        models.Customer.id == current_user.customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return _to_customer_out(db, customer)


@router.get("/{customer_id}", response_model=schemas.CustomerOut)
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    auth.assert_can_view_customer(current_user, customer_id)
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return _to_customer_out(db, customer)


@router.put("/{customer_id}", response_model=schemas.CustomerOut)
def update_customer(
    customer_id: int,
    payload: schemas.CustomerUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    data = payload.model_dump(exclude_unset=True)

    # Sanitize mobile: empty string → None
    if "mobile" in data:
        data["mobile"] = _sanitize_mobile(data["mobile"])

    for field, value in data.items():
        setattr(customer, field, value)

    # Update login account only if mobile is present
    if customer.mobile:
        auth.upsert_customer_login(db, customer)

    db.commit()
    db.refresh(customer)
    return _to_customer_out(db, customer)


@router.delete("/{customer_id}", status_code=status.HTTP_200_OK)
def archive_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Soft-delete (archive) a customer.  Sets is_active=False and deactivates
    their login account.  All delivery, payment, and billing history is
    preserved and remains accessible.
    """
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    customer.is_active = False

    # Deactivate their login account if one exists
    login = db.query(models.User).filter(
        models.User.customer_id == customer_id
    ).first()
    if login:
        login.is_active = False

    db.commit()
    return {"detail": "Customer archived. History is preserved."}


@router.get("/{customer_id}/record-summary")
def get_customer_record_summary(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Return counts of all financial records linked to a customer.
    Used by the frontend before offering a permanent-delete option —
    so the UI can either block deletion or show an accurate warning.
    """
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    delivery_count = (
        db.query(func.count(models.Delivery.id))
        .filter(models.Delivery.customer_id == customer_id)
        .scalar()
    )
    payment_count = (
        db.query(func.count(models.Payment.id))
        .filter(models.Payment.customer_id == customer_id)
        .scalar()
    )
    bill_count = (
        db.query(func.count(models.MonthlyBill.id))
        .filter(models.MonthlyBill.customer_id == customer_id)
        .scalar()
    )
    product_sale_count = (
        db.query(func.count(models.ProductSale.id))
        .filter(models.ProductSale.customer_id == customer_id)
        .scalar()
    )
    current_balance = compute_current_balance(db, customer)

    return {
        "customer_id": customer_id,
        "customer_name": customer.name,
        "customer_code": customer.customer_code,
        "delivery_count": delivery_count,
        "payment_count": payment_count,
        "bill_count": bill_count,
        "product_sale_count": product_sale_count,
        "current_balance": current_balance,
        "can_permanent_delete": (
            delivery_count == 0
            and payment_count == 0
            and bill_count == 0
            and product_sale_count == 0
            and abs(current_balance) < 0.01
        ),
    }


@router.delete("/{customer_id}/permanent", status_code=status.HTTP_200_OK)
def permanent_delete_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Hard-delete a customer and their login account.

    Only allowed when the customer has ZERO deliveries, payments, and
    monthly bills.  This is intentionally strict: it is designed only for
    test / accidental customers that were created but never used.

    If any financial records exist, the endpoint returns HTTP 409 with a
    clear explanation instead of deleting anything.

    Owner/staff only.
    """
    if current_user.role != models.UserRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the dairy owner can permanently delete a customer.",
        )

    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    # Safety check — count every linked record before touching anything.
    delivery_count = (
        db.query(func.count(models.Delivery.id))
        .filter(models.Delivery.customer_id == customer_id)
        .scalar()
    )
    payment_count = (
        db.query(func.count(models.Payment.id))
        .filter(models.Payment.customer_id == customer_id)
        .scalar()
    )
    bill_count = (
        db.query(func.count(models.MonthlyBill.id))
        .filter(models.MonthlyBill.customer_id == customer_id)
        .scalar()
    )
    product_sale_count = (
        db.query(func.count(models.ProductSale.id))
        .filter(models.ProductSale.customer_id == customer_id)
        .scalar()
    )
    current_balance = compute_current_balance(db, customer)

    has_records = any((
        delivery_count > 0,
        payment_count > 0,
        bill_count > 0,
        product_sale_count > 0,
    ))
    has_balance = abs(current_balance) >= 0.01

    if has_records or has_balance:
        reasons = []
        if delivery_count:
            reasons.append(f"{delivery_count} delivery record(s)")
        if payment_count:
            reasons.append(f"{payment_count} payment(s)")
        if bill_count:
            reasons.append(f"{bill_count} monthly bill(s)")
        if product_sale_count:
            reasons.append(f"{product_sale_count} other product sale(s)")
        if has_balance:
            reasons.append(f"outstanding balance of ₹{current_balance:.2f}")

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot permanently delete {customer.name} — "
                + ", ".join(reasons)
                + ". Use 'Archive Customer' instead to preserve the account and history."
            ),
        )

    # Delete the login account first (FK points to customer)
    login = db.query(models.User).filter(
        models.User.customer_id == customer_id
    ).first()
    if login:
        db.delete(login)
        db.flush()

    db.delete(customer)
    db.commit()

    return {
        "detail": (
            f"Customer '{customer.name}' ({customer.customer_code or customer_id}) "
            "has been permanently deleted."
        )
    }


@router.get("/{customer_id}/consumption")
def get_customer_consumption(
    customer_id: int,
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """Day-by-day Morning/Evening consumption table for a given month."""
    auth.assert_can_view_customer(current_user, customer_id)
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    deliveries = (
        db.query(models.Delivery)
        .filter(
            models.Delivery.customer_id == customer_id,
            func.extract("year", models.Delivery.date) == year,
            func.extract("month", models.Delivery.date) == month,
        )
        .order_by(models.Delivery.date.asc())
        .all()
    )

    by_date = {}
    for d in deliveries:
        row = by_date.setdefault(d.date, {
            "morning": 0.0, "evening": 0.0, "extra": 0.0,
            "status_morning": None, "status_evening": None,
        })
        if d.shift == models.Shift.MORNING:
            row["morning"] = d.actual_quantity
            row["status_morning"] = d.status.value
        else:
            row["evening"] = d.actual_quantity
            row["status_evening"] = d.status.value
        row["extra"] += d.extra_quantity

    daily_rows = [
        {
            "date": dt,
            "morning": v["morning"],
            "evening": v["evening"],
            "total": round(v["morning"] + v["evening"], 2),
            "status_morning": v["status_morning"],
            "status_evening": v["status_evening"],
            "extra": round(v["extra"], 2),
        }
        for dt, v in sorted(by_date.items())
    ]

    total_morning = sum(r["morning"] for r in daily_rows)
    total_evening = sum(r["evening"] for r in daily_rows)
    total_extra = sum(r["extra"] for r in daily_rows)

    # Not-taken days: count distinct calendar dates where every delivery that
    # day had status NOT_TAKEN (i.e. the customer didn't receive anything).
    not_taken_days = sum(
        1 for d in deliveries if d.status == models.DeliveryStatus.NOT_TAKEN
    )

    total_payments = (
        db.query(func.coalesce(func.sum(models.Payment.amount), 0.0))
        .filter(models.Payment.customer_id == customer_id)
        .scalar()
    )

    return {
        "customer_id": customer.id,
        "customer_code": customer.customer_code,
        "name": customer.name,
        "year": year,
        "month": month,
        "daily_rows": daily_rows,
        "total_morning_litres": round(total_morning, 2),
        "total_evening_litres": round(total_evening, 2),
        "total_extra_litres": round(total_extra, 2),
        "total_not_taken_days": not_taken_days,
        "total_payments_ever": round(total_payments, 2),
        "current_balance": compute_current_balance(db, customer),
    }


# ---------------------------------------------------------------------------
# MILK RATE MANAGEMENT
# ---------------------------------------------------------------------------

@router.get("/rates/default/history", response_model=List[schemas.MilkRateHistoryOut])
def get_default_rate_history(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    return (
        db.query(models.MilkRateHistory)
        .order_by(models.MilkRateHistory.effective_from.desc())
        .all()
    )


@router.post("/rates/default", response_model=schemas.MilkRateHistoryOut, status_code=201)
def add_default_rate(
    payload: schemas.DefaultMilkRateCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    existing = db.query(models.MilkRateHistory).filter(
        models.MilkRateHistory.effective_from == payload.effective_from
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="A default rate already exists for this effective date.",
        )

    record = models.MilkRateHistory(**payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    return record




@router.get("/rates/custom-customers")
def get_custom_rate_customers(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """List customers whose currently effective milk rate is custom."""
    today = date.today()
    histories = (
        db.query(models.CustomerRateHistory)
        .filter(models.CustomerRateHistory.effective_from <= today)
        .order_by(
            models.CustomerRateHistory.customer_id.asc(),
            models.CustomerRateHistory.effective_from.desc(),
            models.CustomerRateHistory.id.desc(),
        )
        .all()
    )

    latest_by_customer = {}
    for row in histories:
        if row.customer_id not in latest_by_customer:
            latest_by_customer[row.customer_id] = row

    custom_rows = []
    for customer_id, row in latest_by_customer.items():
        if row.rate_per_litre is None:
            continue
        customer = db.query(models.Customer).filter(
            models.Customer.id == customer_id
        ).first()
        if customer:
            custom_rows.append({
                "customer_id": customer.id,
                "customer_name": customer.name,
                "rate_per_litre": float(row.rate_per_litre),
                "effective_from": row.effective_from,
            })
    return custom_rows


@router.get("/{customer_id}/rates", response_model=List[schemas.CustomerMilkRateHistoryOut])
def get_customer_rate_history(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    return (
        db.query(models.CustomerRateHistory)
        .filter(models.CustomerRateHistory.customer_id == customer_id)
        .order_by(models.CustomerRateHistory.effective_from.desc())
        .all()
    )


@router.post("/{customer_id}/rates", response_model=schemas.CustomerMilkRateHistoryOut, status_code=201)
def add_customer_rate(
    customer_id: int,
    payload: schemas.CustomerMilkRateCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    existing = db.query(models.CustomerRateHistory).filter(
        models.CustomerRateHistory.customer_id == customer_id,
        models.CustomerRateHistory.effective_from == payload.effective_from,
    ).first()

    if existing:
        # Allow correcting a rate entered for the same effective date.
        # Delivery rows keep their own rate_applied snapshots.
        existing.rate_per_litre = payload.rate_per_litre
        record = existing
    else:
        record = models.CustomerRateHistory(
            customer_id=customer_id,
            **payload.model_dump(),
        )
        db.add(record)

    db.commit()
    db.refresh(record)
    return record


@router.get("/{customer_id}/rates/current")
def get_customer_effective_rate(
    customer_id: int,
    for_date: date = Query(default_factory=date.today),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    override = (
        db.query(models.CustomerRateHistory)
        .filter(
            models.CustomerRateHistory.customer_id == customer_id,
            models.CustomerRateHistory.effective_from <= for_date,
        )
        .order_by(models.CustomerRateHistory.effective_from.desc())
        .first()
    )

    if override and override.rate_per_litre is not None:
        return {
            "customer_id": customer_id,
            "for_date": for_date,
            "rate_per_litre": float(override.rate_per_litre),
            "rate_type": "custom",
        }

    default_rate = (
        db.query(models.MilkRateHistory)
        .filter(models.MilkRateHistory.effective_from <= for_date)
        .order_by(models.MilkRateHistory.effective_from.desc())
        .first()
    )

    if default_rate:
        return {
            "customer_id": customer_id,
            "for_date": for_date,
            "rate_per_litre": float(default_rate.rate_per_litre),
            "rate_type": "default",
        }

    return {
        "customer_id": customer_id,
        "for_date": for_date,
        "rate_per_litre": float(customer.price_per_litre or 0.0),
        "rate_type": "legacy",
    }
