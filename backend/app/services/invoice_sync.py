from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..contifico import get_document_page
from ..models import Alert, Invoice, InvoiceStatus, Payment, PaymentStatus
from .contifico_sync import sync_windows


def parse_date(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    for format_value in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(value, format_value).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return datetime.now(timezone.utc)


def status(value: object) -> InvoiceStatus:
    value = str(value or "").upper()
    return {"P": InvoiceStatus.PENDIENTE, "PENDIENTE": InvoiceStatus.PENDIENTE, "C": InvoiceStatus.COBRADA, "COBRADA": InvoiceStatus.COBRADA}.get(value, InvoiceStatus.ANULADA)


def customer(document: dict) -> tuple[str, str]:
    person = document.get("cliente") or document.get("persona") or {}
    if not isinstance(person, dict):
        person = {}
    return str(person.get("id") or person.get("id_integracion") or document.get("persona_id") or "SIN_CLIENTE"), str(person.get("razon_social") or person.get("nombre_comercial") or document.get("cliente_nombre") or "Cliente sin nombre")


def upsert_document(db: Session, document: dict) -> tuple[Invoice, bool]:
    contifico_id = str(document["id"])
    current = db.scalar(select(Invoice).where(Invoice.contifico_id == contifico_id))
    customer_id, customer_name = customer(document)
    previous_status = current.status if current else None
    values = {
        "sequence": str(document.get("documento") or document.get("numero_documento") or contifico_id),
        "route": str((document.get("vendedor") or {}).get("nombre") or document.get("ruta") or "SIN_RUTA"),
        "customer_id": customer_id,
        "customer_name": customer_name,
        "issued_at": parse_date(document.get("fecha_emision") or document.get("fecha_creacion")),
        "due_at": parse_date(document.get("fecha_vencimiento")) if document.get("fecha_vencimiento") else None,
        "total": Decimal(str(document.get("total") or 0)),
        "balance": Decimal(str(document.get("saldo") if document.get("saldo") is not None else document.get("total") or 0)),
        "status": status(document.get("estado")),
        "raw_payload": document,
        "synced_at": datetime.now(timezone.utc),
    }
    if current:
        for key, value in values.items():
            setattr(current, key, value)
        invoice = current
    else:
        invoice = Invoice(contifico_id=contifico_id, **values)
        db.add(invoice)
    db.flush()
    cancelled_with_payments = previous_status != InvoiceStatus.ANULADA and invoice.status == InvoiceStatus.ANULADA
    if cancelled_with_payments:
        payments = db.scalars(select(Payment).where(Payment.invoice_id == invoice.id, Payment.status == PaymentStatus.APROBADO)).all()
        for payment in payments:
            payment.status = PaymentStatus.REASIGNACION_REQUERIDA
        if payments:
            db.add(Alert(type="FACTURA_ANULADA_CON_PAGOS", invoice_id=invoice.id, message=f"Factura {invoice.sequence} anulada; reasignar {len(payments)} pago(s)."))
    return invoice, cancelled_with_payments


async def synchronize_invoices(db: Session, for_date: date) -> dict:
    received = updated = 0
    for start, end in sync_windows(for_date):
        page = 1
        while True:
            documents = await get_document_page(start, end, page)
            if not documents:
                break
            for document in documents:
                if str(document.get("estado", "")).upper() not in {"P", "C", "A", "PENDIENTE", "COBRADA", "ANULADA"}:
                    continue
                upsert_document(db, document)
                received += 1
            updated += len(documents)
            if len(documents) < 100:
                break
            page += 1
    db.commit()
    return {"windows": [{"from": start.isoformat(), "to": end.isoformat()} for start, end in sync_windows(for_date)], "documents_processed": received, "documents_read": updated}