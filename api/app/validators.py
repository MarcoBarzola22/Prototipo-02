"""Validadores argentinos: formato y dígito verificador. No verifican titularidad ni que la cuenta esté activa."""

import re

# Prefijos de CUIT/CUIL vigentes. Regla configurable ante casos históricos (context pack §3).
CUIT_PREFIXES = frozenset({"20", "23", "24", "25", "26", "27", "30", "33", "34"})

_SEPARATORS = re.compile(r"[\s\-]")
_CUIT_WEIGHTS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_CBU_BLOCK1_WEIGHTS = (7, 1, 3, 9, 7, 1, 3)
_CBU_BLOCK2_WEIGHTS = (3, 9, 7, 1, 3, 9, 7, 1, 3, 9, 7, 1, 3)
_ALIAS = re.compile(r"[A-Za-z0-9.\-]{6,20}")


def normalize(value: str) -> str:
    """Saca guiones y espacios: '20-12345678-9' -> '20123456789'."""
    return _SEPARATORS.sub("", value)


def is_valid_cuit(value: str, prefixes: frozenset[str] = CUIT_PREFIXES) -> bool:
    """CUIT/CUIL: 11 dígitos, prefijo válido y dígito verificador mod 11."""
    digits = normalize(value)
    if not re.fullmatch(r"[0-9]{11}", digits) or digits[:2] not in prefixes:
        return False
    check = 11 - sum(int(d) * w for d, w in zip(digits, _CUIT_WEIGHTS)) % 11
    if check == 11:
        check = 0
    return check != 10 and check == int(digits[10])  # 10 no es un verificador válido


def _mod10(digits: str, weights: tuple[int, ...]) -> int:
    return (10 - sum(int(d) * w for d, w in zip(digits, weights)) % 10) % 10


def is_valid_cbu(value: str) -> bool:
    """CBU o CVU: 22 dígitos con doble mod 10 (bloque 1 = entidad+sucursal, bloque 2 = cuenta)."""
    digits = normalize(value)
    if not re.fullmatch(r"[0-9]{22}", digits):
        return False
    return (_mod10(digits[:7], _CBU_BLOCK1_WEIGHTS) == int(digits[7])
            and _mod10(digits[8:21], _CBU_BLOCK2_WEIGHTS) == int(digits[21]))


def is_cvu(value: str) -> bool:
    """CVU: misma validación que el CBU y empieza con 000."""
    return is_valid_cbu(value) and normalize(value).startswith("000")


def is_valid_alias(value: str) -> bool:
    """Alias: solo formato (6 a 20 caracteres: letras, números, punto y guion). No hay consulta pública."""
    return bool(_ALIAS.fullmatch(value))


def identifier_errors(cuit: str | None, cbu: str | None) -> list[str]:
    errors = []
    if cuit and not is_valid_cuit(cuit):
        errors.append("CUIT/CUIL con prefijo o dígito verificador inválido")
    if cbu and not is_valid_cbu(cbu):
        errors.append("CBU/CVU con dígito verificador inválido")
    return errors
