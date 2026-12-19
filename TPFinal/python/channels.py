"""Modelo del canal: multitrayecto, AWGN referida a BW y deterioros de sincronización.

Canales de prueba (anteproyecto, sección 6.4). Los coeficientes están en
muestras a fs = 50 kS/s (OS = 2): un período T = 1/BW de Vangelista son dos
muestras, así que los trayectos van separados de a dos coeficientes. Todos
tienen energía unitaria, de modo que la potencia media de la señal no cambia
al atravesarlos.

Port a C: `channel_emu.c` (issue #20) usa estos mismos coeficientes,
exportados como vectores de prueba (#15).
"""
import numpy as np
from scipy import signal, special

import config


def normalizar(h):
    """Escala los coeficientes a energía unitaria."""
    h = np.asarray(h, dtype=complex)
    return h / np.linalg.norm(h)


def _solo_lectura(h):
    h.setflags(write=False)
    return h


CANALES = {
    "C1": _solo_lectura(normalizar([np.sqrt(0.8), 0, np.sqrt(0.2)])),           # Vangelista
    "C2": _solo_lectura(normalizar([0.8, 0, 0.5 * np.exp(1j * np.pi / 3),        # tres trayectos,
                                    0, 0.3 * np.exp(-1j * np.pi / 4)])),         # nulo en la banda
    "C3": _solo_lectura(normalizar([np.sqrt(0.2), 0, np.sqrt(0.8)])),           # fase no mínima
}

C4_TRAYECTOS = 5
C4_TAU = 2.0        # en trayectos: el último queda 8,7 dB debajo del primero. El anteproyecto
                    # no fija τ; con 5 trayectos a 1 chip el eco más largo dura 4 chips,
                    # dentro de lo que cubre el NLMS (L = 16 a T/2: 8 chips).


def canal_c4(rng, n_trayectos=C4_TRAYECTOS, tau=C4_TAU, separacion=config.LORA_OS):
    """C4: trayectos separados 1 chip, potencias ∝ e^(-k/τ) y fases aleatorias.

    Cada llamada es una realización: para curvas promediadas por Monte Carlo
    se llama con el mismo generador una vez por trama.
    """
    k = np.arange(n_trayectos)
    trayectos = np.exp(-k / (2 * tau)) * np.exp(2j * np.pi * rng.uniform(size=n_trayectos))
    h = np.zeros((n_trayectos - 1) * separacion + 1, dtype=complex)
    h[::separacion] = trayectos
    return normalizar(h)


def aplicar_canal(x, h):
    """FIR causal y[n] = Σ h_k x[n-k], del mismo largo que la entrada (como el emulador en C).

    Con `x` de forma (..., largo) filtra cada trama por separado.
    """
    x = np.asarray(x, dtype=complex)
    return signal.lfilter(np.asarray(h, dtype=complex), [1.0], x, axis=-1)


def respuesta_en_frecuencia(h, n_puntos=4001, fs=config.LORA_FS_HZ):
    """H(f) en n_puntos equiespaciados de -fs/2 a fs/2 (con 4001 puntos, cada 12,5 Hz)."""
    f = np.linspace(-fs / 2, fs / 2, n_puntos)
    k = np.arange(len(h))
    return f, np.exp(-2j * np.pi * np.outer(f, k) / fs) @ np.asarray(h)


def aplicar_canal_variante(x, h, rng, muestras_coherencia):
    """Canal de variación lenta: cada coeficiente es un proceso de Gauss-Markov.

        h_k[n] = ρ·h_k[n-1] + √(1-ρ²)·|h_k|·w_k[n],   ρ = e^(-1/N),   h_k[0] = h_k

    con w ~ CN(0, 1) y N = `muestras_coherencia`. Arranca en el canal dado, se
    decorrela con constante de tiempo de N muestras y cada coeficiente conserva
    su potencia media |h_k|². Con N = inf es el canal estático.

    Devuelve la salida y los coeficientes de cada instante, de forma (largo, K).
    """
    x = np.asarray(x, dtype=complex)
    h = np.asarray(h, dtype=complex)
    n, k = x.size, h.size
    if np.isinf(muestras_coherencia):
        h_t = np.tile(h, (n, 1))
    else:
        rho = np.exp(-1 / muestras_coherencia)
        innovacion = (rng.standard_normal((n, k)) + 1j * rng.standard_normal((n, k))) / np.sqrt(2)
        innovacion *= np.sqrt(1 - rho**2) * np.abs(h)
        innovacion[0] = 0                                # h_t[0] = h: lo pone el estado inicial
        h_t, _ = signal.lfilter([1.0], [1.0, -rho], innovacion, axis=0, zi=h[None, :])

    retardadas = np.zeros((n, k), dtype=complex)       # retardadas[n, j] = x[n - j]
    for j in range(k):
        retardadas[j:, j] = x[: n - j]
    return np.sum(h_t * retardadas, axis=1), h_t


# ---- Ruido -------------------------------------------------------------------

def awgn(forma, snr_db, rng, os=config.LORA_OS, potencia_senal=1.0):
    """Ruido complejo blanco en todo fs con la SNR referida a BW.

    SNR = P_señal / (N0·BW) y el ruido ocupa fs = OS·BW, así que su varianza
    total es OS veces la de la banda útil: σ² = OS·P_señal / SNR.
    """
    sigma2 = os * potencia_senal / 10 ** (snr_db / 10)
    return np.sqrt(sigma2 / 2) * (rng.standard_normal(forma) + 1j * rng.standard_normal(forma))


def agregar_awgn(x, snr_db, rng, os=config.LORA_OS, potencia_senal=None):
    """Suma AWGN referida a BW.

    Sin `potencia_senal` la estima como la potencia media de `x`, como el
    trabajo previo y como lo va a hacer el receptor (anteproyecto, sección
    5.2). Si `x` tiene silencio alrededor de la trama, la estimación queda
    baja: en ese caso conviene pasar la potencia (1 para los chirps).
    """
    x = np.asarray(x)
    if potencia_senal is None:
        potencia_senal = np.mean(np.abs(x) ** 2)
    return x + awgn(x.shape, snr_db, rng, os, potencia_senal)


# ---- Sincronismo: STO, CFO y SFO -----------------------------------------------

_MEDIO_ANCHO = 32       # coeficientes del sinc a cada lado del instante pedido
_BETA_KAISER = 8.6      # ≈86 dB de atenuación: error < 1e-3 para lo que cae en la banda útil


def _interpolar(x, instantes):
    """Evalúa la señal en instantes fraccionarios con un sinc enventanado (Kaiser).

    Fuera de [0, len(x)) la señal vale cero.
    """
    base = np.floor(instantes).astype(np.int64)
    fraccion = instantes - base
    y = np.zeros(instantes.shape, dtype=complex)
    for j in range(-_MEDIO_ANCHO + 1, _MEDIO_ANCHO + 1):
        indice = base + j
        distancia = fraccion - j                         # instante - indice
        u = np.clip(distancia / _MEDIO_ANCHO, -1, 1)
        peso = np.sinc(distancia) * special.i0(_BETA_KAISER * np.sqrt(1 - u * u)) / special.i0(_BETA_KAISER)
        valido = (indice >= 0) & (indice < x.size)
        y[valido] += peso[valido] * x[indice[valido]]
    return y


def deteriorar_sincronismo(x, sto_muestras=0.0, cfo_hz=0.0, sfo_ppm=0.0, fs=config.LORA_FS_HZ):
    """Lo que ve un receptor con otro reloj: desfasaje, corrimiento de frecuencia y deriva.

    - STO: la señal llega `sto_muestras` después (puede ser fraccionario).
    - SFO: el reloj del receptor es (1 + ε) veces más rápido que el del
      transmisor, con ε = sfo_ppm·1e-6: su muestra m cae en el instante
      m / (1 + ε) del transmisor.
    - CFO: rota la fase cfo_hz·m/fs ciclos.

    La salida tiene el mismo largo que la entrada.
    """
    x = np.asarray(x, dtype=complex)
    m = np.arange(x.size)
    instantes = m / (1 + sfo_ppm * 1e-6) - sto_muestras
    if np.allclose(instantes, np.round(instantes)):     # corrimiento entero: copia exacta
        y = np.zeros_like(x)
        origen = np.round(instantes).astype(np.int64)
        valido = (origen >= 0) & (origen < x.size)
        y[valido] = x[origen[valido]]
    else:
        y = _interpolar(x, instantes)
    return y * np.exp(2j * np.pi * cfo_hz / fs * m)


def cfo_por_sfo(sfo_ppm, f_portadora_hz=config.CONV_FIF_HZ):
    """CFO que acompaña a un SFO cuando portadora y muestreo salen del mismo cristal.

    El transmisor sube a f(1 + a) y el receptor baja con f(1 + b): queda
    CFO = f·(a - b) = -f·ε, con ε = b - a el SFO. En el enlace analógico la
    portadora es la IF de 100 kHz: 50 ppm dan 5 Hz.
    """
    return -f_portadora_hz * sfo_ppm * 1e-6
