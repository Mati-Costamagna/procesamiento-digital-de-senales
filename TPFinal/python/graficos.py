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


# ---- Ecualizador (sección 7, issue #8) ------------------------------------------------

GRIS_REFERENCIA = "#9a9a9a"


def _db(potencia):
    return 10 * np.log10(np.maximum(potencia, 1e-12))


def curvas_de_aprendizaje(ax, curvas, desde=config.EQ_DELTA, suavizado=16, muestras_simbolo=config.LORA_MUESTRAS_SIMBOLO):
    """MSE en dB durante el preámbulo, en unidades de upchirp.

    Se grafica desde n = Δ (antes, d[n] = 0 y no hay error) y con un promedio
    móvil de `suavizado` muestras, que deja ver los picos sin el ruido residual
    del promedio entre realizaciones.
    """
    for (nombre, mse), trazo in zip(curvas.items(), SERIES):
        suave = np.convolve(mse, np.ones(suavizado) / suavizado, mode="same")
        n = np.arange(desde + suavizado // 2, mse.size - suavizado // 2)
        ax.plot(n / muestras_simbolo, _db(suave[n]), label=nombre, **trazo)
    ax.set_xlim(0, mse.size / muestras_simbolo)
    ax.set_xlabel("Tiempo [upchirps del preámbulo]")
    ax.set_ylabel("MSE [dB]")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(curvas))


def respuesta_ecualizada(ax, f, h, w, fs=config.LORA_FS_HZ, bw=config.LORA_BW_HZ, rango_db=(-25.0, 15.0)):
    """|H|, |W| y la respuesta conjunta |H·W| en dB, con la banda útil sombreada."""
    ax.axvspan(-bw / 2e3, bw / 2e3, color=GRIS_BANDA, linewidth=0)
    for valores, nombre, trazo in ((h, "Canal |H|", {**SERIES[0], "linewidth": 1.8}),
                                   (w, "Ecualizador |W|", SERIES[1]),
                                   (h * w, "Conjunto |H·W|", {**SERIES[2], "linestyle": "-", "linewidth": 2.6})):
        ax.plot(f / 1e3, 20 * np.log10(np.maximum(np.abs(valores), 1e-12)), label=nombre, **trazo)
    ax.set_xlim(-fs / 2e3, fs / 2e3)
    ax.set_ylim(*rango_db)
    ax.set_yticks(np.arange(np.ceil(rango_db[0] / 10) * 10, rango_db[1] + 1, 10))
    ax.set_xlabel("Frecuencia en banda base [kHz]")
    ax.set_ylabel("Magnitud [dB]")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3)


def curvas_ser(axes, datos, canales=("C1", "C2", "C3")):
    """SER vs SNR por canal: plano (referencia), sin ecualizar y con NLMS. Omite los puntos sin errores."""
    snr = np.asarray(datos["snr"])
    limite = 1 / (datos["tramas"] * datos["simbolos_por_trama"])

    def con_errores(serie):
        serie = np.asarray(serie, dtype=float)
        return snr[serie > 0], serie[serie > 0]

    for ax, canal in zip(axes, canales):
        ax.plot(*con_errores(datos["AWGN"]), color=GRIS_REFERENCIA, linewidth=1.4, label="AWGN (canal plano)")
        ax.plot(*con_errores(datos[f"{canal}_sin"]), color=SERIES[1]["color"], linestyle="--", linewidth=1.6,
                marker="o", markersize=4, label="Sin ecualizar")
        ax.plot(*con_errores(datos[f"{canal}_eq"]), color=SERIES[0]["color"], linestyle="-", linewidth=1.8,
                marker="s", markersize=4, label="NLMS (preámbulo)")
        ax.axhline(limite, color=GRIS_REFERENCIA, linestyle=":", linewidth=0.8)
        ax.set_yscale("log")
        ax.set_ylim(1e-5, 1)
        ax.set_xlim(snr.min() - 0.5, snr.max() + 0.5)
        ax.set_title(f"Canal {canal}")
        ax.set_xlabel("SNR [dB]")
    axes[0].set_ylabel("SER")
    axes[0].figure.legend(*axes[0].get_legend_handles_labels(), loc="lower center",
                          bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False)


def curvas_ser_fde(ejes, datos, canales=("C1", "C2", "C3")):
    """SER vs SNR del FDE: una fila por estimador de Ĥ (por bin, Ec. 10; con L coeficientes), una columna por canal.

    En cada panel, el canal plano, sin ecualizar, el NLMS, FDE-ZF, FDE-MMSE y la
    MMSE con el canal conocido (la cota). Omite los puntos sin errores.
    """
    snr = np.asarray(datos["snr"])
    limite = 1 / (datos["tramas"] * datos["simbolos_por_trama"])
    filas = (("", "Ĥ por bin (Ec. 10)"), ("_l", f"Ĥ con L = {datos['n_cp'] + 1} coeficientes"))

    def con_errores(serie):
        serie = np.asarray(serie, dtype=float)
        return snr[serie > 0], serie[serie > 0]

    for fila, (sufijo, estimador) in zip(ejes, filas):
        for ax, canal in zip(fila, canales):
            ax.plot(*con_errores(datos["AWGN_sin"]), color=GRIS_REFERENCIA, linewidth=1.4, label="AWGN (canal plano)")
            ax.plot(*con_errores(datos[f"{canal}_mmse_genie"]), color="#555555", linestyle=":", linewidth=1.6,
                    label="MMSE con H conocido")
            ax.plot(*con_errores(datos[f"{canal}_sin"]), color=SERIES[1]["color"], linestyle="--", linewidth=1.4,
                    marker="o", markersize=3, label="Sin ecualizar")
            ax.plot(*con_errores(datos[f"{canal}_nlms"]), color=SERIES[0]["color"], linestyle="-", linewidth=1.4,
                    marker="s", markersize=3, label="NLMS")
            ax.plot(*con_errores(datos[f"{canal}_zf{sufijo}"]), color="#b0436e", linestyle="-.", linewidth=1.4,
                    marker="v", markersize=3, label="FDE-ZF")
            ax.plot(*con_errores(datos[f"{canal}_mmse{sufijo}"]), color=SERIES[2]["color"], linestyle="-",
                    linewidth=2.2, marker="D", markersize=3, label="FDE-MMSE")
            ax.axhline(limite, color=GRIS_REFERENCIA, linestyle=":", linewidth=0.8)
            ax.set_yscale("log")
            ax.set_ylim(1e-5, 1)
            ax.set_xlim(snr.min() - 0.5, snr.max() + 0.5)
        fila[0].set_ylabel(f"{estimador}\nSER")
    for ax, canal in zip(ejes[0], canales):
        ax.set_title(f"Canal {canal}")
    for ax in ejes[-1]:
        ax.set_xlabel("SNR [dB]")
    ejes[0][0].figure.legend(*ejes[0][0].get_legend_handles_labels(), loc="lower center",
                             bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False)


def perfiles_mse(ax, perfil, mus, retardo=config.EQ_DELTA, titulo=None):
    """MSE en régimen dentro del upchirp para varios μ̃ del NLMS y para el filtro fijo de Wiener."""
    largo = perfil.perfiles["wiener"].size
    n = np.arange(largo)
    ax.plot(n, _db(perfil.perfiles["wiener"]), color=GRIS_REFERENCIA, linewidth=2.6, label="Wiener (fijo)")
    for mu, trazo in zip(mus, SERIES):
        ax.plot(n, _db(perfil.perfiles[mu]), label=f"NLMS μ̃ = {mu:g}".replace(".", ","),
                **{**trazo, "linewidth": 1.4})
    ax.axvline(retardo, color="#555555", linestyle=":", linewidth=1.2, label="salto de d[n]: +BW/2 → −BW/2")
    ax.set_xlim(0, largo)
    ax.set_xlabel("Muestra dentro del upchirp")
    if titulo:
        ax.set_title(titulo)


def curvas_ser_fde_sin_cp(ejes, datos, canales=("C1", "C2", "C3", "C4"), minimo_errores=50):
    """FDE sin prefijo (variante (b)) contra la variante (a) y el NLMS: `ejes` es (2, canales).

    Fila 1: SER vs SNR (sin los puntos sin errores). La variante (a) usa el estilo de FDE-MMSE de
    `curvas_ser_fde`; b0 es el bloque sin tratar la ISI, b1r la cancelación con restauración y b2 el FIR
    por overlap-save. Fila 2: 100·(errores − errores de (a)) / errores de (a) con bandas de ±2 errores
    estándar de la diferencia apareada (`pares`), sólo donde (a) tiene al menos `minimo_errores`; el eje
    se recorta a ±40 %.
    """
    snr = np.asarray(datos["snr"])
    limite = 1 / (datos["tramas"] * datos["simbolos_por_trama"])
    b0 = dict(color="#8a6d1d", linestyle="--", linewidth=1.5, marker="^", markersize=4)
    b1r = dict(color="#7b3fb5", linestyle="-", linewidth=1.5, marker="o", markersize=4)
    b2 = dict(color="#00a0c6", linestyle="-.", linewidth=1.5, marker="P", markersize=4)
    series = (("AWGN_sin", "AWGN (canal plano)", dict(color=GRIS_REFERENCIA, linewidth=1.4)),
              ("{c}_bloque_genie", "MMSE con H conocido", dict(color="#555555", linestyle=":", linewidth=1.6)),
              ("{c}_sin", "Sin ecualizar", dict(color=SERIES[1]["color"], linestyle="--", linewidth=1.4,
                                                marker="o", markersize=3)),
              ("{c}_nlms", "NLMS", dict(color=SERIES[0]["color"], linestyle="-", linewidth=1.4, marker="s",
                                        markersize=3)),
              ("{c}_cp", "FDE-MMSE (a): con prefijo, N_cp = 8", dict(color=SERIES[2]["color"], linestyle="-",
                                                                   linewidth=2.2, marker="D", markersize=3)),
              ("{c}_bloque", "(b0): sin prefijo, sin tratar la ISI", b0),
              ("{c}_cancelacion_restauracion", "(b1r): cancelación + restauración", b1r),
              ("{c}_overlap_save", "(b2): FIR por overlap-save", b2))
    relativas = (("bloque", "b0", b0), ("cancelacion_restauracion", "b1r", b1r), ("overlap_save", "b2", b2))
    for ax, canal in zip(ejes[0], canales):
        for clave, etiqueta, estilo in series:
            serie = np.asarray(datos[clave.format(c=canal)], dtype=float)
            ax.plot(snr[serie > 0], serie[serie > 0], label=etiqueta, **estilo)
        ax.axhline(limite, color=GRIS_REFERENCIA, linestyle=":", linewidth=0.8)
        ax.set_yscale("log")
        ax.set_ylim(1e-5, 1)
        ax.set_title(f"Canal {canal}")
    for ax, canal in zip(ejes[1], canales):
        base = np.asarray(datos[f"{canal}_cp_errores"], dtype=float)
        suficiente = base >= minimo_errores
        ax.axhline(0, color="#555555", linewidth=1.0)
        for receptor, _, estilo in relativas:
            dif, error = np.asarray(datos["pares"][f"{canal}|{receptor}|cp"], dtype=float).T
            pct, banda = 100 * dif[suficiente] / base[suficiente], 200 * error[suficiente] / base[suficiente]
            ax.plot(snr[suficiente], pct, **estilo)
            ax.fill_between(snr[suficiente], pct - banda, pct + banda, color=estilo["color"], alpha=0.15,
                            linewidth=0)
        ax.set_xlabel("SNR [dB]")
        ax.set_ylim(-40, 40)                                       # b2 en C4 (hasta +600 %) sale del cuadro
    for ax in ejes.ravel():
        ax.set_xlim(snr.min() - 0.5, snr.max() + 0.5)
    ejes[0][0].set_ylabel("SER")
    ejes[1][0].set_ylabel("Errores respecto de (a) [%]\n(banda: ±2 e.e.)")
    ejes[0][0].figure.legend(*ejes[0][0].get_legend_handles_labels(), loc="lower center",
                             bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False)


# ---- Estimación por dechirp e inicialización del NLMS (issue #10) --------------------------

ESTIMADORES_DECHIRP = (
    ("dechirp", "Dechirp (5 retardos)", {"color": "#2a6fd6", "linestyle": "-", "linewidth": 2.4, "marker": "o"}),
    ("dechirp_pares", "Dechirp, sólo muestras pares", {"color": "#2a6fd6", "linestyle": ":", "linewidth": 1.4}),
    ("ls_coef", "LS con 9 coeficientes (FDE)", {"color": "#17a97b", "linestyle": "-.", "linewidth": 1.8, "marker": "D"}),
    ("ls_bin", "LS por bin (FDE)", {"color": "#b0436e", "linestyle": "--", "linewidth": 1.6, "marker": "v"}),
    ("lms", "Identificación con LMS", {"color": "#ec6a35", "linestyle": "--", "linewidth": 1.6, "marker": "s"}),
)


def error_de_estimacion(ejes, datos, canales=("C1", "C2", "C3")):
    """Error de Ĥ en la banda útil [dB, relativo a |H|²] vs SNR, un panel por canal, con la teoría del dechirp."""
    snr = np.asarray(datos["snr"])
    for ax, canal in zip(ejes, canales):
        for clave, nombre, trazo in ESTIMADORES_DECHIRP:
            ax.plot(snr, datos[canal][clave], label=nombre, markersize=3, **trazo)
        ax.plot(snr, datos["teoria_dechirp"], color="#555555", linestyle=":", linewidth=1.0, label="Teoría del dechirp")
        ax.set_title(f"Canal {canal}")
        ax.set_xlabel("SNR [dB]")
    ejes[0].set_ylabel("Error de Ĥ [dB]")
    ejes[0].figure.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                          ncol=3, frameon=False)


def aprendizaje_inicializado(ejes, datos, canal="C1", muestras_simbolo=config.LORA_MUESTRAS_SIMBOLO):
    """MSE del NLMS en el preámbulo (promedio de un símbolo) desde ceros y con w₀ por dechirp; un panel por SNR."""
    for ax, (snr, por_snr) in zip(ejes, datos.items()):
        curvas = por_snr[canal]["curva_db"]
        n = (muestras_simbolo - 1 + por_snr["paso_muestras"] * np.arange(len(curvas["ceros"]))) / muestras_simbolo
        ax.plot(n, curvas["ceros"], label="NLMS desde ceros", **SERIES[1])
        ax.plot(n, curvas["ini"], label="NLMS con w₀ por dechirp", **SERIES[0])
        ax.axhline(por_snr[canal]["regimen_db"], color=GRIS_REFERENCIA, linestyle=":", linewidth=1.0)
        ax.set_title(f"Canal {canal}, SNR = {float(snr):g} dB")
        ax.set_xlabel("Tiempo [upchirps del preámbulo]")
    ejes[0].set_ylabel("MSE (ventana de un símbolo) [dB]")
    ejes[0].figure.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                          ncol=2, frameon=False)


def curvas_ser_dechirp(ejes, datos, canales=("AWGN", "C1", "C2", "C3")):
    """SER vs SNR: sin ecualizar, NLMS desde ceros, NLMS inicializado y w₀ sin adaptar, un panel por canal."""
    snr = np.asarray(datos["snr"])
    limite = 1 / (datos["tramas"] * datos["simbolos_por_trama"])
    series = (("sin", "Sin ecualizar", {"color": SERIES[1]["color"], "linestyle": "--", "linewidth": 1.4, "marker": "o"}),
              ("nlms0", "NLMS desde ceros", {"color": SERIES[0]["color"], "linestyle": "-", "linewidth": 1.6, "marker": "s"}),
              ("nlms_ini", "NLMS inicializado", {"color": "#7b3fa0", "linestyle": "-", "linewidth": 1.6, "marker": "o"}),
              ("w0", "w₀ sin adaptar", {"color": "#8c5a2b", "linestyle": "-.", "linewidth": 1.6, "marker": "v"}))
    for ax, canal in zip(ejes, canales):
        for clave, nombre, trazo in series:
            serie = np.asarray(datos[f"{canal}_{clave}"], dtype=float)
            ax.plot(snr[serie > 0], serie[serie > 0], label=nombre, markersize=3, **trazo)
        ax.axhline(limite, color=GRIS_REFERENCIA, linestyle=":", linewidth=0.8)
        ax.set_yscale("log")
        ax.set_ylim(2e-5, 1)
        ax.set_xlim(snr.min() - 0.5, snr.max() + 0.5)
        ax.set_xticks(np.arange(np.ceil(snr.min() / 2) * 2, snr.max() + 1, 4))
        ax.set_title("AWGN" if canal == "AWGN" else f"Canal {canal}")
        ax.set_xlabel("SNR [dB]")
    ejes[0].set_ylabel("SER")
    ejes[0].figure.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", bbox_to_anchor=(0.5, 1.0),
                          ncol=4, frameon=False)
