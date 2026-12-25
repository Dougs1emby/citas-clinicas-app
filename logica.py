"""Cálculos de la agenda (todo en Python). Aquí no hay base de datos, solo reglas."""
from datetime import date, datetime, time, timedelta

INTERVALO = 20              # minutos que dura cada cupo
MARGEN_CONFIRMAR = 30       # el paciente puede responder hasta 30 minutos antes


def cupos_del_turno(inicio: time, fin: time):
    """Devuelve las horas de un turno, de 20 en 20. La hora 'fin' ya no cuenta."""
    base = date(2000, 1, 1)
    actual, limite = datetime.combine(base, inicio), datetime.combine(base, fin)
    horas = []
    while actual < limite:
        horas.append(actual.time())
        actual += timedelta(minutes=INTERVALO)
    return horas


def limite_respuesta(fecha: date, hora: time) -> datetime:
    """Último momento en que el paciente puede confirmar, cancelar o cambiar."""
    return datetime.combine(fecha, hora) - timedelta(minutes=MARGEN_CONFIRMAR)


def puede_responder(fecha: date, hora: time, ahora: datetime) -> bool:
    return ahora <= limite_respuesta(fecha, hora)


def solo_digitos(telefono: str) -> str:
    return "".join(c for c in (telefono or "") if c.isdigit())


def mismo_telefono(escrito: str, guardado: str) -> bool:
    """Acepta el número con o sin prefijo del país (mínimo 8 cifras)."""
    a, b = solo_digitos(escrito), solo_digitos(guardado)
    corto, largo = sorted((a, b), key=len)
    return len(corto) >= 8 and largo.endswith(corto)
