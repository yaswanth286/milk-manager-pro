
"""
routers/products.py
--------------------
CRUD for Product catalogue and customer ProductSale records.

Products
--------
GET    /products
POST   /products
PUT    /products/{id}
DELETE /products/{id}

Sales
-----
GET    /products/sales
POST   /products/sales
PUT    /products/sales/{id}
DELETE /products/sales/{id}
"""

from datetime import date as date_type
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import models, schemas, auth
from app.database import get_db


router = APIRouter(prefix="/products", tags=["Products"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _next_product_code(db: Session) -> str:
    """
    Generate the next product code.
    Example: PRD-0001, PRD-0002.
    """

    row = (
        db.query(models.Product.product_code)
        .filter(models.Product.product_code.isnot(None))
        .order_by(models.Product.id.desc())
        .first()
    )

    if row and row[0]:
        try:
            num = int(row[0].split("-")[1]) + 1
        except (IndexError, ValueError):
            num = 1
    else:
        num = 1

    return f"PRD-{num:04d}"


def _sale_to_out(sale: models.ProductSale) -> schemas.ProductSaleOut:
    out = schemas.ProductSaleOut.model_validate(sale)

    out.customer_name = sale.customer.name if sale.customer else None
    out.product_name = sale.product.name if sale.product else None
    out.product_code = (
        sale.product.product_code if sale.product else None
    )

    return out


def _get_product(db: Session, product_id: int):
    product = (
        db.query(models.Product)
        .filter(models.Product.id == product_id)
        .first()
    )

    if not product:
        raise HTTPException(
            status_code=404,
            detail="Product not found."
        )

    return product


# ---------------------------------------------------------------------------
# Product endpoints
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=List[schemas.ProductOut]
)
def list_products(
    active_only: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    query = db.query(models.Product)

    if active_only:
        query = query.filter(
            models.Product.is_active.is_(True)
        )

    return query.order_by(
        models.Product.name.asc()
    ).all()


@router.post(
    "",
    response_model=schemas.ProductOut,
    status_code=status.HTTP_201_CREATED
)
def create_product(
    payload: schemas.ProductCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Create a new product in the catalogue.
    """

    name = payload.name.strip()
    unit = payload.unit.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Product name is required."
        )

    if not unit:
        raise HTTPException(
            status_code=400,
            detail="Product unit is required."
        )

    # Prevent duplicate product names
    existing_product = (
        db.query(models.Product)
        .filter(
            func.lower(models.Product.name) == name.lower()
        )
        .first()
    )

    if existing_product:
        raise HTTPException(
            status_code=409,
            detail="A product with this name already exists."
        )

    try:
        product = models.Product(
            **payload.model_dump(exclude={"name", "unit"}),
            name=name,
            unit=unit,
            product_code=_next_product_code(db),
        )

        db.add(product)
        db.commit()
        db.refresh(product)

        return product

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Product already exists or violates a database constraint."
        )

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while creating product."
        )


@router.put(
    "/{product_id}",
    response_model=schemas.ProductOut
)
def update_product(
    product_id: int,
    payload: schemas.ProductUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    product = _get_product(db, product_id)

    updates = payload.model_dump(exclude_unset=True)

    if "name" in updates and updates["name"] is not None:
        updates["name"] = updates["name"].strip()

        if not updates["name"]:
            raise HTTPException(
                status_code=400,
                detail="Product name cannot be empty."
            )

        duplicate = (
            db.query(models.Product)
            .filter(
                func.lower(models.Product.name)
                == updates["name"].lower(),
                models.Product.id != product_id
            )
            .first()
        )

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Another product with this name already exists."
            )

    if "unit" in updates and updates["unit"] is not None:
        updates["unit"] = updates["unit"].strip()

        if not updates["unit"]:
            raise HTTPException(
                status_code=400,
                detail="Product unit cannot be empty."
            )

    try:
        for field, value in updates.items():
            setattr(product, field, value)

        db.commit()
        db.refresh(product)

        return product

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while updating product."
        )


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_200_OK
)
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    """
    Permanently delete a product only when it has no sales.
    """

    if current_user.role != models.UserRole.OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the dairy owner can delete products."
        )

    product = _get_product(db, product_id)

    sale_count = (
        db.query(func.count(models.ProductSale.id))
        .filter(
            models.ProductSale.product_id == product_id
        )
        .scalar()
    )

    if sale_count > 0:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete '{product.name}' because it has "
                f"{sale_count} sale record(s). "
                "Deactivate it instead."
            )
        )

    try:
        product_name = product.name

        db.delete(product)
        db.commit()

        return {
            "detail": f"Product '{product_name}' deleted successfully."
        }

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while deleting product."
        )




# ---------------------------------------------------------------------------
# PRODUCT PRICE HISTORY (one common price per product for every customer)
# ---------------------------------------------------------------------------

@router.get("/{product_id}/rates", response_model=List[schemas.ProductRateHistoryOut])
def get_product_rate_history(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    _get_product(db, product_id)
    return (
        db.query(models.ProductRateHistory)
        .filter(models.ProductRateHistory.product_id == product_id)
        .order_by(models.ProductRateHistory.effective_from.desc())
        .all()
    )


@router.post("/{product_id}/rates", response_model=schemas.ProductRateHistoryOut, status_code=status.HTTP_201_CREATED)
def add_product_rate(
    product_id: int,
    payload: schemas.ProductRateCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    _get_product(db, product_id)
    existing = db.query(models.ProductRateHistory).filter(
        models.ProductRateHistory.product_id == product_id,
        models.ProductRateHistory.effective_from == payload.effective_from,
    ).first()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="A price already exists for this product on that effective date.",
        )

    record = models.ProductRateHistory(
        product_id=product_id,
        **payload.model_dump(),
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
        return record
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A price already exists for this effective date.")


@router.get("/{product_id}/rates/current")
def get_product_effective_rate(
    product_id: int,
    for_date: date_type = Query(default_factory=date_type.today),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    product = _get_product(db, product_id)
    record = (
        db.query(models.ProductRateHistory)
        .filter(
            models.ProductRateHistory.product_id == product_id,
            models.ProductRateHistory.effective_from <= for_date,
        )
        .order_by(models.ProductRateHistory.effective_from.desc())
        .first()
    )
    return {
        "product_id": product_id,
        "product_name": product.name,
        "for_date": for_date,
        "price_per_unit": float(record.price_per_unit) if record else None,
        "effective_from": record.effective_from if record else None,
    }


# ---------------------------------------------------------------------------
# Sale endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/sales",
    response_model=List[schemas.ProductSaleOut]
)
def list_sales(
    customer_id: Optional[int] = None,
    product_id: Optional[int] = None,
    date_from: Optional[date_type] = None,
    date_to: Optional[date_type] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    query = db.query(models.ProductSale)

    if customer_id is not None:
        query = query.filter(
            models.ProductSale.customer_id == customer_id
        )

    if product_id is not None:
        query = query.filter(
            models.ProductSale.product_id == product_id
        )

    if date_from:
        query = query.filter(
            models.ProductSale.sale_date >= date_from
        )

    if date_to:
        query = query.filter(
            models.ProductSale.sale_date <= date_to
        )

    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date."
        )

    sales = (
        query
        .order_by(
            models.ProductSale.sale_date.desc(),
            models.ProductSale.id.desc()
        )
        .limit(2000)
        .all()
    )

    return [_sale_to_out(sale) for sale in sales]


@router.post(
    "/sales",
    response_model=schemas.ProductSaleOut,
    status_code=status.HTTP_201_CREATED
)
def create_sale(
    payload: schemas.ProductSaleCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    customer = (
        db.query(models.Customer)
        .filter(
            models.Customer.id == payload.customer_id
        )
        .first()
    )

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found."
        )

    product = _get_product(db, payload.product_id)

    if not product.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Product '{product.name}' is inactive."
        )

    if payload.quantity <= 0:
        raise HTTPException(
            status_code=400,
            detail="Quantity must be greater than zero."
        )

    if payload.price_per_unit < 0:
        raise HTTPException(
            status_code=400,
            detail="Price per unit cannot be negative."
        )

    try:
        rate_record = (
            db.query(models.ProductRateHistory)
            .filter(
                models.ProductRateHistory.product_id == payload.product_id,
                models.ProductRateHistory.effective_from <= payload.sale_date,
            )
            .order_by(models.ProductRateHistory.effective_from.desc())
            .first()
        )
        if not rate_record:
            raise HTTPException(
                status_code=400,
                detail=f"No price is configured for {product.name} on {payload.sale_date}. Add a price in Settings first.",
            )

        sale_data = payload.model_dump()
        sale_data["price_per_unit"] = float(rate_record.price_per_unit)
        quantity_in_base_unit = (
            payload.quantity / 1000
            if product.unit.lower() == "kg" and payload.unit.lower() == "g"
            else payload.quantity
        )
        sale_data["total_amount"] = round(
            quantity_in_base_unit * sale_data["price_per_unit"],
            2
        )
        sale = models.ProductSale(**sale_data)

        db.add(sale)
        db.commit()
        db.refresh(sale)

        return _sale_to_out(sale)

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while recording product sale."
        )


@router.put(
    "/sales/{sale_id}",
    response_model=schemas.ProductSaleOut
)
def update_sale(
    sale_id: int,
    payload: schemas.ProductSaleUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    sale = (
        db.query(models.ProductSale)
        .filter(
            models.ProductSale.id == sale_id
        )
        .first()
    )

    if not sale:
        raise HTTPException(
            status_code=404,
            detail="Sale not found."
        )

    updates = payload.model_dump(exclude_unset=True)

    if "customer_id" in updates:
        customer = (
            db.query(models.Customer)
            .filter(
                models.Customer.id == updates["customer_id"]
            )
            .first()
        )

        if not customer:
            raise HTTPException(
                status_code=404,
                detail="Customer not found."
            )

    if "product_id" in updates:
        product = _get_product(
            db,
            updates["product_id"]
        )

        if not product.is_active:
            raise HTTPException(
                status_code=400,
                detail="Cannot assign a sale to an inactive product."
            )

    if "quantity" in updates and updates["quantity"] <= 0:
        raise HTTPException(
            status_code=400,
            detail="Quantity must be greater than zero."
        )

    if (
        "price_per_unit" in updates
        and updates["price_per_unit"] < 0
    ):
        raise HTTPException(
            status_code=400,
            detail="Price per unit cannot be negative."
        )

    try:
        date_changed = "sale_date" in updates and updates["sale_date"] != sale.sale_date
        # A sale keeps its saved price unless its sale date is explicitly changed.
        # Client-supplied prices are ignored so every new sale uses the shared timeline.
        updates.pop("price_per_unit", None)
        for field, value in updates.items():
            setattr(sale, field, value)

        if date_changed:
            rate_record = (
                db.query(models.ProductRateHistory)
                .filter(
                    models.ProductRateHistory.product_id == sale.product_id,
                    models.ProductRateHistory.effective_from <= sale.sale_date,
                )
                .order_by(models.ProductRateHistory.effective_from.desc())
                .first()
            )
            if not rate_record:
                raise HTTPException(
                    status_code=400,
                    detail=f"No price is configured for {sale.product.name} on {sale.sale_date}.",
                )
            sale.price_per_unit = float(rate_record.price_per_unit)

        if "quantity" in updates or "unit" in updates or date_changed:
            quantity_in_base_unit = (
                sale.quantity / 1000
                if sale.product and sale.product.unit.lower() == "kg" and sale.unit.lower() == "g"
                else sale.quantity
            )
            sale.total_amount = round(
                quantity_in_base_unit * sale.price_per_unit,
                2
            )

        db.commit()
        db.refresh(sale)

        return _sale_to_out(sale)

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while updating sale."
        )


@router.delete(
    "/sales/{sale_id}",
    status_code=status.HTTP_200_OK
)
def delete_sale(
    sale_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.require_staff),
):
    if current_user.role != models.UserRole.OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the dairy owner can delete sales."
        )

    sale = (
        db.query(models.ProductSale)
        .filter(
            models.ProductSale.id == sale_id
        )
        .first()
    )

    if not sale:
        raise HTTPException(
            status_code=404,
            detail="Sale not found."
        )

    detail = (
        f"Sale of {sale.quantity} {sale.unit} "
        f"{sale.product.name if sale.product else ''} "
        f"for {sale.customer.name if sale.customer else ''} "
        f"on {sale.sale_date} deleted."
    )

    try:
        db.delete(sale)
        db.commit()

        return {"detail": detail}

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Database error while deleting sale."
        )
