"""Figuras de depuración y del informe: se generan sin errores (sin mirar el dibujo)."""
import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402

import figuras  # noqa: E402
from frame import generar_trama  # noqa: E402
from graficos import espectrograma  # noqa: E402


def test_la_figura_de_respuesta_de_los_canales_se_guarda(tmp_path):
    destino = tmp_path / "resp_canales.pdf"

    figuras.respuesta_canales(destino)

    assert destino.stat().st_size > 0


def test_el_espectrograma_de_una_trama_se_dibuja():
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    espectrograma(ax, generar_trama(np.arange(16)))

    assert ax.images or ax.collections
    plt.close(fig)


# ---- Figuras de la sección 7 (#8) ----------------------------------------------------

def test_las_curvas_de_aprendizaje_se_guardan(tmp_path):
    destino = tmp_path / "aprendizaje_nlms.pdf"

    figuras.aprendizaje_nlms(destino, realizaciones=3)

    assert destino.stat().st_size > 0


def test_la_respuesta_conjunta_de_c3_se_guarda(tmp_path):
    destino = tmp_path / "hw_c3.pdf"

    figuras.hw_c3(destino)

    assert destino.stat().st_size > 0


def test_las_curvas_de_ser_se_dibujan_desde_los_datos_omitiendo_los_ceros(tmp_path):
    from test_simulacion import ANTEPROYECTO

    destino = tmp_path / "ser_snr.pdf"
    datos = {**ANTEPROYECTO, "tramas": 1000, "simbolos_por_trama": 32}

    figura = figuras.ser_snr(destino, datos)

    assert destino.stat().st_size > 0
    ejes = figura.axes
    assert [ax.get_title() for ax in ejes] == ["Canal C1", "Canal C2", "Canal C3"]
    for ax in ejes:
        for linea in ax.get_lines():
            assert np.all(np.asarray(linea.get_ydata()) > 0)       # en escala log, sin ceros


def test_los_perfiles_de_mse_en_el_simbolo_se_guardan(tmp_path):
    destino = tmp_path / "picos_mse.pdf"

    figuras.picos_mse(destino, realizaciones=3)

    assert destino.stat().st_size > 0


def test_el_registro_tiene_todas_las_figuras_de_la_seccion_7():
    assert {"resp_canales", "aprendizaje_nlms", "hw_c3", "ser_snr", "picos_mse"} <= set(figuras.FIGURAS)
