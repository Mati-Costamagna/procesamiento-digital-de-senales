"""Barrido de μ̃ del NLMS: la evidencia de EQ_MU y EQ_SNR_MIN_DB (#8, decisión 0001)."""
import io
import json
import sys

import numpy as np
import pytest

import barrido_mu as bm
import config
import simulacion as sim

JSON = sim.CARPETA / "barrido_mu.json"


def test_la_razon_de_errores_es_la_del_cociente_con_su_intervalo():
    razon, bajo, alto = bm.razon_errores(1000, 2000)

    # Con muchos errores, log(razón) es casi normal con desvío sqrt(1/a + 1/b).
    medio_ancho = 1.96 * np.sqrt(1 / 1000 + 1 / 2000)
    assert razon == 2.0
    assert np.log(bajo) == pytest.approx(np.log(2.0) - medio_ancho, rel=0.05)
    assert np.log(alto) == pytest.approx(np.log(2.0) + medio_ancho, rel=0.05)


def test_sin_errores_de_referencia_la_razon_no_tiene_cota_superior():
    razon, bajo, alto = bm.razon_errores(0, 5)

    assert alto == np.inf and bajo > 0


def test_el_umbral_elige_por_trama_entre_ecualizar_y_no():
    errores_eq = np.array([0, 5, 1])
    errores_sin = np.array([3, 0, 2])
    snr_estimada = np.array([-5.0, -15.0, -12.0])

    assert bm.errores_conmutado(errores_eq, errores_sin, snr_estimada, -12.0) == 0 + 0 + 1
    assert bm.errores_conmutado(errores_eq, errores_sin, snr_estimada, -np.inf) == 6


def test_el_barrido_devuelve_cada_configuracion_sobre_las_mismas_tramas():
    datos = bm.barrido(n_tramas=2, configuraciones=((0.02, "instantanea"), (0.05, "bloque")),
                       snrs=(-8.0,), canales=("C1",), realizaciones_ripple=2, tramas_mse=2)

    assert set(datos["configuraciones"]) == {"0.02", "0.05_bloque"}
    for valores in datos["configuraciones"].values():
        assert len(valores["ser"]["C1"]) == 1 and len(valores["ripple_db"]) == 2
        assert set(valores["umbrales"]) == {"siempre", "oraculo", *map(str, bm.UMBRALES_DB)}
        assert len(valores["mse_payload_db"]["C1"]) == len(bm.SNR_MSE_DB)
    assert len(datos["sin"]["C1"]) == 1          # uno solo: todas usan las mismas tramas y ruido


def test_con_el_paso_de_la_seccion_7_reproduce_un_punto_de_ser_json():
    referencia = json.loads((sim.CARPETA / "ser.json").read_text(encoding="utf-8"))
    i = referencia["snr"].index(-8.0)

    datos = bm.barrido(n_tramas=sim.N_TRAMAS, configuraciones=((sim.MU_SECCION_7, "instantanea"),),
                       snrs=sim.SNR_DB[i:i + 1], canales=("C2",), realizaciones_ripple=1, tramas_mse=1,
                       indices_snr=(i,))

    assert datos["configuraciones"]["0.05"]["ser"]["C2"] == [referencia["C2_eq"][i]]
    assert datos["sin"]["C2"] == [referencia["C2_sin"][i]]


def test_la_prueba_rapida_no_escribe_y_se_imprime_en_cp1252(monkeypatch, tmp_path):
    monkeypatch.setattr(bm, "CARPETA", tmp_path)
    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)

    bm.main(["--tramas", "1"])

    salida.flush()
    texto = salida.buffer.getvalue().decode("cp1252")
    assert "no se escribe nada" in texto and "0.05/0.02" in texto
    assert not list(tmp_path.iterdir())


# ---- barrido_mu.json del repositorio: la decisión 0001 sigue sustentada -------------------

@pytest.fixture(scope="module")
def barrido():
    if not JSON.exists():
        pytest.fail("falta barrido_mu.json: correr python barrido_mu.py")
    return json.loads(JSON.read_text(encoding="utf-8"))


def test_barrido_mu_json_reproduce_la_rama_nlms_de_ser_json(barrido):
    referencia = json.loads((sim.CARPETA / "ser.json").read_text(encoding="utf-8"))

    assert barrido["snr"] == referencia["snr"] and barrido["tramas"] == referencia["tramas"]
    for canal in sim.CANALES_SIM:
        assert barrido["configuraciones"]["0.05"]["ser"][canal] == referencia[f"{canal}_eq"]
        assert barrido["sin"][canal] == referencia[f"{canal}_sin"]


def test_en_barrido_mu_json_el_paso_de_diseno_da_menos_errores_que_el_de_la_seccion_7(barrido):
    _, bajo, _ = barrido["razones"]["0.05"]["-9..-4"]["todos"]

    assert bm.clave(config.EQ_MU, "instantanea") in barrido["configuraciones"]
    assert bajo > 1.5


def test_en_barrido_mu_json_ningun_umbral_mejora_ecualizar_siempre_con_el_paso_de_diseno(barrido):
    umbrales = barrido["configuraciones"][bm.clave(config.EQ_MU, "instantanea")]["umbrales"]

    assert all(umbrales["siempre"] <= umbrales[str(u)] for u in bm.UMBRALES_DB)
    assert config.EQ_SNR_MIN_DB < min(bm.UMBRALES_DB)
