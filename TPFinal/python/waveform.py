"""Waveform former FSCM: upchirp base y desplazamiento cíclico.

Con M = 2^SF y sobremuestreo OS = fs / BW, el símbolo s es una rotación
cíclica del upchirp base (Ec. 2 del anteproyecto):

    c_s[n] = c_0[(n + s·OS) mod (M·OS)]
    c_0[n] = exp{ j2π [ (n/OS)² / (2M) - (n/OS) / 2 ] }

c_0 barre de -BW/2 a +BW/2 en M·OS muestras con módulo 1, así que cada muestra
tiene potencia unitaria. En C (issue #17) c_0 es una LUT y modular un símbolo
es leerla a partir del índice s·OS: no se calcula ninguna exponencial.
"""
import numpy as np

import config


def upchirp(sf=config.LORA_SF, os=config.LORA_OS):
    """Upchirp base c_0 (símbolo 0): M·OS muestras complejas de módulo 1."""
    m = 1 << sf
    u = np.arange(m * os) / os                      # tiempo en períodos T = 1/BW
    return np.exp(2j * np.pi * (u * u / (2 * m) - u / 2))


def downchirp(sf=config.LORA_SF, os=config.LORA_OS):
    """Conjugado del upchirp base: referencia del dechirp y chirp del SFD."""
    return np.conj(upchirp(sf, os))


def modular(simbolos, sf=config.LORA_SF, os=config.LORA_OS):
    """Una fila de M·OS muestras por símbolo: forma (cantidad, M·OS).

    `.ravel()` da la señal continua que sale del transmisor.
    """
    m = 1 << sf
    simbolos = np.asarray(simbolos, dtype=np.int64)
    if np.any((simbolos < 0) | (simbolos >= m)):
        raise ValueError(f"hay símbolos fuera de [0, {m})")
    largo = m * os
    indices = (np.arange(largo) + simbolos[:, None] * os) % largo
    return upchirp(sf, os)[indices]
