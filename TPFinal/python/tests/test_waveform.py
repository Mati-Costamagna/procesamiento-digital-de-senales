"""Waveform former FSCM: upchirp base y desplazamiento cíclico (Ec. 2)."""
import numpy as np
import pytest

import config
from waveform import downchirp, modular, upchirp


def frecuencia_instantanea(x):
    """En ciclos por muestra, sin ambigüedad de unwrap."""
    return np.angle(x[1:] * np.conj(x[:-1])) / (2 * np.pi)


@pytest.mark.parametrize("sf,os", [(7, 1), (7, 2), (8, 2)])
def test_el_upchirp_tiene_m_por_os_muestras_de_modulo_unitario(sf, os):
    c0 = upchirp(sf, os)

    assert c0.shape == ((1 << sf) * os,)
    np.testing.assert_allclose(np.abs(c0), 1.0)


@pytest.mark.parametrize("os", [1, 2])
def test_el_upchirp_barre_de_menos_bw_medios_a_mas_bw_medios(os):
    m = 1 << 7
    f_en_bw = frecuencia_instantanea(upchirp(7, os)) * os   # fs = OS * BW

    assert f_en_bw[0] == pytest.approx(-0.5, abs=2 / m)
    assert f_en_bw[-1] == pytest.approx(0.5, abs=2 / m)
    assert np.all(np.diff(f_en_bw) > 0)


def test_el_downchirp_es_el_conjugado_del_upchirp():
    np.testing.assert_allclose(downchirp(7, 2), np.conj(upchirp(7, 2)))


@pytest.mark.parametrize("os", [1, 2])
def test_cada_simbolo_es_una_rotacion_ciclica_del_upchirp(os):
    sf, m = 7, 128
    c0 = upchirp(sf, os)
    simbolos = np.array([0, 1, 64, 127])
    n = np.arange(m * os)

    x = modular(simbolos, sf, os)

    assert x.shape == (4, m * os)
    for fila, s in zip(x, simbolos):
        np.testing.assert_allclose(fila, c0[(n + s * os) % (m * os)])   # Ec. (2)


def test_con_os_1_el_dechirp_de_cada_simbolo_es_un_tono_en_su_bin():
    simbolos = np.arange(128)

    tonos = modular(simbolos, 7, 1) * downchirp(7, 1)

    np.testing.assert_array_equal(np.argmax(np.abs(np.fft.fft(tonos, axis=1)), axis=1), simbolos)


def test_por_defecto_usa_los_parametros_de_config():
    assert upchirp().shape == (config.LORA_MUESTRAS_SIMBOLO,)
    assert modular([3]).shape == (1, config.LORA_MUESTRAS_SIMBOLO)


def test_rechaza_simbolos_fuera_de_rango():
    with pytest.raises(ValueError):
        modular([128], 7, 2)
