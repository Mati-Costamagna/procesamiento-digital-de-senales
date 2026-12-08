"""Demodulador FSCM: dechirp + FFT con zero padding + peak merging CPA + argmax.

Algoritmo de Xu et al., igual que el trabajo previo:

1. Dechirp: se multiplica la ventana de M·OS muestras por el downchirp (o por
   el upchirp, para buscar downchirps en el SFD).
2. FFT de M·OS·ZP puntos. El zero padding interpola el espectro: el pico del
   símbolo s cae en el bin s·ZP, y un corrimiento fraccionario (CFO, desfasaje
   temporal) se mide con resolución 1/ZP de bin.
3. Peak merging CPA. Con OS > 1 el tramo del chirp que se "enrolla" de +BW/2 a
   -BW/2 queda corrido -BW respecto del resto, y su energía cae M bins más
   arriba. Se suman los módulos de las dos zonas: |F[:M·ZP]| + |F[-M·ZP:]|.
4. Argmax.

Los bins que devuelven `dechirp` y `espectro_cpa` están en unidades de 1/ZP de
bin de símbolo: van de 0 a M·ZP - 1.

Port a C: `lora_demod.c` (issue #18), con arm_cfft_f32 (longitud potencia de 2
de hasta 4096 puntos, por eso ZP = 8) o PowerQuad.
"""
import numpy as np

import config
from waveform import downchirp, upchirp


def espectro_cpa(ventanas, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP,
                 ascendente=True):
    """Módulo del espectro del dechirp, con las dos zonas del CPA sumadas.

    `ventanas` es una ventana de M·OS muestras o un arreglo (cantidad, M·OS).
    Con `ascendente=False` se busca un downchirp: se multiplica por el upchirp.
    """
    m = 1 << sf
    referencia = downchirp(sf, os) if ascendente else upchirp(sf, os)
    n_fft = m * os * zp
    espectro = np.abs(np.fft.fft(np.asarray(ventanas) * referencia, n_fft, axis=-1))
    if os == 1:
        return espectro                             # no hay tramo enrollado que sumar
    bins = m * zp
    return espectro[..., :bins] + espectro[..., -bins:]


def dechirp(ventanas, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP, ascendente=True):
    """Bin del pico (en 1/ZP de bin) y su altura, por ventana.

    Es `dechirping_and_peak_merging` del trabajo previo.
    """
    espectro = espectro_cpa(ventanas, sf, os, zp, ascendente)
    pico = np.argmax(espectro, axis=-1)
    potencia = np.take_along_axis(espectro, np.expand_dims(pico, -1), axis=-1)[..., 0]
    if np.ndim(pico) == 0:
        return int(pico), float(potencia)
    return pico, potencia


def demodular(ventanas, sf=config.LORA_SF, os=config.LORA_OS, zp=config.LORA_ZP):
    """Símbolo detectado por ventana, suponiendo ventanas alineadas y sin CFO."""
    pico, _ = dechirp(np.atleast_2d(ventanas), sf, os, zp)
    return np.round(pico / zp).astype(np.int64) % (1 << sf)
