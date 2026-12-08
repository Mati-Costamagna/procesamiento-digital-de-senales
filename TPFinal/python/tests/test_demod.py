"""Demodulador: dechirp + FFT con zero padding + peak merging CPA + argmax."""
import numpy as np
import pytest

from demod import dechirp, demodular, espectro_cpa
from metricas import ser, ser_teorica_awgn
from waveform import downchirp, modular, upchirp


@pytest.mark.parametrize("sf,os,zp", [(7, 1, 1), (7, 1, 8), (7, 2, 1), (7, 2, 8), (8, 2, 8)])
def test_sin_ruido_demodula_todos_los_simbolos(sf, os, zp):
    simbolos = np.arange(1 << sf)

    np.testing.assert_array_equal(demodular(modular(simbolos, sf, os), sf, os, zp), simbolos)


def test_el_pico_cae_en_el_bin_s_por_zp():
    pico, potencia = dechirp(modular([37], 7, 2)[0], 7, 2, 8)

    assert pico == 37 * 8
    assert potencia == pytest.approx(256)   # toda la energía de las 256 muestras


def test_con_os_2_la_cpa_suma_las_dos_partes_del_chirp():
    # Con OS = 2 el tramo enrollado del símbolo queda corrido -BW: su energía
    # cae en el bin s + M. Para s = M/2 las dos partes miden 128 muestras.
    sf, os, m, s = 7, 2, 128, 64
    x = modular([s], sf, os)[0]
    espectro = np.abs(np.fft.fft(x * downchirp(sf, os)))

    assert espectro[s] == pytest.approx(espectro[s + m])
    assert espectro_cpa(x, sf, os, 1)[s] == pytest.approx(espectro[s] + espectro[s + m])


def test_distingue_upchirps_de_downchirps():
    _, como_up = dechirp(upchirp(7, 2), 7, 2, 8, ascendente=True)
    _, como_down = dechirp(upchirp(7, 2), 7, 2, 8, ascendente=False)
    pico_down, _ = dechirp(downchirp(7, 2), 7, 2, 8, ascendente=False)

    assert como_up > 4 * como_down
    assert pico_down == 0


def test_procesa_varias_ventanas_a_la_vez():
    x = modular([5, 90], 7, 2)

    picos, potencias = dechirp(x, 7, 2, 8)

    np.testing.assert_array_equal(picos, [40, 720])
    assert potencias.shape == (2,)


@pytest.mark.parametrize("snr_db", [-10, -9])
def test_en_awgn_la_ser_coincide_con_la_teorica(snr_db, rng, ruido):
    # FSCM es ortogonal (Vangelista), así que en AWGN su SER es la de la
    # señalización ortogonal no coherente. Con OS = 1 y sin zero padding el
    # dechirp + FFT es exactamente ese detector y la SNR por muestra es la
    # SNR referida a BW. La tolerancia es de 4 desvíos de la binomial.
    sf, n = 7, 20_000
    simbolos = rng.integers(0, 128, n)
    x = modular(simbolos, sf, 1)

    detectados = demodular(x + ruido(x.shape, snr_db), sf, 1, 1)

    p = ser_teorica_awgn(snr_db, sf)
    assert abs(ser(simbolos, detectados) - p) <= 4 * np.sqrt(p * (1 - p) / n)
