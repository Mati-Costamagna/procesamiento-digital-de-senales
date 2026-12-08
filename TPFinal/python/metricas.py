"""Métricas de desempeño: SER, BER y la SER teórica de FSCM en AWGN."""
import numpy as np
from scipy import integrate, special

import config


def _fraccion_distinta(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape:
        raise ValueError(f"longitudes distintas: {a.shape} y {b.shape}")
    return float(np.mean(a != b))


def ser(simbolos_tx, simbolos_rx):
    """Tasa de error de símbolo."""
    return _fraccion_distinta(simbolos_tx, simbolos_rx)


def ber(bits_tx, bits_rx):
    """Tasa de error de bit."""
    return _fraccion_distinta(bits_tx, bits_rx)


def _ser_teorica(snr_db, m):
    # Señalización M-aria ortogonal con detección no coherente. Normalizando por
    # el ruido, el bin correcto es |√γ + n| (Rice) y los otros M-1 son |n_k|
    # (Rayleigh), con n, n_k ~ CN(0, 1) y γ = Es/N0. Hay error si alguno de los
    # M-1 supera al correcto:
    #   Pe = ∫ f_Rice(r) · [1 - (1 - e^{-r²})^(M-1)] dr
    # Se integra Pe y no 1 - Pc para no perder precisión cuando Pe es chica.
    gamma = m * 10 ** (snr_db / 10)                 # Es/N0 = M · SNR
    a = np.sqrt(gamma)

    def integrando(r):
        rice = 2 * r * np.exp(-(r - a) ** 2) * special.i0e(2 * r * a)
        alguno_supera = -np.expm1((m - 1) * np.log1p(-np.exp(-r * r)))
        return rice * alguno_supera

    pe, _ = integrate.quad(integrando, max(0.0, a - 12), a + 12, points=[a], limit=200)
    return pe


def ser_teorica_awgn(snr_db, sf=config.LORA_SF):
    """SER de FSCM en AWGN con detección por dechirp + DFT.

    FSCM es una modulación ortogonal (Vangelista), así que su SER en AWGN es la
    de la señalización ortogonal no coherente. `snr_db` es la SNR referida a BW
    (por muestra con fs = BW); acepta un escalar o un arreglo.
    """
    m = 1 << sf
    resultado = np.vectorize(_ser_teorica, otypes=[float])(snr_db, m)
    return resultado if resultado.ndim else float(resultado)
