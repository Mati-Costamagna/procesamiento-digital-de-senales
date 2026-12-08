"""Sincronización de trama: detección de preámbulo, alineación con el SFD y CFO/SFO.

Port del algoritmo del trabajo previo (basado en Xu et al.). Recorre la señal
en ventanas de un símbolo (M·OS muestras). En unidades de bin de símbolo, con
la ventana corrida e muestras respecto del borde de un chirp y un CFO de c
bins, el dechirp da:

    upchirp:   pico en  e/OS + c
    downchirp: pico en -e/OS + c

El CFO corre los dos picos en el mismo sentido y el desfasaje en sentidos
opuestos. La detección deja el pico del upchirp en cero (e = -c·OS); el
downchirp del SFD mide entonces 2c, y de ahí sale la corrección temporal.

Cambios respecto del notebook: los parámetros son explícitos (el notebook
usaba variables globales), las correcciones temporales escalan con OS (el
notebook suponía OS = 2) y se informa con None cuando no hay SFD.

Port a C: `sync.c` (issue #19).
"""
import numpy as np

import config
from demod import dechirp


def _con_signo(pico, bins):
    """Lleva un bin de [0, bins) a [-bins/2, bins/2)."""
    return pico - bins if pico > bins / 2 else pico


def detectar_preambulo(senal, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP,
                       n_upchirps=config.LORA_PREAMBULO_UPCHIRPS):
    """Índice de un borde de upchirp del preámbulo, o -1 si no lo encuentra.

    Busca n_upchirps - 1 ventanas consecutivas con el pico en el mismo bin
    (con tolerancia de un bin) y corrige el desfasaje de la última con la
    posición de su pico. El CFO se confunde con desfasaje: lo separa
    `alinear_ventana`.
    """
    largo = (1 << sf) * os
    bins = (1 << sf) * zp
    picos = []
    idx = 0
    while idx < len(senal) - largo * n_upchirps:
        pico, _ = dechirp(senal[idx: idx + largo], sf, os, zp)
        if picos:
            distancia = (picos[-1] - pico) % bins
            distancia = min(distancia, bins - distancia)
            picos = picos + [pico] if distancia <= zp else [pico]
        else:
            picos = [pico]
        idx += largo
        if len(picos) == n_upchirps - 1:
            return idx - round(pico / zp * os)
    return -1


def alinear_ventana(senal, inicio, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP,
                    bw_hz=config.LORA_BW_HZ):
    """Alinea la ventana con el SFD y estima el CFO.

    Devuelve (índice del primer símbolo del payload, CFO en Hz, bin del pico
    del último upchirp del preámbulo), o None si no encuentra el SFD.
    """
    m = 1 << sf
    largo = m * os
    bins = m * zp

    # 1) Primera ventana con más energía de downchirp que de upchirp: SFD.
    idx = inicio
    while True:
        if idx >= len(senal) - 2 * largo:
            return None
        ventana = senal[idx: idx + largo]
        _, potencia_up = dechirp(ventana, sf, os, zp)
        _, potencia_down = dechirp(ventana, sf, os, zp, ascendente=False)
        idx += largo
        if potencia_down > potencia_up:
            break

    # 2) El downchirp siguiente mide 2·CFO (con la ventana ya corrida -CFO·OS
    #    por la detección): se corrige medio pico, en muestras.
    pico_down, _ = dechirp(senal[idx: idx + largo], sf, os, zp, ascendente=False)
    idx += round(_con_signo(pico_down, bins) / zp * os / 2)
    if idx < 2 * largo:
        return None

    # 3) Con la ventana alineada, el último upchirp del preámbulo mide el CFO.
    bin_preambulo, _ = dechirp(senal[idx - 2 * largo: idx - largo], sf, os, zp)
    cfo_hz = _con_signo(bin_preambulo, bins) * bw_hz / bins

    # 4) Saltear el resto del SFD: 1,25 símbolos si idx quedó en el segundo
    #    downchirp, 2,25 si quedó en el primero.
    anterior = senal[idx - largo: idx]
    _, potencia_up = dechirp(anterior, sf, os, zp)
    _, potencia_down = dechirp(anterior, sf, os, zp, ascendente=False)
    resto_sfd = 2.25 if potencia_up > potencia_down else 1.25
    return idx + round(resto_sfd * largo), cfo_hz, bin_preambulo


def compensar_sfo(simbolos, sf=config.LORA_SF, cfo_hz=0.0, f_portadora_hz=config.CONV_FIF_HZ):
    """Descuenta la deriva de reloj de los símbolos (en bins, sin redondear).

    Si la portadora y el muestreo salen del mismo cristal, SFO = CFO / f_portadora,
    y cada símbolo del payload acumula M·SFO bins más que el anterior. En el
    trabajo previo f_portadora era la RF (900 MHz); en el enlace analógico de
    este proyecto es la IF (`CONV_FIF_HZ`), que se mezcla con relojes distintos.
    """
    m = 1 << sf
    simbolos = np.asarray(simbolos, dtype=float)
    deriva = np.arange(1, simbolos.size + 1) * m * cfo_hz / f_portadora_hz
    return (simbolos - deriva) % m
