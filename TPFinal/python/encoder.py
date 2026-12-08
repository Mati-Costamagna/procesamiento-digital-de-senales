"""Codificador y decodificador bits <-> símbolos FSCM.

Cada bloque de SF bits se lee como un entero en base 2, con el primer bit como
el más significativo (Vangelista; mismo orden que el trabajo previo). No hay
header, CRC, Hamming, whitening, interleaving ni código Gray: es el alcance
del anteproyecto (sección 2.3).

Port a C: `lora_mod.c` (issue #17).
"""
import numpy as np

import config


def codificar(bits, sf=config.LORA_SF):
    """Agrupa los bits de a SF y devuelve un símbolo en [0, 2^SF) por bloque."""
    bits = np.asarray(bits)
    if bits.size % sf != 0:
        raise ValueError(f"la cantidad de bits ({bits.size}) no es múltiplo de SF = {sf}")
    if np.any((bits != 0) & (bits != 1)):
        raise ValueError("los bits sólo pueden valer 0 o 1")
    pesos = 1 << np.arange(sf - 1, -1, -1)          # 2^(SF-1), ..., 2, 1
    return bits.reshape(-1, sf).astype(np.int64) @ pesos


def decodificar(simbolos, sf=config.LORA_SF):
    """Inverso de `codificar`: SF bits por símbolo, el MSB primero."""
    simbolos = np.asarray(simbolos, dtype=np.int64)
    if np.any((simbolos < 0) | (simbolos >= 1 << sf)):
        raise ValueError(f"hay símbolos fuera de [0, {1 << sf})")
    desplazamientos = np.arange(sf - 1, -1, -1)
    return ((simbolos[:, None] >> desplazamientos) & 1).ravel()
