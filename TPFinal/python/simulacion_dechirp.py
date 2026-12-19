"""Estimación por dechirp e inicialización del NLMS (issue #10): errores de estimación, aprendizaje, |H·W| y SER.

    python simulacion_dechirp.py              # campaña completa: estimacion_dechirp.json y ser_dechirp.json
    python simulacion_dechirp.py --tramas 50  # prueba rápida de la SER, no escribe nada
    python simulacion_dechirp.py --estudio    # μ̃ de la identificación de planta y C4, por consola

Las figuras (estimacion_dechirp, aprendizaje_dechirp y ser_dechirp) las dibuja `figuras.py`.

Condiciones de la sección 7 (SF = 7, OS = 2, sincronismo ideal, AWGN referida
a BW, tramas de 32 símbolos, receptor con FIR de 33 coeficientes + ↓2 + FFT de
128 puntos, sin prefijo cíclico) y el NLMS de diseño (μ̃ = `config.EQ_MU`).
Todos los receptores de un punto ven las mismas tramas y el mismo ruido:
- sin: sin ecualizar.
- nlms0: NLMS entrenado con el preámbulo desde ceros.
- nlms_ini: el mismo NLMS, inicializado con `canal_dechirp.inicializacion_dechirp`.
- w0: el filtro inicial congelado, sin adaptar (qué tanto hace el dechirp solo).

Métrica común de estimación (`canal_dechirp.error_estimacion_db`): error
cuadrático medio de Ĥ en los M bins de la banda útil, relativo a la potencia de
H. Cada punto usa un generador [semilla, 10, ...], se puede recalcular solo.
"""
import argparse
import json

import numpy as np

import canal_dechirp as cd
import config
import fde
import simulacion
from channels import CANALES, agregar_awgn, aplicar_canal, canal_c4, respuesta_en_frecuencia
from equalizer import N_PREAMBULO, entrenar_con_preambulo, filtrar, nlms, respuesta, senal_deseada, wiener
from waveform import upchirp

CARPETA = simulacion.CARPETA
SEMILLA = 2026
SNR_ESTIMACION_DB = [float(s) for s in range(-14, 1, 2)]
SNR_DB = [float(s) for s in range(-14, -5)]
CANALES_SIM = ["AWGN", "C1", "C2", "C3"]
N_TRAMAS = 1500
RECEPTORES = ("sin", "nlms0", "nlms_ini", "w0")
ESTIMADORES = ("dechirp", "dechirp_pares", "ls_bin", "ls_coef", "lms")
N = config.FDE_N_FFT
LARGO_SIMBOLO = config.LORA_MUESTRAS_SIMBOLO
FRACCION_CONVERGENCIA = 0.1         # convergido: queda ≤ 10 % del MSE que se puede quitar


def _preambulo():
    return np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)


def preambulos_recibidos(h, snr_db, realizaciones, rng):
    rx = aplicar_canal(np.tile(_preambulo(), (realizaciones, 1)), h)
    return agregar_awgn(rx, snr_db, rng, potencia_senal=1.0)


def _canal(canal):
    return np.ones(1, dtype=complex) if canal == "AWGN" else CANALES[canal]


# ---- Error de estimación vs SNR ---------------------------------------------------------------

def estimadores(rx, n_chips=cd.N_CHIPS):
    """Ĥ (en la grilla de 256 bins) de cada estimador con el preámbulo recibido `rx` (..., 2048)."""
    ventanas = fde.ventanas_preambulo(rx)
    return {
        "dechirp": cd.estimar_canal_dechirp(ventanas, n_chips).h,
        "dechirp_pares": cd.estimar_canal_dechirp(ventanas, n_chips, diezmado="pares").h,
        "ls_bin": fde.estimar_canal_ls(ventanas).h,
        "ls_coef": fde.estimar_canal_ls_coeficientes(ventanas).h,
        "lms": cd.identificar_planta_lms(rx, _preambulo()).h,
    }


def error_vs_snr(snrs=SNR_ESTIMACION_DB, canales=("C1", "C2", "C3"), realizaciones=300, semilla=SEMILLA):
    """Error de Ĥ [dB] de cada estimador para cada canal y SNR, más la teoría del dechirp."""
    datos = {"snr": [float(s) for s in snrs], "realizaciones": realizaciones}
    for k, canal in enumerate(canales):
        serie = {nombre: [] for nombre in ESTIMADORES}
        for i, snr_db in enumerate(snrs):
            rx = preambulos_recibidos(CANALES[canal], snr_db, realizaciones, np.random.default_rng([semilla, 10, 1, k, i]))
            for nombre, h in estimadores(rx).items():
                serie[nombre].append(cd.error_estimacion_db(h, CANALES[canal]))
        datos[canal] = serie
    datos["teoria_dechirp"] = [float(10 * np.log10(cd.varianza_teorica(s))) for s in snrs]
    return datos


def estudio_mu_lms(mus=(0.005, 0.01, 0.02, 0.05, 0.1), snrs=(-14.0, -8.0, 0.0), canal="C1", realizaciones=100,
                   semilla=SEMILLA):
    """Error de la identificación de planta con LMS para cada μ̃ y SNR (de dónde sale `canal_dechirp.LMS_MU`)."""
    filas = {}
    for i, snr_db in enumerate(snrs):
        rx = preambulos_recibidos(CANALES[canal], snr_db, realizaciones, np.random.default_rng([semilla, 10, 2, i]))
        filas[snr_db] = {mu: cd.error_estimacion_db(cd.identificar_planta_lms(rx, _preambulo(), mu=mu).h, CANALES[canal])
                         for mu in mus}
    return filas


def estudio_c4(snr_db=-8.0, separaciones=(2, 1), canales=60, semilla=SEMILLA):
    """Error de Ĥ con C4 (5 trayectos al azar) con ecos a chip entero (separación 2) o a medio chip (1).

    Promedia el error relativo (lineal) sobre `canales` realizaciones del canal. Estimadores: dechirp con 5
    retardos, con 9, con los M retardos (el canal a T completo) y las LS de la sección 3.5.
    """
    rng = np.random.default_rng([semilla, 10, 3])
    filas = {}
    for separacion in separaciones:
        errores = {n: [] for n in ("dechirp_5", "dechirp_9", "dechirp_todos", "ls_bin", "ls_coef")}
        for _ in range(canales):
            h = canal_c4(rng, separacion=separacion)
            ventanas = fde.ventanas_preambulo(preambulos_recibidos(h, snr_db, 1, rng))
            estimas = {"dechirp_5": cd.estimar_canal_dechirp(ventanas, 5).h,
                       "dechirp_9": cd.estimar_canal_dechirp(ventanas, 9).h,
                       "dechirp_todos": cd.estimar_canal_dechirp(ventanas, None).h,
                       "ls_bin": fde.estimar_canal_ls(ventanas).h,
                       "ls_coef": fde.estimar_canal_ls_coeficientes(ventanas).h}
            for nombre, est in estimas.items():
                errores[nombre].append(10 ** (cd.error_estimacion_db(est, h) / 10))
        filas[separacion] = {n: float(10 * np.log10(np.mean(e))) for n, e in errores.items()}
    return filas


# ---- Curvas de aprendizaje ------------------------------------------------------------------------

def mse_deslizante(error):
    """MSE medio sobre ventanas de un símbolo que terminan en n = 255, 256, ...: quita el perfil periódico del chirp."""
    potencia = np.mean(np.abs(error) ** 2, axis=0)
    return np.convolve(potencia, np.ones(LARGO_SIMBOLO) / LARGO_SIMBOLO, mode="valid")


def tiempo_convergencia(curva, regimen, fraccion=FRACCION_CONVERGENCIA, inicio=1.0):
    """Primera muestra n (fin de la ventana) en que el MSE excede a `regimen` en ≤ fracción·(inicio − regimen).

    `inicio` = 1 es el MSE con w = 0 (|d|² = 1). La primera ventana termina en n = 255: es el piso de la medida.
    """
    convergido = np.flatnonzero(curva - regimen <= fraccion * (inicio - regimen))
    return int(convergido[0]) + LARGO_SIMBOLO - 1 if convergido.size else None


def aprendizaje(canales=("C1", "C2", "C3"), snr_db=10.0, realizaciones=200, grupos=10, semilla=SEMILLA, mu=config.EQ_MU):
    """MSE del NLMS en el preámbulo desde ceros y con w₀ por dechirp, y el tiempo de convergencia.

    El MSE en régimen es el de los dos últimos upchirps del NLMS desde ceros (los dos terminan en el mismo valor).
    El tiempo es la media entre `grupos` grupos de realizaciones independientes, con su desvío estándar.
    """
    datos = {"snr": float(snr_db), "realizaciones": realizaciones, "mu": mu, "paso_muestras": 16}
    for k, canal in enumerate(canales):
        rng = np.random.default_rng([semilla, 10, 4, k, int(snr_db) + 100])
        rx = preambulos_recibidos(CANALES[canal], snr_db, realizaciones, rng)
        d = senal_deseada(np.tile(_preambulo(), (realizaciones, 1)))
        errores = {"ceros": nlms(rx, d, mu=mu).error,
                   "ini": nlms(rx, d, mu=mu, w0=cd.inicializacion_dechirp(rx)).error}
        curvas = {n: mse_deslizante(e) for n, e in errores.items()}
        regimen = float(np.mean(np.abs(errores["ceros"][:, -2 * LARGO_SIMBOLO:]) ** 2))
        por_grupo = {n: [tiempo_convergencia(mse_deslizante(e[g::grupos]), regimen) for g in range(grupos)]
                     for n, e in errores.items()}
        datos[canal] = {
            "regimen_db": float(10 * np.log10(regimen)),
            "primer_simbolo_db": {n: float(10 * np.log10(np.mean(np.abs(e[:, :LARGO_SIMBOLO]) ** 2)))
                                  for n, e in errores.items()},
            "convergencia": {n: [float(np.mean(t)), float(np.std(t))] for n, t in por_grupo.items()},
            "curva_db": {n: (10 * np.log10(c[::16])).tolist() for n, c in curvas.items()},
        }
    return datos


# ---- |H·W| ---------------------------------------------------------------------------------------------

def _hw_db(h, w, banda):
    f, hf = respuesta_en_frecuencia(h)
    _, wf = respuesta(w)
    return 20 * np.log10(np.abs(hf * wf)[banda(f)])


def respuesta_conjunta(canales=("C1", "C2", "C3"), snrs=(10.0, -8.0), realizaciones=50, semilla=SEMILLA):
    """|H·W| con el ecualizador inicializado, medido como en #8 y contra el Wiener con el canal conocido.

    - `rizado`: pico a pico [dB] en el centro de la banda (|f| < BW/4), mediana sobre realizaciones.
    - `desvio`: raíz del error cuadrático medio [dB] de |H·W| respecto del de Wiener con H y σ² verdaderos, en
      |f| < 0,9·BW/2 (el borde lo domina el salto del chirp), mediana. A SNR baja Wiener no es plano (|H·W| < 1).
    """
    centro = lambda f: np.abs(f) < config.LORA_BW_HZ / 4
    util = lambda f: np.abs(f) < 0.9 * config.LORA_BW_HZ / 2
    datos = {"snr": [float(s) for s in snrs], "realizaciones": realizaciones}
    for k, canal in enumerate(canales):
        h = CANALES[canal]
        genie_h = fde.respuesta_canal(h) * fde.banda_util()
        for i, snr_db in enumerate(snrs):
            rng = np.random.default_rng([semilla, 10, 5, k, i])
            rx = preambulos_recibidos(h, snr_db, realizaciones, rng)
            w0 = cd.inicializacion_dechirp(rx)
            genie = cd.inverso_wiener(genie_h, config.LORA_OS * 10 ** (-snr_db / 10))
            ws = {"w0": w0, "nlms0": entrenar_con_preambulo(rx, _preambulo()).w,
                  "nlms_ini": entrenar_con_preambulo(rx, _preambulo(), w0=w0).w}
            referencia = _hw_db(h, genie, util)
            fila = {"wiener_genie": {"rizado": float(np.ptp(_hw_db(h, genie, centro)))}}
            for nombre, w in ws.items():
                fila[nombre] = {
                    "rizado": float(np.median([np.ptp(_hw_db(h, wi, centro)) for wi in w])),
                    "desvio": float(np.median([np.sqrt(np.mean((_hw_db(h, wi, util) - referencia) ** 2)) for wi in w])),
                }
            datos.setdefault(canal, {})[f"{snr_db:g}"] = fila
    return datos


# ---- SER ----------------------------------------------------------------------------------------------------

def simular_punto_dechirp(canal, snr_db, n_tramas, rng, n_simbolos=config.LORA_PAYLOAD_SIMBOLOS, lote=250,
                          mu=config.EQ_MU):
    """Errores por trama de cada receptor sobre las mismas tramas. `canal` es "AWGN" o uno de CANALES."""
    h = _canal(canal)
    errores = {}
    for desde in range(0, n_tramas, lote):
        simbolos = rng.integers(0, config.LORA_M, (min(lote, n_tramas - desde), n_simbolos))
        tx = simulacion.tramas(simbolos)
        rx = agregar_awgn(aplicar_canal(tx, h), snr_db, rng, potencia_senal=1.0)
        w0 = cd.inicializacion_dechirp(rx)
        retardo = simulacion.RETARDO_FIR + config.EQ_DELTA
        detectados = {"sin": simulacion.demodular_diezmada(rx, simulacion.RETARDO_FIR, n_simbolos)[0]}
        for nombre, w in (("nlms0", entrenar_con_preambulo(rx, tx, mu=mu).w),
                          ("nlms_ini", entrenar_con_preambulo(rx, tx, mu=mu, w0=w0).w), ("w0", w0)):
            detectados[nombre] = simulacion.demodular_diezmada(filtrar(rx, w), retardo, n_simbolos)[0]
        for nombre, d in detectados.items():
            errores.setdefault(nombre, []).append(np.sum(d != simbolos, axis=1))
    return simulacion.Punto(n_simbolos, {k: np.concatenate(v) for k, v in errores.items()})


def diferencia_ser(punto, receptor, referencia="sin"):
    """(ΔSER, semiancho del IC 95 %) de receptor − referencia, apareado por trama (los errores de una trama están
    correlacionados: comparten el ecualizador)."""
    d = (punto.errores[receptor] - punto.errores[referencia]) / punto.simbolos_por_trama
    semiancho = 1.96 * np.std(d, ddof=1) / np.sqrt(d.size) if d.size > 1 else 0.0
    return float(np.mean(d)), float(semiancho)


def simular_ser_dechirp(snrs=None, canales=CANALES_SIM, n_tramas=N_TRAMAS, semilla=SEMILLA, progreso=None):
    """Las curvas en el formato de ser_dechirp.json: SER, errores totales y ΔSER (con IC 95 %) respecto de `sin`."""
    snrs = SNR_DB if snrs is None else snrs
    datos = {"snr": [float(s) for s in snrs]}
    for k, canal in enumerate(canales):
        for i, snr_db in enumerate(snrs):
            punto = simular_punto_dechirp(canal, snr_db, n_tramas, np.random.default_rng([semilla, 10, 6, k, i]))
            for receptor in RECEPTORES:
                datos.setdefault(f"{canal}_{receptor}", []).append(punto.ser(receptor))
                datos.setdefault(f"{canal}_errores_{receptor}", []).append(int(np.sum(punto.errores[receptor])))
            for receptor in ("nlms0", "nlms_ini", "w0"):
                datos.setdefault(f"{canal}_dif_{receptor}", []).append(diferencia_ser(punto, receptor))
            if progreso:
                progreso(canal, snr_db, punto)
    datos.update({"mu_nlms": config.EQ_MU, "tramas": n_tramas, "simbolos_por_trama": config.LORA_PAYLOAD_SIMBOLOS,
                  "semilla": semilla})
    return datos


def _mostrar(canal, snr_db, punto):
    print(f"{canal:5s} {snr_db:6.1f} dB  " + "  ".join(f"{r} {punto.ser(r):.3g}" for r in RECEPTORES), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tramas", type=int, default=N_TRAMAS)
    parser.add_argument("--estudio", action="store_true", help="μ̃ de la identificación de planta y C4")
    args = parser.parse_args(argv)

    if args.estudio:
        n = max(args.tramas // 20, 2)
        print("Identificacion de planta con LMS (C1): error de H [dB] segun mu y SNR")
        for snr_db, fila in estudio_mu_lms(realizaciones=n).items():
            print(f"SNR {snr_db:5.1f} dB: " + "  ".join(f"mu={mu:g} {e:6.1f}" for mu, e in fila.items()))
        print("\nC4: error de H [dB] a -8 dB (separacion 2 = ecos a chip entero, 1 = a medio chip)")
        for separacion, fila in estudio_c4(canales=n).items():
            print(f"separacion {separacion}: " + "  ".join(f"{k} {v:6.1f}" for k, v in fila.items()))
        return

    if args.tramas == N_TRAMAS:
        estimacion = {"error": error_vs_snr(), "aprendizaje": {f"{s:g}": aprendizaje(snr_db=s) for s in (10.0, -8.0)},
                      "respuesta_conjunta": respuesta_conjunta()}
        (CARPETA / "estimacion_dechirp.json").write_text(json.dumps(estimacion) + "\n", encoding="utf-8")
        print(f"-> {CARPETA / 'estimacion_dechirp.json'}", flush=True)
    datos = simular_ser_dechirp(n_tramas=args.tramas, progreso=_mostrar)
    if args.tramas != N_TRAMAS:
        print("prueba rapida: no se escribe nada")
        return
    (CARPETA / "ser_dechirp.json").write_text(json.dumps(datos) + "\n", encoding="utf-8")
    print(f"-> {CARPETA / 'ser_dechirp.json'}")


if __name__ == "__main__":
    main()
