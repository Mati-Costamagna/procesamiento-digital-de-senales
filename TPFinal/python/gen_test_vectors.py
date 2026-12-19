"""Generador de vectores de prueba: Python -> headers C del firmware.

    cd TPFinal/python
    python gen_test_vectors.py

Escribe `firmware/common/test_vectors/tv_*.h`, un header por bloque del port a
C. Metodología del anteproyecto: cada bloque en C se valida contra su par de
Python antes de integrarlo (criterio de E2: error relativo < 1e-5 en float32).

Convenciones de los headers:
- Complejos intercalados (re, im), el formato de CMSIS-DSP.
- float32 con la representación más corta que lo recupera exacto.
- Q15/Q31: redondeo al más cercano y saturación, como arm_float_to_q15/q31
  con ARM_MATH_ROUNDING; la tolerancia es de 1 LSB.
- El ruido va en el vector: el generador de NumPy no es el de C.
- Cada header comprueba con #error que lora_params.h no cambió desde que se
  generó.
- Los vectores son parciales (tramas de 8 símbolos, segmentos de 512
  muestras) para no llenar la flash: una trama completa ocupa ≈86 kB.

Cada set usa su propio generador aleatorio [SEMILLA, k], así que agregar uno
nuevo no cambia los demás. El de DDC lo agrega #14.
"""
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

import config
import fde
from channels import CANALES, agregar_awgn, aplicar_canal, awgn, canal_c4, cfo_por_sfo, deteriorar_sincronismo
from demod import dechirp, demodular, espectro_cpa
from encoder import codificar, texto_a_bits
from equalizer import filtrar, nlms, senal_deseada
from frame import demodular_trama, generar_trama
from sync import alinear_ventana, detectar_preambulo
from waveform import downchirp, modular, upchirp

DESTINO = Path(__file__).resolve().parents[1] / "firmware" / "common" / "test_vectors"
SEMILLA = 2026
TOLERANCIA_F32 = 1e-5          # error relativo: max|c - ref| / max|ref|
TOLERANCIA_W_FDE = 2e-4        # los W del FDE: el nulo de C2 (40 dB) amplifica el redondeo de Ĥ

_BYTES = {"float": 4, "int32_t": 4, "int16_t": 2, "uint16_t": 2, "uint8_t": 1}
_POR_LINEA = 8


@dataclass
class Arreglo:
    nombre: str
    valores: np.ndarray        # ya en su representación final (float32 intercalado o enteros)
    tipo: str
    descripcion: str


@dataclass
class Header:
    nombre: str
    issue: str
    descripcion: str
    macros: list = field(default_factory=list)      # (nombre, literal C, comentario)
    arreglos: list = field(default_factory=list)
    semilla: list = None                            # la completa `generar`
    guardas: list = field(default_factory=list)     # (macro de lora_params.h, valor) que además se verifican


# ---- Conversión de valores ------------------------------------------------------

def intercalar(z):
    """Complejos -> float32 intercalados (re, im)."""
    z = np.asarray(z, dtype=complex).ravel()
    return np.column_stack([z.real, z.imag]).ravel().astype(np.float32)


def _a_punto_fijo(x, bits):
    escala = 1 << (bits - 1)
    x = np.asarray(x, dtype=float) * escala
    redondeado = np.sign(x) * np.floor(np.abs(x) + 0.5)               # empates lejos de cero
    return np.clip(redondeado, -escala, escala - 1).astype(np.int64)


def a_q15(x):
    return _a_punto_fijo(x, 16)


def a_q31(x):
    return _a_punto_fijo(x, 32)


def _literal(valor, tipo):
    if tipo == "float":
        texto = str(np.float32(valor))              # el más corto que recupera el mismo float32
        assert np.isfinite(np.float32(valor)), texto
        if not any(c in texto for c in ".e"):
            texto += ".0"
        return texto + "f"
    valor = int(valor)
    if tipo == "int32_t" and valor == -(2**31):
        return "(-2147483647 - 1)"
    return str(valor)


# ---- Escritura --------------------------------------------------------------------

def escribir(header, carpeta):
    """Escribe `<nombre>.h` y devuelve los bytes que ocupan sus arreglos."""
    total = sum(a.valores.size * _BYTES[a.tipo] for a in header.arreglos)
    guarda = header.nombre.upper() + "_H"
    p = config
    lineas = [
        "/*",
        f" * {header.nombre}.h - {header.descripcion}",
        " *",
        " * GENERADO por TPFinal/python/gen_test_vectors.py: no editar a mano.",
        " * Regenerar con: cd TPFinal/python && python gen_test_vectors.py",
        " *",
        f" * Parametros: SF = {p.LORA_SF}, OS = {p.LORA_OS}, ZP = {p.LORA_ZP}, BW = {p.LORA_BW_HZ} Hz.",
        *([f" * Semilla: {header.semilla} (numpy.random.default_rng)."] if header.semilla else []),
        " * Complejos intercalados (re, im), como los usa CMSIS-DSP.",
        " * float: comparar con error relativo max|c - ref| / max|ref| < TV_TOL_F32.",
        " * Q15/Q31: redondeo al mas cercano con saturacion; tolerancia de 1 LSB.",
        f" * Bloque en C: {header.issue}.",
        " */",
        "",
        f"#ifndef {guarda}",
        f"#define {guarda}",
        "",
        "#include <stdint.h>",
        '#include "lora_params.h"',
        "",
        f"#if (LORA_SF != {p.LORA_SF}U) || (LORA_OS != {p.LORA_OS}U) || (LORA_ZP != {p.LORA_ZP}U) || \\",
        f"    (LORA_BW_HZ != {p.LORA_BW_HZ}U) || (LORA_PREAMBULO_UPCHIRPS != {p.LORA_PREAMBULO_UPCHIRPS}U) || \\",
        f"    (LORA_SFD_CUARTOS != {p.LORA_SFD_CUARTOS}U)",
        f'#error "{header.nombre}.h se genero con otros parametros de lora_params.h: regenerar con gen_test_vectors.py"',
        "#endif",
        *([f"#if {' || '.join(f'({macro} != {valor}U)' for macro, valor in header.guardas)}",
           f'#error "{header.nombre}.h se genero con otros parametros del ecualizador en lora_params.h: '
           'regenerar con gen_test_vectors.py"',
           "#endif"] if header.guardas else []),
        "",
        "#ifndef TV_DATO",
        "#define TV_DATO static const __attribute__((unused))   /* cada test usa solo algunos arreglos */",
        "#endif",
        "#ifndef TV_TOL_F32",
        f"#define TV_TOL_F32 {_literal(TOLERANCIA_F32, 'float')}   /* error relativo maximo en float32 (etapa E2) */",
        "#endif",
        "",
        f"#define {header.nombre.upper()}_BYTES {total}U   /* total de los arreglos en flash */",
    ]
    for nombre, literal, comentario in header.macros:
        lineas.append(f"#define {nombre} {literal}   /* {comentario} */")
    for a in header.arreglos:
        valores = [_literal(v, a.tipo) for v in a.valores]
        lineas += ["", f"/* {a.descripcion} */", f"TV_DATO {a.tipo} {a.nombre}[{len(valores)}] = {{"]
        for i in range(0, len(valores), _POR_LINEA):
            lineas.append("    " + ", ".join(valores[i:i + _POR_LINEA]) + ",")
        lineas.append("};")
    lineas += ["", f"#endif /* {guarda} */", ""]

    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{header.nombre}.h").write_text("\n".join(lineas), encoding="ascii", newline="\n")
    return total


# ---- Sets de vectores, uno por bloque del port a C ----------------------------------------

def vectores_encoder(rng):
    texto = "Hola Mundo"
    bits_hola = texto_a_bits(texto)
    bits = rng.integers(0, 2, 16 * config.LORA_SF)
    return Header("tv_encoder", "lora_mod.c, codificador (#17)", "Vectores del codificador bits -> simbolos.",
                  macros=[("TV_ENC_HOLA_MUNDO", f'"{texto}"', "criterio de aceptacion de #17"),
                          ("TV_ENC_HOLA_MUNDO_CARACTERES", f"{len(texto)}U", "un simbolo por caracter con SF = 7 u 8"),
                          ("TV_ENC_ALEATORIOS", "16U", "simbolos del bloque aleatorio")],
                  arreglos=[Arreglo("tv_enc_hola_mundo_bits", bits_hola, "uint8_t", "bits de \"Hola Mundo\", SF por caracter, MSB primero"),
                            Arreglo("tv_enc_hola_mundo_simbolos", codificar(bits_hola), "uint16_t", "simbolos de \"Hola Mundo\""),
                            Arreglo("tv_enc_bits", bits, "uint8_t", "bits aleatorios"),
                            Arreglo("tv_enc_simbolos", codificar(bits), "uint16_t", "simbolos de tv_enc_bits")])


def vectores_mod(rng):
    n = 8
    simbolos = rng.integers(0, config.LORA_M, n)
    trama = generar_trama(simbolos)
    c0 = upchirp()
    return Header("tv_lora_mod", "lora_mod.c (#17)", "Vectores del modulador: LUT del upchirp y trama.",
                  macros=[("TV_MOD_PAYLOAD_SIMBOLOS", f"{n}U", "trama parcial: 8 simbolos de payload"),
                          ("TV_MOD_TRAMA_MUESTRAS", f"{trama.size}U", "muestras complejas de tv_mod_trama")],
                  arreglos=[Arreglo("tv_mod_upchirp", intercalar(c0), "float", "LUT del upchirp base c0[n], Ec. (2)"),
                            Arreglo("tv_mod_upchirp_q15", a_q15(intercalar(c0)), "int16_t", "LUT del upchirp en Q15"),
                            Arreglo("tv_mod_upchirp_q31", a_q31(intercalar(c0)), "int32_t", "LUT del upchirp en Q31"),
                            Arreglo("tv_mod_simbolos", simbolos, "uint16_t", "simbolos del payload"),
                            Arreglo("tv_mod_trama", intercalar(trama), "float",
                                    "trama: 8 upchirps + 2,25 downchirps + payload")])


def _margen_cpa(espectro, zp):
    """Pico principal sobre el mayor pico de otro símbolo (a más de ZP bins)."""
    pico = int(np.argmax(espectro))
    distancia = np.abs((np.arange(espectro.size) - pico + espectro.size // 2) % espectro.size - espectro.size // 2)
    return espectro[pico] / espectro[distancia > zp].max()


def vectores_demod(rng):
    n, snr_db = 4, 0.0
    simbolos = rng.integers(0, config.LORA_M, n)
    ventanas = modular(simbolos) + awgn((n, config.LORA_MUESTRAS_SIMBOLO), snr_db, rng)
    dechirp0 = ventanas[0] * downchirp()
    fft0 = np.fft.fft(dechirp0, config.LORA_MUESTRAS_SIMBOLO * config.LORA_ZP)
    cpa = espectro_cpa(ventanas)
    picos, _ = dechirp(ventanas)
    detectados = demodular(ventanas)
    assert np.array_equal(detectados, simbolos), "con esta SNR tienen que detectarse todos"
    assert min(_margen_cpa(e, config.LORA_ZP) for e in cpa) > 1.5, "picos casi empatados: cambiar la semilla"
    return Header("tv_lora_demod", "lora_demod.c (#18)", "Vectores del demodulador: dechirp, FFT, CPA y argmax.",
                  macros=[("TV_DEMOD_VENTANAS", f"{n}U", "ventanas de un simbolo"),
                          ("TV_DEMOD_SNR_DB", _literal(snr_db, "float"), "SNR referida a BW del ruido sumado")],
                  arreglos=[Arreglo("tv_demod_ventanas", intercalar(ventanas), "float", "ventanas alineadas con ruido"),
                            Arreglo("tv_demod_dechirp0", intercalar(dechirp0), "float", "ventana 0 por el downchirp"),
                            Arreglo("tv_demod_fft0", intercalar(fft0), "float", "FFT de LORA_MUESTRAS_SIMBOLO * LORA_ZP puntos del dechirp 0"),
                            Arreglo("tv_demod_cpa", cpa.ravel().astype(np.float32), "float",
                                    "|FFT[:M*ZP]| + |FFT[-M*ZP:]| de cada ventana (peak merging CPA)"),
                            Arreglo("tv_demod_picos", picos, "uint16_t", "argmax del CPA, en 1/ZP de bin"),
                            Arreglo("tv_demod_simbolos", detectados, "uint16_t", "simbolos detectados")])


def vectores_sync(rng):
    n, snr_db, sto, ppm, prefijo = 8, 10.0, 0.37, 50.0, 300
    simbolos = rng.integers(0, config.LORA_M, n)
    limpia = np.concatenate([np.zeros(prefijo), generar_trama(simbolos), np.zeros(config.LORA_MUESTRAS_SIMBOLO)])
    cfo = cfo_por_sfo(ppm)
    x = deteriorar_sincronismo(limpia, sto_muestras=sto, cfo_hz=cfo, sfo_ppm=ppm)
    x = agregar_awgn(x, snr_db, rng, potencia_senal=1.0)
    inicio = detectar_preambulo(x)
    idx, cfo_hz, bin_preambulo = alinear_ventana(x, inicio)
    assert np.array_equal(demodular_trama(x, n), simbolos), "la sincronizacion tiene que recibir la trama"
    return Header("tv_sync", "sync.c (#19)", "Vectores de la sincronizacion: trama con STO, CFO, SFO y ruido.",
                  macros=[("TV_SYNC_MUESTRAS", f"{x.size}U", "muestras complejas de tv_sync_senal"),
                          ("TV_SYNC_PAYLOAD_SIMBOLOS", f"{n}U", "simbolos de payload"),
                          ("TV_SYNC_PREFIJO", f"{prefijo}U", "muestras de silencio antes de la trama"),
                          ("TV_SYNC_STO_MUESTRAS", _literal(sto, "float"), "desfasaje fraccionario inyectado"),
                          ("TV_SYNC_SFO_PPM", _literal(ppm, "float"), "reloj del receptor mas rapido"),
                          ("TV_SYNC_CFO_INYECTADO_HZ", _literal(cfo, "float"), "CFO que acompana al SFO en la IF"),
                          ("TV_SYNC_SNR_DB", _literal(snr_db, "float"), "SNR referida a BW"),
                          ("TV_SYNC_INICIO_PREAMBULO", f"{inicio}U", "salida de detectar_preambulo"),
                          ("TV_SYNC_INICIO_PAYLOAD", f"{idx}U", "salida de alinear_ventana"),
                          ("TV_SYNC_BIN_PREAMBULO", f"{bin_preambulo}U", "pico del ultimo upchirp, en 1/ZP de bin"),
                          ("TV_SYNC_CFO_HZ", _literal(cfo_hz, "float"), "CFO estimado: incluye el STO fraccionario que la alineacion no corrige")],
                  arreglos=[Arreglo("tv_sync_senal", intercalar(x), "float", "senal recibida"),
                            Arreglo("tv_sync_simbolos", simbolos, "uint16_t", "simbolos del payload")])


def vectores_canal(rng):
    n, snr_db = 512, 0.0
    entrada = modular(rng.integers(0, config.LORA_M, n // config.LORA_MUESTRAS_SIMBOLO)).ravel()
    canales = {**{nombre.lower(): h for nombre, h in CANALES.items()}, "c4": canal_c4(rng)}
    salidas = {nombre: aplicar_canal(entrada, h) for nombre, h in canales.items()}
    ruido = awgn(n, 0.0, rng, os=1)                      # CN(0, 1): varianza unitaria
    potencia = float(np.mean(np.abs(salidas["c1"]) ** 2))
    sigma = float(np.sqrt(config.LORA_OS * potencia / 10 ** (snr_db / 10)))
    macros = [("TV_CANAL_MUESTRAS", f"{n}U", "muestras complejas de cada vector"),
              ("TV_CANAL_SNR_DB", _literal(snr_db, "float"), "SNR referida a BW de tv_canal_ruidosa_c1"),
              ("TV_CANAL_POTENCIA", _literal(potencia, "float"), "potencia media de la salida de C1"),
              ("TV_CANAL_SIGMA", _literal(sigma, "float"), "sqrt(OS * potencia / SNR)")]
    macros += [(f"TV_CANAL_{nombre.upper()}_COEFICIENTES", f"{h.size}U", f"coeficientes de {nombre.upper()}")
               for nombre, h in canales.items()]
    arreglos = [Arreglo("tv_canal_entrada", intercalar(entrada), "float", "dos simbolos modulados")]
    arreglos += [Arreglo(f"tv_canal_{nombre}", intercalar(h), "float", f"coeficientes de {nombre.upper()}, energia unitaria")
                 for nombre, h in canales.items()]
    arreglos += [Arreglo(f"tv_canal_salida_{nombre}", intercalar(y), "float", f"salida del FIR causal de {nombre.upper()}")
                 for nombre, y in salidas.items()]
    arreglos += [Arreglo("tv_canal_ruido", intercalar(ruido), "float", "ruido CN(0, 1) pregenerado"),
                 Arreglo("tv_canal_ruidosa_c1", intercalar(salidas["c1"] + sigma * ruido), "float",
                         "salida de C1 + TV_CANAL_SIGMA * tv_canal_ruido")]
    return Header("tv_canal", "channel_emu.c (#20)", "Vectores del emulador de canal: FIR C1-C4 y AWGN calibrada.",
                  macros=macros, arreglos=arreglos)


def vectores_nlms(rng):
    snr_db, canal, n_salida = 10.0, "C1", config.LORA_MUESTRAS_SIMBOLO
    preambulo = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)
    entrada = agregar_awgn(aplicar_canal(preambulo, CANALES[canal]), snr_db, rng, potencia_senal=1.0)
    # La referencia se calcula con los valores ya redondeados a float32: son los que lee el C.
    entrada = intercalar(entrada)
    deseada = intercalar(senal_deseada(preambulo))
    x = entrada[0::2].astype(np.float64) + 1j * entrada[1::2]
    d = deseada[0::2].astype(np.float64) + 1j * deseada[1::2]
    entrenado = nlms(x, d)
    simple = nlms(x.astype(np.complex64), d.astype(np.complex64), dtipo=np.complex64)
    desvio = np.max(np.abs(simple.w - entrenado.w)) / np.max(np.abs(entrenado.w))
    assert desvio < TOLERANCIA_F32 / 5, f"el NLMS en float32 se aparta {desvio:.1e}"
    congelada = filtrar(x, entrenado.w)[-n_salida:]
    return Header("tv_nlms", "eq_nlms.c (#22)",
                  "Vectores del NLMS complejo: entrenamiento con el preambulo y coeficientes congelados.",
                  macros=[("TV_NLMS_MUESTRAS", f"{x.size}U", "muestras de entrenamiento: los 8 upchirps del preambulo"),
                          ("TV_NLMS_SALIDA_MUESTRAS", f"{n_salida}U", "muestras de tv_nlms_salida y tv_nlms_congelada"),
                          ("TV_NLMS_L", f"{config.EQ_L}U", "coeficientes; x[0] es la muestra actual, y = w^H x"),
                          ("TV_NLMS_DELTA", f"{config.EQ_DELTA}U", "d[n] = preambulo[n - DELTA]"),
                          ("TV_NLMS_MU", _literal(config.EQ_MU, "float"), "paso normalizado de la Ec. 13"),
                          ("TV_NLMS_REG", _literal(config.EQ_REG, "float"), "delta de la Ec. 13"),
                          ("TV_NLMS_SNR_DB", _literal(snr_db, "float"), f"SNR referida a BW, canal {canal}")],
                  arreglos=[Arreglo("tv_nlms_entrada", entrada, "float", f"preambulo recibido por {canal} con ruido"),
                            Arreglo("tv_nlms_deseada", deseada, "float", "senal deseada d[n] (la referencia)"),
                            Arreglo("tv_nlms_salida", intercalar(entrenado.salida[:n_salida]), "float",
                                    "salida y[n] = w[n]^H x[n] del primer upchirp, antes de actualizar w: para depurar"),
                            Arreglo("tv_nlms_w", intercalar(entrenado.w), "float",
                                    "coeficientes al terminar el entrenamiento (||x||^2 directa en cada paso)"),
                            Arreglo("tv_nlms_congelada", intercalar(congelada), "float",
                                    "salida con w congelado, filtrando tv_nlms_entrada entera: sus ultimas muestras")],
                  guardas=[("EQ_L", config.EQ_L), ("EQ_DELTA", config.EQ_DELTA)])


def fde_float32(ventanas, bloque):
    """La cadena del FDE en complex64, como la haría el C en float32: para medir el redondeo."""
    c64 = np.complex64
    y = np.fft.fft(np.asarray(ventanas, dtype=c64), axis=-1)
    media = np.mean(y, axis=-2, dtype=c64)
    ruido = np.mean(np.sum(np.abs(y - media) ** 2, axis=-2) / np.float32(y.shape[-2] - 1), dtype=np.float32)
    x = fde.espectro_upchirp().astype(c64)
    x2 = np.abs(x) ** 2
    banda = fde.banda_util()

    def mmse(h):
        return np.where(banda, np.conj(h) / (np.abs(h) ** 2 + ruido / x2), 0).astype(c64)

    h = media / x
    coeficientes = media[fde.BINS_BANDA] @ fde.pseudoinversa_ls(config.FDE_N_CP + 1).T.astype(c64)
    h_l = np.fft.fft(coeficientes, config.FDE_N_FFT)
    w_l = mmse(h_l)
    return {"tv_fde_h": h, "tv_fde_w_zf": np.where(banda, 1 / h, 0).astype(c64), "tv_fde_w_mmse": mmse(h),
            "tv_fde_coeficientes": coeficientes, "tv_fde_h_l": h_l, "tv_fde_w_mmse_l": w_l,
            "tv_fde_ecualizado": fde.diezmar(np.fft.fft(np.asarray(bloque, dtype=c64)) * w_l)}


def vectores_fde(rng):
    snr_db, canal, n_cp, n = 10.0, "C2", config.FDE_N_CP, config.FDE_N_FFT
    simbolo = int(rng.integers(0, config.LORA_M))
    tx = np.concatenate([np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS),
                         fde.agregar_prefijo(modular(np.array([simbolo])), n_cp)])
    rx = intercalar(agregar_awgn(aplicar_canal(tx, CANALES[canal]), snr_db, rng, potencia_senal=1.0))
    # La referencia se calcula con los valores ya redondeados a float32: son los que lee el C.
    x = rx[0::2].astype(np.float64) + 1j * rx[1::2]
    ventanas = fde.ventanas_preambulo(x)
    bloque = fde.quitar_prefijo(x, 1, n_cp, inicio=config.LORA_PREAMBULO_UPCHIRPS * n)[0]
    por_bin = fde.estimar_canal_ls(ventanas)
    con_l = fde.estimar_canal_ls_coeficientes(ventanas)
    w_l = fde.ecualizador_mmse(con_l.h, con_l.ruido)
    referencia = {"tv_fde_h": por_bin.h, "tv_fde_w_zf": fde.ecualizador_zf(por_bin.h),
                  "tv_fde_w_mmse": fde.ecualizador_mmse(por_bin.h, por_bin.ruido),
                  "tv_fde_coeficientes": con_l.coeficientes, "tv_fde_h_l": con_l.h, "tv_fde_w_mmse_l": w_l,
                  "tv_fde_ecualizado": fde.diezmar(np.fft.fft(bloque) * w_l)}
    detectado = np.argmax(np.abs(np.fft.fft(referencia["tv_fde_ecualizado"] * downchirp(config.LORA_SF, 1))))
    assert detectado == simbolo, "el bloque de prueba no se demodula bien"
    simple = fde_float32(ventanas, bloque)
    for nombre, valor in referencia.items():
        tolerancia = TOLERANCIA_W_FDE if "_w_" in nombre or "ecualizado" in nombre else TOLERANCIA_F32
        desvio = np.max(np.abs(simple[nombre] - valor)) / np.max(np.abs(valor))
        assert desvio < tolerancia / 5, f"{nombre} en float32 se aparta {desvio:.1e}"
    return Header("tv_fde", "eq_fde.c (#23)",
                  "Vectores del FDE: estimacion LS con el preambulo, ZF/MMSE y un bloque del payload.",
                  macros=[("TV_FDE_N", f"{n}U", "puntos de la FFT por simbolo"),
                          ("TV_FDE_P", f"{config.FDE_UPCHIRPS}U", "ventanas del preambulo que promedia la estimacion"),
                          ("TV_FDE_L", f"{config.FDE_N_CP + 1}U", "coeficientes del canal en la estimacion corta"),
                          ("TV_FDE_N_CP", f"{n_cp}U", "prefijo ciclico de cada simbolo del payload"),
                          ("TV_FDE_RUIDO", _literal(por_bin.ruido, "float"),
                           "sigma^2 estimada: varianza del ruido por bin de la FFT"),
                          ("TV_FDE_SIMBOLO", f"{simbolo}U", "simbolo de tv_fde_bloque"),
                          ("TV_FDE_SNR_DB", _literal(snr_db, "float"), f"SNR referida a BW, canal {canal}"),
                          ("TV_FDE_TOL_W", _literal(TOLERANCIA_W_FDE, "float"),
                           "tolerancia de los W y del bloque ecualizado: el nulo de C2 amplifica el redondeo")],
                  arreglos=[Arreglo("tv_fde_entrada", intercalar(ventanas), "float",
                                    f"ventanas 1 a {config.FDE_UPCHIRPS} del preambulo recibido por {canal} "
                                    "(la 0 no tiene prefijo y se descarta)"),
                            Arreglo("tv_fde_h", intercalar(referencia["tv_fde_h"]), "float",
                                    "H_LS por bin (Ec. 14), en el orden de la FFT"),
                            Arreglo("tv_fde_w_zf", intercalar(referencia["tv_fde_w_zf"]), "float",
                                    "W_ZF = 1/H en la banda util (|m| < M/2) y 0 afuera"),
                            Arreglo("tv_fde_w_mmse", intercalar(referencia["tv_fde_w_mmse"]), "float",
                                    "W_MMSE = H* / (|H|^2 + sigma^2/|X[m]|^2) en la banda util y 0 afuera"),
                            Arreglo("tv_fde_coeficientes", intercalar(con_l.coeficientes), "float",
                                    "los L coeficientes del canal estimados por LS en la banda util"),
                            Arreglo("tv_fde_h_l", intercalar(con_l.h), "float", "H = FFT de los L coeficientes"),
                            Arreglo("tv_fde_w_mmse_l", intercalar(w_l), "float", "W_MMSE con H de los L coeficientes"),
                            Arreglo("tv_fde_bloque", intercalar(bloque), "float",
                                    "un simbolo del payload recibido, sin su prefijo"),
                            Arreglo("tv_fde_ecualizado", intercalar(referencia["tv_fde_ecualizado"]), "float",
                                    "FFT del bloque x W_MMSE (L coef.), bins de la banda, IFFT de M: un chip por muestra")],
                  guardas=[("FDE_UPCHIRPS", config.FDE_UPCHIRPS), ("FDE_N_CP", config.FDE_N_CP)])


HEADERS = {
    "tv_encoder": vectores_encoder,
    "tv_lora_mod": vectores_mod,
    "tv_lora_demod": vectores_demod,
    "tv_sync": vectores_sync,
    "tv_canal": vectores_canal,
    "tv_nlms": vectores_nlms,
    "tv_fde": vectores_fde,
}


def generar(carpeta=DESTINO):
    """Escribe todos los headers y devuelve los bytes en flash de cada uno."""
    tamanos = {}
    for k, (nombre, construir) in enumerate(HEADERS.items()):
        header = construir(np.random.default_rng([SEMILLA, k]))
        assert header.nombre == nombre
        header.semilla = [SEMILLA, k]
        tamanos[nombre] = escribir(header, Path(carpeta))
    return tamanos


if __name__ == "__main__":
    tamanos = generar()
    for nombre, bytes_ in tamanos.items():
        print(f"{nombre + '.h':20s} {bytes_ / 1024:7.1f} kB")
    print(f"{'total':20s} {sum(tamanos.values()) / 1024:7.1f} kB  ->  {DESTINO}")
