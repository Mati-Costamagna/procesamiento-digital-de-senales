"""Curvas SER vs SNR del FDE sin prefijo cíclico (issue #12): cancelación de ISI y overlap-save.

    python simulacion_fde_sin_cp.py              # 1000 tramas por punto: ser_fde_sin_cp.json
    python simulacion_fde_sin_cp.py --tramas 50  # prueba rápida, no escribe nada
    python simulacion_fde_sin_cp.py --estudio    # eco largo, estimación de coeficientes y costo, por consola

La figura (ser_fde_sin_cp) la dibuja `figuras.py`. Los receptores y la decisión sobre cuál portar a C
están en `fde_sin_cp.py`.

Condiciones de `simulacion_fde.py` (SF = 7, OS = 2, sincronismo ideal, AWGN referida a BW, tramas de 32
símbolos, mismo preámbulo y mismo estimador de Ĥ con L = 9 coeficientes) con tramas estándar, sin prefijo.
Todos los receptores sin prefijo ven las mismas tramas y el mismo ruido (apareados). La variante (a) lleva
FDE_N_CP = 8 muestras de prefijo por símbolo: ve los mismos símbolos y, en el preámbulo y en cada bloque, el
mismo ruido (`ruido_con_prefijo`; el ruido de las muestras del prefijo no se usa), así que la diferencia
con "bloque" es sólo la ISI y la circularidad.

Receptores (ver `fde_sin_cp.py`):
- sin, nlms: como en #9, sin prefijo.
- cp, cp_genie: variante (a) con N_cp = 8, MMSE con Ĥ de L coeficientes y con el canal conocido.
- bloque (b0): MMSE por bloque ignorando la ISI; bloque_suave: lo mismo con W ventaneado como el FIR.
- cancelacion (b1): resta la cola del símbolo anterior (decidido) con ĥ.
- cancelacion_restauracion (b1r): además suma la cola propia con la primera decisión; _suave: con W ventaneado.
- oraculo: b1r con los símbolos anteriores verdaderos (la cota de la propagación de errores).
- overlap_save (b2): FIR de 17 coeficientes derivado de la MMSE, aplicado a la señal continua por bloques.
- bloque_genie, cancelacion_restauracion_genie: con el canal y el ruido verdaderos.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import config
import fde
import fde_sin_cp as fsc
import simulacion
import simulacion_fde as sf
from channels import CANALES, agregar_awgn, aplicar_canal, canal_c4
from equalizer import entrenar_con_preambulo, filtrar

CARPETA = simulacion.CARPETA
SEMILLA = 2026
SNR_DB = [float(s) for s in range(-14, -1)]
N_TRAMAS = 1000
N = config.FDE_N_FFT
L = config.FDE_N_CP + 1
CANAL_C4 = canal_c4(np.random.default_rng([SEMILLA, 12, 4]))      # una realización fija de C4 (memoria de 8 muestras)
CANALES_SIM = ["AWGN", "C1", "C2", "C3", "C4"]
RECEPTORES = ("sin", "nlms", "cp", "cp_genie", "bloque", "bloque_suave", "cancelacion", "cancelacion_restauracion",
              "cancelacion_restauracion_suave", "oraculo", "overlap_save", "bloque_genie",
              "cancelacion_restauracion_genie")
# (a, b): la diferencia de errores a − b, apareada por trama, se guarda en el JSON
PARES = (("overlap_save", "nlms"), ("overlap_save", "bloque"), ("overlap_save", "cp"), ("bloque", "cp"),
         ("cancelacion_restauracion", "bloque"), ("cancelacion_restauracion", "cp"), ("bloque_suave", "bloque"),
         ("overlap_save", "bloque_suave"), ("cancelacion_restauracion", "oraculo"), ("bloque", "nlms"))


def respuesta_al_impulso(canal):
    """El FIR de un canal de la simulación: "AWGN", C1-C3 (channels.py) o la realización fija de C4."""
    if canal == "AWGN":
        return np.ones(1, dtype=complex)
    return CANAL_C4 if canal == "C4" else CANALES[canal]


def ruido_con_prefijo(z, n_bloques, n_cp, inicio=simulacion.INICIO_PAYLOAD):
    """El ruido z de una trama sin prefijo, llevado a la trama con prefijo: igual en el preámbulo y en los bloques.

    En las muestras del prefijo (que el receptor descarta) y en el silencio final vale cero.
    """
    z = np.asarray(z)
    zcp = np.zeros(z.shape[:-1] + (inicio + n_bloques * (N + n_cp) + N,), dtype=complex)
    zcp[..., :inicio] = z[..., :inicio]
    bloques = z[..., inicio: inicio + n_bloques * N].reshape(z.shape[:-1] + (n_bloques, N))
    cuerpo = zcp[..., inicio: inicio + n_bloques * (N + n_cp)].reshape(z.shape[:-1] + (n_bloques, N + n_cp))
    cuerpo[..., n_cp:] = bloques
    return zcp


def diferencia_pareada(a, b):
    """(Σ(a − b), su error estándar) para los errores por trama de dos receptores sobre las mismas tramas."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if np.all(d == d[0]):
        return int(d.sum()), 0.0
    return int(d.sum()), float(np.sqrt(d.size) * np.std(d, ddof=1))


def simular_punto_sin_cp(canal, snr_db, n_tramas, rng, n_simbolos=config.LORA_PAYLOAD_SIMBOLOS, lote=250,
                         mu=config.EQ_MU, receptores=RECEPTORES, n_cp=config.FDE_N_CP):
    """Errores por trama de cada receptor sobre las mismas tramas. `canal` es "AWGN", C1-C4."""
    h = respuesta_al_impulso(canal)
    h_l = np.zeros(L, dtype=complex)
    h_l[: len(h)] = h
    inicio = simulacion.INICIO_PAYLOAD
    pide = set(receptores)
    banda = fde.banda_util().astype(complex)
    todos = rng.integers(0, config.LORA_M, (n_tramas, n_simbolos))
    errores = {}
    for desde in range(0, n_tramas, lote):
        simbolos = todos[desde: desde + lote]
        tx = simulacion.tramas(simbolos)
        z = agregar_awgn(np.zeros_like(tx), snr_db, rng, potencia_senal=1.0)
        rx = aplicar_canal(tx, h) + z
        est = fde.estimar_canal_ls_coeficientes(fde.ventanas_preambulo(rx))
        sigma = sf.ruido_por_bin(snr_db)
        det = {}
        if "sin" in pide:
            bl = rx[..., inicio: inicio + n_simbolos * N].reshape(rx.shape[:-1] + (n_simbolos, N))
            det["sin"] = fde.demodular_bloques(bl, fde.ventanas_preambulo(rx, descartar=0), banda)
        if "nlms" in pide:
            y = filtrar(rx, entrenar_con_preambulo(rx, tx, mu=mu).w)
            r = config.EQ_DELTA
            yb = y[..., r + inicio: r + inicio + n_simbolos * N].reshape(y.shape[:-1] + (n_simbolos, N))
            det["nlms"] = fde.demodular_bloques(yb, fde.ventanas_preambulo(y[..., r:], descartar=0), banda)
        if pide & {"cp", "cp_genie"}:
            rx_cp = aplicar_canal(sf.tramas_con_cp(simbolos, n_cp), h) + ruido_con_prefijo(z, n_simbolos, n_cp)
            est_cp = fde.estimar_canal_ls_coeficientes(fde.ventanas_preambulo(rx_cp))
            prea = fde.ventanas_preambulo(rx_cp, descartar=0)
            bl = fde.quitar_prefijo(rx_cp, n_simbolos, n_cp, inicio=inicio)
            det["cp"] = fde.demodular_bloques(bl, prea, fde.ecualizador_mmse(est_cp.h, est_cp.ruido))
            det["cp_genie"] = fde.demodular_bloques(bl, prea, fde.ecualizador_mmse(fde.respuesta_canal(h), sigma))
        for nombre in fsc.RECEPTORES_SIN_CP:
            if nombre in pide:
                det[nombre] = fsc.demodular_sin_cp(rx, est.coeficientes, est.ruido, n_simbolos, receptor=nombre,
                                                   oraculo=simbolos)
        if "bloque_suave" in pide:
            det["bloque_suave"] = fsc.demodular_sin_cp(rx, est.coeficientes, est.ruido, n_simbolos,
                                                       receptor="bloque", suavizar=True)
        if "cancelacion_restauracion_suave" in pide:
            det["cancelacion_restauracion_suave"] = fsc.demodular_sin_cp(
                rx, est.coeficientes, est.ruido, n_simbolos, receptor="cancelacion_restauracion", suavizar=True)
        for nombre in ("bloque", "cancelacion_restauracion"):
            if nombre + "_genie" in pide:
                det[nombre + "_genie"] = fsc.demodular_sin_cp(rx, h_l, sigma, n_simbolos, receptor=nombre)
        for nombre, d in det.items():
            errores.setdefault(nombre, []).append(np.sum(d != simbolos, axis=1))
    return simulacion.Punto(n_simbolos, {k: np.concatenate(v) for k, v in errores.items()})


def _punto(args):
    canal, snr_db, n_tramas, semilla_rng = args
    return simular_punto_sin_cp(canal, snr_db, n_tramas, np.random.default_rng(semilla_rng))


def simular_ser_sin_cp(snrs=None, canales=CANALES_SIM, n_tramas=N_TRAMAS, semilla=SEMILLA, progreso=None,
                       procesos=1):
    """Las curvas en el formato de ser_fde_sin_cp.json. Cada punto usa su generador [semilla, 12, canal, SNR]."""
    snrs = SNR_DB if snrs is None else snrs
    tareas = [(canal, snr_db, n_tramas, [semilla, 12, k, i])
              for k, canal in enumerate(canales) for i, snr_db in enumerate(snrs)]
    if procesos > 1:
        with ProcessPoolExecutor(max_workers=procesos) as pool:
            puntos = list(pool.map(_punto, tareas))
    else:
        puntos = map(_punto, tareas)
    datos = {"snr": [float(s) for s in snrs]}
    pares = {}
    for (canal, snr_db, _, _), punto in zip(tareas, puntos):
        for receptor in RECEPTORES:
            datos.setdefault(f"{canal}_{receptor}", []).append(punto.ser(receptor))
            datos.setdefault(f"{canal}_{receptor}_errores", []).append(int(np.sum(punto.errores[receptor])))
        for a, b in PARES:
            pares.setdefault(f"{canal}|{a}|{b}", []).append(list(diferencia_pareada(punto.errores[a], punto.errores[b])))
        if progreso:
            progreso(canal, snr_db, punto)
    datos.update({"pares": pares, "n_cp": config.FDE_N_CP, "largo_fir": fsc.FIR_LARGO, "mu_nlms": config.EQ_MU,
                  "tramas": n_tramas, "simbolos_por_trama": config.LORA_PAYLOAD_SIMBOLOS, "semilla": semilla})
    return datos


# ---- Estudio: eco largo, estimación de los coeficientes y costo -------------------------

def ganancia_ruido_coeficientes(largo):
    """Cuánto amplifica el LS de `largo` coeficientes (T/2) el ruido de Ȳ: ‖pinv‖²_F · mediana del |X|² de la banda."""
    p = fde.pseudoinversa_ls(largo)
    return float(np.sum(np.abs(p) ** 2) / largo * np.median(np.abs(fde.espectro_upchirp()[fde.BINS_BANDA]) ** 2))


def estudio_eco_largo(retardos=(16, 32, 64), snr_db=-8.0, n_tramas=200, semilla=SEMILLA):
    """Un eco de potencia 0,3 a `retardo` muestras: errores con el canal conocido, sin ISI y con cada variante.

    Se usa el canal exacto para cancelar (el LS con tantos coeficientes no lo estima: ver
    `ganancia_ruido_coeficientes`). La variante (a) lleva un prefijo de `retardo` muestras.
    """
    filas = []
    for j, d in enumerate(retardos):
        h = np.zeros(d + 1, dtype=complex)
        h[0], h[d] = np.sqrt(0.7), np.sqrt(0.3) * np.exp(1j * np.pi / 3)
        rng = np.random.default_rng([semilla, 12, 200, j])
        simbolos = rng.integers(0, config.LORA_M, (n_tramas, config.LORA_PAYLOAD_SIMBOLOS))
        n = simbolos.shape[1]
        sigma = sf.ruido_por_bin(snr_db)
        tx = simulacion.tramas(simbolos)
        z = agregar_awgn(np.zeros_like(tx), snr_db, rng, potencia_senal=1.0)
        rx = aplicar_canal(tx, h) + z
        errores = {}
        for nombre, receptor in (("bloque", "bloque"), ("cancelacion_restauracion", "cancelacion_restauracion"),
                                 ("overlap_save", "overlap_save")):
            kw = {"largo_fir": 2 * d + 1} if receptor == "overlap_save" else {}
            detectados = fsc.demodular_sin_cp(rx, np.tile(h, (n_tramas, 1)), sigma, n, receptor=receptor, **kw)
            errores[nombre] = int(np.sum(detectados != simbolos))
        # sin ISI: la misma señal por un canal circular (cada bloque aislado), la cota de cualquier cancelación
        bloques = simulacion.tramas(simbolos)[..., simulacion.INICIO_PAYLOAD:][..., : n * N].reshape(n_tramas, n, N)
        circular = np.fft.ifft(np.fft.fft(bloques, axis=-1) * fde.respuesta_canal(h)[None, None, :], axis=-1)
        cabecera = simulacion.tramas(simbolos)[..., : simulacion.INICIO_PAYLOAD]
        rx_ideal = np.concatenate([aplicar_canal(cabecera, h), circular.reshape(n_tramas, -1),
                                   np.zeros((n_tramas, N), dtype=complex)], axis=1) + z
        errores["sin_isi"] = int(np.sum(fsc.demodular_sin_cp(rx_ideal, np.tile(h, (n_tramas, 1)), sigma, n,
                                                             receptor="bloque") != simbolos))
        rx_cp = aplicar_canal(sf.tramas_con_cp(simbolos, d), h) + ruido_con_prefijo(z, n, d)
        bl = fde.quitar_prefijo(rx_cp, n, d, inicio=simulacion.INICIO_PAYLOAD)
        errores["cp"] = int(np.sum(fde.demodular_bloques(
            bl, fde.ventanas_preambulo(rx_cp, descartar=0), fde.ecualizador_mmse(fde.respuesta_canal(h), sigma))
            != simbolos))
        filas.append({"retardo": d, "snr": snr_db, "simbolos": n_tramas * n, "errores": errores,
                      "perdida_cp": sf.perdida_por_prefijo(d)})
    return filas


def _mostrar(canal, snr_db, punto):
    print(f"{canal:5s} {snr_db:6.1f} dB  " + "  ".join(
        f"{r} {int(punto.errores[r].sum())}" for r in ("sin", "nlms", "cp", "bloque", "cancelacion_restauracion",
                                                      "overlap_save")), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tramas", type=int, default=N_TRAMAS)
    parser.add_argument("--procesos", type=int, default=1, help="procesos en paralelo (el resultado no cambia)")
    parser.add_argument("--estudio", action="store_true", help="eco largo, estimación de coeficientes y costo")
    args = parser.parse_args(argv)

    if args.estudio:
        print("Ganancia de ruido del LS de L coeficientes a T/2 (relativa a L = 9)")
        base = ganancia_ruido_coeficientes(9)
        for largo in (5, 9, 17, 33):
            print(f"L = {largo:2d}: {10 * np.log10(ganancia_ruido_coeficientes(largo) / base):6.1f} dB")
        n_tramas = max(args.tramas, 1)
        print(f"\nEco de potencia 0,3 a d muestras, canal conocido, {n_tramas} tramas (errores de {n_tramas * 32})")
        for fila in estudio_eco_largo(n_tramas=n_tramas):
            tasa, db = fila["perdida_cp"]
            print(f"d = {fila['retardo']:2d} a {fila['snr']:.0f} dB: "
                  + "  ".join(f"{k} {v}" for k, v in fila["errores"].items())
                  + f"  (prefijo de d: -{100 * tasa:.1f} % de tasa)")
        print("\nCosto por simbolo (multiplicaciones complejas, FFT radix-2 = N/2 log2 N)")
        for nombre, c in fsc.costo_por_simbolo().items():
            print(f"{nombre:26s} {c['multiplicaciones']:6d}  {c['detalle']}")
        return

    datos = simular_ser_sin_cp(n_tramas=args.tramas, progreso=_mostrar, procesos=args.procesos)
    if args.tramas != N_TRAMAS:
        print("prueba rapida: no se escribe nada")
        return
    (CARPETA / "ser_fde_sin_cp.json").write_text(json.dumps(datos) + "\n", encoding="utf-8")
    print(f"-> {CARPETA / 'ser_fde_sin_cp.json'}")


if __name__ == "__main__":
    main()
