"""Sincronización de trama: preámbulo, alineación con el SFD, CFO y SFO.

Port del algoritmo del trabajo previo (basado en Xu et al.). Estos tests
cubren desfasajes enteros de muestras y CFO de bins enteros, que es lo que
validaba el trabajo previo; STO/CFO fraccionarios y SFO generados los agrega
la issue #7.
"""
import numpy as np
import pytest

from frame import generar_trama
from sync import alinear_ventana, compensar_sfo, detectar_preambulo

SF, M = 7, 128


def recibir(trama, prefijo, os, ruido, cfo_bins=0, snr_db=30):
    """Trama con ruido antes y después, y un CFO de `cfo_bins` bins de BW/M."""
    largo = M * os
    x = np.concatenate([np.zeros(prefijo), trama, np.zeros(2 * largo)]).astype(complex)
    x *= np.exp(2j * np.pi * cfo_bins / (M * os) * np.arange(x.size))   # 1 bin = BW/M = fs/(M·OS)
    return x + ruido(x.shape, snr_db)


@pytest.mark.parametrize("os", [1, 2])
@pytest.mark.parametrize("prefijo", [0, 1, 37, 300, 701])
def test_el_preambulo_se_detecta_en_un_borde_de_chirp(os, prefijo, rng, ruido):
    trama = generar_trama(rng.integers(0, M, 16), SF, os)

    inicio = detectar_preambulo(recibir(trama, prefijo, os, ruido), SF, os, zp=8)

    assert inicio >= prefijo
    assert (inicio - prefijo) % (M * os) == 0
    assert inicio < prefijo + 8 * M * os


@pytest.mark.parametrize("os", [1, 2])
@pytest.mark.parametrize("prefijo", [0, 37, 701])
def test_la_alineacion_encuentra_el_inicio_del_payload(os, prefijo, rng, ruido):
    largo = M * os
    trama = generar_trama(rng.integers(0, M, 16), SF, os)
    x = recibir(trama, prefijo, os, ruido)

    resultado = alinear_ventana(x, detectar_preambulo(x, SF, os, zp=8), SF, os, zp=8)

    assert resultado is not None
    idx_datos, cfo_hz, _ = resultado
    assert idx_datos == prefijo + 8 * largo + 9 * largo // 4
    assert cfo_hz == pytest.approx(0.0, abs=25e3 / (M * 8))


@pytest.mark.parametrize("os", [1, 2])
@pytest.mark.parametrize("cfo_bins", [-3, 1, 4])
def test_la_alineacion_separa_el_cfo_del_desfasaje_temporal(os, cfo_bins, rng, ruido):
    # El CFO corre el pico del upchirp y el del downchirp en el mismo sentido
    # y el desfasaje temporal en sentidos opuestos: con los dos se separan.
    largo, bw = M * os, 25e3
    trama = generar_trama(rng.integers(0, M, 16), SF, os)
    x = recibir(trama, 123, os, ruido, cfo_bins=cfo_bins)

    idx_datos, cfo_hz, _ = alinear_ventana(x, detectar_preambulo(x, SF, os, zp=8), SF, os, zp=8, bw_hz=bw)

    assert idx_datos == 123 + 8 * largo + 9 * largo // 4
    assert cfo_hz == pytest.approx(cfo_bins * bw / M, abs=bw / (M * 8))


def test_sin_trama_no_detecta_preambulo(ruido):
    assert detectar_preambulo(ruido(40 * M * 2, 0), SF, 2, zp=8) == -1


def test_sin_sfd_la_alineacion_devuelve_none(ruido):
    preambulo_solo = np.tile(generar_trama([], SF, 2)[: 8 * M * 2], 3)
    x = preambulo_solo + ruido(preambulo_solo.shape, 30)

    assert alinear_ventana(x, 0, SF, 2, zp=8) is None


def test_sin_cfo_la_compensacion_de_sfo_no_cambia_los_simbolos():
    simbolos = np.array([0.0, 5.0, 127.0])

    np.testing.assert_allclose(compensar_sfo(simbolos, SF, cfo_hz=0.0, f_portadora_hz=100e3), simbolos)


def test_la_compensacion_de_sfo_descuenta_una_deriva_lineal():
    # Mismo cristal para la portadora y el muestreo: SFO = CFO / f_portadora.
    # Cada símbolo acumula M · SFO bins más que el anterior (el primero, uno).
    sfo = 1e-3
    simbolos = np.array([10.0, 10.0, 10.0])

    corregidos = compensar_sfo(simbolos, SF, cfo_hz=sfo * 100e3, f_portadora_hz=100e3)

    np.testing.assert_allclose(corregidos, 10.0 - M * sfo * np.array([1, 2, 3]))
