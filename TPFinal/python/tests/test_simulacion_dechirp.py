"""Campaña de la issue #10: estimación por dechirp, aprendizaje, |H·W| y SER con el NLMS inicializado."""
import io
import sys

import numpy as np
import pytest

import canal_dechirp as cd
import config
import simulacion
import simulacion_dechirp as sd


def test_el_error_de_estimacion_sigue_a_la_teoria_y_el_dechirp_supera_a_las_ls_a_snr_baja():
    datos = sd.error_vs_snr(snrs=[-12.0, -6.0], canales=["C1", "C3"], realizaciones=60, semilla=1)

    assert datos["snr"] == [-12.0, -6.0] and set(datos["C1"]) == set(sd.ESTIMADORES)
    for canal in ("C1", "C3"):
        np.testing.assert_allclose(datos[canal]["dechirp"], datos["teoria_dechirp"], atol=1.0)
        for i in range(2):
            assert datos[canal]["dechirp"][i] < datos[canal]["ls_coef"][i] < datos[canal]["ls_bin"][i]
            assert datos[canal]["dechirp"][i] < datos[canal]["lms"][i]
        assert datos[canal]["dechirp"][1] < datos[canal]["dechirp"][0] - 3.0       # mejora con la SNR


def test_el_tiempo_de_convergencia_es_la_primera_ventana_dentro_del_10_por_ciento():
    curva = np.concatenate([np.linspace(1.0, 0.2, 100), np.full(100, 0.2)])

    n = sd.tiempo_convergencia(curva, regimen=0.2)

    assert curva[n - 255] - 0.2 <= 0.1 * 0.8 < curva[n - 256] - 0.2
    assert sd.tiempo_convergencia(np.ones(10), regimen=0.2) is None


def test_el_mse_deslizante_quita_el_perfil_periodico_del_simbolo():
    perfil = np.tile(np.linspace(0.0, 2.0, 256), 4)                     # error periódico, media 1

    np.testing.assert_allclose(sd.mse_deslizante(np.sqrt(perfil)[None]), 1.0, atol=1e-9)


def test_el_nlms_inicializado_converge_en_la_primera_ventana_y_desde_ceros_tarda_varios_simbolos():
    datos = sd.aprendizaje(canales=["C1", "C2"], snr_db=10.0, realizaciones=40, grupos=4, semilla=1)

    for canal in ("C1", "C2"):
        ini, ceros = (datos[canal]["convergencia"][n][0] for n in ("ini", "ceros"))
        assert ini == config.LORA_MUESTRAS_SIMBOLO - 1                  # el piso de la medida: ya está en régimen
        assert ceros > 2 * config.LORA_MUESTRAS_SIMBOLO                 # tres símbolos aproximadamente
        assert datos[canal]["primer_simbolo_db"]["ini"] < datos[canal]["primer_simbolo_db"]["ceros"] - 3.0
        assert abs(datos[canal]["curva_db"]["ini"][-1] - datos[canal]["regimen_db"]) < 0.5


def test_la_respuesta_conjunta_con_el_inicializado_cumple_el_rizado_de_8_en_c1():
    datos = sd.respuesta_conjunta(canales=["C1"], snrs=[10.0], realizaciones=12, semilla=1)

    fila = datos["C1"]["10"]
    assert fila["wiener_genie"]["rizado"] < 2.0                         # criterio de #8: ≤ 2 dB pico a pico
    assert fila["w0"]["rizado"] < 2.0 and fila["nlms_ini"]["rizado"] < 2.5
    assert fila["w0"]["desvio"] < 0.5                                   # el estimado reproduce al Wiener genie


def test_un_punto_de_ser_trae_los_cuatro_receptores_sobre_las_mismas_tramas(rng):
    punto = sd.simular_punto_dechirp("C1", -10.0, 4, rng, lote=2)

    assert set(punto.errores) == set(sd.RECEPTORES)
    assert all(e.shape == (4,) for e in punto.errores.values())
    alto = sd.simular_punto_dechirp("C1", 10.0, 3, np.random.default_rng(2))
    assert all(alto.ser(r) < 0.01 for r in sd.RECEPTORES)


def test_en_awgn_el_receptor_sin_ecualizar_es_el_de_la_teoria():
    punto = sd.simular_punto_dechirp("AWGN", -12.0, 60, np.random.default_rng(3))

    from metricas import ser_teorica_awgn
    assert punto.ser("sin") == pytest.approx(ser_teorica_awgn(-12.0), abs=0.03)


def test_la_diferencia_de_ser_es_apareada_y_trae_su_intervalo():
    punto = simulacion.Punto(32, {"sin": np.array([10, 12, 8, 10]), "nlms_ini": np.array([6, 9, 6, 7])})

    delta, semiancho = sd.diferencia_ser(punto, "nlms_ini")

    assert delta == pytest.approx(-3.0 / 32)
    assert semiancho == pytest.approx(1.96 * np.std([-4, -3, -2, -3], ddof=1) / 2 / 32)


def test_la_campana_de_ser_tiene_el_formato_del_json_y_es_reproducible():
    datos = sd.simular_ser_dechirp(snrs=[-10.0, -8.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1)

    for canal in ("AWGN", "C2"):
        for receptor in sd.RECEPTORES:
            assert len(datos[f"{canal}_{receptor}"]) == 2 and len(datos[f"{canal}_errores_{receptor}"]) == 2
        for receptor in ("nlms0", "nlms_ini", "w0"):
            assert len(datos[f"{canal}_dif_{receptor}"]) == 2 and len(datos[f"{canal}_dif_{receptor}"][0]) == 2
    assert datos["tramas"] == 3 and datos["mu_nlms"] == config.EQ_MU
    assert sd.simular_ser_dechirp(snrs=[-10.0, -8.0], canales=["AWGN", "C2"], n_tramas=3, semilla=1) == datos


def test_el_estudio_de_c4_distingue_ecos_a_chip_entero_y_a_medio_chip():
    filas = sd.estudio_c4(snr_db=40.0, canales=8, semilla=1)

    assert filas[2]["dechirp_5"] < -17.0                                # ecos a chip entero: ralo, 5 retardos alcanzan
    assert filas[1]["dechirp_5"] > filas[2]["dechirp_5"] + 5.0          # a medio chip: se pierde la cola del sinc
    assert filas[1]["dechirp_todos"] < filas[1]["dechirp_5"]


def test_la_prueba_rapida_imprime_en_una_consola_cp1252_y_no_escribe_nada(monkeypatch, tmp_path):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)
    monkeypatch.setattr(sd, "CARPETA", tmp_path)
    monkeypatch.setattr(sd, "SNR_DB", [-6.0])

    sd.main(["--tramas", "1"])

    salida.flush()
    assert b"prueba r" in salida.buffer.getvalue()
    assert not any(tmp_path.iterdir())


def test_el_estudio_imprime_en_una_consola_cp1252(monkeypatch):
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)

    sd.main(["--estudio", "--tramas", "40"])

    salida.flush()
    texto = salida.buffer.getvalue().decode("cp1252")
    assert "mu=0.01" in texto and "separacion 1" in texto
