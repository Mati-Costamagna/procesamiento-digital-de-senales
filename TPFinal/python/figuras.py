"""Regenera las figuras de `documentacion/TPFinal/figuras/` que salen de la simulación.

    python figuras.py                  # todas
    python figuras.py resp_canales     # una sola

Reemplaza al script de la sección 7 del anteproyecto, que se perdió: cada
issue agrega acá las figuras de su bloque (#7: canales; #8: NLMS y SER; #9: FDE; #10: dechirp;
#12: FDE sin prefijo). `ser_snr` dibuja ser.json, `ser_fde`, ser_fde.json y `ser_fde_sin_cp`,
ser_fde_sin_cp.json: primero hay que correr `python simulacion.py`, `python simulacion_fde.py` y
`python simulacion_fde_sin_cp.py`; las del dechirp, `python simulacion_dechirp.py`.
"""
import json
import sys
from pathlib import Path

import matplotlib
import numpy as np
from matplotlib.figure import Figure

import canal_dechirp
import simulacion
import simulacion_dechirp as sd
from channels import CANALES, respuesta_en_frecuencia
from equalizer import entrenar_con_preambulo, respuesta
from graficos import (ESTILO, aprendizaje_inicializado, curvas_de_aprendizaje, curvas_ser, curvas_ser_dechirp,
                      curvas_ser_fde, curvas_ser_fde_sin_cp, error_de_estimacion, perfiles_mse,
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


def estimacion_dechirp(destino=CARPETA / "estimacion_dechirp.pdf", datos=None):
    """Error de Ĥ vs SNR (dechirp, LMS y las LS del FDE) para C1-C3, a partir de estimacion_dechirp.json (#10)."""
    if datos is None:
        datos = json.loads((CARPETA / "estimacion_dechirp.json").read_text(encoding="utf-8"))["error"]
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 3.0))
        error_de_estimacion(figura.subplots(1, 3, sharey=True), datos)
        figura.savefig(destino)
    return figura


def aprendizaje_dechirp(destino=CARPETA / "aprendizaje_dechirp.pdf", datos=None):
    """Curva de aprendizaje del NLMS desde ceros y con w₀ por dechirp (C1, a 10 y a -8 dB), de estimacion_dechirp.json."""
    if datos is None:
        datos = json.loads((CARPETA / "estimacion_dechirp.json").read_text(encoding="utf-8"))["aprendizaje"]
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 2.8))
        aprendizaje_inicializado(figura.subplots(1, 2), datos)
        figura.savefig(destino)
    return figura


def hw_dechirp(destino=CARPETA / "hw_dechirp.pdf", canal="C3", snr_db=10.0):
    """|H|, |W| y |H·W| de C3 a 10 dB con el w₀ por dechirp y con el NLMS inicializado entrenado en el preámbulo."""
    rx = sd.preambulos_recibidos(CANALES[canal], snr_db, 1, np.random.default_rng([simulacion.SEMILLA, 10, 7]))
    w0 = canal_dechirp.inicializacion_dechirp(rx)
    f, h = respuesta_en_frecuencia(CANALES[canal])
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 3.0))
        ejes = figura.subplots(1, 2, sharey=True)
        for ax, w, titulo in ((ejes[0], w0[0], "w₀ por dechirp"),
                              (ejes[1], entrenar_con_preambulo(rx, sd._preambulo(), w0=w0).w[0], "NLMS inicializado")):
            respuesta_ecualizada(ax, f, h, respuesta(w)[1])
            ax.set_title(f"{titulo}: {canal}, SNR = {snr_db:g} dB")
            ax.get_legend().remove()
        ejes[1].set_ylabel("")
        figura.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3,
                      frameon=False)
        figura.savefig(destino)
    return destino


def ser_dechirp(destino=CARPETA / "ser_dechirp.pdf", datos=None):
    """SER vs SNR sin ecualizar, con NLMS desde ceros y con NLMS inicializado por dechirp, de ser_dechirp.json."""
    if datos is None:
        datos = json.loads((CARPETA / "ser_dechirp.json").read_text(encoding="utf-8"))
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(7.2, 2.7))
        curvas_ser_dechirp(figura.subplots(1, 4, sharey=True), datos)
        figura.savefig(destino)
    return figura


FIGURAS = {
    "resp_canales": respuesta_canales,
    "aprendizaje_nlms": aprendizaje_nlms,
    "hw_c3": hw_c3,
    "ser_snr": ser_snr,
    "picos_mse": picos_mse,
    "ser_fde": ser_fde,
    "ser_fde_sin_cp": ser_fde_sin_cp,
    "estimacion_dechirp": estimacion_dechirp,
    "aprendizaje_dechirp": aprendizaje_dechirp,
    "hw_dechirp": hw_dechirp,
    "ser_dechirp": ser_dechirp,
}


def main(nombres):
    for nombre in nombres or FIGURAS:
        FIGURAS[nombre]()
        print(CARPETA / f"{nombre}.pdf")


if __name__ == "__main__":
    main(sys.argv[1:])
