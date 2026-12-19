"""Curvas SER vs SNR del FDE sin prefijo cíclico contra la variante (a) y el NLMS (issue #12)."""
import io
import json
import sys

import numpy as np
import pytest

import config
import fde
import fde_sin_cp as fsc
import simulacion
import simulacion_fde as sf
import simulacion_fde_sin_cp as ss
from channels import CANALES, aplicar_canal

N = config.FDE_N_FFT


def test_el_ruido_de_la_variante_con_prefijo_es_el_mismo_en_el_preambulo_y_en_los_bloques(rng):
    z = rng.standard_normal((2, simulacion.INICIO_PAYLOAD + 3 * N + N)) + 0j

    zcp = ss.ruido_con_prefijo(z, 3, 8)

    assert zcp.shape == (2, simulacion.INICIO_PAYLOAD + 3 * (N + 8) + N)
    np.testing.assert_array_equal(zcp[:, : simulacion.INICIO_PAYLOAD], z[:, : simulacion.INICIO_PAYLOAD])
    np.testing.assert_array_equal(fde.quitar_prefijo(zcp, 3, 8, inicio=simulacion.INICIO_PAYLOAD),
                                  z[:, simulacion.INICIO_PAYLOAD: simulacion.INICIO_PAYLOAD + 3 * N].reshape(2, 3, N))


@pytest.mark.parametrize("canal", ["C1", "C3", "C4"])
def test_a_snr_alta_todos_los_receptores_detectan_sin_errores(canal, rng):
    punto = ss.simular_punto_sin_cp(canal, 20.0, 3, rng, n_simbolos=10)

    assert set(punto.errores) == set(ss.RECEPTORES)
    for receptor, errores in punto.errores.items():
        assert errores.sum() == 0, receptor


def test_en_awgn_sin_ecualizar_sigue_la_teoria(rng):
    from metricas import ser_teorica_awgn

    punto = ss.simular_punto_sin_cp("AWGN", -10.0, 100, rng, receptores=("sin",))

    assert set(punto.errores) == {"sin"}
    assert 0.5 * ser_teorica_awgn(-10.0) < punto.ser("sin") < ser_teorica_awgn(-10.5)


def test_el_punto_es_reproducible_con_la_misma_semilla():
    a = ss.simular_punto_sin_cp("C1", -8.0, 4, np.random.default_rng(1), n_simbolos=8)
    b = ss.simular_punto_sin_cp("C1", -8.0, 4, np.random.default_rng(1), n_simbolos=8)

    for r in ss.RECEPTORES:
        np.testing.assert_array_equal(a.errores[r], b.errores[r])


def test_el_formato_de_ser_fde_sin_cp_json():
    datos = ss.simular_ser_sin_cp(snrs=[-6.0, -5.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1)

    assert datos["snr"] == [-6.0, -5.0]
    for canal in ("AWGN", "C2"):
        for receptor in ss.RECEPTORES:
            assert len(datos[f"{canal}_{receptor}"]) == 2
            assert len(datos[f"{canal}_{receptor}_errores"]) == 2
    assert datos["tramas"] == 3 and datos["n_cp"] == config.FDE_N_CP and datos["largo_fir"] == fsc.FIR_LARGO
    clave = "C2|overlap_save|nlms"
    assert len(datos["pares"][clave]) == 2 and len(datos["pares"][clave][0]) == 2
    assert ss.simular_ser_sin_cp(snrs=[-6.0, -5.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1) == datos


def test_la_diferencia_pareada_es_la_suma_de_las_diferencias_por_trama():
    a, b = np.array([3, 0, 5, 1]), np.array([1, 0, 2, 1])

    dif, error = ss.diferencia_pareada(a, b)

    assert dif == 5
    assert error == pytest.approx(np.sqrt(4) * np.std(a - b, ddof=1))
    assert ss.diferencia_pareada(a, a) == (0, 0.0)


def test_el_resultado_en_paralelo_es_el_mismo_que_en_serie():
    kw = dict(snrs=[-6.0, -5.0], canales=["C1", "C3"], n_tramas=3, semilla=1)

    assert ss.simular_ser_sin_cp(**kw, procesos=2) == ss.simular_ser_sin_cp(**kw)


def test_la_prueba_rapida_imprime_en_una_consola_cp1252_y_no_escribe_nada(monkeypatch, tmp_path):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)
    monkeypatch.setattr(ss, "CARPETA", tmp_path)
    monkeypatch.setattr(ss, "SNR_DB", [-6.0])

    ss.main(["--tramas", "1"])

    salida.flush()
    assert b"prueba r" in salida.buffer.getvalue()
    assert not any(tmp_path.iterdir())


def test_el_estudio_imprime_en_una_consola_cp1252(monkeypatch):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)

    ss.main(["--estudio", "--tramas", "2"])

    salida.flush()
    texto = salida.buffer.getvalue().decode("cp1252")
    assert "L = 9" in texto and "d = 32" in texto and "multiplicaciones" in texto


def test_el_estudio_del_eco_largo_devuelve_las_cuentas_de_cada_receptor():
    filas = ss.estudio_eco_largo(retardos=(16,), snr_db=-8.0, n_tramas=2)

    assert [f["retardo"] for f in filas] == [16]
    assert set(filas[0]["errores"]) == {"sin_isi", "bloque", "cancelacion_restauracion", "overlap_save", "cp"}


def test_la_ganancia_de_ruido_de_los_coeficientes_crece_con_su_numero():
    g = [ss.ganancia_ruido_coeficientes(largo) for largo in (5, 9, 17)]

    assert g[0] < g[1] < g[2]
    assert g[2] > 100 * g[1]                                          # con 17 coeficientes a T/2 el LS no identifica el canal


# ---- ser_fde_sin_cp.json del repositorio -------------------------------------------

def leer():
    return json.loads((ss.CARPETA / "ser_fde_sin_cp.json").read_text(encoding="utf-8"))


def test_el_json_del_repositorio_tiene_las_curvas_de_c1_a_c3():
    datos = leer()

    assert datos["snr"] == ss.SNR_DB
    assert datos["tramas"] == ss.N_TRAMAS and datos["semilla"] == ss.SEMILLA
    for canal in ss.CANALES_SIM:
        for receptor in ss.RECEPTORES:
            assert len(datos[f"{canal}_{receptor}"]) == len(ss.SNR_DB)


def test_en_el_json_el_fde_sin_prefijo_no_pierde_contra_el_nlms_en_c1_a_c3():
    datos = leer()

    for canal in ("C1", "C2", "C3"):
        for i, snr in enumerate(datos["snr"]):
            dif, error = datos["pares"][f"{canal}|overlap_save|nlms"][i]
            assert dif < 3 * error + 3, (canal, snr, dif, error)       # en errores totales; sin ruido estadístico


def test_en_el_json_ignorar_la_isi_cuesta_poco_frente_al_prefijo_y_el_overlap_save_falla_en_c4():
    datos = leer()
    i = datos["snr"].index(-10.0)

    for canal in ("C1", "C2", "C3", "C4"):
        bloque, cp = datos[f"{canal}_bloque_errores"][i], datos[f"{canal}_cp_errores"][i]
        assert cp <= bloque <= 1.15 * cp, canal                   # hasta ~8 % más de errores que con prefijo
        assert datos[f"{canal}_cancelacion_restauracion_errores"][i] <= 1.1 * cp, canal
    assert datos["C4_overlap_save_errores"][i] > 1.3 * datos["C4_nlms_errores"][i]
    for canal in ("C1", "C3"):
        assert datos[f"{canal}_overlap_save_errores"][i] < 0.9 * datos[f"{canal}_nlms_errores"][i]
