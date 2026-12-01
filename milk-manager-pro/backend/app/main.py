"""
main.py
-------
Application entry-point.

Run with:
    uvicorn app.main:app --reload
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app import models

from app.bootstrap import (
    ensure_schema,
    ensure_products_schema,
    backfill_customer_codes,
    backfill_customer_logins,
    backfill_product_codes,
)

from app.routers import (
    auth,
    customers,
    deliveries,
    payments,
    bills,
    dashboard,
    reports,
)

from app.routers import products as products_router


# --------------------------------------------------
# Database setup and migrations
# --------------------------------------------------

Base.metadata.create_all(bind=engine)

ensure_schema()
ensure_products_schema()

backfill_customer_codes()
backfill_customer_logins()
backfill_product_codes()


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(
    title="Milk Manager Pro API",
    description="Daily milk delivery, billing, and product sales management.",
    version="3.0.0",
)


# --------------------------------------------------
# CORS configuration
# --------------------------------------------------

allowed_origins = os.getenv("CORS_ORIGINS", "*").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# Register API routers
# --------------------------------------------------

app.include_router(auth.router)
app.include_router(customers.router)
app.include_router(deliveries.router)
app.include_router(payments.router)
app.include_router(bills.router)
app.include_router(dashboard.router)
app.include_router(reports.router)

# Products and inventory APIs
app.include_router(products_router.router)


# --------------------------------------------------
# Health check
# --------------------------------------------------

@app.get("/", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "service": "Milk Manager Pro API",
        "version": "3.0.0",
    }
