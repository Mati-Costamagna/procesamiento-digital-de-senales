"""FDE del payload sin prefijo cíclico (sección 3.5, variante (b), issue #12).

La trama estándar de LoRa no tiene prefijo cíclico en el payload. Con un canal de L coeficientes, el
bloque recibido k (N = 256 muestras) es la convolución lineal del símbolo k con h, truncada a N, más la
cola de ISI del símbolo k − 1 en sus primeras L − 1 muestras:

    r_k = (h * s_k)[0 : N] + cola(s_{k−1}),    cola(s)[n] = (h * s)[N + n] = Σ_{j > n} h_j s[N + n − j]

La convolución circular que el FDE necesita es (h * s_k)[0 : N] + cola(s_k) (la cola propia, "envuelta"
al principio). Es la misma función: `cola_isi(s, h)`. Los receptores (`demodular_sin_cp`) son:

- bloque (b0): el FDE-MMSE de #9 sobre el bloque tal cual, sin prefijo. Ignora los dos términos.
- cancelacion (b1): resta la cola del símbolo anterior, reconstruida con la decisión â⁻ y ĥ (los L = 9
  coeficientes estimados en el preámbulo). Para el primer símbolo, el anterior es el final del SFD, conocido.
- cancelacion_restauracion (b1r): además suma la cola propia con la primera decisión del bloque y decide de
  nuevo, así que el bloque queda circular y vale H·X por bin. Cuesta dos pasadas de la cadena por símbolo.
- oraculo: b1r con los símbolos anteriores verdaderos, la cota de la propagación de errores.
- overlap_save (b2): un FIR de FIR_LARGO = 17 coeficientes (los centrados en 0 de IFFT(W_MMSE), con ventana
  de Hann; retardo 8 = EQ_DELTA) aplicado a la señal continua por bloques de FFT (`overlap_save`: es la
  convolución lineal causal exacta) y luego la misma cadena de #9. No usa decisiones, así que no propaga
  errores.

Resultados (`ser_fde_sin_cp.json`: 1000 tramas de 32 símbolos por punto, −14 a −2 dB, C1-C3, AWGN y una
realización fija de C4; apareados con el NLMS, y con la variante (a) de N_cp = 8 con el mismo ruido en el
preámbulo y los bloques; errores de 32 000 símbolos por punto):

- La ISI importa poco a la SNR de LoRa: ignorarla (b0) cuesta 0,5 a 8 % más de errores que con prefijo
  entre −12 y −10 dB. Equivale (interpolando la curva de (a)) a unos 0,01 dB (C1), 0,02 a 0,04 (C2), 0,06 a 0,08 (C3) y
  0,09 a 0,10 dB (C4) de SNR. El
  prefijo de 8 muestras cuesta 3,0 % de la tasa y 0,13 dB de Eb/N0 (`simulacion_fde.perdida_por_prefijo`).
  Con estas 0,13 dB, b0 no pierde contra (a) en ningún canal, aunque en C4 queda cerca (0,10 contra 0,13).
- La cancelación sin restauración (b1) no mejora b0 (±0,3 % de los errores). Con restauración (b1r) se
  recupera un tercio a la mitad de lo que b0 pierde contra (a) en C2-C4, o sea 1 a 3 % de los errores:
  claro en C3 y C4 (−109 ± 19 errores en C3 y −157 ± 23 en C4 a −12 dB, de unos 9 400 y 11 400); en C1 y C2
  son de unos 2 desvíos. Con los símbolos anteriores verdaderos (oráculo) el resultado es el mismo: las
  diferencias son de a lo sumo 24 errores (2,4 desvíos) y de signo cambiante, así que la propagación
  de errores de la realimentación no se ve a estas SNR.
- b2 tiene menos errores que b0 en C1 y C3 (15 a 21 % entre −12 y −10 dB) pero casi todo es el suavizado de Ĥ, no la
  ISI: con W ventaneado igual y sin tratar la ISI (bloque_suave) quedan prácticamente los mismos errores
  (−32 ± 24 en C1 y −125 ± 32 en C3 a −12 dB a favor de b2, 1 a 4 desvíos). Ĥ de L coeficientes tiene
  ruido; limitar el W a pocos coeficientes lo promedia (son 15 % menos de errores incluso en AWGN, donde no
  hay ISI). Pero el FIR de 17 coeficientes no alcanza para C4: ahí b2 y bloque_suave tienen 30 a 90 % más
  de errores que b0 entre −12 y −10 dB, y b2 pierde contra el NLMS. No es robusto.
- Contra el NLMS (sin prefijo, 16 coeficientes): b0 tiene 6 a 20 % menos de errores entre −12 y −10 dB en
  C1-C4, y la variante (a), 8 a 26 % menos.
- Un eco de potencia 0,3 a d = 16, 32 y 64 muestras con el canal conocido (`--estudio`): b1r recupera
  un tercio a la mitad de los errores que ignorar la ISI agrega sobre el canal circular; (a) los recupera
  todos pero con 6, 11 y 20 % de tasa. Con estimar ĥ, no: el LS de más de 9 coeficientes a T/2 no es
  identificable en la banda (con 17, 57 dB más de ruido que con 9), así que b1 y b1r están limitados a
  canales de memoria ≤ 8 muestras con este estimador.

Costo por símbolo (multiplicaciones complejas; `costo_por_simbolo`, FFT radix-2 como cota): (a) y b0, 2176;
b1, 2212; b1r, 4424; b2, 4517 (FIR de 17 coeficientes con FFT de 128 puntos); NLMS congelado, 6144.
En una Cortex-M33 con CMSIS-DSP en float32 (FFT de 256 y 128 puntos y un producto vectorial complejo) b0
es la cadena de #9 sin el descarte del prefijo; b1 le agrega 36 productos y leer la LUT del chirp de la
decisión; b1r, otra pasada de la cadena y un segundo ciclo de decisión por símbolo, que además serializa el
procesamiento (cada símbolo necesita las decisiones del anterior).

RECOMENDACIÓN para el port a C (#23), pendiente de la confirmación del usuario: portar b0, el FDE-MMSE
con Ĥ de L = 9 coeficientes sobre la trama estándar, sin prefijo. Es la misma cadena por bloque que ya valida
`tv_fde.h`, mantiene el formato de trama de LoRa, no pierde tasa ni
Eb/N0, no depende de decisiones (sin propagación de errores) y cuesta lo mismo por símbolo. Pierde menos
(unos 0,10 dB como máximo, en C4) de lo que el prefijo cuesta (0,13 dB y 3 % de tasa) y tiene menos errores que el NLMS.
La cancelación (b1r) queda como mejora opcional sólo si los canales reales tienen memoria de varias muestras
(C3-C4): da 1 a 3 % menos de errores a doble costo. b2 no se porta: no es robusto en C4 y su ventaja
en C1-C3 se obtiene también ventaneando W.
"""
import numpy as np
from scipy import signal

import config
import fde
import simulacion
from frame import generar_trama
from waveform import downchirp, modular

N = config.FDE_N_FFT
FIR_LARGO = 17
RECEPTORES_SIN_CP = ("bloque", "cancelacion", "cancelacion_restauracion", "oraculo", "overlap_save")


def cola_isi(bloque, h):
    """La cola de ISI que el último símbolo `bloque` (..., ≥ L−1 muestras) derrama sobre el siguiente.

    Es (h * s)[N : N + L − 1]: la muestra n de la cola (n = 0 … L−2) es Σ_{j > n} h_j · s[N + n − j].
    Sale con forma (..., L − 1) y se resta de las primeras L − 1 muestras del bloque que sigue
    (o se suma a las del propio bloque para volverlo circular).
    """
    bloque = np.asarray(bloque)
    h = np.asarray(h)
    largo = h.shape[-1]
    cola = np.zeros(np.broadcast_shapes(bloque.shape[:-1], h.shape[:-1]) + (largo - 1,), dtype=complex)
    for j in range(1, largo):
        cola[..., :j] += h[..., j, None] * bloque[..., -j:]
    return cola


def cancelar_y_restaurar(rx_bloque, previo, propio, h):
    """El bloque recibido (..., N) menos la cola del símbolo `previo` más la del `propio`, si se da.

    Con las dos y el canal exacto, el bloque es la convolución circular de h con el símbolo propio:
    por bin, H[m]·X[m].
    """
    y = np.array(rx_bloque, dtype=complex)
    corte = np.asarray(h).shape[-1] - 1
    y[..., :corte] -= cola_isi(previo, h)
    if propio is not None:
        y[..., :corte] += cola_isi(propio, h)
    return y


def overlap_save(x, b, n_fft):
    """Los primeros len(x) puntos de la convolución lineal causal x * b, por bloques de FFT de n_fft puntos."""
    x = np.asarray(x, dtype=complex)
    b = np.asarray(b, dtype=complex)
    if n_fft <= b.shape[-1]:
        raise ValueError("la FFT debe ser más larga que el FIR")
    avance = n_fft - b.shape[-1] + 1
    memoria = b.shape[-1] - 1
    n_bloques = -(-x.shape[-1] // avance)
    relleno = np.concatenate([np.zeros(x.shape[:-1] + (memoria,), dtype=complex), x,
                              np.zeros(x.shape[:-1] + (n_bloques * avance - x.shape[-1],), dtype=complex)], axis=-1)
    fb = np.fft.fft(b, n_fft, axis=-1)
    salida = np.empty(x.shape[:-1] + (n_bloques * avance,), dtype=complex)
    for i in range(n_bloques):
        y = np.fft.ifft(np.fft.fft(relleno[..., i * avance: i * avance + n_fft], axis=-1) * fb, axis=-1)
        salida[..., i * avance: (i + 1) * avance] = y[..., memoria:]
    return salida[..., : x.shape[-1]]


def _ventana(largo, ventana):
    return np.ones(largo) if ventana is None else signal.windows.hann(largo, sym=True)


def fir_desde_w(w, largo=FIR_LARGO, ventana="hann"):
    """FIR causal de `largo` coeficientes con la respuesta de W (N bins), y su retardo (largo // 2).

    Son los `largo` coeficientes centrados en 0 de IFFT(W), por la ventana (Hann o ninguna).
    """
    retardo = largo // 2
    h = np.fft.ifft(np.asarray(w), axis=-1)
    return h[..., (np.arange(largo) - retardo) % N] * _ventana(largo, ventana), retardo


def suavizar_w(w, largo=FIR_LARGO, ventana="hann"):
    """W con la misma ventana en el tiempo que el FIR de `fir_desde_w`, pero circular: N bins, sin retardo."""
    b, retardo = fir_desde_w(w, largo, ventana)
    h = np.zeros(np.asarray(w).shape, dtype=complex)
    h[..., (np.arange(largo) - retardo) % N] = b
    return np.fft.fft(h, axis=-1)


def _modular(simbolos):
    simbolos = np.asarray(simbolos)
    return modular(simbolos.ravel()).reshape(simbolos.shape + (N,))


def _dechirp(bloques, w):
    return np.fft.fft(fde.diezmar(np.fft.fft(bloques, axis=-1) * w[..., None, :]) * downchirp(config.LORA_SF, 1),
                      axis=-1)


def demodular_sin_cp(rx, h_est, ruido, n_simbolos, receptor="cancelacion_restauracion", oraculo=None,
                     inicio=simulacion.INICIO_PAYLOAD, largo_fir=FIR_LARGO, suavizar=False):
    """Símbolos del payload sin prefijo de las tramas rx (..., largo)."""
    h_est = np.asarray(h_est, dtype=complex)
    w = fde.ecualizador_mmse(fde.respuesta_canal(h_est), ruido)
    sf = config.LORA_SF
    m = 1 << sf
    cabecera = generar_trama(np.empty(0, dtype=np.int64), sf)

    if suavizar:
        w = suavizar_w(w, largo_fir)
    if receptor == "overlap_save":
        b, retardo = fir_desde_w(w, largo_fir)
        rx = overlap_save(rx, b, 4 * largo_fir)[..., retardo:]
        w = fde.banda_util().astype(complex) * np.ones(rx.shape[:-1] + (1,))
    preambulo = fde.ventanas_preambulo(rx, descartar=0)
    bin_pre = np.argmax(np.sum(np.abs(_dechirp(preambulo, w)) ** 2, axis=-2), axis=-1)

    def decidir(bloque):
        return (np.argmax(np.abs(_dechirp(bloque[..., None, :], w))[..., 0, :], axis=-1) - bin_pre) % m

    detectados = np.empty(rx.shape[:-1] + (n_simbolos,), dtype=np.int64)
    previo = np.broadcast_to(cabecera[-N:], rx.shape[:-1] + (N,))
    for k in range(n_simbolos):
        bloque = rx[..., inicio + k * N: inicio + (k + 1) * N]
        if receptor in ("bloque", "overlap_save"):
            detectados[..., k] = decidir(bloque)
            continue
        y = cancelar_y_restaurar(bloque, previo, None, h_est)
        d = decidir(y)
        if receptor != "cancelacion":
            y = cancelar_y_restaurar(bloque, previo, _modular(d), h_est)
            d = decidir(y)
        detectados[..., k] = d
        previo = _modular(oraculo[..., k] if receptor == "oraculo" else d)
    return detectados


def _fft(n):
    """Multiplicaciones complejas de una FFT radix-2 de n puntos: n/2 · log2 n (una cota; CMSIS usa radix-4)."""
    return n * int(np.log2(n)) // 2


def costo_por_simbolo(largo_fir=FIR_LARGO, largo_h=config.FDE_N_CP + 1):
    """Multiplicaciones complejas por símbolo de cada receptor (sin contar la estimación de Ĥ, una vez por trama).

    La cadena común es FFT256, producto por W en los M bins, IFFT128, dechirp y FFT128. La cola de ISI
    cuesta Σ_{j=1}^{L−1} j; modular una decisión es leer una LUT. El overlap-save con FFT de n_fft puntos
    avanza n_fft − largo_fir + 1 muestras por bloque y cuesta dos FFT y n_fft productos por bloque.
    """
    m = config.LORA_M
    cadena = _fft(N) + m + _fft(m) + m + _fft(m)
    sin_w = cadena - m
    cola = largo_h * (largo_h - 1) // 2
    candidatos = {}
    n_fft = 1 << int(np.ceil(np.log2(largo_fir + 1)))
    while n_fft <= 2 * N:
        avance = n_fft - largo_fir + 1
        candidatos[n_fft] = int(np.ceil(N / avance * (2 * _fft(n_fft) + n_fft)))
        n_fft *= 2
    mejor = min(candidatos, key=candidatos.get)
    directo = largo_fir * N
    return {
        "nlms congelado": {"multiplicaciones": 16 * N + sin_w,
                           "detalle": f"FIR de 16 coef. a T/2 ({16 * N}) + cadena sin W ({sin_w})"},
        "cp (a), bloque (b0)": {"multiplicaciones": cadena, "detalle": f"cadena: FFT256 + {m} + 2 FFT128 + {m}"},
        "cancelacion (b1)": {"multiplicaciones": cadena + cola, "detalle": f"cadena + cola de ISI ({cola})"},
        "cancelacion_restauracion": {"multiplicaciones": 2 * cadena + 2 * cola,
                                     "detalle": f"2 pasadas de la cadena + 2 colas ({2 * cola})"},
        "overlap_save (b2)": {"multiplicaciones": cadena + candidatos[mejor],
                              "detalle": f"cadena + FIR de {largo_fir} coef. con FFT de {mejor} puntos "
                                         f"({candidatos[mejor]}; directo: {directo})"},
    }
