"""Fixtures compartidas por los tests del simulador.

Todas las pruebas con azar usan un generador con semilla fija: un test que
falla tiene que fallar siempre igual.
"""
import numpy as np
import pytest

SEMILLA = 20261208


@pytest.fixture
def rng():
    return np.random.default_rng(SEMILLA)


@pytest.fixture
def ruido(rng):
    """Devuelve una función que genera ruido complejo circular gaussiano.

    La SNR es por muestra, sobre todo el ancho de banda de muestreo, y supone
    señal de potencia unitaria (los chirps tienen módulo 1). Con OS = 1 coincide
    con la SNR referida a BW; la AWGN referida a BW para OS > 1 la define #7.
    """

    def generar(forma, snr_db, potencia_senal=1.0):
        sigma2 = potencia_senal / 10 ** (snr_db / 10)
        return np.sqrt(sigma2 / 2) * (rng.standard_normal(forma) + 1j * rng.standard_normal(forma))

    return generar
