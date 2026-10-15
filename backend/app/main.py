from contextlib import asynccontextmanager
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import date
from decimal import Decimal
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import settings
from .contifico import get_invoices
from .database import Base, engine, get_db, SessionLocal
from .models import Alert, AuditLog, CashClosing, CashClosingAllocation, Invoice, InvoiceStatus, Payment, PaymentStatus
from .schemas import ClosingAllocationCreate, ClosingCreate, PaymentCreate, PaymentDecision
from .services.contifico_sync import sync_windows
from .services.invoice_sync import synchronize_invoices

logger = logging.getLogger("ludafa.sync")
scheduler = AsyncIOScheduler(timezone="America/Guayaquil")

async def scheduled_contifico_sync():
    db = SessionLocal()
    try:
        result = await synchronize_invoices(db, date.today())
        logger.info("Sincronización Contifico completada: %s", result)
    except Exception:
        db.rollback()
        logger.exception("Falló la sincronización programada de Contifico")
    finally:
        db.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    scheduler.add_job(scheduled_contifico_sync, CronTrigger(hour="8,11,13,15,17", minute=0, timezone="America/Guayaquil"), id="contifico-invoices", replace_existing=True)
    scheduler.start()
    try:
        yield
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)

app = FastAPI(title="LUDAFA Cobranzas", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings().cors_origins.split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

def audit(db: Session, actor: str, action: str, entity: str, entity_id: int, comment: str | None = None, detail: dict | None = None):
    db.add(AuditLog(actor_id=actor, action=action, entity_type=entity, entity_id=str(entity_id), comment=comment, detail=detail or {}))

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/sync/contifico/invoices")
async def sync_contifico_invoices(for_date: date | None = None, db: Session = Depends(get_db)):
    """Descarga exclusivamente facturas de clientes y actualiza su copia local."""
    try:
        result = await synchronize_invoices(db, for_date or date.today())
    except RuntimeError as error:
        raise HTTPException(503, str(error))
    return result
@app.get("/invoices")
def list_invoices(route: str | None = None, seller_id: str | None = None, status: InvoiceStatus = InvoiceStatus.PENDIENTE, db: Session = Depends(get_db)):
    query = select(Invoice).where(Invoice.status == status)
    if route:
        query = query.where(Invoice.route == route)
    if seller_id:
        query = query.where(Invoice.seller_id == seller_id)
    return db.scalars(query.order_by(Invoice.sequence)).all()

@app.post("/payments", status_code=201)
def create_payment(data: PaymentCreate, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, data.invoice_id)
    if not invoice or invoice.status != InvoiceStatus.PENDIENTE:
        raise HTTPException(404, "Factura pendiente no encontrada")
    if data.amount > invoice.balance:
        raise HTTPException(422, "El monto no puede superar el saldo de la factura")
    payment = Payment(**data.model_dump())
    db.add(payment)
    db.flush()
    audit(db, data.seller_id, "REGISTRO_COBRO", "payment", payment.id, detail={"invoice_id": invoice.id, "amount": str(data.amount)})
    db.commit()
    return {"id": payment.id, "status": payment.status}

@app.get("/payments/review")
def payments_for_review(db: Session = Depends(get_db)):
    states = [PaymentStatus.PENDIENTE_REVISION, PaymentStatus.CORRECCION]
    return db.scalars(select(Payment).where(Payment.status.in_(states)).order_by(Payment.created_at)).all()

@app.patch("/payments/{payment_id}/decision")
def decide_payment(payment_id: int, data: PaymentDecision, db: Session = Depends(get_db)):
    payment = db.get(Payment, payment_id)
    if not payment:
        raise HTTPException(404, "Cobro no encontrado")
    if data.status not in [PaymentStatus.APROBADO, PaymentStatus.CORRECCION, PaymentStatus.RECHAZADO]:
        raise HTTPException(422, "Estado no permitido para revisión")
    payment.status = data.status
    payment.reviewed_by = data.reviewer_id
    audit(db, data.reviewer_id, f"PAGO_{data.status.value}", "payment", payment.id, data.comment)
    db.commit()
    return {"id": payment.id, "status": payment.status}

@app.post("/cash-closings", status_code=201)
def create_cash_closing(data: ClosingCreate, db: Session = Depends(get_db)):
    closing = CashClosing(**data.model_dump())
    db.add(closing)
    db.flush()
    audit(db, data.seller_id, "REGISTRO_CIERRE_CAJA", "cash_closing", closing.id, data.difference_note)
    db.commit()
    return {"id": closing.id, "status": closing.status}

@app.post("/invoices/{invoice_id}/cancel")
def flag_cancelled_invoice(invoice_id: int, actor_id: str, db: Session = Depends(get_db)):
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        raise HTTPException(404, "Factura no encontrada")
    invoice.status = InvoiceStatus.ANULADA
    payments = db.scalars(select(Payment).where(Payment.invoice_id == invoice.id, Payment.status == PaymentStatus.APROBADO)).all()
    for payment in payments:
        payment.status = PaymentStatus.REASIGNACION_REQUERIDA
    if payments:
        db.add(Alert(type="FACTURA_ANULADA_CON_PAGOS", invoice_id=invoice.id, message=f"Factura {invoice.sequence} anulada: reasignar {len(payments)} pago(s)."))
    audit(db, actor_id, "FACTURA_ANULADA", "invoice", invoice.id)
    db.commit()
    return {"invoice_id": invoice.id, "payments_requiring_reassignment": len(payments)}

@app.get("/alerts")
def alerts(db: Session = Depends(get_db)):
    return db.scalars(select(Alert).where(Alert.is_resolved == False).order_by(Alert.created_at.desc())).all()

@app.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    invoices = db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.PENDIENTE)).all()
    review = db.scalars(select(Payment).where(Payment.status == PaymentStatus.PENDIENTE_REVISION)).all()
    approved = db.scalars(select(Payment).where(Payment.status == PaymentStatus.APROBADO)).all()
    return {"pending_invoices": len(invoices), "payments_for_review": len(review), "approved_total": sum((item.amount for item in approved), Decimal("0"))}
@app.post("/cash-closings/{closing_id}/allocations", status_code=201)
def assign_closing_to_invoice(closing_id: int, data: ClosingAllocationCreate, db: Session = Depends(get_db)):
    closing = db.get(CashClosing, closing_id)
    invoice = db.get(Invoice, data.invoice_id)
    if not closing or not invoice:
        raise HTTPException(404, "Cierre o factura no encontrada")
    if invoice.status != InvoiceStatus.COBRADA:
        raise HTTPException(422, "Solo se pueden asignar cierres a facturas cobradas en Contifico")
    assigned = sum(item.amount for item in db.scalars(select(CashClosingAllocation).where(CashClosingAllocation.cash_closing_id == closing.id)).all())
    if assigned + data.amount > closing.amount:
        raise HTTPException(422, "La suma de facturas no puede superar el monto del comprobante")
    allocation = CashClosingAllocation(cash_closing_id=closing.id, invoice_id=invoice.id, amount=data.amount, assigned_by=data.assigned_by, comment=data.comment)
    db.add(allocation)
    audit(db, data.assigned_by, "ASIGNACION_CIERRE", "cash_closing", closing.id, data.comment, {"invoice_id": invoice.id, "amount": str(data.amount)})
    db.commit()
    return {"id": allocation.id, "remaining": closing.amount - assigned - data.amount}

@app.get("/sync/contifico/plan")
def contifico_sync_plan(for_date: str | None = None):
    from datetime import date
    day = date.fromisoformat(for_date) if for_date else date.today()
    return {"windows": [{"from": start.isoformat(), "to": end.isoformat()} for start, end in sync_windows(day)]}