"""Ecualizador adaptativo complejo en configuración de modelado inverso (sección 3.4).

    tx ──> canal ──> (+ ruido) ──> y[n] ──> W(z) ──> ŷ[n] ──(−)──> e[n]
                                          d[n] = tx[n − Δ] ──(+)──┘

Convención de la Ec. 12 y del borrador en C (Código 1 del anteproyecto): el
vector de regresión es x[n] = [y[n], y[n−1], ..., y[n−L+1]]ᵀ y la salida es
ŷ[n] = wᴴ·x[n]. Como FIR, el ecualizador tiene coeficientes conj(w).

    LMS complejo (Ec. 12):  w[n+1] = w[n] + μ · x[n] · e*[n]
    NLMS (Ec. 13):          w[n+1] = w[n] + μ̃ / (δ + ‖x[n]‖²) · x[n] · e*[n]

Todas las funciones aceptan dimensiones adelante, una por realización: el lazo
en n es secuencial, pero cada paso procesa todas las tramas a la vez.

Teoría en la convención de la Ec. 12, verificada en tests/test_equalizer.py:

    desajuste              𝓜 ≈ μ · tr(R) / 2        (medido: 0,75 a 0,9 de eso)
    constante del MSE      τ_mse ≈ 1 / (2 μ λ)      (por modo; la más lenta, con λ_min)
    estabilidad            μ < 2 / tr(R) según la teoría de independencia, pero con
                           la entrada correlacionada a T/2 el MSE diverge desde
                           ≈ 0,75 / tr(R): en la práctica, μ < 1/tr(R) es el borde.

La sección 3.4 da 𝓜 ≈ μ tr(R) y τ ≈ 1/(4μλ_min): son las de Widrow para su
LMS real w ← w + 2μ·e·x, es decir con μ_Widrow = μ/2. Aplicadas tal cual al LMS
de la Ec. 12 se equivocan en un factor 2. El NLMS se comporta como un LMS con
μ = μ̃ / tr(R), porque E{‖x‖²} = tr(R).

Salvedades con el chirp (detalle en la issue #8):
- A T/2 (OS = 2) el chirp ocupa la mitad de la banda de fs, así que la mitad
  de los autovalores de R son casi nulos: sólo los levanta el ruido fuera de
  banda (dispersión ≈ 20 a 10 dB). La dispersión ≈ 1 del anteproyecto vale
  con una muestra por chip.
- El chirp no es estacionario: su frecuencia instantánea recorre la banda. Si
  τ_mse < T_sym el NLMS la sigue, y ‖x[n]‖² sigue a |H(f_inst)|, así que el
  NLMS pondera de más las frecuencias que el canal atenúa y no converge a
  Wiener. Normalizar con la potencia media del preámbulo sí (ver
  `entrenar_con_preambulo`).

Port a C: `eq_nlms.c` (issue #22), validado con `tv_nlms.h`.
"""
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

import config
from channels import respuesta_en_frecuencia
from waveform import downchirp

N_PREAMBULO = config.LORA_PREAMBULO_UPCHIRPS * config.LORA_MUESTRAS_SIMBOLO   # 2048 muestras


def regresores(y, largo=config.EQ_L):
    """Vista de forma (..., N, largo) con [..., n, i] = y[n − i]; antes del inicio, ceros."""
    y = np.asarray(y)
    previo = np.zeros(y.shape[:-1] + (largo - 1,), dtype=y.dtype)
    return sliding_window_view(np.concatenate([previo, y], axis=-1), largo, axis=-1)[..., ::-1]


def senal_deseada(x, retardo=config.EQ_DELTA):
    """d[n] = x[n − Δ], con ceros en las primeras Δ muestras."""
    x = np.asarray(x)
    d = np.zeros(x.shape, dtype=np.result_type(x.dtype, np.complex64))
    d[..., retardo:] = x[..., : x.shape[-1] - retardo]
    return d


def filtrar(y, w):
    """Ecualizador con los coeficientes congelados: ŷ[n] = wᴴ·x[n]."""
    w = np.asarray(w)
    return np.einsum("...ni,...i->...n", regresores(y, w.shape[-1]), np.conj(w))


def respuesta(w, n_puntos=4001, fs=config.LORA_FS_HZ):
    """W(f) del ecualizador (el FIR de coeficientes conj(w)), de −fs/2 a fs/2."""
    return respuesta_en_frecuencia(np.conj(np.asarray(w)), n_puntos, fs)


# ---- Algoritmos adaptivos ------------------------------------------------------------

@dataclass
class Adaptacion:
    w: np.ndarray           # coeficientes al terminar, forma (..., L)
    salida: np.ndarray      # ŷ[n] = w[n]ᴴ·x[n], con los coeficientes de antes de actualizar
    error: np.ndarray       # e[n] = d[n] − ŷ[n]


def _adaptar(y, d, largo, w0, paso, dtipo):
    y = np.asarray(y, dtype=dtipo)
    d = np.broadcast_to(np.asarray(d, dtype=dtipo), y.shape)     # una deseada para todas las realizaciones
    x = regresores(y, largo)
    w = np.zeros(y.shape[:-1] + (largo,), dtype=dtipo)
    if w0 is not None:
        w[...] = w0
    salida = np.empty_like(y)
    for n in range(y.shape[-1]):
        xn = x[..., n, :]
        salida[..., n] = np.einsum("...i,...i->...", np.conj(w), xn)
        error = d[..., n] - salida[..., n]
        w += (paso(xn) * np.conj(error))[..., None] * xn
    return Adaptacion(w, salida, d - salida)


def lms(y, d, mu, largo=config.EQ_L, w0=None, dtipo=np.complex128):
    """LMS complejo de la Ec. 12 con paso fijo μ (estable si μ < 2 / tr(R))."""
    return _adaptar(y, d, largo, w0, lambda xn: mu, dtipo)


def nlms(y, d, mu=config.EQ_MU, largo=config.EQ_L, reg=config.EQ_REG, w0=None, dtipo=np.complex128):
    """NLMS de la Ec. 13: paso μ̃ / (δ + ‖x[n]‖²), con 0 < μ̃ < 2.

    Con `dtipo=np.complex64` todas las cuentas son en precisión simple, como
    en el MCU: sirve para medir cuánto se aparta el port a C.
    """
    def paso(xn):
        return mu / (reg + np.sum(xn.real * xn.real + xn.imag * xn.imag, axis=-1))
    return _adaptar(y, d, largo, w0, paso, dtipo)


def entrenar_con_preambulo(rx, tx, n_entrenamiento=N_PREAMBULO, mu=config.EQ_MU, largo=config.EQ_L,
                           retardo=config.EQ_DELTA, reg=config.EQ_REG, normalizacion="instantanea", w0=None):
    """Ecualizador entrenado con las primeras muestras de la trama (los 8 upchirps del preámbulo).

    Supone sincronismo ideal: rx[0] y tx[0] son el comienzo de la trama. Los
    coeficientes que devuelve (`.w`) se congelan para el payload con `filtrar`.

    - normalizacion="instantanea": NLMS de la Ec. 13 (el de la sección 7).
    - normalizacion="bloque": LMS con μ = μ̃ / (δ + L·P̂), con P̂ la potencia
      media del tramo de entrenamiento. Con chirps llega a Wiener; el NLMS no,
      porque ‖x[n]‖² sigue a |H(f_inst)| y pondera de más lo que el canal atenúa.

    `w0` son los coeficientes iniciales (por defecto, ceros): `canal_dechirp`
    los calcula con el canal estimado por dechirp (issue #10).
    """
    rx, tx = np.asarray(rx), np.asarray(tx)
    y = rx[..., :n_entrenamiento]
    d = senal_deseada(tx[..., :n_entrenamiento], retardo)
    if normalizacion == "instantanea":
        return nlms(y, d, mu, largo, reg, w0=w0)
    if normalizacion == "bloque":
        traza = largo * np.mean(np.abs(y) ** 2, axis=-1)
        return _adaptar(y, d, largo, w0, lambda xn: mu / (reg + traza), np.complex128)
    raise ValueError(f"normalizacion desconocida: {normalizacion}")


# ---- Solución de Wiener y teoría ---------------------------------------------------------

@dataclass
class Wiener:
    R: np.ndarray           # E{x xᴴ}
    p: np.ndarray           # E{x d*}
    w: np.ndarray           # w_o = R⁻¹ p
    j_min: float            # σ_d² − pᴴ w_o: el MSE de w_o


def wiener(y, d, largo=config.EQ_L, desde=0):
    """Solución de Wiener con R y p estimados sobre los datos (todas las realizaciones, n ≥ desde)."""
    x = regresores(np.asarray(y, dtype=complex), largo)[..., desde:, :].reshape(-1, largo)
    d = np.asarray(d, dtype=complex)[..., desde:].reshape(-1)
    R = x.T @ x.conj() / d.size
    p = x.T @ d.conj() / d.size
    w = np.linalg.solve(R, p)
    return Wiener(R, p, w, float(np.mean(np.abs(d) ** 2) - np.real(np.vdot(p, w))))


@dataclass
class TeoriaLMS:
    autovalores: np.ndarray     # de R, de menor a mayor
    dispersion: float           # λ_max / λ_min
    mu_max: float               # cota de la teoría de independencia: 2 / tr(R) (optimista a T/2)
    desajuste: float            # μ·tr(R) / 2
    tau_mse: float              # 1 / (2 μ λ_min), en muestras: el modo más lento


def teoria_lms(R, mu):
    """Predicciones de la teoría del LMS complejo (Ec. 12) para la matriz R y el paso μ."""
    lam = np.linalg.eigvalsh(R)
    traza = float(np.sum(lam))
    return TeoriaLMS(lam, float(lam[-1] / lam[0]), 2 / traza, mu * traza / 2, 1 / (2 * mu * lam[0]))


def mu_equivalente_nlms(mu_normalizado, R, reg=0.0):
    """Paso del LMS que equivale en media al NLMS: μ̃ / (δ + tr(R))."""
    return mu_normalizado / (reg + np.trace(R).real)


# ---- Criterio para desactivar el ecualizador ----------------------------------------------

def snr_preambulo(ventanas, vecinos=4):
    """SNR referida a BW estimada con los upchirps del preámbulo, en dB.

    `ventanas` tiene forma (..., P, M): los P upchirps alineados, a una muestra
    por chip (OS = 1, como quedan tras el FIR y el diezmado). Se promedia
    S[k] = |FFT(ventana · downchirp)|² / M sobre los P upchirps. Cada bin de
    ruido aporta σ², la potencia del ruido en BW; la señal pone P·M en el bin
    del preámbulo y en sus ecos, a ±`vecinos` bins (un eco a k chips cae k bins
    más abajo). Entonces

        SNR = (Σ_señal S − (2·vecinos + 1)·σ²) / (M·σ²),

    con σ² la media de los otros bins. Promediar 8 upchirps da ≈ ±1 dB a −14 dB.
    """
    v = np.asarray(ventanas)
    m = v.shape[-1]
    s = np.mean(np.abs(np.fft.fft(v * downchirp(int(np.log2(m)), 1), axis=-1)) ** 2, axis=-2) / m
    pico = np.argmax(s, axis=-1)
    indices = (pico[..., None] + np.arange(-vecinos, vecinos + 1)) % m
    en_senal = np.take_along_axis(s, indices, axis=-1).sum(axis=-1)
    n_senal = 2 * vecinos + 1
    ruido = (s.sum(axis=-1) - en_senal) / (m - n_senal)
    snr = (en_senal - n_senal * ruido) / (m * ruido)
    return 10 * np.log10(np.maximum(snr, 1e-6))


def usar_ecualizador(snr_estimada_db, umbral_db=config.EQ_SNR_MIN_DB):
    """True si conviene ecualizar: con SNR más baja el entrenamiento da coeficientes ruidosos."""
    usar = np.asarray(snr_estimada_db) >= umbral_db
    return bool(usar) if usar.ndim == 0 else usar
