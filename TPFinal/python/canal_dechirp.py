"""Estimación de canal por dechirp del preámbulo e inicialización del NLMS (sección 3.6, issue #10).

En el preámbulo (a⁻ = a = 0) los upchirps son idénticos y consecutivos, así
que cada ventana p ≥ 1 es una convolución cíclica del upchirp base c₀ con el
canal. La DFT del dechirp (Ec. 4: R̃ = FFT(r · c₀*)) vale M·α₀ en el bin 0 y
M·α̃ᵢ en los bins −kᵢ mod M, con α̃ᵢ = αᵢ·c₀[M − kᵢ]. Por lo tanto

    α̂ᵢ = R̃[−kᵢ] / (M · c₀[M − kᵢ])

para cada retardo de eco kᵢ en chips. Como c₀ tiene autocorrelación cíclica
perfecta (es una secuencia CAZAC), es lo mismo que correlacionar la ventana
con c₀ en todos los retardos: un estimador del canal que sale de la FFT que el
demodulador calcula igual. Con M = 128 chips y P = 7 ventanas, cada α̂ᵢ tiene
varianza σ_c² / (M·P), con σ_c² = 1/SNR la varianza del ruido por chip.

**Tratamiento de OS = 2.** La fórmula vive a un chip por muestra: los kᵢ son
enteros. Se diezma la ventana a T (pasabajos ideal en la FFT de 256 puntos y
↓2, como `fde.diezmar`) y se estima el canal *equivalente a T*: α̂ₖ,
k = 0..M−1, cuya DFT de M puntos es Ĥ en los M bins de la banda útil.

- Ecos a un número entero de chips (C1–C3: retardos pares en muestras): el
  canal a T es ralo, con α̂ₖ = h₂ₖ. Soporte: los primeros `N_CHIPS` = FDE_N_CP/OS + 1
  = 5 retardos (4 chips = 8 muestras, lo mismo que cubre el prefijo del FDE);
  el resto de los α̂ₖ es sólo ruido y se descarta.
- Ecos a medio chip (C4 con `separacion=1`): el canal a T es el canal
  muestreado a T tras el pasabajos ideal, y un eco a medio chip se reparte
  como un sinc (cola ∝ 1/k) por todos los α̂ₖ. Quedarse con 5 retardos pierde
  esa cola (error ≈ −9 dB aun sin ruido); con todos los retardos (`n_chips=None`)
  se recupera Ĥ pero sin la reducción de ruido de la estimación acotada, que
  queda igual a la LS por bin. El estimador no es ralo, y las cuentas con un
  eco por pico no valen: hay que leer α̂ como la respuesta al impulso a T.
- Diezmado `"pares"`: tomar sólo las muestras pares, sin filtrar, es exacto con
  C1–C3 (los ecos pares no se mezclan) pero deja pasar el doble de ruido (3 dB
  peor) y confunde los ecos impares. Por eso la opción por defecto es el pasabajos.

El resultado no es exacto ni siquiera sin ruido (−21 a −31 dB en C1–C3): el
upchirp a OS = 2 no es de banda limitada, y la ventana diezmada difiere de c₀
en el borde de la banda. Es un piso muy por debajo del error por ruido a las
SNR de LoRa.

**Inicialización del NLMS.** Con Ĥ y σ̂² se arma el filtro de Wiener de L = EQ_L
coeficientes y retardo Δ = EQ_DELTA para el modelo estacionario del preámbulo
(`inverso_wiener`): R y p salen de los espectros de potencia

    S_y[m] = |H[m]·X[m]|² + N·σ²,      S_yd[m] = H[m]·|X[m]|²

con X la DFT de N = 256 puntos del upchirp base, R[i,j] = r_y[j − i] y
p[i] = r_yd[Δ − i], con r(l) = IFFT(S)[l] / N. En la convención del NLMS
(ŷ = wᴴ·x) w = R⁻¹ p. Sirve para cualquier Ĥ (por dechirp, LS o LMS).
"""
from dataclasses import dataclass

import numpy as np

import config
import fde
from equalizer import N_PREAMBULO, nlms
from waveform import upchirp

M = config.LORA_M
N = config.FDE_N_FFT
N_CHIPS = config.FDE_N_CP // config.LORA_OS + 1          # 5 retardos: 0..4 chips = 0..8 muestras
LMS_MU = 0.01                                            # μ̃ de la identificación de planta: el mejor a −8 dB (ver README)


@dataclass
class EstimacionDechirp:
    alfa: np.ndarray            # (..., M): α̂ₖ de todos los retardos a T, antes de acotar el soporte
    coeficientes: np.ndarray    # (..., n_chips): los α̂ₖ que se conservan (o los M, si n_chips es None)
    h: np.ndarray               # (..., N): Ĥ en la grilla de la FFT de 256 puntos (0 fuera de la banda útil)
    ruido: np.ndarray           # (...,): σ̂², varianza del ruido por muestra a T/2


def a_chips(ventanas, diezmado="pasabajos"):
    """Ventanas (..., P, N) a T/2 → (..., P, M) a un chip por muestra."""
    ventanas = np.asarray(ventanas)
    if diezmado == "pasabajos":
        return fde.diezmar(np.fft.fft(ventanas, axis=-1))
    if diezmado == "pares":
        return ventanas[..., :: config.LORA_OS]
    raise ValueError(f"diezmado desconocido: {diezmado}")


def dechirp_alfa(chips):
    """α̂ₖ = R̃[−k] / (M·c₀[M−k]) de cada ventana (..., P, M): una fila de M retardos por ventana."""
    c0 = upchirp(config.LORA_SF, 1)
    r = np.fft.fft(chips * np.conj(c0), axis=-1)
    k = np.arange(M)
    return r[..., (-k) % M] / (M * c0[(M - k) % M])


def estimar_canal_dechirp(ventanas, n_chips=N_CHIPS, diezmado="pasabajos"):
    """Canal por dechirp con las ventanas (..., P, N) del preámbulo que tienen prefijo (`fde.ventanas_preambulo`).

    Promedia las P ventanas, conserva los primeros `n_chips` retardos (todos con
    `None`) y estima σ̂² con la dispersión entre ventanas, como `fde.estimar_canal_ls`.
    """
    por_ventana = dechirp_alfa(a_chips(ventanas, diezmado))
    p = por_ventana.shape[-2]
    alfa = np.mean(por_ventana, axis=-2)
    dispersion = np.sum(np.abs(por_ventana - alfa[..., None, :]) ** 2, axis=-2) / (p - 1)
    sigma_chip = M * np.mean(dispersion, axis=-1)                   # σ_c²: cada α̂ₖ tiene σ_c² / M
    ruido = sigma_chip * (config.LORA_OS if diezmado == "pasabajos" else 1)
    conservados = alfa if n_chips is None else alfa[..., :n_chips]
    soporte = np.zeros(alfa.shape, dtype=complex)
    soporte[..., : conservados.shape[-1]] = conservados
    h = np.zeros(alfa.shape[:-1] + (N,), dtype=complex)
    h[..., fde.BINS_BANDA] = np.fft.fft(soporte, axis=-1)
    return EstimacionDechirp(alfa, conservados, h, ruido)


def varianza_teorica(snr_db, n_chips=N_CHIPS, n_ventanas=config.FDE_UPCHIRPS):
    """Error cuadrático medio de Ĥ en la banda útil (por la ley de Parseval): n_chips·σ_c² / (M·P)."""
    return n_chips * 10 ** (-np.asarray(snr_db) / 10) / (M * n_ventanas)


def identificar_planta_lms(rx, tx, largo=config.FDE_N_CP + 1, mu=LMS_MU, n_entrenamiento=N_PREAMBULO):
    """Identificación de planta con NLMS: entrada = preámbulo conocido, deseada = lo recibido.

    Es la configuración de identificación de la cátedra (el filtro adaptativo
    en paralelo con el canal): y[n] = Σ hₖ·x[n−k] = wᴴ·x con w = conj(h). Los
    coeficientes son los de un FIR a T/2 de `largo` coeficientes. Devuelve la
    estimación con Ĥ en la grilla de la FFT de 256 puntos, en banda útil.
    """
    rx = np.asarray(rx)
    tx = np.broadcast_to(np.asarray(tx), rx.shape)
    adaptado = nlms(tx[..., :n_entrenamiento], rx[..., :n_entrenamiento], mu=mu, largo=largo)
    h = np.conj(adaptado.w)
    return fde.EstimacionCanal(fde.respuesta_canal(h) * fde.banda_util(), np.mean(np.abs(adaptado.error[..., -N:]) ** 2, axis=-1), h)


def error_estimacion_db(h_estimada, h_real):
    """Error de Ĥ en la banda útil, normalizado por la potencia de H, en dB (promedio sobre realizaciones)."""
    banda = fde.banda_util()
    real = fde.respuesta_canal(np.asarray(h_real))[banda]
    error = np.mean(np.abs(np.asarray(h_estimada)[..., banda] - real) ** 2)
    return float(10 * np.log10(error / np.mean(np.abs(real) ** 2)))


# ---- Inverso de Wiener a partir de Ĥ ------------------------------------------------------

def inverso_wiener(h, ruido, largo=config.EQ_L, retardo=config.EQ_DELTA):
    """w (convención ŷ = wᴴ·x) del Wiener con retardo Δ para el canal Ĥ (..., N) y σ² por muestra `ruido`."""
    h = np.asarray(h)
    x2 = np.abs(fde.espectro_upchirp()) ** 2
    ruido = np.asarray(ruido, dtype=float)[..., None]
    r_y = np.fft.ifft(np.abs(h) ** 2 * x2 + N * ruido, axis=-1) / N
    r_yd = np.fft.ifft(h * x2, axis=-1) / N
    i = np.arange(largo)
    R = r_y[..., (i[None, :] - i[:, None]) % N]
    p = r_yd[..., (retardo - i) % N]
    return np.linalg.solve(R, p[..., None])[..., 0]


def inicializacion_dechirp(rx, n_chips=N_CHIPS, largo=config.EQ_L, retardo=config.EQ_DELTA):
    """w₀ del NLMS a partir del preámbulo recibido: dechirp → Ĥ, σ̂² → inverso de Wiener."""
    estimacion = estimar_canal_dechirp(fde.ventanas_preambulo(rx), n_chips)
    return inverso_wiener(estimacion.h, estimacion.ruido, largo, retardo)
