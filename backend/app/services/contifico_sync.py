from calendar import monthrange
from datetime import date


def sync_windows(for_date: date) -> list[tuple[date, date]]:
    """Ventanas solicitadas: mes actual acumulado y, los primeros cinco días, mes previo completo."""
    current_start = for_date.replace(day=1)
    windows = [(current_start, for_date)]
    if for_date.day <= 5:
        previous_end = current_start.fromordinal(current_start.toordinal() - 1)
        previous_start = previous_end.replace(day=1)
        windows.insert(0, (previous_start, previous_end))
    return windows


def contifico_query(start: date, end: date) -> dict[str, str]:
    return {"fecha_inicio": start.isoformat(), "fecha_fin": end.isoformat()}