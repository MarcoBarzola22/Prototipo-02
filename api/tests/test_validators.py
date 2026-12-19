"""Validadores CUIT/CUIL y CBU/CVU (100 % de cobertura exigida en docs/qa.md) + firma HMAC."""

import pytest

from app.security import sign, verify_signature
from app.validators import (identifier_errors, is_cvu, is_valid_alias, is_valid_cbu, is_valid_cuit, normalize)
from conftest import bad_cuit, cbu, cuit

W = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def _first_with_remainder(prefix: str, remainder: int) -> str:
    """Primer cuerpo cuya suma ponderada deja ese resto mod 11 (para cubrir los casos borde del verificador)."""
    for body in range(10**8):
        s = f"{prefix}{body:08d}"
        if sum(int(d) * w for d, w in zip(s, W)) % 11 == remainder:
            return s


def test_normalize():
    assert normalize("20-11111111-2") == "20111111112"
    assert normalize(" 285 0590 ") == "2850590"


@pytest.mark.parametrize("value", [cuit("20", 11111111), cuit("30", 12345678), cuit("27", 99999999)])
def test_cuit_valido(value):
    assert is_valid_cuit(value)
    assert is_valid_cuit(f"{value[:2]}-{value[2:10]}-{value[10]}")


def test_cuit_verificador_11_se_toma_como_0():
    s = _first_with_remainder("20", 0)  # 11 - 0 = 11 -> 0
    assert is_valid_cuit(s + "0")
    assert not is_valid_cuit(s + "1")


def test_cuit_verificador_10_es_invalido():
    s = _first_with_remainder("20", 1)  # 11 - 1 = 10: ningún dígito lo representa
    assert not any(is_valid_cuit(s + str(d)) for d in range(10))


@pytest.mark.parametrize("value", [
    bad_cuit(cuit("20", 11111111)),      # dígito verificador cambiado
    "1" + cuit("20", 11111111)[1:],      # prefijo inexistente (10)
    "2011111111", "201111111123",        # largo
    "20-1111111A-2", "",
])
def test_cuit_invalido(value):
    assert not is_valid_cuit(value)


def test_cuit_prefijos_configurables():
    value = cuit("20", 11111111)
    assert not is_valid_cuit(value, prefixes=frozenset({"30"}))


def test_cbu_valido_y_cvu():
    value = cbu()
    assert is_valid_cbu(value) and not is_cvu(value)
    assert is_valid_cbu(f"{value[:8]} {value[8:]}")
    cvu = cbu(entity="000", branch="0007", account="9000000000123")
    assert is_valid_cbu(cvu) and is_cvu(cvu)


def test_cbu_invalido():
    value = cbu()
    flip = lambda s, i: s[:i] + str((int(s[i]) + 1) % 10) + s[i + 1:]
    assert not is_valid_cbu(flip(value, 7))    # verificador del bloque 1
    assert not is_valid_cbu(flip(value, 21))   # verificador del bloque 2
    assert not is_valid_cbu(value[:-1])        # 21 dígitos
    assert not is_valid_cbu(value[:-1] + "X")
    assert not is_cvu(flip(value, 21))


@pytest.mark.parametrize("value,ok", [("cliente.demo", True), ("mi-alias-01", True), ("abc", False),
                                      ("a" * 21, False), ("con espacio", False), ("ñandú.pagos", False)])
def test_alias_solo_formato(value, ok):
    assert is_valid_alias(value) is ok


def test_identifier_errors():
    assert identifier_errors(None, None) == []
    assert identifier_errors(cuit("20", 11111111), cbu()) == []
    value = cbu()
    bad_cbu = value[:21] + str((int(value[21]) + 1) % 10)
    assert len(identifier_errors(bad_cuit(cuit("20", 11111111)), bad_cbu)) == 2


# --- Firma HMAC del webhook ---------------------------------------------------------

SECRET, BODY, TS = b"secreto-de-prueba", b'{"event_id":"e1"}', 1_700_000_000


def header(ts=TS, body=BODY, secret=SECRET):
    return f"ts={ts},v1={sign(secret, ts, body)}"


def test_firma_valida():
    assert verify_signature(header(), BODY, SECRET, 300, now=TS + 10) == TS


@pytest.mark.parametrize("hdr,body,reason", [
    (None, BODY, "Falta"),
    ("v1=abc", BODY, "mal formado"),
    ("ts=xx,v1=abc", BODY, "mal formado"),
    (header(), BODY + b" ", "Firma inválida"),                    # cuerpo alterado
    (header(secret=b"otro"), BODY, "Firma inválida"),
])
def test_firma_rechazada(hdr, body, reason):
    with pytest.raises(ValueError, match=reason):
        verify_signature(hdr, body, SECRET, 300, now=TS)


@pytest.mark.parametrize("delta", [301, -301])
def test_firma_fuera_de_ventana(delta):
    with pytest.raises(ValueError, match="ventana"):
        verify_signature(header(), BODY, SECRET, 300, now=TS + delta)
