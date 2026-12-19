"""Script de la sección 7: cadena del receptor, SER, curvas de aprendizaje y archivos generados (#8)."""
import inspect
import json

import numpy as np
import pytest
from scipy import signal

import config
import simulacion as sim
from frame import generar_trama
from metricas import ser_teorica_awgn

# ser.json del anteproyecto (el que generó el script perdido): la referencia del
# criterio de aceptación "valores compatibles estadísticamente".
ANTEPROYECTO = {
    "snr": [-14.0, -13.0, -12.0, -11.0, -10.0, -9.0, -8.0, -7.0, -6.0, -5.0, -4.0],
    "AWGN": [0.5165625, 0.37728125, 0.23871875, 0.1255, 0.0505625, 0.01434375, 0.0025625, 0.00025, 0.0, 0.0, 0.0],
    "C1_sin": [0.65828125, 0.52909375, 0.3908125, 0.25809375, 0.154375, 0.0779375, 0.03796875, 0.01884375,
               0.007875, 0.0041875, 0.00109375],
    "C1_eq": [0.736625, 0.5876875, 0.42865625, 0.26690625, 0.13228125, 0.049375, 0.01259375, 0.003, 0.0004375,
              0.0, 0.0],
    "C2_sin": [0.788375, 0.66859375, 0.5561875, 0.42109375, 0.30078125, 0.1993125, 0.131875, 0.088625,
               0.05884375, 0.038875, 0.02346875],
    "C2_eq": [0.7233125, 0.58196875, 0.423875, 0.25746875, 0.1213125, 0.0459375, 0.01228125, 0.00184375,
              0.0001875, 3.125e-05, 3.125e-05],
    "C3_sin": [0.73328125, 0.58225, 0.4229375, 0.27171875, 0.1619375, 0.08565625, 0.04234375, 0.02153125,
               0.00940625, 0.004375, 0.00209375],
    "C3_eq": [0.7258125, 0.59678125, 0.43065625, 0.25853125, 0.1305, 0.0491875, 0.01390625, 0.00275, 0.00071875,
              9.375e-05, 3.125e-05],
}
SIMBOLOS_ANTEPROYECTO = 32_000


# ---- Cadena del receptor -------------------------------------------------------------

def test_el_fir_tiene_33_coeficientes_ganancia_unitaria_y_corta_en_bw_medio():
    h = sim.filtro_diezmador()
    f, respuesta = signal.freqz(h, worN=[0.0, config.LORA_BW_HZ / 2, 0.75 * config.LORA_FS_HZ / 2],
                                fs=config.LORA_FS_HZ)

    assert h.size == 33 and sim.RETARDO_FIR == 16
    np.testing.assert_allclose(h, h[::-1])                      # fase lineal
    db = 20 * np.log10(np.abs(respuesta))
    assert db[0] == pytest.approx(0, abs=0.01)
    assert db[1] == pytest.approx(-6, abs=0.5)                  # corte en BW/2 = fs/4
    assert db[2] < -40                                          # lo que se pliega al diezmar


def test_cada_trama_es_la_del_trabajo_previo_mas_un_simbolo_de_silencio(rng):
    simbolos = rng.integers(0, config.LORA_M, (3, 32))

    tx = sim.tramas(simbolos)

    assert tx.shape == (3, generar_trama(simbolos[0]).size + config.LORA_MUESTRAS_SIMBOLO)
    for fila, s in zip(tx, simbolos):
        np.testing.assert_array_equal(fila[: -config.LORA_MUESTRAS_SIMBOLO], generar_trama(s))
    assert not np.any(tx[:, -config.LORA_MUESTRAS_SIMBOLO:])


def test_sin_ruido_ni_canal_el_receptor_diezmado_recupera_los_simbolos(rng):
    simbolos = rng.integers(0, config.LORA_M, (4, 32))

    detectados, preambulo = sim.demodular_diezmada(sim.tramas(simbolos), sim.RETARDO_FIR)

    np.testing.assert_array_equal(detectados, simbolos)
    assert preambulo.shape == (4, config.LORA_PREAMBULO_UPCHIRPS, config.LORA_M)


@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_con_snr_alta_el_nlms_no_comete_errores(canal, rng):
    punto = sim.simular_punto(canal, 20.0, 20, rng)

    assert punto.errores["eq"].sum() == 0
    assert punto.errores["eq"].shape == (20,)


def test_en_awgn_la_cadena_pierde_menos_de_medio_db_frente_a_la_teoria(rng):
    snr_db = -8.0
    punto = sim.simular_punto("AWGN", snr_db, 400, rng)

    ser = punto.ser("sin")
    assert set(punto.errores) == {"sin"}
    assert 0.5 * ser_teorica_awgn(snr_db) < ser < ser_teorica_awgn(snr_db - 0.5)


def test_el_nlms_reduce_la_ser_de_c2_mas_de_20_veces_a_menos_6_db(rng):
    punto = sim.simular_punto("C2", -6.0, 150, rng)

    assert punto.errores["sin"].sum() > 20 * max(punto.errores["eq"].sum(), 1)


def test_el_receptor_conmutado_elige_por_trama_segun_la_snr_estimada(rng):
    punto = sim.simular_punto("C1", -10.0, 60, rng, umbral_db=-10.0)

    usar = punto.snr_estimada >= -10.0
    assert 0 < usar.sum() < usar.size                          # cerca del umbral hay de los dos
    np.testing.assert_array_equal(punto.errores["conm"],
                                  np.where(usar, punto.errores["eq"], punto.errores["sin"]))
    assert np.median(punto.snr_estimada) == pytest.approx(-10.0, abs=1.0)


def test_simular_ser_devuelve_el_formato_de_ser_json():
    datos = sim.simular_ser(snrs=[-6.0, -5.0], canales=["C2"], n_tramas=4, semilla=1)

    assert datos["snr"] == [-6.0, -5.0]
    for clave in ("AWGN", "C2_sin", "C2_eq", "C2_conm"):
        assert len(datos[clave]) == 2 and all(0 <= v <= 1 for v in datos[clave])
    assert datos["tramas"] == 4 and datos["simbolos_por_trama"] == config.LORA_PAYLOAD_SIMBOLOS
    assert datos["umbral_db"] == sim.UMBRAL_SECCION_7_DB
    assert sim.simular_ser(snrs=[-6.0, -5.0], canales=["C2"], n_tramas=4, semilla=1) == datos


def test_la_prueba_rapida_imprime_en_una_consola_cp1252_y_no_escribe_nada(monkeypatch, tmp_path):
    # En Windows, con la salida redirigida, Python usa cp1252: sin μ ni τ.
    import io
    import sys

    salida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", salida)
    monkeypatch.setattr(sim, "CARPETA", tmp_path)

    sim.main(["--tramas", "1"])

    salida.flush()
    assert b"prueba r" in salida.buffer.getvalue()
    assert not any(tmp_path.iterdir())


def test_la_seccion_7_usa_su_propio_mu_y_no_el_de_diseno(monkeypatch):
    # La sección 7 es la reproducción del anteproyecto (μ̃ = 0,05): cambiar
    # config.EQ_MU, que va al firmware y a tv_nlms.h, no tiene que moverla.
    pasos = []
    entrenar = sim.entrenar_con_preambulo

    def espia(*args, mu, **kwargs):
        pasos.append(mu)
        return entrenar(*args, mu=mu, **kwargs)

    monkeypatch.setattr(sim, "entrenar_con_preambulo", espia)
    sim.simular_punto("C1", -6.0, 1, np.random.default_rng(0))
    sim.curvas_aprendizaje(["C1"], realizaciones=1)
    sim.respuesta_conjunta("C3")

    assert sim.MU_SECCION_7 == 0.05
    assert pasos == [sim.MU_SECCION_7] * 3
    # Y el umbral del receptor conmutado de ser.json: el óptimo para μ̃ = 0,05.
    assert sim.UMBRAL_SECCION_7_DB == -12.0
    for funcion in (sim.simular_punto, sim.simular_ser):
        assert inspect.signature(funcion).parameters["umbral_db"].default == sim.UMBRAL_SECCION_7_DB


# ---- Curvas de aprendizaje, |H·W| y estudio de μ̃ ----------------------------------------

def test_las_curvas_de_aprendizaje_bajan_hasta_el_piso_de_ruido():
    curvas = sim.curvas_aprendizaje(["C1", "C2"], snr_db=10.0, realizaciones=20, semilla=3)

    for mse in curvas.values():
        assert mse.shape == (sim.N_PREAMBULO,)
        db = 10 * np.log10(mse[config.EQ_DELTA:])                             # antes, d = 0 y e = 0
        assert db[:16].mean() > -5                                            # arranca con w = 0
        assert -12 < np.median(db[-config.LORA_MUESTRAS_SIMBOLO:]) < -6         # piso ≈ ruido en BW (−10 dB)


def test_la_respuesta_conjunta_es_la_del_canal_por_la_del_ecualizador_entrenado():
    f, h, w = sim.respuesta_conjunta("C3", snr_db=10.0, semilla=0)

    assert f.shape == h.shape == w.shape
    centro = np.abs(f) < config.LORA_BW_HZ / 4
    assert np.all(np.abs(20 * np.log10(np.abs(h * w)[centro])) < 3)


def test_el_pico_de_mse_del_salto_de_frecuencia_lo_tiene_tambien_wiener():
    estudio = sim.perfil_mse_en_simbolo("C1", snr_db=10.0, mus=[0.01, 0.2], realizaciones=30, semilla=4)

    for clave, perfil in estudio.perfiles.items():
        assert perfil.shape == (config.LORA_MUESTRAS_SIMBOLO,)
        assert abs(int(np.argmax(perfil)) - config.EQ_DELTA) <= 2, clave     # cuando d[n] salta a -BW/2
    # No es del seguimiento: el filtro fijo óptimo tiene el mismo pico.
    assert estudio.pico_db("wiener") == pytest.approx(estudio.pico_db(0.2), abs=2)
    # Con τ_mse < T_sym el NLMS sigue la frecuencia: mejor que Wiener junto al
    # salto y peor en el centro de la banda.
    assert estudio.db(0.2, sim.ZONA_SALTO) < estudio.db("wiener", sim.ZONA_SALTO)
    assert estudio.db(0.2, sim.ZONA_CENTRO) > estudio.db("wiener", sim.ZONA_CENTRO) + 1


# ---- Archivos de la sección 7 -------------------------------------------------------------

def test_la_tabla_latex_formatea_la_ser_y_los_ceros_con_la_cota_estadistica():
    datos = {**ANTEPROYECTO, "tramas": 1000, "simbolos_por_trama": 32}

    tex = sim.tabla_latex(datos)

    assert r"C1 & \num{1.9e-2} & \num{3.0e-3} & \num{7.9e-3} & \num{4.4e-4}\\" in tex
    assert r"C3 & \num{2.2e-2} & \num{2.8e-3} & \num{9.4e-3} & \num{7.2e-4}\\" in tex     # 0,00275 -> 2,8
    assert r"AWGN (referencia) & \num{2.5e-4} & -- & \num{<3e-5} & --\\" in tex
    assert r"\num{32000} símbolos (1000 tramas de 32 símbolos)" in tex
    assert "baja entre 13 y 310" in tex
    assert r"($\le\qty{-11}{\decibel}$)" in tex
    assert "en C1 y C3" in tex


def leer_ser_json():
    with open(sim.CARPETA / "ser.json", encoding="utf-8") as archivo:
        return json.load(archivo)


def test_ser_resultados_tex_esta_generado_desde_el_ser_json_del_repositorio():
    texto = (sim.CARPETA / "ser_resultados.tex").read_text(encoding="utf-8")

    assert texto == sim.tabla_latex(leer_ser_json())


def z_entre(nuevo, n_nuevo, referencia, n_referencia):
    """Diferencia normalizada de dos proporciones (efecto de diseño ≈ 1: se midió en #8)."""
    piso = 1 / max(n_nuevo, n_referencia)                       # un punto sin errores no es una SER cero
    var = max(nuevo, piso) / n_nuevo + max(referencia, piso) / n_referencia
    return (nuevo - referencia) / np.sqrt(var)


def test_ser_json_reproduce_la_tabla_de_ser_del_anteproyecto():
    # tab:ser (la issue #8 la llama "Tabla 9"): SER a -7 y -6 dB de C1-C3.
    datos = leer_ser_json()
    n = datos["tramas"] * datos["simbolos_por_trama"]

    assert datos["snr"] == ANTEPROYECTO["snr"]
    for snr in (-7.0, -6.0):
        i = datos["snr"].index(snr)
        for clave in ("C1_sin", "C1_eq", "C2_sin", "C2_eq", "C3_sin", "C3_eq"):
            nuevo, ref = datos[clave][i], ANTEPROYECTO[clave][i]
            assert nuevo == pytest.approx(ref, rel=0.5), (clave, snr)        # mismo orden de magnitud
    # Los factores de mejora del NLMS a −6 dB (la conclusión de la tabla).
    i = datos["snr"].index(-6.0)
    for canal in ("C1", "C2", "C3"):
        mejora = datos[f"{canal}_sin"][i] / max(datos[f"{canal}_eq"][i], 1 / n)
        assert mejora > 8, canal


def ventaja_db(nuevo, snr, curva_referencia, snrs):
    """Cuántos dB más necesita la curva de referencia para llegar a la SER `nuevo`.

    Positivo: la curva nueva es mejor. Interpola linealmente log10(SER) entre
    los puntos de la referencia, y fuera de su rango extiende el tramo extremo;
    nan si `nuevo` no tiene errores.
    """
    if nuevo <= 0:
        return np.nan
    con_errores = [(s, r) for s, r in zip(snrs, curva_referencia) if r > 0]
    log_ser = np.log10([r for _, r in con_errores])
    snr_ref = np.array([s for s, _ in con_errores], dtype=float)
    tramo = np.clip(np.searchsorted(-log_ser, -np.log10(nuevo)), 1, len(log_ser) - 1)
    (s0, s1), (l0, l1) = snr_ref[tramo - 1:tramo + 1], log_ser[tramo - 1:tramo + 1]
    return float(s0 + (np.log10(nuevo) - l0) * (s1 - s0) / (l1 - l0) - snr)


def test_ser_json_es_compatible_estadisticamente_con_el_del_anteproyecto():
    # Un punto es compatible si |z| < 3 o si las curvas difieren menos que la tolerancia
    # en SNR: con SER del 50 % y 32000 símbolos, 0,1 dB ya da |z| > 3.
    datos = leer_ser_json()
    n = datos["tramas"] * datos["simbolos_por_trama"]
    snrs = ANTEPROYECTO["snr"]
    for clave in (c for c in ANTEPROYECTO if c != "snr"):
        for i, snr in enumerate(snrs):
            nuevo, ref = datos[clave][i], ANTEPROYECTO[clave][i]
            z = z_entre(nuevo, n, ref, SIMBOLOS_ANTEPROYECTO)
            ventaja = ventaja_db(nuevo, snr, ANTEPROYECTO[clave], snrs)
            # Nunca peor que el anteproyecto.
            assert z < 3, (clave, snr, z)
            if clave.endswith("_eq") or clave == "AWGN":
                # La rama NLMS y el canal plano: dentro de 0,3 dB en toda la grilla.
                assert abs(z) < 3 or abs(ventaja) < 0.3, (clave, snr, z, ventaja)
            else:
                # Sin ecualizar, la reconstrucción es 0,2-0,5 dB mejor en C1 y C3; no se encontró
                # el detalle del script perdido que lo causa (#8). Hasta 1 dB en −14/−13 dB, donde
                # también el canal plano del anteproyecto empeora (su bin del preámbulo falla más),
                # y en −4 dB, donde la distancia sale de extender el último tramo de la referencia.
                tolerancia = 0.5 if -12 <= snr < snrs[-1] else 1.0
                assert abs(z) < 3 or -0.3 < ventaja < tolerancia, (clave, snr, z, ventaja)


def test_ventaja_db_mide_la_distancia_horizontal_entre_curvas():
    snrs = [-2.0, -1.0, 0.0]
    curva = [1e-1, 1e-2, 1e-3]

    assert ventaja_db(1e-2, -2.0, curva, snrs) == pytest.approx(1.0)
    assert ventaja_db(1e-1, -1.0, curva, snrs) == pytest.approx(-1.0)
    assert ventaja_db(10 ** -2.5, -1.0, curva, snrs) == pytest.approx(0.5)
    assert ventaja_db(1e-4, 0.0, curva, snrs) == pytest.approx(1.0)         # extiende el último tramo
    assert ventaja_db(1.0, -2.0, curva, snrs) == pytest.approx(-1.0)        # y el primero
    assert np.isnan(ventaja_db(0.0, 0.0, curva, snrs))
