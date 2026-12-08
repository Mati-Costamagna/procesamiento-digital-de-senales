"""Trama LoRa simplificada: armado en el transmisor y recepción completa.

    | 8 upchirps (preámbulo) | 2,25 downchirps (SFD) | payload: 16 a 32 símbolos |

Igual que el trabajo previo. El transmisor no agrega ruido ni desfasaje antes
de la trama (el notebook sí lo hacía): los deterioros del canal son de #7.
"""
import numpy as np

import config
from demod import dechirp
from sync import alinear_ventana, compensar_sfo, detectar_preambulo
from waveform import downchirp, modular, upchirp


def generar_trama(simbolos, sf=config.LORA_SF, os=config.LORA_OS,
                  n_upchirps=config.LORA_PREAMBULO_UPCHIRPS, sfd_cuartos=config.LORA_SFD_CUARTOS):
    """Preámbulo + SFD + payload como una señal continua de muestras complejas."""
    largo = (1 << sf) * os
    abajo = downchirp(sf, os)
    sfd = np.tile(abajo, sfd_cuartos // 4 + 1)[: sfd_cuartos * largo // 4]
    return np.concatenate([np.tile(upchirp(sf, os), n_upchirps), sfd, modular(simbolos, sf, os).ravel()])


def demodular_trama(senal, n_simbolos, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP,
                    bw_hz=config.LORA_BW_HZ, f_portadora_hz=None):
    """Sincroniza la trama y devuelve los símbolos del payload.

    Devuelve un arreglo vacío si no encuentra el preámbulo o el SFD, o si la
    señal no alcanza para `n_simbolos`. Con `f_portadora_hz` se compensa la
    deriva de reloj (SFO) a partir del CFO; con None (enlace digital, sin
    relojes distintos) no se compensa.
    """
    m = 1 << sf
    largo = m * os
    nada = np.array([], dtype=np.int64)

    inicio = detectar_preambulo(senal, sf, os, zp)
    if inicio < 0:
        return nada
    alineada = alinear_ventana(senal, inicio, sf, os, zp, bw_hz)
    if alineada is None:
        return nada
    idx, cfo_hz, bin_preambulo = alineada
    payload = senal[idx: idx + n_simbolos * largo]
    if payload.size < n_simbolos * largo:
        return nada

    picos, _ = dechirp(payload.reshape(n_simbolos, largo), sf, os, zp)
    simbolos = ((picos - bin_preambulo) / zp) % m          # el CFO corre todos los picos igual
    if f_portadora_hz is not None:
        simbolos = compensar_sfo(simbolos, sf, cfo_hz, f_portadora_hz)
    return np.round(simbolos).astype(np.int64) % m
