"""Trama: 8 upchirps + 2,25 downchirps (SFD) + payload, y su recepción completa."""
import numpy as np
import pytest

import config
from encoder import codificar, decodificar
from frame import demodular_trama, generar_trama
from waveform import downchirp, modular, upchirp

SF, M = 7, 128


@pytest.mark.parametrize("os", [1, 2])
def test_la_trama_es_preambulo_sfd_y_payload(os, rng):
    largo = M * os
    simbolos = rng.integers(0, M, 32)

    trama = generar_trama(simbolos, SF, os)

    assert trama.size == 8 * largo + 9 * largo // 4 + 32 * largo
    np.testing.assert_allclose(trama[: 8 * largo], np.tile(upchirp(SF, os), 8))
    sfd = trama[8 * largo: 8 * largo + 9 * largo // 4]
    np.testing.assert_allclose(sfd[: 2 * largo], np.tile(downchirp(SF, os), 2))
    np.testing.assert_allclose(sfd[2 * largo:], downchirp(SF, os)[: largo // 4])
    np.testing.assert_allclose(trama[-32 * largo:], modular(simbolos, SF, os).ravel())


def test_por_defecto_usa_la_trama_de_config():
    trama = generar_trama(np.zeros(config.LORA_PAYLOAD_SIMBOLOS, dtype=int))

    simbolos_totales = config.LORA_PREAMBULO_UPCHIRPS + config.LORA_SFD_CUARTOS / 4 + config.LORA_PAYLOAD_SIMBOLOS
    assert trama.size == simbolos_totales * config.LORA_MUESTRAS_SIMBOLO


def recibir(trama, prefijo, os, ruido, snr_db, cfo_bins=0):
    x = np.concatenate([np.zeros(prefijo), trama, np.zeros(M * os)]).astype(complex)
    x *= np.exp(2j * np.pi * cfo_bins / (M * os) * np.arange(x.size))
    return x + ruido(x.shape, snr_db)


@pytest.mark.parametrize("os", [1, 2])
@pytest.mark.parametrize("prefijo,cfo_bins", [(0, 0), (37, 0), (701, 2), (180, -4)])
def test_bits_a_bits_con_desfasaje_y_cfo(os, prefijo, cfo_bins, rng, ruido):
    bits = rng.integers(0, 2, 32 * SF)
    trama = generar_trama(codificar(bits, SF), SF, os)

    simbolos = demodular_trama(recibir(trama, prefijo, os, ruido, 20, cfo_bins), 32, SF, os)

    np.testing.assert_array_equal(decodificar(simbolos, SF), bits)


def test_con_ruido_moderado_recibe_todas_las_tramas(rng, ruido):
    for _ in range(5):
        simbolos = rng.integers(0, M, 32)
        x = recibir(generar_trama(simbolos, SF, 2), int(rng.integers(0, 3 * M * 2)), 2, ruido, 0)

        np.testing.assert_array_equal(demodular_trama(x, 32, SF, 2), simbolos)


def test_sin_trama_devuelve_un_arreglo_vacio(ruido):
    assert demodular_trama(ruido(60 * M * 2, 0), 32, SF, 2).size == 0


def test_si_falta_payload_devuelve_un_arreglo_vacio(rng, ruido):
    trama = generar_trama(rng.integers(0, M, 8), SF, 2)
    x = trama + ruido(trama.shape, 30)

    assert demodular_trama(x, 32, SF, 2).size == 0
