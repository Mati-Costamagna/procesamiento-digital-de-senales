"""Regenera las figuras de `documentacion/TPFinal/figuras/` que salen de la simulación.

    python figuras.py                  # todas
    python figuras.py resp_canales     # una sola

Reemplaza al script de la sección 7 del anteproyecto, que se perdió: cada
issue agrega acá las figuras de su bloque (#7: canales; #8: NLMS y SER; #9: FDE).
`ser_snr` dibuja ser.json, `ser_fde`, ser_fde.json y `ser_fde_sin_cp`, ser_fde_sin_cp.json: primero hay
que correr `python simulacion.py`, `python simulacion_fde.py` y `python simulacion_fde_sin_cp.py`.
"""
import json
import sys
from pathlib import Path

import matplotlib
from matplotlib.figure import Figure

import simulacion
from channels import CANALES
from graficos import (ESTILO, curvas_de_aprendizaje, curvas_ser, curvas_ser_fde, curvas_ser_fde_sin_cp, perfiles_mse,
                      respuesta_de_canales, respuesta_ecualizada)

CARPETA = simulacion.CARPETA


def respuesta_canales(destino=CARPETA / "resp_canales.pdf"):
    """fig:canales del anteproyecto: |H(f)| de C1-C3 en banda base."""
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(6.4, 3.0))
        respuesta_de_canales(figura.subplots(), CANALES)
        figura.savefig(destino)
    return destino


def aprendizaje_nlms(destino=CARPETA / "aprendizaje_nlms.pdf", realizaciones=100):
    """fig:aprendizaje: curvas de aprendizaje del NLMS durante el preámbulo, C1-C3 a 10 dB."""
    curvas = simulacion.curvas_aprendizaje(realizaciones=realizaciones)
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(6.4, 3.0))
        curvas_de_aprendizaje(figura.subplots(), curvas)
        figura.savefig(destino)
    return destino


def hw_c3(destino=CARPETA / "hw_c3.pdf"):
    """fig:hw: C3, el NLMS entrenado a 10 dB y la respuesta conjunta |H·W|."""
    f, h, w = simulacion.respuesta_conjunta("C3")
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(6.4, 3.0))
        respuesta_ecualizada(figura.subplots(), f, h, w)
        figura.savefig(destino)
    return destino


def ser_snr(destino=CARPETA / "ser_snr.pdf", datos=None):
    """fig:ser: SER vs SNR de C1-C3, a partir de ser.json (lo escribe simulacion.py)."""
    if datos is None:
        datos = json.loads((CARPETA / "ser.json").read_text(encoding="utf-8"))
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 2.7))
        curvas_ser(figura.subplots(1, 3, sharey=True), datos)
        figura.savefig(destino)
    return figura


def ser_fde(destino=CARPETA / "ser_fde.pdf", datos=None):
    """SER vs SNR del FDE (ZF y MMSE) para C1-C3, a partir de ser_fde.json (lo escribe simulacion_fde.py)."""
    if datos is None:
        datos = json.loads((CARPETA / "ser_fde.json").read_text(encoding="utf-8"))
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 5.0))
        curvas_ser_fde(figura.subplots(2, 3, sharex=True, sharey=True), datos)
        figura.savefig(destino)
    return figura


def ser_fde_sin_cp(destino=CARPETA / "ser_fde_sin_cp.pdf", datos=None):
    """SER vs SNR del FDE sin prefijo cíclico (#12) para C1-C4, a partir de ser_fde_sin_cp.json."""
    if datos is None:
        datos = json.loads((CARPETA / "ser_fde_sin_cp.json").read_text(encoding="utf-8"))
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 5.2))
        curvas_ser_fde_sin_cp(figura.subplots(2, 4, sharex=True, sharey="row"), datos)
        figura.savefig(destino)
    return figura


def picos_mse(destino=CARPETA / "picos_mse.pdf", realizaciones=100, mus=(0.01, 0.05, 0.2)):
    """Perfil del MSE dentro del upchirp (C1 y C2 a 10 dB): el pico del salto lo tiene también Wiener."""
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 2.9))
        ejes = figura.subplots(1, 2, sharey=True)
        for ax, canal in zip(ejes, ("C1", "C2")):
            perfil = simulacion.perfil_mse_en_simbolo(canal, mus=mus, realizaciones=realizaciones)
            perfiles_mse(ax, perfil, mus, titulo=f"Canal {canal}, SNR = 10 dB")
        ejes[0].set_ylabel("MSE en régimen [dB]")
        figura.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                      ncol=3, frameon=False)
        figura.savefig(destino)
    return destino


FIGURAS = {
    "resp_canales": respuesta_canales,
    "aprendizaje_nlms": aprendizaje_nlms,
    "hw_c3": hw_c3,
    "ser_snr": ser_snr,
    "picos_mse": picos_mse,
    "ser_fde": ser_fde,
    "ser_fde_sin_cp": ser_fde_sin_cp,
}


def main(nombres):
    for nombre in nombres or FIGURAS:
        FIGURAS[nombre]()
        print(CARPETA / f"{nombre}.pdf")


if __name__ == "__main__":
    main(sys.argv[1:])
