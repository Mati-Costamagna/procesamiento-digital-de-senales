"""Simulación de la sección 7 del anteproyecto: SER con y sin el NLMS entrenado con el preámbulo.

    python simulacion.py               # 1000 tramas por punto: ser.json y ser_resultados.tex (≈ 3 min)
    python simulacion.py --tramas 50   # prueba rápida, no escribe nada
    python simulacion.py --estudio     # estudio de μ̃ (picos de MSE, payload, SER), por consola

Las figuras (aprendizaje_nlms, hw_c3, ser_snr y picos_mse) las dibuja `figuras.py`.

Reescribe el script perdido de la sección 7 (issue #8). Condiciones de la
sección 7: SF = 7, OS = 2; NLMS con L = 16, μ̃ = 0,05 (`MU_SECCION_7`, fijo
aunque cambie `config.EQ_MU`) y Δ = 8, entrenado sólo
con los 8 upchirps y congelado en el payload; FIR pasabajos de 33
coeficientes, ↓2 y FFT de 128 puntos; sincronización ideal y bin corregido
con el del preámbulo; SNR referida a BW, de −14 a −4 dB, con 1000 tramas de 32
símbolos por punto.

Lo que el anteproyecto no fija se reconstruyó en #8:
- FIR: firwin(33, 1/OS), Hamming con corte en BW/2. Su retardo de grupo (16
  muestras) y el Δ del ecualizador se compensan: es parte del sincronismo ideal.
- Bin del preámbulo: argmax de la suma de |FFT|² de los 8 upchirps.
- Ruido con potencia de referencia 1 (chirps de módulo 1 y canales de energía
  unitaria). Cada trama termina con un símbolo de silencio, para que el FIR no
  recorte el último símbolo del payload.
- Sin ecualizar y con NLMS se miden sobre las mismas tramas y el mismo ruido.
- Receptor conmutado ("conm"): ecualiza sólo si la SNR estimada con el
  preámbulo llega a `UMBRAL_SECCION_7_DB` (el criterio que propone #8). Con el
  μ̃ = 0,02 de diseño ecualizar siempre conviene en esta grilla: ver config.py.

Con esto se reproducen la rama NLMS, C2 y el canal plano; C1 y C3 sin
ecualizar dan ≈ 0,25 dB mejor que el script perdido entre −9 y −7 dB, y a
SNR ≤ −11 dB todas las curvas dan algo mejor (ver la issue #8).
"""
import argparse
import json
from decimal import ROUND_HALF_UP, Decimal
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import signal

import config
from channels import CANALES, agregar_awgn, aplicar_canal, respuesta_en_frecuencia
from equalizer import (N_PREAMBULO, entrenar_con_preambulo, filtrar, respuesta, senal_deseada,
                       snr_preambulo, usar_ecualizador, wiener)
from frame import generar_trama
from waveform import downchirp, modular, upchirp

CARPETA = Path(__file__).resolve().parents[2] / "documentacion" / "TPFinal" / "figuras"
SEMILLA = 2026
MU_SECCION_7 = 0.05                     # μ̃ de la sección 7; el de diseño es config.EQ_MU
UMBRAL_SECCION_7_DB = -12.0             # óptimo del receptor conmutado con μ̃ = 0,05 (#8)
SNR_DB = [float(s) for s in range(-14, -3)]
CANALES_SIM = ["C1", "C2", "C3"]
N_TRAMAS = 1000

FIR_COEFICIENTES = 33
RETARDO_FIR = (FIR_COEFICIENTES - 1) // 2
INICIO_PAYLOAD = (config.LORA_PREAMBULO_UPCHIRPS * config.LORA_MUESTRAS_SIMBOLO
                  + config.LORA_SFD_CUARTOS * config.LORA_MUESTRAS_SIMBOLO // 4)


# ---- Transmisor, canal y receptor -----------------------------------------------------

def filtro_diezmador(os=config.LORA_OS):
    """FIR pasabajos de 33 coeficientes con corte en BW/2, antes de ↓OS."""
    return signal.firwin(FIR_COEFICIENTES, 1 / os)


def tramas(simbolos, sf=config.LORA_SF, os=config.LORA_OS):
    """Una trama por fila (preámbulo + SFD + payload) seguida de un símbolo de silencio."""
    simbolos = np.atleast_2d(simbolos)
    cabecera = generar_trama(np.empty(0, dtype=np.int64), sf, os)
    payload = modular(simbolos.ravel(), sf, os).reshape(simbolos.shape[0], -1)
    silencio = np.zeros((simbolos.shape[0], (1 << sf) * os), dtype=complex)
    return np.concatenate([np.tile(cabecera, (simbolos.shape[0], 1)), payload, silencio], axis=1)


def demodular_diezmada(z, retardo, n_simbolos=config.LORA_PAYLOAD_SIMBOLOS, sf=config.LORA_SF,
                       os=config.LORA_OS):
    """FIR + ↓OS + dechirp con FFT de M puntos, con sincronismo ideal.

    `retardo` son las muestras (a OS) que la cadena atrasó la trama: el del FIR
    y, si se ecualizó, el Δ del ecualizador. Devuelve los símbolos ya
    corregidos con el bin del preámbulo y los upchirps del preámbulo a OS = 1.
    """
    m = 1 << sf
    r = signal.lfilter(filtro_diezmador(os), [1.0], z, axis=-1)[..., retardo::os]
    abajo = downchirp(sf, 1)
    preambulo = r[..., : config.LORA_PREAMBULO_UPCHIRPS * m].reshape(r.shape[:-1] + (-1, m))
    inicio = INICIO_PAYLOAD // os
    payload = r[..., inicio: inicio + n_simbolos * m].reshape(r.shape[:-1] + (n_simbolos, m))
    bin_preambulo = np.argmax(np.sum(np.abs(np.fft.fft(preambulo * abajo, axis=-1)) ** 2, axis=-2), axis=-1)
    picos = np.argmax(np.abs(np.fft.fft(payload * abajo, axis=-1)), axis=-1)
    return (picos - bin_preambulo[..., None]) % m, preambulo


@dataclass
class Punto:
    """Errores por trama de cada receptor en un punto (canal, SNR)."""
    simbolos_por_trama: int
    errores: dict = field(default_factory=dict)         # "sin", "eq", "conm" -> (tramas,)
    snr_estimada: np.ndarray = None                     # dB, con el preámbulo sin ecualizar

    def ser(self, receptor):
        return float(np.sum(self.errores[receptor]) / (self.errores[receptor].size * self.simbolos_por_trama))


def simular_punto(canal, snr_db, n_tramas, rng, n_simbolos=config.LORA_PAYLOAD_SIMBOLOS, lote=250,
                  umbral_db=UMBRAL_SECCION_7_DB, mu=MU_SECCION_7, normalizacion="instantanea"):
    """SER sin ecualizar, con el ecualizador y conmutado, sobre las mismas tramas.

    `canal` es "AWGN" (canal plano: sólo el receptor sin ecualizar) o uno de CANALES.
    """
    h = np.ones(1, dtype=complex) if canal == "AWGN" else CANALES[canal]
    errores, snr_est = {}, []
    for inicio in range(0, n_tramas, lote):
        simbolos = rng.integers(0, config.LORA_M, (min(lote, n_tramas - inicio), n_simbolos))
        tx = tramas(simbolos)
        rx = agregar_awgn(aplicar_canal(tx, h), snr_db, rng, potencia_senal=1.0)
        sin, preambulo = demodular_diezmada(rx, RETARDO_FIR, n_simbolos)
        por_receptor = {"sin": sin}
        snr_est.append(snr_preambulo(preambulo))
        if canal != "AWGN":
            w = entrenar_con_preambulo(rx, tx, mu=mu, normalizacion=normalizacion).w
            eq, _ = demodular_diezmada(filtrar(rx, w), RETARDO_FIR + config.EQ_DELTA, n_simbolos)
            por_receptor["eq"] = eq
            por_receptor["conm"] = np.where(usar_ecualizador(snr_est[-1], umbral_db)[:, None], eq, sin)
        for receptor, detectados in por_receptor.items():
            errores.setdefault(receptor, []).append(np.sum(detectados != simbolos, axis=1))
    return Punto(n_simbolos, {k: np.concatenate(v) for k, v in errores.items()}, np.concatenate(snr_est))


def simular_ser(snrs=SNR_DB, canales=CANALES_SIM, n_tramas=N_TRAMAS, semilla=SEMILLA,
                umbral_db=UMBRAL_SECCION_7_DB, progreso=None):
    """Las curvas de fig:ser (sección 7) en el formato de ser.json.

    Cada punto usa su propio generador [semilla, canal, SNR]: se puede
    recalcular uno solo sin cambiar los demás.
    """
    datos = {"snr": [float(s) for s in snrs]}
    series = {}
    for k, canal in enumerate(["AWGN", *canales]):
        for i, snr_db in enumerate(snrs):
            punto = simular_punto(canal, snr_db, n_tramas, np.random.default_rng([semilla, k, i]),
                                  umbral_db=umbral_db)
            for receptor in punto.errores:
                clave = canal if canal == "AWGN" else f"{canal}_{receptor}"
                series.setdefault(clave, []).append(punto.ser(receptor))
            if progreso:
                progreso(canal, snr_db, punto)
    orden = ["AWGN"] + [f"{c}_{r}" for c in canales for r in ("sin", "eq")] + [f"{c}_conm" for c in canales]
    datos.update({clave: series[clave] for clave in orden})
    datos.update({"umbral_db": float(umbral_db), "tramas": n_tramas,
                  "simbolos_por_trama": config.LORA_PAYLOAD_SIMBOLOS, "semilla": semilla})
    return datos


# ---- Curvas de aprendizaje, |H·W| y estudio de μ̃ -----------------------------------------

def _preambulos_recibidos(canal, snr_db, realizaciones, rng):
    preambulo = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)
    rx = agregar_awgn(aplicar_canal(np.tile(preambulo, (realizaciones, 1)), CANALES[canal]), snr_db, rng,
                      potencia_senal=1.0)
    return rx, preambulo


def curvas_aprendizaje(canales=CANALES_SIM, snr_db=10.0, realizaciones=100, semilla=SEMILLA, mu=MU_SECCION_7):
    """MSE |e[n]|² del NLMS durante el preámbulo, promediado sobre las realizaciones."""
    curvas = {}
    for k, canal in enumerate(canales):
        rx, preambulo = _preambulos_recibidos(canal, snr_db, realizaciones, np.random.default_rng([semilla, 100, k]))
        curvas[canal] = np.mean(np.abs(entrenar_con_preambulo(rx, preambulo, mu=mu).error) ** 2, axis=0)
    return curvas


def respuesta_conjunta(canal="C3", snr_db=10.0, semilla=SEMILLA, mu=MU_SECCION_7):
    """f, H(f) y W(f) del NLMS entrenado con una realización del preámbulo."""
    rx, preambulo = _preambulos_recibidos(canal, snr_db, 1, np.random.default_rng([semilla, 200]))
    f, h = respuesta_en_frecuencia(CANALES[canal])
    _, w = respuesta(entrenar_con_preambulo(rx[0], preambulo, mu=mu).w)
    return f, h, w


ZONA_SALTO = slice(config.EQ_DELTA + 4, config.EQ_DELTA + 28)      # después del pico, junto al borde de banda
ZONA_CENTRO = slice(3 * config.LORA_MUESTRAS_SIMBOLO // 8, 5 * config.LORA_MUESTRAS_SIMBOLO // 8)


@dataclass
class PerfilMSE:
    """MSE en régimen en función de la posición dentro del upchirp (0 a M·OS − 1).

    Claves de `perfiles`: cada μ̃ del NLMS y "wiener" (el filtro fijo óptimo
    para el preámbulo, calculado con los mismos datos).
    """
    perfiles: dict

    def db(self, clave, zona=slice(None)):
        return float(10 * np.log10(np.mean(self.perfiles[clave][zona])))

    def pico_db(self, clave):
        return float(10 * np.log10(np.max(self.perfiles[clave])))


def perfil_mse_en_simbolo(canal="C1", snr_db=10.0, mus=(0.01, 0.02, 0.05, 0.1, 0.2), realizaciones=100,
                          semilla=SEMILLA, upchirps_regimen=4):
    """Perfil del MSE dentro del símbolo (últimos upchirps del preámbulo) para cada μ̃ y para Wiener.

    Lo que muestra (issue #8): el pico de MSE cae en n = Δ, cuando d[n] salta
    de +BW/2 a −BW/2, y el filtro fijo de Wiener lo tiene igual de alto: no lo
    causa el seguimiento del NLMS sino la discontinuidad de frecuencia en el
    borde de la banda, donde C1 y C3 atenúan 7 dB (en C2 el pico está en el
    nulo, a −8 kHz). Lo que cambia con μ̃ es el resto del perfil: con
    τ_mse ≈ L/(2μ̃) < T_sym el NLMS sigue la frecuencia instantánea, queda mejor
    que Wiener junto al salto y peor en el centro de la banda.
    """
    rx, preambulo = _preambulos_recibidos(canal, snr_db, realizaciones, np.random.default_rng([semilla, 300]))
    largo = config.LORA_MUESTRAS_SIMBOLO

    def perfil(error):
        en_regimen = error.reshape(error.shape[:-1] + (-1, largo))[..., -upchirps_regimen:, :]
        return np.mean(np.abs(en_regimen) ** 2, axis=(0, 1))

    perfiles = {mu: perfil(entrenar_con_preambulo(rx, preambulo, mu=mu).error) for mu in mus}
    d = senal_deseada(np.tile(preambulo, (realizaciones, 1)))
    optimo = wiener(rx, d, desde=N_PREAMBULO - upchirps_regimen * largo)
    perfiles["wiener"] = perfil(d - filtrar(rx, optimo.w))
    return PerfilMSE(perfiles)


def estudio_mu(mus=(0.01, 0.02, 0.05, 0.1, 0.2), snr_db=-6.0, n_tramas=1000, semilla=SEMILLA):
    """SER a `snr_db` con el ecualizador entrenado con cada μ̃, para C1–C3 (y la normalización por bloque)."""
    filas = []
    for j, (mu, normalizacion) in enumerate([*((m, "instantanea") for m in mus), (MU_SECCION_7, "bloque")]):
        fila = {"mu": mu, "normalizacion": normalizacion}
        for k, canal in enumerate(CANALES_SIM):
            punto = simular_punto(canal, snr_db, n_tramas, np.random.default_rng([semilla, 400, k]),
                                  mu=mu, normalizacion=normalizacion)
            fila[canal] = punto.ser("eq")
            fila[f"{canal}_sin"] = punto.ser("sin")
        filas.append(fila)
    return filas


# ---- ser_resultados.tex ------------------------------------------------------------------

def _num(valor, cota):
    if valor == 0:
        return rf"\num{{<{_mantisa(cota, 0)}}}"
    return rf"\num{{{_mantisa(valor, 1)}}}"


def _mantisa(valor, decimales):
    """Notación científica con redondeo decimal al más cercano (0,00275 -> 2.8e-3)."""
    exponente = int(np.floor(np.log10(valor)))
    mantisa = Decimal(repr(valor)).scaleb(-exponente).quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)
    if mantisa >= 10:
        mantisa, exponente = mantisa / 10, exponente + 1
    return f"{mantisa:.{decimales}f}e{exponente}"


def _cifras(valor):
    """Dos cifras significativas, sin decimales: 13, 18, 310."""
    return f"{float(f'{valor:.2g}'):.0f}"


def _lista(nombres):
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _snr_para(snrs, ser, objetivo):
    """SNR a la que la curva cruza `objetivo` (interpolación lineal en log10 de la SER)."""
    for (s0, p0), (s1, p1) in zip(zip(snrs, ser), zip(snrs[1:], ser[1:])):
        if p0 >= objetivo > p1 and p1 > 0:
            return s0 + (s1 - s0) * np.log10(p0 / objetivo) / np.log10(p0 / p1)
    return None


def tabla_latex(datos):
    """ser_resultados.tex: fig:ser, tab:ser y su lectura, a partir de ser.json."""
    snrs = datos["snr"]
    n = datos["tramas"] * datos["simbolos_por_trama"]
    cota = 1 / n
    canales = sorted({clave.split("_")[0] for clave in datos if clave.endswith("_eq")})
    i7, i6 = snrs.index(-7.0), snrs.index(-6.0)

    filas = [rf"AWGN (referencia) & {_num(datos['AWGN'][i7], cota)} & -- & {_num(datos['AWGN'][i6], cota)} & --\\"]
    for c in canales:
        filas.append(rf"{c} & {_num(datos[c + '_sin'][i7], cota)} & {_num(datos[c + '_eq'][i7], cota)} & "
                     rf"{_num(datos[c + '_sin'][i6], cota)} & {_num(datos[c + '_eq'][i6], cota)}\\")

    mejoras = {c: datos[c + "_sin"][i6] / max(datos[c + "_eq"][i6], cota) for c in canales}
    mas_beneficiado = max(mejoras, key=mejoras.get)
    mas_severo = max(canales, key=lambda c: datos[c + "_sin"][i6])
    beneficio = rf"El mayor beneficio se da en {mas_beneficiado}"
    if mas_beneficiado == mas_severo:
        beneficio += ", justamente el canal más severo"
    referencia = _snr_para(snrs, datos["AWGN"], 1e-3)
    distancias = [_snr_para(snrs, datos[c + "_eq"], 1e-3) for c in canales]
    distancia = np.mean([d - referencia for d in distancias if d is not None]) if referencia is not None else 0
    peor_sin = max(canales, key=lambda c: datos[c + "_sin"][-1])
    exponente = int(np.floor(np.log10(datos[peor_sin + "_sin"][-1])))

    empeora = [(s, c) for c in canales for s, sin, eq in zip(snrs, datos[c + "_sin"], datos[c + "_eq"]) if eq > sin]
    if empeora:
        limite = max(s for s, _ in empeora)
        afectados = sorted({c for _, c in empeora})
        baja_snr = (rf"  \item \textbf{{A SNR muy baja}} ($\le\qty{{{limite:.0f}}}{{\decibel}}$) el ecualizador no"
                    "\n        aporta e incluso empeora levemente el resultado en "
                    f"{_lista(afectados)}: con tan\n")
    else:
        baja_snr = (r"  \item \textbf{A SNR muy baja} el ecualizador casi no aporta: con tan" "\n")

    return (
        f"% Generado por TPFinal/python/simulacion.py a partir de figuras/ser.json ({n} simbolos por punto).\n"
        "% No editar a mano: regenerar con  cd TPFinal/python && python simulacion.py\n"
        "\\begin{figure}[H]\n"
        "\\centering\n"
        "\\includegraphics[width=\\linewidth]{figuras/ser_snr.pdf}\n"
        "\\caption{SER frente a SNR para los canales C1--C3, sin ecualizar y con el NLMS\n"
        "entrenado con el preámbulo; en gris, el canal plano como referencia. Cada punto\n"
        f"promedia \\num{{{n}}} símbolos ({datos['tramas']} tramas de {datos['simbolos_por_trama']} símbolos); "
        "la línea punteada\n"
        f"marca el límite estadístico de la simulación ($1/\\num{{{n}}}$). Se omiten los\n"
        "puntos sin errores.}\n"
        "\\label{fig:ser}\n"
        "\\end{figure}\n"
        "\n"
        "\\begin{table}[H]\n"
        "\\centering\\small\n"
        "\\caption{SER simulada a \\qty{-7}{\\decibel} y \\qty{-6}{\\decibel} de SNR.}\n"
        "\\label{tab:ser}\n"
        "\\begin{tabular}{@{}l c c c c@{}}\n"
        "\\toprule\n"
        "& \\multicolumn{2}{c}{\\textbf{SNR $=\\qty{-7}{\\decibel}$}} & "
        "\\multicolumn{2}{c}{\\textbf{SNR $=\\qty{-6}{\\decibel}$}}\\\\\n"
        "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\n"
        "\\textbf{Canal} & \\textbf{Sin ecualizar} & \\textbf{NLMS} & \\textbf{Sin ecualizar} & "
        "\\textbf{NLMS}\\\\\n"
        "\\midrule\n"
        + "\n".join(filas) + "\n"
        "\\bottomrule\n"
        "\\end{tabular}\n"
        "\\end{table}\n"
        "\n"
        "La Figura~\\ref{fig:ser} y la Tabla~\\ref{tab:ser} resumen el resultado\n"
        "principal de la simulación:\n"
        "\\begin{itemize}[leftmargin=*,itemsep=2pt]\n"
        "  \\item \\textbf{Sin ecualizar}, los tres canales presentan una caída de la SER\n"
        f"        mucho más lenta que la del canal plano. En {peor_sin}, cuyo nulo cae dentro de\n"
        f"        la banda, la SER sigue por encima de $10^{{{exponente}}}$ aun a\n"
        f"        \\qty{{{snrs[-1]:.0f}}}{{\\decibel}}.\n"
        "  \\item \\textbf{Con el NLMS}, a \\qty{-6}{\\decibel} la SER baja entre "
        f"{_cifras(min(mejoras.values()))} y {_cifras(max(mejoras.values()))}\n"
        "        veces según el canal, y las curvas quedan aproximadamente a\n"
        f"        \\qty{{{round(distancia * 2) / 2:g}}}{{\\decibel}} de la del canal plano.\n"
        f"        {beneficio}.\n"
        + baja_snr +
        "        poca SNR el entrenamiento sobre 2048 muestras produce coeficientes\n"
        "        ruidosos. Esto motiva evaluar el FDE (que promedia la estimación sobre\n"
        "        todo el preámbulo), la inicialización con la estimación por\n"
        "        \\emph{dechirp} y un criterio para desactivar el ecualizador por debajo\n"
        "        de cierta SNR estimada.\n"
        "\\end{itemize}\n"
    )


# ---- Línea de comandos ------------------------------------------------------------------

def _mostrar(canal, snr_db, punto):
    texto = "  ".join(f"{r} {punto.ser(r):.3g}" for r in punto.errores)
    print(f"{canal:5s} {snr_db:6.1f} dB  {texto}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tramas", type=int, default=N_TRAMAS)
    parser.add_argument("--estudio", action="store_true", help="estudio de μ̃ en lugar de las curvas de SER")
    args = parser.parse_args(argv)

    if args.estudio:
        for canal in ("C1", "C2"):
            perfil = perfil_mse_en_simbolo(canal)
            print(f"\nPerfil de MSE en el upchirp, {canal} a 10 dB (dB)")
            print("mu       tau_mse/T_sym  pico  junto al salto  centro  media")
            for clave in perfil.perfiles:
                tau = "" if clave == "wiener" else f"{config.EQ_L / (2 * clave) / config.LORA_MUESTRAS_SIMBOLO:.2f}"
                print(f"{str(clave):8s} {tau:>8s}  {perfil.pico_db(clave):6.1f}  {perfil.db(clave, ZONA_SALTO):10.1f}"
                      f"  {perfil.db(clave, ZONA_CENTRO):8.1f}  {perfil.db(clave):5.1f}")
        print(f"\nSER a -6 dB con el ecualizador ({args.tramas} tramas):")
        for fila in estudio_mu(n_tramas=args.tramas):
            print(f"mu = {fila['mu']:<5g} {fila['normalizacion']:11s} "
                  + "  ".join(f"{c} {fila[c]:.2e} (sin {fila[c + '_sin']:.2e})" for c in CANALES_SIM))
        return

    datos = simular_ser(n_tramas=args.tramas, progreso=_mostrar)
    if args.tramas != N_TRAMAS:
        print("prueba rápida: no se escribe nada")
        return
    (CARPETA / "ser.json").write_text(json.dumps(datos) + "\n", encoding="utf-8")
    (CARPETA / "ser_resultados.tex").write_text(tabla_latex(datos), encoding="utf-8")
    print(f"-> {CARPETA / 'ser.json'}\n-> {CARPETA / 'ser_resultados.tex'}")


if __name__ == "__main__":
    main()
