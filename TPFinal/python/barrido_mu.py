"""Barrido del paso del NLMS: la evidencia de EQ_MU y EQ_SNR_MIN_DB (#8, decisión 0001).

    python barrido_mu.py              # 1000 tramas por punto: barrido_mu.json (≈ 15 min)
    python barrido_mu.py --tramas 20  # prueba rápida, no escribe nada

Para cada configuración (μ̃ y normalización del paso) mide, con las mismas
tramas y el mismo ruido que ser.json (generador [SEMILLA, canal, SNR] de
`simulacion.simular_ser`):

- la SER del NLMS en la grilla de la sección 7 (C1–C3, −14 a −4 dB) y los
  errores por tramo de SNR, con la razón contra el paso de diseño y su
  intervalo de confianza;
- la SER del receptor conmutado para cada umbral de EQ_SNR_MIN_DB (ecualiza
  sólo si la SNR estimada con el preámbulo llega al umbral);
- la ondulación pico a pico de |H·W| en |f| < BW/4 (C1 a 10 dB, una
  realización del preámbulo por semilla), y la de Wiener como referencia;
- el MSE del payload con los coeficientes congelados (C1–C3 a 10, 0 y −6 dB).

Con μ̃ = 0,05 y normalización instantánea reproduce la rama "eq" de ser.json:
es el control de que las tramas son las mismas. Reemplaza los scripts del
barrido que quedaron fuera del repositorio cuando se decidió EQ_MU.
"""
import argparse
import json

import numpy as np
from scipy.stats import beta

import config
import simulacion as sim
from channels import CANALES, agregar_awgn, aplicar_canal, respuesta_en_frecuencia
from equalizer import entrenar_con_preambulo, filtrar, respuesta, senal_deseada, wiener
from waveform import upchirp

CARPETA = sim.CARPETA
CONFIGURACIONES = ((0.01, "instantanea"), (0.02, "instantanea"), (0.05, "instantanea"), (0.02, "bloque"))
UMBRALES_DB = (-15.0, -14.5, -14.0, -13.5, -13.0, -12.5, -12.0, -11.0)
TRAMOS = {"-14..-10": (-14.0, -10.0), "-9..-4": (-9.0, -4.0)}
REALIZACIONES_RIPPLE = 60
SNR_MSE_DB = (10.0, 0.0, -6.0)
TRAMAS_MSE = 200


def clave(mu, normalizacion):
    """Nombre de una configuración en barrido_mu.json: "0.02" o "0.02_bloque"."""
    return f"{mu:g}" + ("" if normalizacion == "instantanea" else f"_{normalizacion}")


def razon_errores(referencia, otro):
    """otro / referencia con su IC del 95 %.

    Con la misma exposición (mismos símbolos), condicionado al total cada error
    es de uno u otro con probabilidad fija: el intervalo sale de la binomial
    (Clopper-Pearson) y se traduce a la razón.
    """
    n = referencia + otro
    bajo_p = beta.ppf(0.025, referencia, otro + 1) if referencia > 0 else 0.0
    alto_p = beta.ppf(0.975, referencia + 1, otro) if otro > 0 else 1.0
    razon = otro / referencia if referencia > 0 else np.inf
    return (float(razon), float((1 - alto_p) / alto_p) if n else 0.0,
            float((1 - bajo_p) / bajo_p) if bajo_p > 0 else np.inf)


def errores_conmutado(errores_eq, errores_sin, snr_estimada, umbral_db):
    """Errores del receptor que ecualiza sólo las tramas con SNR estimada ≥ umbral."""
    return int(np.sum(np.where(np.asarray(snr_estimada) >= umbral_db, errores_eq, errores_sin)))


def _barrer_ser(mu, normalizacion, n_tramas, semilla, snrs, canales, indices_snr):
    """Errores por trama del NLMS y sin ecualizar, y la SNR estimada, en cada punto."""
    puntos = {}
    for canal in canales:
        k = ["AWGN", *sim.CANALES_SIM].index(canal)        # el mismo generador que simular_ser
        for i, snr_db in zip(indices_snr, snrs):
            puntos[(canal, snr_db)] = sim.simular_punto(canal, snr_db, n_tramas, np.random.default_rng([semilla, k, i]),
                                                        mu=mu, normalizacion=normalizacion)
    return puntos


def ripple_hw(mu, normalizacion, realizaciones=REALIZACIONES_RIPPLE, canal="C1", snr_db=10.0):
    """Ondulación pico a pico de |H·W| en |f| < BW/4 [dB], una por realización (y la de Wiener)."""
    preambulo = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)
    f, h = respuesta_en_frecuencia(CANALES[canal])
    banda = np.abs(f) < config.LORA_BW_HZ / 4

    def ripple(w):
        hw = 20 * np.log10(np.abs(h[banda] * respuesta(w)[1][banda]))
        return float(hw.max() - hw.min())

    nlms, optimo = [], []
    for semilla in range(realizaciones):                 # como simulacion.respuesta_conjunta(semilla=…)
        rx = agregar_awgn(aplicar_canal(preambulo, CANALES[canal]), snr_db, np.random.default_rng([semilla, 200]),
                          potencia_senal=1.0)
        nlms.append(ripple(entrenar_con_preambulo(rx, preambulo, mu=mu, normalizacion=normalizacion).w))
        optimo.append(ripple(wiener(rx, senal_deseada(preambulo)).w))
    return nlms, optimo


def mse_payload(mu, normalizacion, canales=sim.CANALES_SIM, n_tramas=TRAMAS_MSE, semilla=sim.SEMILLA):
    """MSE del payload [dB] con los coeficientes entrenados con el preámbulo y congelados."""
    rng = np.random.default_rng([semilla, 500])
    inicio = sim.INICIO_PAYLOAD + config.EQ_DELTA
    payload = slice(inicio, inicio + config.LORA_PAYLOAD_SIMBOLOS * config.LORA_MUESTRAS_SIMBOLO)
    resultado = {}
    for canal in canales:
        for snr_db in SNR_MSE_DB:
            tx = sim.tramas(rng.integers(0, config.LORA_M, (n_tramas, config.LORA_PAYLOAD_SIMBOLOS)))
            rx = agregar_awgn(aplicar_canal(tx, CANALES[canal]), snr_db, rng, potencia_senal=1.0)
            w = entrenar_con_preambulo(rx, tx, mu=mu, normalizacion=normalizacion).w
            e = filtrar(rx, w) - senal_deseada(tx)
            resultado.setdefault(canal, []).append(float(10 * np.log10(np.mean(np.abs(e[:, payload]) ** 2))))
    return resultado


def _umbrales(puntos, simbolos):
    """SER del receptor conmutado sumada sobre la grilla, por umbral (y ecualizando siempre / el mejor por punto)."""
    def total(umbral_db):
        return sum(errores_conmutado(p.errores["eq"], p.errores["sin"], p.snr_estimada, umbral_db) / simbolos
                   for p in puntos.values())
    resultado = {"siempre": total(-np.inf), "oraculo": sum(min(p.ser("eq"), p.ser("sin")) for p in puntos.values())}
    resultado.update({str(u): total(u) for u in UMBRALES_DB})
    return resultado


def _en_tramo(snr_db, tramo):
    bajo, alto = TRAMOS[tramo]
    return bajo <= snr_db <= alto


def barrido(n_tramas=sim.N_TRAMAS, configuraciones=CONFIGURACIONES, snrs=sim.SNR_DB, canales=sim.CANALES_SIM,
            realizaciones_ripple=REALIZACIONES_RIPPLE, tramas_mse=TRAMAS_MSE, indices_snr=None,
            semilla=sim.SEMILLA, progreso=None):
    """Todo el barrido en el formato de barrido_mu.json.

    `indices_snr` ubica las SNR pedidas en la grilla de la sección 7 (para
    usar su generador); por omisión son las de `snrs` en orden.
    """
    snrs = [float(s) for s in snrs]
    indices_snr = list(range(len(snrs))) if indices_snr is None else list(indices_snr)
    simbolos = n_tramas * config.LORA_PAYLOAD_SIMBOLOS
    datos = {"snr": snrs, "tramas": n_tramas, "simbolos_por_trama": config.LORA_PAYLOAD_SIMBOLOS,
             "semilla": semilla, "referencia": clave(config.EQ_MU, "instantanea"), "configuraciones": {}}
    errores_por_trama, sin = {}, None
    for mu, normalizacion in configuraciones:
        nombre = clave(mu, normalizacion)
        puntos = _barrer_ser(mu, normalizacion, n_tramas, semilla, snrs, canales, indices_snr)
        errores_sin = {k: p.errores["sin"] for k, p in puntos.items()}
        if sin is None:
            sin = errores_sin
        assert all(np.array_equal(sin[k], errores_sin[k]) for k in sin), "las configuraciones no ven las mismas tramas"
        errores_por_trama[nombre] = {k: p.errores["eq"] for k, p in puntos.items()}
        ripple, optimo = ripple_hw(mu, normalizacion, realizaciones_ripple)
        datos["configuraciones"][nombre] = {
            "mu": mu, "normalizacion": normalizacion,
            "ser": {c: [puntos[(c, s)].ser("eq") for s in snrs] for c in canales},
            "errores": {c: [int(puntos[(c, s)].errores["eq"].sum()) for s in snrs] for c in canales},
            "umbrales": _umbrales(puntos, simbolos),
            "ripple_db": ripple,
            "mse_payload_db": mse_payload(mu, normalizacion, canales, tramas_mse, semilla)}
        datos["ripple_wiener_db"] = optimo
        if progreso:
            progreso(nombre, datos["configuraciones"][nombre])
    datos["sin"] = {c: [float(sin[(c, s)].sum() / simbolos) for s in snrs] for c in canales}
    datos["razones"], datos["tramas_mejor_peor"] = _comparar(errores_por_trama, datos["referencia"], snrs, canales)
    return datos


def _comparar(errores_por_trama, referencia, snrs, canales):
    """Razón de errores contra la referencia por tramo, y en cuántas tramas la referencia gana o pierde."""
    if referencia not in errores_por_trama:
        return {}, {}
    razones, pares = {}, {}
    base = errores_por_trama[referencia]
    for nombre, errores in errores_por_trama.items():
        if nombre == referencia:
            continue
        razones[nombre], pares[nombre] = {}, {}
        for tramo in TRAMOS:
            claves = [(c, s) for c in canales for s in snrs if _en_tramo(s, tramo)]
            if not claves:
                continue
            fila = {}
            for grupo in [*canales, "todos"]:
                elegidas = [k for k in claves if grupo in ("todos", k[0])]
                fila[grupo] = list(razon_errores(int(sum(base[k].sum() for k in elegidas)),
                                                 int(sum(errores[k].sum() for k in elegidas))))
            razones[nombre][tramo] = fila
            diferencia = np.concatenate([base[k] - errores[k] for k in claves])
            pares[nombre][tramo] = {"referencia_mejor": int(np.sum(diferencia < 0)),
                                    "referencia_peor": int(np.sum(diferencia > 0))}
    return razones, pares


def _mostrar(datos):
    referencia = datos["referencia"]
    print(f"SER del NLMS ({datos['tramas']} tramas x {datos['simbolos_por_trama']} simbolos), "
          f"SNR {datos['snr'][0]:+.0f} a {datos['snr'][-1]:+.0f} dB")
    for canal, ser_sin in datos["sin"].items():
        print(f"{canal} sin          " + " ".join(f"{v:8.2e}" for v in ser_sin))
        for nombre, valores in datos["configuraciones"].items():
            print(f"{canal} {nombre:12s} " + " ".join(f"{v:8.2e}" for v in valores["ser"][canal]))
    print(f"\nErrores contra {referencia} (razon, IC 95 %); tramas donde {referencia} gana / pierde")
    for nombre, por_tramo in datos["razones"].items():
        for tramo, fila in por_tramo.items():
            r, bajo, alto = fila["todos"]
            par = datos["tramas_mejor_peor"][nombre][tramo]
            print(f"{nombre}/{referencia} {tramo:9s} {r:.2f} [{bajo:.2f}, {alto:.2f}]  "
                  f"{par['referencia_mejor']} / {par['referencia_peor']}")
    print("\nReceptor conmutado: SER sumada sobre la grilla (siempre / mejor umbral / oraculo por punto)")
    for nombre, valores in datos["configuraciones"].items():
        u = valores["umbrales"]
        mejor = min(UMBRALES_DB, key=lambda x: u[str(x)])
        print(f"{nombre:12s} {u['siempre']:.4f} / {u[str(mejor)]:.4f} (umbral {mejor:+.1f} dB) / {u['oraculo']:.4f}")
    print("\nRipple pico a pico de |H.W| (C1, 10 dB, |f| < BW/4) [dB]: mediana / p90 / max")
    filas = [(n, v["ripple_db"]) for n, v in datos["configuraciones"].items()] + [("Wiener", datos["ripple_wiener_db"])]
    for nombre, valores in filas:
        print(f"{nombre:12s} {np.median(valores):.2f} / {np.percentile(valores, 90):.2f} / {np.max(valores):.2f}")
    print("\nMSE del payload con w congelado [dB] a " + ", ".join(f"{s:+.0f}" for s in SNR_MSE_DB) + " dB")
    for nombre, valores in datos["configuraciones"].items():
        print(f"{nombre:12s} " + "  ".join(f"{c} " + " ".join(f"{v:6.2f}" for v in mse)
                                           for c, mse in valores["mse_payload_db"].items()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tramas", type=int, default=sim.N_TRAMAS)
    args = parser.parse_args(argv)
    rapido = args.tramas != sim.N_TRAMAS
    datos = barrido(args.tramas, realizaciones_ripple=2 if rapido else REALIZACIONES_RIPPLE,
                    tramas_mse=args.tramas if rapido else TRAMAS_MSE,
                    progreso=lambda nombre, _: print(f"listo {nombre}", flush=True))
    _mostrar(datos)
    if rapido:
        print("\nprueba rapida: no se escribe nada")
        return
    destino = CARPETA / "barrido_mu.json"
    destino.write_text(json.dumps(datos, indent=1) + "\n", encoding="utf-8")
    print(f"\n-> {destino}")


if __name__ == "__main__":
    main()
