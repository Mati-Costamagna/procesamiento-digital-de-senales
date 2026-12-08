"""SER, BER y la SER teórica de FSCM en AWGN (referencia de la curva de Vangelista)."""
import numpy as np
import pytest

from metricas import ber, ser, ser_teorica_awgn


def test_ser_y_ber_son_la_fraccion_de_errores():
    assert ser([1, 2, 3, 4], [1, 2, 0, 4]) == 0.25
    assert ber([0, 1, 1, 0], [0, 1, 1, 1]) == 0.25


def test_ser_y_ber_rechazan_longitudes_distintas():
    with pytest.raises(ValueError):
        ser([1, 2], [1])
    with pytest.raises(ValueError):
        ber([0, 1], [0, 1, 1])


@pytest.mark.parametrize("snr_db", [-3, 0, 5, 10])
def test_con_m_igual_a_2_es_la_de_fsk_binaria_no_coherente(snr_db):
    # Única forma cerrada simple: Pe = exp(-Es/N0 / 2) / 2, con Es/N0 = M * SNR.
    es_n0 = 2 * 10 ** (snr_db / 10)

    assert ser_teorica_awgn(snr_db, sf=1) == pytest.approx(0.5 * np.exp(-es_n0 / 2), rel=1e-6)


def test_con_snr_muy_baja_tiende_a_elegir_al_azar():
    assert ser_teorica_awgn(-40, sf=7) == pytest.approx(127 / 128, rel=1e-3)


def test_es_decreciente_y_respeta_la_cota_de_la_union():
    snr_db = np.arange(-14, -4)

    pe = ser_teorica_awgn(snr_db, sf=7)

    assert np.all(np.diff(pe) < 0)
    cota = 127 / 2 * np.exp(-128 * 10 ** (snr_db / 10) / 2)
    assert np.all(pe <= cota)
