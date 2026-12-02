"""
routers/bills.py
-----------------
Monthly billing with proper lifecycle management (v2.0).

Bill lifecycle:
  draft     → bill was generated and can be regenerated freely
  finalized → bill is frozen; GET returns the stored snapshot, not live data
  reopened  → owner explicitly reopened a finalized bill (with a reason)

Formula (unchanged):
  Milk Charges   = Σ(actual_quantity × rate_applied) for deliveries in month
  Opening Balance = previous_balance - advance_amount
                    + Σ charges BEFORE this month
                    - Σ payments BEFORE this month
  Closing Balance = Opening + Milk Charges - Payments during month

Bug fixes in v2.0:
  - days_delivered counts distinct calendar dates (not individual shifts)
  - days_not_taken counts distinct calendar dates where customer took nothing
  - finalized bills are immutable (GET returns snapshot, POST is rejected)
  - reopen endpoint unlocks a finalized bill (owner-only, requires reason)
"""

import calendar
from datetime import date as date_type, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func

from app import models, schemas, auth
from app.database import get_db

router = APIRouter(prefix="/bills", tags=["Bills"])


# ---------------------------------------------------------------------------
# Core calculation (always live — called for draft/preview)
# ---------------------------------------------------------------------------

def _calculate_bill(
    db: Session, customer: models.Customer, year: int, month: int
) -> schemas.BillOut:
    first_day = date_type(year, month, 1)
    last_day = date_type(year, month, calendar.monthrange(year, month)[1])

    deliveries = (
        db.query(models.Delivery)
        .filter(
            models.Delivery.customer_id == customer.id,
            models.Delivery.date >= first_day,
            models.Delivery.date <= last_day,
        )
        .order_by(models.Delivery.date.asc())
        .all()
    )

    # Group by date first, then aggregate per shift
    by_date: dict = {}
    morning_total = evening_total = extra_total = milk_charges = 0.0

    for d in deliveries:
        row = by_date.setdefault(d.date, {
            "morning": 0.0, "evening": 0.0, "extra": 0.0,
            "status_morning": None, "status_evening": None,
            "has_morning": False, "has_evening": False,
        })
        if d.shift == models.Shift.MORNING:
            row["morning"] = d.actual_quantity
            row["status_morning"] = d.status.value
            row["has_morning"] = True
        else:
            row["evening"] = d.actual_quantity
            row["status_evening"] = d.status.value
            row["has_evening"] = True

        row["extra"] += d.extra_quantity
        extra_total += d.extra_quantity
        milk_charges += d.actual_quantity * d.rate_applied

        morning_total += d.actual_quantity if d.shift == models.Shift.MORNING else 0
        evening_total += d.actual_quantity if d.shift == models.Shift.EVENING else 0

    # days_delivered = distinct calendar dates where AT LEAST ONE delivery
    # had status DELIVERED (correct: counts days, not shifts)
    days_delivered = sum(
        1 for dt, v in by_date.items()
        if (v["status_morning"] == "delivered" or v["status_evening"] == "delivered")
    )

    # days_not_taken = distinct calendar dates where ALL recorded deliveries
    # that day had status NOT_TAKEN (customer consciously declined)
    days_not_taken = 0
    for dt, v in by_date.items():
        statuses = []
        if v["has_morning"]:
            statuses.append(v["status_morning"])
        if v["has_evening"]:
            statuses.append(v["status_evening"])
        if statuses and all(s == "not_taken" for s in statuses):
            days_not_taken += 1

    daily_rows = [
        schemas.DailyConsumptionRow(
            date=dt,
            morning=v["morning"],
            evening=v["evening"],
            total=round(v["morning"] + v["evening"], 2),
            status_morning=v["status_morning"],
            status_evening=v["status_evening"],
            extra=round(v["extra"], 2),
        )
        for dt, v in sorted(by_date.items())
    ]

    total_litres = morning_total + evening_total

    # Opening balance: everything before this month
    charges_before = (
        db.query(func.coalesce(
            func.sum(models.Delivery.actual_quantity * models.Delivery.rate_applied), 0.0
        ))
        .filter(
            models.Delivery.customer_id == customer.id,
            models.Delivery.date < first_day,
        )
        .scalar()
    )
    unpaid_product_charges_before = (
        db.query(func.coalesce(func.sum(models.ProductSale.total_amount), 0.0))
        .filter(
            models.ProductSale.customer_id == customer.id,
            models.ProductSale.sale_date < first_day,
            models.ProductSale.is_paid.is_(False),
        )
        .scalar()
    )
    payments_before = (
        db.query(func.coalesce(func.sum(models.Payment.amount), 0.0))
        .filter(
            models.Payment.customer_id == customer.id,
            models.Payment.date < first_day,
        )
        .scalar()
    )
    opening_balance = (
        customer.previous_balance - customer.advance_amount
        + charges_before + unpaid_product_charges_before - payments_before
    )

    payments_during_month = (
        db.query(func.coalesce(func.sum(models.Payment.amount), 0.0))
        .filter(
            models.Payment.customer_id == customer.id,
            models.Payment.date >= first_day,
            models.Payment.date <= last_day,
        )
        .scalar()
    )

    closing_balance = opening_balance + milk_charges - payments_during_month

    # Blended effective rate for display only
    effective_rate = (
        round(milk_charges / total_litres, 2) if total_litres > 0
        else customer.price_per_litre
    )

    # ── Other product purchases this month ──────────────────────────────
    product_sale_rows = (
        db.query(models.ProductSale)
        .filter(
            models.ProductSale.customer_id == customer.id,
            models.ProductSale.sale_date >= first_day,
            models.ProductSale.sale_date <= last_day,
            models.ProductSale.is_paid.is_(False),
        )
        .order_by(models.ProductSale.sale_date.asc())
        .all()
    )

    product_sales_out: list[schemas.ProductSaleBillRow] = [
        schemas.ProductSaleBillRow(
            id=s.id,
            sale_date=s.sale_date,
            product_name=s.product.name if s.product else "Unknown",
            product_code=s.product.product_code if s.product else None,
            quantity=s.quantity,
            unit=s.unit,
            price_per_unit=s.price_per_unit,
            total_amount=round(s.total_amount, 2),
            remarks=s.remarks,
        )
        for s in product_sale_rows
    ]
    product_charges_total = round(sum(s.total_amount for s in product_sale_rows), 2)

    # Grand closing balance includes product charges
    closing_balance = round(
        opening_balance + milk_charges + product_charges_total - payments_during_month,
        2,
    )

    return schemas.BillOut(
        customer_id=customer.id,
        customer_name=customer.name,
        customer_code=customer.customer_code,
        mobile=customer.mobile,
        year=year,
        month=month,
        morning_total=round(morning_total, 2),
        evening_total=round(evening_total, 2),
        extra_total=round(extra_total, 2),
        total_litres=round(total_litres, 2),
        rate_applied=effective_rate,
        milk_charges=round(milk_charges, 2),
        product_sales=product_sales_out,
        product_charges_total=product_charges_total,
        opening_balance=round(opening_balance, 2),
        payments_during_month=round(payments_during_month, 2),
        closing_balance=closing_balance,
        days_delivered=days_delivered,
        days_not_taken=days_not_taken,
        daily_rows=daily_rows,
        status=None,
        finalized_at=None,
    )


def _bill_from_record(
    db: Session, record: models.MonthlyBill, customer: models.Customer,
    year: int, month: int,
) -> schemas.BillOut:
    """Reconstruct a BillOut from a saved MonthlyBill snapshot (no recalculation)."""
    # We still need the daily_rows — they aren't stored in the snapshot,
    # so we read them from deliveries.  The financial totals come from the
    # frozen snapshot, not from re-summing deliveries.
    first_day = date_type(year, month, 1)
    last_day = date_type(year, month, calendar.monthrange(year, month)[1])

    deliveries = (
        db.query(models.Delivery)
        .filter(
            models.Delivery.customer_id == customer.id,
            models.Delivery.date >= first_day,
            models.Delivery.date <= last_day,
        )
        .order_by(models.Delivery.date.asc())
        .all()
    )

    by_date: dict = {}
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
        schemas.DailyConsumptionRow(
            date=dt,
            morning=v["morning"],
            evening=v["evening"],
            total=round(v["morning"] + v["evening"], 2),
            status_morning=v["status_morning"],
            status_evening=v["status_evening"],
            extra=round(v["extra"], 2),
        )
        for dt, v in sorted(by_date.items())
    ]

    # Product sales are always read live (not stored in snapshot)
    product_sale_rows = (
        db.query(models.ProductSale)
        .filter(
            models.ProductSale.customer_id == customer.id,
            models.ProductSale.sale_date >= first_day,
            models.ProductSale.sale_date <= last_day,
            models.ProductSale.is_paid.is_(False),
        )
        .order_by(models.ProductSale.sale_date.asc())
        .all()
    )
    product_sales_out: list[schemas.ProductSaleBillRow] = [
        schemas.ProductSaleBillRow(
            id=s.id,
            sale_date=s.sale_date,
            product_name=s.product.name if s.product else "Unknown",
            product_code=s.product.product_code if s.product else None,
            quantity=s.quantity,
            unit=s.unit,
            price_per_unit=s.price_per_unit,
            total_amount=round(s.total_amount, 2),
            remarks=s.remarks,
        )
        for s in product_sale_rows
    ]
    product_charges_total = round(sum(s.total_amount for s in product_sale_rows), 2)

    return schemas.BillOut(
        customer_id=customer.id,
        customer_name=customer.name,
        customer_code=customer.customer_code,
        mobile=customer.mobile,
        year=record.year,
        month=record.month,
        morning_total=record.morning_total,
        evening_total=record.evening_total,
        extra_total=record.extra_total,
        total_litres=record.total_litres,
        rate_applied=record.rate_applied,
        milk_charges=record.milk_charges,
        product_sales=product_sales_out,
        product_charges_total=product_charges_total,
        opening_balance=record.opening_balance,
        payments_during_month=record.payments_during_month,
        closing_balance=round(
            record.opening_balance
            + record.milk_charges
            + product_charges_total
            - record.payments_during_month,
            2,
        ),
        days_delivered=record.days_delivered,
        days_not_taken=record.days_not_taken,
        daily_rows=daily_rows,
        status=record.status.value,
        finalized_at=record.finalized_at,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/batch/{year}/{month}", response_model=list[schemas.BillOut])
def get_all_bills(
    year: int,
    month: int,
    only_with_activity: bool = True,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Returns bills for every active customer.
    - If a finalized/reopened record exists, returns the snapshot.
    - Otherwise calculates live.
    """
    if not (1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12")

    customers = (
        db.query(models.Customer)
        .filter(models.Customer.is_active.is_(True))
        .order_by(models.Customer.name.asc())
        .all()
    )

    bills = []
    for customer in customers:
        record = (
            db.query(models.MonthlyBill)
            .filter(
                models.MonthlyBill.customer_id == customer.id,
                models.MonthlyBill.year == year,
                models.MonthlyBill.month == month,
            )
            .first()
        )
        if record and record.status == models.BillStatus.FINALIZED:
            bill = _bill_from_record(db, record, customer, year, month)
        else:
            bill = _calculate_bill(db, customer, year, month)
            if record:
                bill.status = record.status.value

        if (
            only_with_activity
            and bill.total_litres == 0
            and bill.opening_balance == 0
            and bill.closing_balance == 0
        ):
            continue
        bills.append(bill)

    return bills


@router.get("/{customer_id}/{year}/{month}", response_model=schemas.BillOut)
def get_bill(
    customer_id: int,
    year: int,
    month: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    """
    Retrieve a bill.
    - Finalized bills: returns frozen snapshot (no recalculation).
    - Draft / no record: calculates live.
    """
    auth.assert_can_view_customer(current_user, customer_id)
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    if not (1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12")

    record = (
        db.query(models.MonthlyBill)
        .filter(
            models.MonthlyBill.customer_id == customer_id,
            models.MonthlyBill.year == year,
            models.MonthlyBill.month == month,
        )
        .first()
    )

    if record and record.status == models.BillStatus.FINALIZED:
        return _bill_from_record(db, record, customer, year, month)

    bill = _calculate_bill(db, customer, year, month)
    if record:
        bill.status = record.status.value
    return bill


@router.post("/generate", response_model=schemas.BillOut)
def generate_bill(
    customer_id: int,
    year: int,
    month: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Calculate bill and FINALIZE it (save as immutable snapshot).
    Rejected if a FINALIZED bill already exists — use /reopen first.
    """
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    existing = (
        db.query(models.MonthlyBill)
        .filter(
            models.MonthlyBill.customer_id == customer_id,
            models.MonthlyBill.year == year,
            models.MonthlyBill.month == month,
        )
        .first()
    )

    if existing and existing.status == models.BillStatus.FINALIZED:
        raise HTTPException(
            status_code=400,
            detail=(
                "This bill is already finalized and cannot be modified. "
                "Use the reopen endpoint to unlock it first."
            ),
        )

    bill = _calculate_bill(db, customer, year, month)

    if existing:
        record = existing
    else:
        record = models.MonthlyBill(customer_id=customer_id, year=year, month=month)
        db.add(record)

    record.morning_total = bill.morning_total
    record.evening_total = bill.evening_total
    record.extra_total = bill.extra_total
    record.total_litres = bill.total_litres
    record.rate_applied = bill.rate_applied
    record.milk_charges = bill.milk_charges
    record.opening_balance = bill.opening_balance
    record.payments_during_month = bill.payments_during_month
    record.closing_balance = bill.closing_balance
    record.days_delivered = bill.days_delivered
    record.days_not_taken = bill.days_not_taken
    record.status = models.BillStatus.FINALIZED
    record.finalized_at = datetime.utcnow()

    db.commit()

    bill.status = "finalized"
    bill.finalized_at = record.finalized_at
    return bill


@router.post("/generate-all/{year}/{month}", response_model=list[schemas.BillOut])
def generate_all_bills(
    year: int,
    month: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """Finalize bills for every active customer in one call (skip already-finalized)."""
    if not (1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12")

    customers = (
        db.query(models.Customer)
        .filter(models.Customer.is_active.is_(True))
        .order_by(models.Customer.name.asc())
        .all()
    )
    results = []
    now = datetime.utcnow()

    for customer in customers:
        existing = (
            db.query(models.MonthlyBill)
            .filter(
                models.MonthlyBill.customer_id == customer.id,
                models.MonthlyBill.year == year,
                models.MonthlyBill.month == month,
            )
            .first()
        )
        # Skip already-finalized bills
        if existing and existing.status == models.BillStatus.FINALIZED:
            results.append(_bill_from_record(db, existing, customer, year, month))
            continue

        bill = _calculate_bill(db, customer, year, month)
        record = existing or models.MonthlyBill(
            customer_id=customer.id, year=year, month=month
        )
        if not existing:
            db.add(record)

        record.morning_total = bill.morning_total
        record.evening_total = bill.evening_total
        record.extra_total = bill.extra_total
        record.total_litres = bill.total_litres
        record.rate_applied = bill.rate_applied
        record.milk_charges = bill.milk_charges
        record.opening_balance = bill.opening_balance
        record.payments_during_month = bill.payments_during_month
        record.closing_balance = bill.closing_balance
        record.days_delivered = bill.days_delivered
        record.days_not_taken = bill.days_not_taken
        record.status = models.BillStatus.FINALIZED
        record.finalized_at = now

        bill.status = "finalized"
        bill.finalized_at = now
        results.append(bill)

    db.commit()
    return results


@router.post("/{customer_id}/{year}/{month}/reopen", response_model=schemas.BillOut)
def reopen_bill(
    customer_id: int,
    year: int,
    month: int,
    payload: schemas.BillReopenRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Owner-only: unlock a finalized bill so it can be regenerated.
    Requires a reopen reason for audit purposes.
    """
    if current_user.role != models.UserRole.OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the dairy owner can reopen a finalized bill.",
        )
    if not payload.reason or not payload.reason.strip():
        raise HTTPException(status_code=400, detail="A reopen reason is required.")

    record = (
        db.query(models.MonthlyBill)
        .filter(
            models.MonthlyBill.customer_id == customer_id,
            models.MonthlyBill.year == year,
            models.MonthlyBill.month == month,
        )
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="No bill found for this customer/month.")
    if record.status != models.BillStatus.FINALIZED:
        raise HTTPException(status_code=400, detail="Only finalized bills can be reopened.")

    record.status = models.BillStatus.REOPENED
    record.reopen_reason = payload.reason.strip()
    db.commit()

    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()
    bill = _calculate_bill(db, customer, year, month)
    bill.status = "reopened"
    return bill


@router.get("/previous-dues")
def get_previous_dues(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Return every active customer's month-by-month bill history through the
    previous month. Payments are allocated to the oldest outstanding amount
    first, so each month's paid/due/status reflects the actual remaining debt.
    """
    today = date_type.today()
    current_month_start = date_type(today.year, today.month, 1)
    customers = (
        db.query(models.Customer)
        .filter(models.Customer.is_active.is_(True))
        .order_by(models.Customer.name.asc())
        .all()
    )

    results = []
    for customer in customers:
        first_dates = [
            db.query(func.min(models.Delivery.date)).filter(
                models.Delivery.customer_id == customer.id
            ).scalar(),
            db.query(func.min(models.ProductSale.sale_date)).filter(
                models.ProductSale.customer_id == customer.id
            ).scalar(),
            db.query(func.min(models.Payment.date)).filter(
                models.Payment.customer_id == customer.id
            ).scalar(),
            customer.start_date,
        ]
        first_dates = [d for d in first_dates if d and d < current_month_start]
        opening_due = max(
            float(customer.previous_balance or 0) - float(customer.advance_amount or 0),
            0.0,
        )
        opening_credit = max(
            float(customer.advance_amount or 0) - float(customer.previous_balance or 0),
            0.0,
        )

        if not first_dates and opening_due <= 0 and opening_credit <= 0:
            continue

        first_day = min(first_dates) if first_dates else current_month_start
        cursor = date_type(first_day.year, first_day.month, 1)
        months = []
        outstanding = []

        # Legacy balance is kept separate from monthly bills, but payments
        # clear it before being allocated to individual monthly bills.
        if opening_due > 0:
            outstanding.append({
                "kind": "opening",
                "due": round(opening_due, 2),
                "paid": 0.0,
                "row": None,
            })
        credit = opening_credit

        while cursor < current_month_start:
            last_day = date_type(
                cursor.year, cursor.month,
                calendar.monthrange(cursor.year, cursor.month)[1],
            )
            milk_charges = float(db.query(func.coalesce(func.sum(
                models.Delivery.actual_quantity * models.Delivery.rate_applied
            ), 0.0)).filter(
                models.Delivery.customer_id == customer.id,
                models.Delivery.date >= cursor,
                models.Delivery.date <= last_day,
            ).scalar() or 0)
            product_charges = float(db.query(func.coalesce(func.sum(
                models.ProductSale.total_amount
            ), 0.0)).filter(
                models.ProductSale.customer_id == customer.id,
                models.ProductSale.sale_date >= cursor,
                models.ProductSale.sale_date <= last_day,
                models.ProductSale.is_paid.is_(False),
            ).scalar() or 0)
            payments_received = float(db.query(func.coalesce(func.sum(
                models.Payment.amount
            ), 0.0)).filter(
                models.Payment.customer_id == customer.id,
                models.Payment.date >= cursor,
                models.Payment.date <= last_day,
            ).scalar() or 0)

            bill_amount = round(milk_charges + product_charges, 2)
            row = {
                "year": cursor.year,
                "month": cursor.month,
                "bill_amount": bill_amount,
                "milk_charges": round(milk_charges, 2),
                "product_charges": round(product_charges, 2),
                "payments_received": round(payments_received, 2),
                "paid_amount": 0.0,
                "due_amount": 0.0,
                "status": "paid",
            }

            # Any opening credit reduces the earliest monthly bill.
            if bill_amount > 0 and credit > 0:
                used_credit = min(bill_amount, credit)
                row["paid_amount"] += used_credit
                bill_amount -= used_credit
                credit -= used_credit

            if bill_amount > 0:
                outstanding.append({
                    "kind": "month",
                    "due": bill_amount,
                    "paid": row["paid_amount"],
                    "row": row,
                })

            # Payments in this month are applied oldest-first, including the
            # legacy opening balance and earlier monthly bills.
            remaining_payment = payments_received
            for item in outstanding:
                if remaining_payment <= 0:
                    break
                applied = min(item["due"], remaining_payment)
                item["due"] = round(item["due"] - applied, 2)
                item["paid"] = round(item["paid"] + applied, 2)
                remaining_payment = round(remaining_payment - applied, 2)
                if item["row"] is not None:
                    item["row"]["paid_amount"] = round(
                        item["row"]["paid_amount"] + applied, 2
                    )

            # Excess payment becomes a credit for the next bill month.
            credit = round(credit + remaining_payment, 2)

            if row["bill_amount"] > 0 or payments_received > 0:
                months.append(row)

            cursor = date_type(
                cursor.year + (1 if cursor.month == 12 else 0),
                1 if cursor.month == 12 else cursor.month + 1,
                1,
            )

        # Payments made in the current month can settle previous months too.
        current_month_payments = float(db.query(func.coalesce(func.sum(
            models.Payment.amount
        ), 0.0)).filter(
            models.Payment.customer_id == customer.id,
            models.Payment.date >= current_month_start,
            models.Payment.date <= today,
        ).scalar() or 0)
        remaining_payment = current_month_payments
        for item in outstanding:
            if remaining_payment <= 0:
                break
            applied = min(item["due"], remaining_payment)
            item["due"] = round(item["due"] - applied, 2)
            item["paid"] = round(item["paid"] + applied, 2)
            remaining_payment = round(remaining_payment - applied, 2)
            if item["row"] is not None:
                item["row"]["paid_amount"] = round(
                    item["row"]["paid_amount"] + applied, 2
                )

        for row in months:
            row["paid_amount"] = round(min(row["paid_amount"], row["bill_amount"]), 2)
            row["due_amount"] = round(
                max(row["bill_amount"] - row["paid_amount"], 0.0), 2
            )
            if row["due_amount"] <= 0.009:
                row["status"] = "paid"
            elif row["paid_amount"] > 0.009:
                row["status"] = "partial"
            else:
                row["status"] = "unpaid"

        total_due = round(
            sum(item["due"] for item in outstanding) + credit * 0,
            2,
        )
        if months or total_due > 0.009:
            results.append({
                "customer_id": customer.id,
                "customer_name": customer.name,
                "customer_code": customer.customer_code,
                "mobile": customer.mobile,
                "total_due": total_due,
                "opening_balance_due": round(
                    next((item["due"] for item in outstanding if item["kind"] == "opening"), 0.0),
                    2,
                ),
                "payments_received_this_month": round(current_month_payments, 2),
                "months": months,
            })

    return {
        "as_of": (current_month_start.fromordinal(current_month_start.toordinal() - 1)).isoformat(),
        "customers": results,
    }
