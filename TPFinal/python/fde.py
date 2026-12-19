"""Ecualizador en el dominio de la frecuencia (FDE, sección 3.5).

Savaux y Savelli: los upchirps del preámbulo son idénticos y consecutivos, así
que cada uno hace de prefijo cíclico del siguiente. Con sincronismo ideal y un
canal más corto que un símbolo, la ventana p ≥ 1 del preámbulo cumple

    Y_p[m] = H[m] · X[m] + N_p[m],

con X la DFT del upchirp base (la primera ventana no: la precede silencio).
Con las P = FDE_UPCHIRPS ventanas restantes (Ec. 10):

    Ĥ_LS[m]  = (1/P) Σ_p Y_p[m] / X[m]
    σ̂²       = media en m de Σ_p |Y_p[m] − Ȳ[m]|² / (P − 1)    (el ruido es blanco)
    W_ZF     = 1 / Ĥ
    W_MMSE   = Ĥ* / (|Ĥ|² + σ̂² / |X[m]|²)

σ̂² es la varianza del ruido en cada bin de la FFT (N·σ² por muestra), y el
σ_w²/σ_x² de la Ec. 10 es por bin: σ_x²[m] = |X[m]|², igual para todos los
símbolos porque son desplazamientos cíclicos del upchirp base. Fuera de la
banda útil (|f| ≥ BW/2) el chirp casi no tiene energía y Ĥ es ruido: ZF y MMSE
valen 0 ahí, que es también el filtro antialias del diezmado.

El LS por bin estima M = 128 incógnitas con sólo P = 7 observaciones de cada
una: a la SNR de LoRa (−6 a −10 dB) Ĥ es tan ruidoso que el ZF y aun la MMSE
quedan peor que no ecualizar (issue #9). Pero el canal es corto: con el
prefijo cubriendo su memoria tiene a lo sumo L = FDE_N_CP + 1 coeficientes, y
estimarlos por LS en la banda útil,

    ĥ = argmin Σ_m |Ȳ[m] − X[m] · Σ_k h_k e^(−j2πmk/N)|²,     Ĥ = DFT(ĥ),

promedia M/L ≈ 14 veces más (≈ 11 dB menos de error; `estimar_canal_ls_coeficientes`).
Es la estimación por DFT de OFDM; la pseudoinversa (L × M) se calcula una vez.

Payload, variante (a): prefijo cíclico de FDE_N_CP muestras por símbolo (no
estándar; es la vía de IQCSS, de Almeida et al.). Con él el canal vuelve a ser
un producto por bin. Cuesta N_cp/(N + N_cp) de la tasa y 10·log10(1 + N_cp/N)
dB de Eb/N0. El payload sin prefijo (cancelación de ISI + overlap-save) es #12.

Receptor por bloque (`demodular_bloques`): FFT de N = 256 puntos → × W → los M
bins de la banda útil → IFFT de M puntos (pasabajos ideal + ↓2) → dechirp +
FFT de M puntos, corregido con el bin del preámbulo. La FFT de 256 puntos la
necesita igual el diezmado en frecuencia: el FDE sólo agrega el producto por
bin. Sin ecualizar, W es la máscara de la banda.

Port a C: eq_fde.c (issue #23), validado con tv_fde.h.
"""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

import config
from waveform import downchirp, upchirp

N_FFT = config.FDE_N_FFT
_MITAD = config.LORA_M // 2
BINS_BANDA = np.r_[0:_MITAD, N_FFT - _MITAD:N_FFT]      # m ∈ [−M/2, M/2), en el orden de una FFT de M


def espectro_upchirp():
    """X[m]: la FFT de N puntos del upchirp base (un símbolo a OS muestras por chip)."""
    return np.fft.fft(upchirp())


def banda_util():
    """Máscara de los M bins con |f| < BW/2: el 98 % de la energía del chirp."""
    banda = np.zeros(N_FFT, dtype=bool)
    banda[BINS_BANDA] = True
    return banda


def agregar_prefijo(bloques, n_cp):
    """(..., B, N) bloques → (..., B·(N + n_cp)) señal con las últimas n_cp muestras delante de cada uno."""
    b = np.asarray(bloques)
    con_prefijo = np.concatenate([b[..., b.shape[-1] - n_cp:], b], axis=-1)
    return con_prefijo.reshape(b.shape[:-2] + (-1,))


def quitar_prefijo(senal, n_bloques, n_cp, inicio=0, n=N_FFT):
    """Los `n_bloques` bloques de `n` muestras que siguen a sus prefijos, desde `inicio`."""
    s = np.asarray(senal)[..., inicio: inicio + n_bloques * (n + n_cp)]
    return s.reshape(s.shape[:-1] + (n_bloques, n + n_cp))[..., n_cp:]


def ventanas_preambulo(rx, descartar=1, n_upchirps=config.LORA_PREAMBULO_UPCHIRPS, n=N_FFT):
    """Las ventanas de los upchirps del preámbulo alineado en 0, sin los `descartar` primeros."""
    v = np.asarray(rx)[..., : n_upchirps * n]
    return v.reshape(v.shape[:-1] + (n_upchirps, n))[..., descartar:, :]


@dataclass
class EstimacionCanal:
    h: np.ndarray                       # (..., N): Ĥ
    ruido: np.ndarray                   # (...,): σ̂², varianza del ruido por bin de la FFT
    coeficientes: np.ndarray = None     # (..., L): ĥ, si se estimaron L coeficientes


def _media_y_ruido(ventanas):
    """Ȳ[m] y σ̂²: la media de las P ventanas y su dispersión, promediada en m."""
    y = np.fft.fft(ventanas, axis=-1)
    media = np.mean(y, axis=-2)
    dispersion = np.sum(np.abs(y - media[..., None, :]) ** 2, axis=-2) / (y.shape[-2] - 1)
    return media, np.mean(dispersion, axis=-1)


def estimar_canal_ls(ventanas):
    """Ĥ_LS por bin y σ̂² con las ventanas (..., P, N) del preámbulo que tienen prefijo (Ec. 10)."""
    media, ruido = _media_y_ruido(ventanas)
    return EstimacionCanal(media / espectro_upchirp(), ruido)


@lru_cache(maxsize=None)
def pseudoinversa_ls(largo):
    """(L × M): de Ȳ en la banda útil a los L coeficientes del canal. Fija: en C va precalculada."""
    k = np.arange(largo)
    a = espectro_upchirp()[BINS_BANDA, None] * np.exp(-2j * np.pi * np.outer(BINS_BANDA, k) / N_FFT)
    p = np.linalg.pinv(a)
    p.setflags(write=False)
    return p


def estimar_canal_ls_coeficientes(ventanas, largo=config.FDE_N_CP + 1):
    """Ĥ = DFT(ĥ) con ĥ, los `largo` primeros coeficientes del canal, estimados por LS en la banda útil."""
    media, ruido = _media_y_ruido(ventanas)
    h = media[..., BINS_BANDA] @ pseudoinversa_ls(largo).T
    return EstimacionCanal(respuesta_canal(h), ruido, h)


def respuesta_canal(h):
    """H[m]: la DFT de N puntos del canal, la referencia con el canal conocido (genie)."""
    return np.fft.fft(h, N_FFT, axis=-1)


def ecualizador_zf(h):
    """W_ZF = 1/Ĥ en la banda útil y 0 afuera."""
    h = np.asarray(h)
    w = np.zeros(h.shape, dtype=complex)
    banda = banda_util()
    w[..., banda] = 1 / h[..., banda]
    return w


def ecualizador_mmse(h, ruido):
    """W_MMSE = Ĥ* / (|Ĥ|² + σ̂²/|X[m]|²) en la banda útil y 0 afuera."""
    h = np.asarray(h)
    regularizacion = np.asarray(ruido, dtype=float)[..., None] / np.abs(espectro_upchirp()) ** 2
    w = np.conj(h) / (np.abs(h) ** 2 + regularizacion)
    return np.where(banda_util(), w, 0)


def diezmar(espectro):
    """Los M bins de la banda útil → IFFT de M puntos: pasabajos ideal + ↓OS, un chip por muestra."""
    return np.fft.ifft(np.asarray(espectro)[..., BINS_BANDA], axis=-1) * (config.LORA_M / N_FFT)


def demodular_bloques(bloques, preambulo, w, sf=config.LORA_SF):
    """Símbolos de los bloques (..., S, N) ecualizados con W (..., N), corregidos con el bin del preámbulo.

    `preambulo` son las ventanas (..., P, N) de los upchirps, que pasan por la
    misma cadena: sin ecualizar, el bin del preámbulo absorbe el retardo del
    trayecto principal.
    """
    m = 1 << sf
    abajo = downchirp(sf, 1)
    w = np.asarray(w)[..., None, :]

    def dechirp(b):
        return np.fft.fft(diezmar(np.fft.fft(b, axis=-1) * w) * abajo, axis=-1)

    bin_preambulo = np.argmax(np.sum(np.abs(dechirp(preambulo)) ** 2, axis=-2), axis=-1)
    picos = np.argmax(np.abs(dechirp(bloques)), axis=-1)
    return (picos - bin_preambulo[..., None]) % m
