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
