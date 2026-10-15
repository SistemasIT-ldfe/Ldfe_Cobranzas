"""Cliente de lectura para documentos Contifico v2. Nunca escribe en Contifico."""
from datetime import date
import httpx
from .config import settings


def format_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


async def get_document_page(start: date, end: date, page: int = 1, page_size: int = 100) -> list[dict]:
    config = settings()
    if not config.contifico_api_key or not config.contifico_invoices_path:
        raise RuntimeError("Configuración de Contifico incompleta")
    params = {"tipo_registro": "CLI", "tipo": "FAC", "fecha_inicial": format_date(start), "fecha_final": format_date(end), "result_page": page, "result_size": page_size}
    async with httpx.AsyncClient(base_url=config.contifico_base_url, timeout=60) as client:
        response = await client.get(config.contifico_invoices_path, headers={"Authorization": config.contifico_api_key}, params=params)
        response.raise_for_status()
        payload = response.json()
    return payload if isinstance(payload, list) else payload.get("data", [])


async def get_invoices(start: date, end: date, page: int = 1, page_size: int = 100) -> list[dict]:
    records = await get_document_page(start, end, page, page_size)
    return [item for item in records if str(item.get("estado", "")).upper() in {"P", "C", "PENDIENTE", "COBRADA"}]