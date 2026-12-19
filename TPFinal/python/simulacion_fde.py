"""Curvas SER vs SNR del FDE (issue #9): ZF y MMSE con el canal estimado en el preámbulo.

    python simulacion_fde.py              # 1000 tramas por punto: ser_fde.json (≈ 12 min)
    python simulacion_fde.py --tramas 50  # prueba rápida, no escribe nada
    python simulacion_fde.py --estudio    # prefijo cíclico y calidad de la estimación, por consola

La figura (ser_fde) la dibuja `figuras.py`.

Condiciones de la sección 7 (SF = 7, OS = 2, sincronismo ideal, AWGN referida
a BW, 1000 tramas de 32 símbolos por punto), salvo dos cosas:
- El payload lleva un prefijo cíclico de FDE_N_CP muestras por símbolo
  (variante (a) de la sección 3.5); el preámbulo queda igual.
- El diezmado es el de la FFT del FDE (pasabajos ideal: `fde.demodular_bloques`)
  y no el FIR de 33 coeficientes.

Todos los receptores ven las mismas tramas y el mismo ruido, y comparten la
cadena de `fde.demodular_bloques`:
- sin: W = la máscara de la banda útil.
- nlms: el NLMS de diseño (config.EQ_MU) entrenado con el preámbulo y
  congelado; filtra en el tiempo y después pasa por la misma cadena.
- zf, mmse: Ĥ_LS por bin y σ̂² del preámbulo (Ec. 10).
- zf_l, mmse_l: Ĥ con los L = FDE_N_CP + 1 coeficientes estimados por LS.
- zf_genie, mmse_genie: el canal y el ruido verdaderos (la cota).
"""
import argparse
import json

import numpy as np

import config
import fde
import simulacion
from channels import CANALES, agregar_awgn, aplicar_canal
from equalizer import entrenar_con_preambulo, filtrar
from frame import generar_trama
from waveform import modular, upchirp

CARPETA = simulacion.CARPETA
SEMILLA = 2026
SNR_DB = [float(s) for s in range(-14, 1)]
CANALES_SIM = ["AWGN", "C1", "C2", "C3"]
N_TRAMAS = 1000
RECEPTORES = ("sin", "nlms", "zf", "mmse", "zf_l", "mmse_l", "zf_genie", "mmse_genie")
N = config.FDE_N_FFT


def tramas_con_cp(simbolos, n_cp=config.FDE_N_CP, sf=config.LORA_SF, os=config.LORA_OS):
    """Una trama por fila (preámbulo + SFD + payload con prefijo) seguida de un símbolo de silencio."""
    simbolos = np.atleast_2d(simbolos)
    cabecera = generar_trama(np.empty(0, dtype=np.int64), sf, os)
    largo = (1 << sf) * os
    payload = fde.agregar_prefijo(modular(simbolos.ravel(), sf, os).reshape(simbolos.shape + (largo,)), n_cp)
    silencio = np.zeros((simbolos.shape[0], largo), dtype=complex)
    return np.concatenate([np.tile(cabecera, (simbolos.shape[0], 1)), payload, silencio], axis=1)


def perdida_por_prefijo(n_cp, n=N):
    """(fracción de la tasa, dB de Eb/N0) que cuesta un prefijo de n_cp muestras por símbolo."""
    if n_cp == 0:
        return 0.0, 0.0
    return n_cp / (n + n_cp), float(10 * np.log10(1 + n_cp / n))


def ruido_por_bin(snr_db):
    """σ² de cada bin de la FFT con la AWGN referida a BW: N·OS/SNR."""
    return N * config.LORA_OS * 10 ** (-snr_db / 10)


def ecualizadores(rx, h, snr_db):
    """W de cada receptor en frecuencia: con el preámbulo de `rx` y, para la cota, con `h` y la SNR."""
    ventanas = fde.ventanas_preambulo(rx)
    por_bin = fde.estimar_canal_ls(ventanas)
    con_l = fde.estimar_canal_ls_coeficientes(ventanas)
    real = fde.respuesta_canal(h)
    return {
        "sin": fde.banda_util().astype(complex),
        "zf": fde.ecualizador_zf(por_bin.h),
        "mmse": fde.ecualizador_mmse(por_bin.h, por_bin.ruido),
        "zf_l": fde.ecualizador_zf(con_l.h),
        "mmse_l": fde.ecualizador_mmse(con_l.h, con_l.ruido),
        "zf_genie": fde.ecualizador_zf(real),
        "mmse_genie": fde.ecualizador_mmse(real, ruido_por_bin(snr_db)),
    }


def simular_punto_fde(canal, snr_db, n_tramas, rng, n_cp=config.FDE_N_CP, n_simbolos=config.LORA_PAYLOAD_SIMBOLOS,
                      lote=250, mu=config.EQ_MU, nlms=True):
    """Errores por trama de cada receptor sobre las mismas tramas. `canal` es "AWGN" o uno de CANALES."""
    h = np.ones(1, dtype=complex) if canal == "AWGN" else CANALES[canal]
    inicio = simulacion.INICIO_PAYLOAD
    errores = {}
    for desde in range(0, n_tramas, lote):
        simbolos = rng.integers(0, config.LORA_M, (min(lote, n_tramas - desde), n_simbolos))
        tx = tramas_con_cp(simbolos, n_cp)
        rx = agregar_awgn(aplicar_canal(tx, h), snr_db, rng, potencia_senal=1.0)
        preambulo = fde.ventanas_preambulo(rx, descartar=0)
        bloques = fde.quitar_prefijo(rx, n_simbolos, n_cp, inicio=inicio)
        detectados = {nombre: fde.demodular_bloques(bloques, preambulo, w)
                      for nombre, w in ecualizadores(rx, h, snr_db).items()}
        if nlms:
            y = filtrar(rx, entrenar_con_preambulo(rx, tx, mu=mu).w)
            retardo = config.EQ_DELTA
            detectados["nlms"] = fde.demodular_bloques(
                fde.quitar_prefijo(y, n_simbolos, n_cp, inicio=inicio + retardo),
                fde.ventanas_preambulo(y[..., retardo:], descartar=0), fde.banda_util().astype(complex))
        for nombre in RECEPTORES:
            if nombre in detectados:
                errores.setdefault(nombre, []).append(np.sum(detectados[nombre] != simbolos, axis=1))
    return simulacion.Punto(n_simbolos, {k: np.concatenate(v) for k, v in errores.items()})


def simular_ser_fde(snrs=None, canales=CANALES_SIM, n_tramas=N_TRAMAS, semilla=SEMILLA, n_cp=config.FDE_N_CP,
                    progreso=None):
    """Las curvas en el formato de ser_fde.json. Cada punto usa su generador [semilla, 9, canal, SNR]."""
    snrs = SNR_DB if snrs is None else snrs
    datos = {"snr": [float(s) for s in snrs]}
    for k, canal in enumerate(canales):
        for i, snr_db in enumerate(snrs):
            punto = simular_punto_fde(canal, snr_db, n_tramas, np.random.default_rng([semilla, 9, k, i]), n_cp)
            for receptor in RECEPTORES:
                datos.setdefault(f"{canal}_{receptor}", []).append(punto.ser(receptor))
            if progreso:
                progreso(canal, snr_db, punto)
    datos.update({"n_cp": n_cp, "mu_nlms": config.EQ_MU, "tramas": n_tramas,
                  "simbolos_por_trama": config.LORA_PAYLOAD_SIMBOLOS, "semilla": semilla})
    return datos


# ---- Estudio: prefijo cíclico y calidad de la estimación -----------------------------

def estudio_prefijo(n_cps=(0, 4, 8, 16), snrs=(-10.0, -8.0), n_tramas=500, semilla=SEMILLA):
    """SER de mmse_l y mmse_genie para cada N_cp, con la pérdida de tasa que cuesta."""
    filas = []
    for j, n_cp in enumerate(n_cps):
        fila = {"n_cp": n_cp, "perdida": perdida_por_prefijo(n_cp), "ser": {}}
        for k, canal in enumerate(("C1", "C2", "C3")):
            for i, snr_db in enumerate(snrs):
                punto = simular_punto_fde(canal, snr_db, n_tramas, np.random.default_rng([semilla, 9, 100 + j, k, i]),
                                          n_cp, nlms=False)
                fila["ser"][(canal, snr_db)] = (punto.ser("mmse_l"), punto.ser("mmse_genie"))
        filas.append(fila)
    return filas


def calidad_estimacion(snrs=(-12.0, -8.0, -4.0, 0.0), canal="C2", realizaciones=500, semilla=SEMILLA):
    """MSE de Ĥ en la banda útil (por bin y con L coeficientes) contra la teoría, y el sesgo de σ̂²."""
    h = CANALES[canal]
    preambulo = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)
    banda = fde.banda_util()
    x2 = np.abs(fde.espectro_upchirp()[banda]) ** 2
    filas = []
    for i, snr_db in enumerate(snrs):
        rng = np.random.default_rng([semilla, 9, 200, i])
        rx = agregar_awgn(aplicar_canal(np.tile(preambulo, (realizaciones, 1)), h), snr_db, rng, potencia_senal=1.0)
        ventanas = fde.ventanas_preambulo(rx)
        real = fde.respuesta_canal(h)[banda]
        por_bin = fde.estimar_canal_ls(ventanas)
        con_l = fde.estimar_canal_ls_coeficientes(ventanas)
        filas.append({
            "snr": snr_db,
            "por_bin": float(np.mean(np.abs(por_bin.h[:, banda] - real) ** 2)),
            "teoria_por_bin": float(np.mean(ruido_por_bin(snr_db) / (config.FDE_UPCHIRPS * x2))),
            "con_l": float(np.mean(np.abs(con_l.h[:, banda] - real) ** 2)),
            "sesgo_ruido": float(np.mean(por_bin.ruido) / ruido_por_bin(snr_db)),
        })
    return filas


def _mostrar(canal, snr_db, punto):
    print(f"{canal:5s} {snr_db:6.1f} dB  " + "  ".join(f"{r} {punto.ser(r):.3g}" for r in RECEPTORES),
          flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tramas", type=int, default=N_TRAMAS)
    parser.add_argument("--estudio", action="store_true", help="prefijo cíclico y calidad de la estimación")
    args = parser.parse_args(argv)

    if args.estudio:
        print("Calidad de la estimacion en C2 (MSE de H en la banda util, dB respecto de |H|^2 = 1)")
        print("SNR     por bin  teoria  L coef.  sigma2 estimada / real")
        for fila in calidad_estimacion():
            print(f"{fila['snr']:5.0f}  {10 * np.log10(fila['por_bin']):7.1f} {10 * np.log10(fila['teoria_por_bin']):7.1f}"
                  f"  {10 * np.log10(fila['con_l']):7.1f}  {fila['sesgo_ruido']:.3f}")
        n_tramas = max(args.tramas // 2, 1)
        print(f"\nPrefijo ciclico: SER de mmse_l / mmse_genie ({n_tramas} tramas)")
        for fila in estudio_prefijo(n_tramas=n_tramas):
            tasa, db = fila["perdida"]
            print(f"N_cp = {fila['n_cp']:2d} (tasa -{100 * tasa:.1f} %, Eb/N0 +{db:.2f} dB): "
                  + "  ".join(f"{c} {s:+.0f} dB {l:.2e}/{g:.2e}" for (c, s), (l, g) in fila["ser"].items()))
        return

    datos = simular_ser_fde(n_tramas=args.tramas, progreso=_mostrar)
    if args.tramas != N_TRAMAS:
        print("prueba rapida: no se escribe nada")
        return
    (CARPETA / "ser_fde.json").write_text(json.dumps(datos) + "\n", encoding="utf-8")
    print(f"-> {CARPETA / 'ser_fde.json'}")


if __name__ == "__main__":
    main()
