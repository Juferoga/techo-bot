from collections.abc import Sequence
from datetime import timedelta
from math import ceil

from techo_bot.portal.api import Balance, Lease

ACADEMIC_NOTICE = "Proyecto académico, no es un canal oficial de la Universidad Distrital."
CATEGORIES = (
    ("PLUMBING", "Plomería"),
    ("ELECTRICAL", "Electricidad"),
    ("APPLIANCE", "Electrodomésticos"),
    ("STRUCTURE", "Estructura"),
    ("OTHER", "Otro"),
)

HELP = (
    "Esto es lo que puedo hacer:\n"
    "/vincular CODIGO: conecta este chat con tu cuenta\n"
    "/saldo: consulta cuánto debes\n"
    "/solicitud: reporta un daño y envía fotos\n"
    "/ayuda: muestra este mensaje\n\n" + ACADEMIC_NOTICE
)
WELCOME = (
    "Hola, soy el bot de Techo. Para empezar, genera un código en el portal y escribe "
    "/vincular CODIGO. Escribe /ayuda para ver lo que puedo hacer.\n\n" + ACADEMIC_NOTICE
)
UNKNOWN_COMMAND = "No conozco ese comando. Escribe /ayuda."
NOTHING_IN_PROGRESS = "No entendí tu mensaje. Escribe /ayuda para ver lo que puedo hacer."
LINK_USAGE = "Escribe /vincular seguido del código que generaste en el portal. Ejemplo: /vincular CODIGO"
LINKED = "Tu chat quedó vinculado. Escribe /ayuda para ver lo que puedo hacer."
INVALID_CODE = "Ese código no es válido o ya venció. Genera uno nuevo en el portal."
NOT_LINKED = "Primero vincula tu cuenta: genera un código en el portal y escribe /vincular CODIGO."
LINK_CHANGED = "El vínculo de este chat cambió. Escribe /solicitud para empezar de nuevo."
TEMPORARY_FAILURE = "No pude atender tu mensaje en este momento. Inténtalo de nuevo más tarde."
PORTAL_UNAVAILABLE = "No pude consultar el portal en este momento. Inténtalo de nuevo más tarde."
PORTAL_FORBIDDEN = "El portal no permite esta consulta para tu cuenta."
NO_ACTIVE_LEASES = "No tienes contratos activos, así que no puedes crear solicitudes."
CANCELLED = "Cancelé la solicitud. No se envió nada."
ASK_DESCRIPTION = "Describe el daño en un solo mensaje. Para salir, escribe cancelar."
INVALID_DESCRIPTION = "La descripción debe ser un texto de máximo {maximum} caracteres."
ASK_PHOTOS = (
    "Envía hasta {maximum} fotos del daño. Cuando termines, escribe listo para enviar la solicitud. "
    "Puedes enviarla sin fotos. Para salir, escribe cancelar."
)
UNEXPECTED_PHOTO = "Todavía no necesito fotos. Responde primero la pregunta anterior."
PHOTO_RECEIVED = "Recibí la foto {count} de {maximum}. Envía otra o escribe listo."
TOO_MANY_PHOTOS = "Ya tienes {maximum} fotos. Escribe listo para enviar la solicitud."
PHOTOS_HINT = "Envía una foto, escribe listo para enviar la solicitud o cancelar para salir."
REQUEST_CREATED = "Tu solicitud quedó registrada con prioridad media."
REQUEST_REJECTED = "El portal rechazó la solicitud. Revisa tu contrato en el portal."
REQUEST_UNCONFIRMED = (
    "No pude confirmar que la solicitud quedara registrada. Revisa en el portal y, si no aparece, "
    "escribe listo para intentarlo de nuevo."
)
PHOTOS_ATTACHED = "Fotos adjuntas: {attached}."
PHOTOS_MISSING = (
    "Fotos adjuntas: {attached} de {total}. No pude adjuntar las demás; revisa la solicitud en el portal."
)


def blocked(retry_after: timedelta) -> str:
    minutes = max(1, ceil(retry_after.total_seconds() / 60))
    unit = "minuto" if minutes == 1 else "minutos"
    return f"Demasiados intentos fallidos. Espera {minutes} {unit} e inténtalo de nuevo."


def money(amount: int) -> str:
    return "$" + f"{amount:,}".replace(",", ".")


def balance(value: Balance) -> str:
    lines = [
        f"Saldo pendiente: {money(value.pending_amount)}",
        f"En mora: {money(value.overdue_amount)}",
        f"Cuentas de cobro abiertas: {value.open_invoices}",
    ]
    if value.next_due_date is not None:
        lines.append(f"Próximo vencimiento: {value.next_due_date:%d/%m/%Y}")
    return "\n".join(lines)


def ask_lease(leases: Sequence[Lease]) -> str:
    options = [
        f"{number}. {lease.building_name}, unidad {lease.unit_code}"
        for number, lease in enumerate(leases, 1)
    ]
    return "\n".join(["Responde con el número del contrato:", *options])


def ask_category() -> str:
    options = [f"{number}. {label}" for number, (_, label) in enumerate(CATEGORIES, 1)]
    return "\n".join(["Responde con el número del tipo de daño:", *options])
