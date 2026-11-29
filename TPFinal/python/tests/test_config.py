"""config.py tiene que ser el espejo exacto de firmware/common/lora_params.h.

El firmware y la simulación comparten parámetros: si alguien cambia uno de los
dos archivos y no el otro, los vectores de prueba dejan de representar lo que
corre en la placa. Estos tests lo detectan.
"""
import re
from pathlib import Path

import pytest

import config

HEADER = Path(__file__).resolve().parents[2] / "firmware" / "common" / "lora_params.h"
PREFIJOS = ("LORA_", "CONV_", "EQ_", "FDE_")

_COMENTARIOS = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
_DEFINE = re.compile(r"^[ \t]*#define[ \t]+([A-Z][A-Z0-9_]*)[ \t]+(.+?)[ \t]*$", re.M)
_SUFIJO = re.compile(r"\b(\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)[uUlLfF]+\b")
_IDENTIFICADOR = re.compile(r"\b[A-Z][A-Z0-9_]*\b")


def leer_macros(texto):
    """Evalúa, en orden, los `#define NOMBRE expresion` de un header C."""
    macros = {}
    for nombre, expresion in _DEFINE.findall(_COMENTARIOS.sub("", texto)):
        expresion = _SUFIJO.sub(r"\1", expresion)

        def sustituir(m, nombre=nombre):
            if m.group(0) not in macros:
                raise ValueError(f"{nombre} usa {m.group(0)}, que no está definida antes")
            return repr(macros[m.group(0)])

        expresion = _IDENTIFICADOR.sub(sustituir, expresion)
        macros[nombre] = eval(expresion, {"__builtins__": {}})  # header propio, sólo aritmética
    return macros


@pytest.fixture(scope="module")
def macros():
    return leer_macros(HEADER.read_text(encoding="utf-8"))


def test_el_parser_entiende_el_formato_del_header():
    texto = (
        "#ifndef GUARDA_H\n"
        "#define GUARDA_H\n"
        "#define A 7U /* comentario */\n"
        "#define B (1U << A)\n"
        "#define C (B / 2U)\n"
        "#define D 0.05f\n"
    )
    assert leer_macros(texto) == {"A": 7, "B": 128, "C": 64, "D": 0.05}


def test_cada_macro_del_header_esta_en_config_con_el_mismo_valor(macros):
    assert macros, "el header no define ninguna macro"
    for nombre, valor in macros.items():
        assert hasattr(config, nombre), f"falta {nombre} en config.py"
        assert getattr(config, nombre) == pytest.approx(valor), nombre


def test_config_no_tiene_parametros_que_falten_en_el_header(macros):
    propios = {nombre for nombre in vars(config) if nombre.startswith(PREFIJOS)}
    assert propios - set(macros) == set()


def test_valores_de_la_tabla_5_del_anteproyecto():
    t_simbolo = config.LORA_M / config.LORA_BW_HZ
    tasa_bits = config.LORA_SF * config.LORA_BW_HZ / config.LORA_M
    assert t_simbolo == pytest.approx(5.12e-3)
    assert tasa_bits == pytest.approx(1367, abs=1)
    assert config.LORA_FS_HZ == 50_000
    assert config.LORA_MUESTRAS_SIMBOLO == 256
    assert config.CONV_FS_HZ == 400_000
    assert config.CONV_FIF_HZ == config.CONV_FS_HZ / 4 == 100_000
    assert config.EQ_DELTA == config.EQ_L / 2
    assert config.FDE_N_FFT == config.LORA_MUESTRAS_SIMBOLO
