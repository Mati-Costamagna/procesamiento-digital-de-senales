"""Gráficos del simulador: estilo común de las figuras y herramientas de depuración.

Las funciones dibujan sobre un `Axes` que reciben, así sirven igual para el
informe (`figuras.py`) y para mirar una señal durante la depuración.
"""
import numpy as np
from scipy import signal

import config
from channels import respuesta_en_frecuencia

# Estilo de las figuras del anteproyecto. Paleta validada (contraste, daltonismo);
# además cada serie tiene su propio trazo, así no depende sólo del color.
ESTILO = {
    "font.family": "serif",
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#555555",
    "axes.grid": True,
    "grid.color": "#e0e0e0",
    "grid.linewidth": 0.8,
    "legend.frameon": False,
    "savefig.bbox": "tight",
    "pdf.fonttype": 42,         # TrueType embebida: el texto del PDF queda como texto
}
SERIES = [
    {"color": "#2a6fd6", "linestyle": "-", "linewidth": 2.6},
    {"color": "#ec6a35", "linestyle": "--", "linewidth": 1.8},
    {"color": "#17a97b", "linestyle": "-.", "linewidth": 1.8},
]
GRIS_BANDA = "#ececec"


def respuesta_de_canales(ax, canales, fs=config.LORA_FS_HZ, bw=config.LORA_BW_HZ, piso_db=-25.0):
    """|H(f)| en dB de cada canal, con la banda útil ±BW/2 sombreada."""
    ax.axvspan(-bw / 2e3, bw / 2e3, color=GRIS_BANDA, linewidth=0, label="banda útil (±BW/2)")
    for (nombre, h), trazo in zip(canales.items(), SERIES):
        f, respuesta = respuesta_en_frecuencia(h, fs=fs)
        db = 20 * np.log10(np.maximum(np.abs(respuesta), 1e-12))
        ax.plot(f / 1e3, db, label=nombre, **trazo)
    ax.set_xlim(-fs / 2e3, fs / 2e3)
    ax.set_ylim(piso_db, 6)
    ax.set_xlabel("Frecuencia en banda base [kHz]")
    ax.set_ylabel("|H(f)| [dB]")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(canales) + 1)


def espectrograma(ax, x, fs=config.LORA_FS_HZ, muestras_ventana=64, rango_db=40.0):
    """Espectrograma (STFT de dos lados) de una señal compleja: los chirps se ven como rampas."""
    f, t, z = signal.stft(x, fs, nperseg=muestras_ventana, return_onesided=False)
    f, z = np.fft.fftshift(f), np.fft.fftshift(z, axes=0)
    db = 20 * np.log10(np.abs(z) + 1e-12)
    malla = ax.pcolormesh(t * 1e3, f / 1e3, db, shading="auto", cmap="Blues",
                          vmin=db.max() - rango_db, vmax=db.max())
    ax.set_xlabel("Tiempo [ms]")
    ax.set_ylabel("Frecuencia [kHz]")
    ax.grid(False)
    ax.figure.colorbar(malla, ax=ax, label="dB")
