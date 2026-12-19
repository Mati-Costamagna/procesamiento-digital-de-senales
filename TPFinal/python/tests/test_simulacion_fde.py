"""Curvas SER vs SNR del FDE contra sin ecualizar, el NLMS y el canal conocido (issue #9)."""
import io
import json
import sys

import numpy as np
import pytest

import config
import fde
import simulacion
import simulacion_fde as sf
from frame import generar_trama
from metricas import ser_teorica_awgn
from waveform import modular

N = config.FDE_N_FFT


def test_la_trama_lleva_el_prefijo_ciclico_solo_en_el_payload(rng):
    simbolos = rng.integers(0, config.LORA_M, (2, 5))

    tx = sf.tramas_con_cp(simbolos, n_cp=8)

    cabecera = generar_trama(np.empty(0, dtype=np.int64))
    assert tx.shape == (2, simulacion.INICIO_PAYLOAD + 5 * (N + 8) + N)
    np.testing.assert_array_equal(tx[:, : cabecera.size], np.tile(cabecera, (2, 1)))
    np.testing.assert_array_equal(fde.quitar_prefijo(tx, 5, 8, inicio=simulacion.INICIO_PAYLOAD),
                                  modular(simbolos.ravel()).reshape(2, 5, N))
    assert not np.any(tx[:, -N:])                                     # termina con un símbolo de silencio


def test_la_perdida_por_el_prefijo():
    tasa, db = sf.perdida_por_prefijo(8)

    assert tasa == pytest.approx(8 / 264)
    assert db == pytest.approx(10 * np.log10(264 / 256))
    assert sf.perdida_por_prefijo(0) == (0.0, 0.0)


@pytest.mark.parametrize("canal", ["C1", "C3"])
def test_a_snr_alta_todos_los_receptores_detectan_sin_errores(canal, rng):
    punto = sf.simular_punto_fde(canal, 10.0, 4, rng)

    assert set(punto.errores) == set(sf.RECEPTORES)
    for receptor, errores in punto.errores.items():
        assert errores.sum() == 0, receptor


def test_en_awgn_sin_ecualizar_sigue_la_teoria(rng):
    punto = sf.simular_punto_fde("AWGN", -10.0, 100, rng, nlms=False)

    assert "nlms" not in punto.errores
    assert 0.5 * ser_teorica_awgn(-10.0) < punto.ser("sin") < ser_teorica_awgn(-10.5)


def test_en_c2_la_mmse_no_queda_peor_que_zf(rng):
    # Criterio de aceptación de #9: el nulo de C2 amplifica el ruido con ZF.
    punto = sf.simular_punto_fde("C2", -6.0, 40, rng, nlms=False)

    for zf, mmse in (("zf", "mmse"), ("zf_l", "mmse_l"), ("zf_genie", "mmse_genie")):
        assert punto.ser(mmse) < 0.5 * punto.ser(zf), (zf, mmse)


def test_estimar_l_coeficientes_rescata_a_la_mmse_a_snr_baja(rng):
    punto = sf.simular_punto_fde("C2", -8.0, 100, rng, nlms=False)

    assert punto.ser("mmse_l") < 0.2 * punto.ser("mmse")
    assert punto.ser("mmse_l") < 0.2 * punto.ser("sin")


def test_simular_ser_fde_devuelve_el_formato_de_ser_fde_json():
    datos = sf.simular_ser_fde(snrs=[-6.0, -5.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1)

    assert datos["snr"] == [-6.0, -5.0]
    for canal in ("AWGN", "C2"):
        for receptor in sf.RECEPTORES:
            serie = datos[f"{canal}_{receptor}"]
            assert len(serie) == 2 and all(0 <= v <= 1 for v in serie)
    assert datos["tramas"] == 3 and datos["simbolos_por_trama"] == config.LORA_PAYLOAD_SIMBOLOS
    assert datos["n_cp"] == config.FDE_N_CP and datos["mu_nlms"] == config.EQ_MU
    assert sf.simular_ser_fde(snrs=[-6.0, -5.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1) == datos


def test_la_prueba_rapida_imprime_en_una_consola_cp1252_y_no_escribe_nada(monkeypatch, tmp_path):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)
    monkeypatch.setattr(sf, "CARPETA", tmp_path)
    monkeypatch.setattr(sf, "SNR_DB", [-6.0])

    sf.main(["--tramas", "1"])

    salida.flush()
    assert b"prueba r" in salida.buffer.getvalue()
    assert not any(tmp_path.iterdir())


def test_el_estudio_imprime_en_una_consola_cp1252(monkeypatch):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)

    sf.main(["--estudio", "--tramas", "2"])

    salida.flush()
    texto = salida.buffer.getvalue().decode("cp1252")
    assert "N_cp =  0" in texto and "N_cp = 16" in texto


def test_el_estudio_del_prefijo_devuelve_la_ser_por_canal_y_snr():
    filas = sf.estudio_prefijo(n_cps=(0, 8), snrs=(-8.0,), n_tramas=2)

    assert [f["n_cp"] for f in filas] == [0, 8]
    assert filas[1]["perdida"] == sf.perdida_por_prefijo(8)
    assert set(filas[0]["ser"]) == {("C1", -8.0), ("C2", -8.0), ("C3", -8.0)}


# ---- ser_fde.json del repositorio -----------------------------------------------------

def leer_ser_fde():
    return json.loads((sf.CARPETA / "ser_fde.json").read_text(encoding="utf-8"))


def test_ser_fde_json_tiene_las_curvas_de_zf_y_mmse_de_c1_a_c3():
    datos = leer_ser_fde()

    assert datos["snr"] == sf.SNR_DB
    assert datos["tramas"] == sf.N_TRAMAS and datos["semilla"] == sf.SEMILLA
    assert datos["n_cp"] == config.FDE_N_CP and datos["mu_nlms"] == config.EQ_MU
    for canal in ("C1", "C2", "C3"):
        for receptor in sf.RECEPTORES:
            assert len(datos[f"{canal}_{receptor}"]) == len(sf.SNR_DB)


def test_en_ser_fde_json_la_mmse_no_queda_peor_que_zf_en_c2():
    datos = leer_ser_fde()
    n = datos["tramas"] * datos["simbolos_por_trama"]

    for zf, mmse in (("zf", "mmse"), ("zf_l", "mmse_l"), ("zf_genie", "mmse_genie")):
        for i, snr in enumerate(datos["snr"]):
            a, b = datos[f"C2_{mmse}"][i], datos[f"C2_{zf}"][i]
            # SER de la MMSE ≤ la de ZF, salvo ruido estadístico (3 desvíos, con piso de 1 error).
            assert a <= b + 3 * np.sqrt(max(a, b, 1 / n) / n), (mmse, snr, a, b)
