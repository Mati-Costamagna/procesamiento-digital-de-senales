"""Ecualizador LMS/NLMS complejo en modelado inverso, solución de Wiener y teoría (issue #8)."""
import numpy as np
import pytest
from scipy import signal

import config
from channels import CANALES, agregar_awgn, aplicar_canal, respuesta_en_frecuencia
from equalizer import (
    entrenar_con_preambulo,
    filtrar,
    lms,
    mu_equivalente_nlms,
    nlms,
    regresores,
    respuesta,
    senal_deseada,
    snr_preambulo,
    teoria_lms,
    usar_ecualizador,
    wiener,
)
from waveform import downchirp, modular, upchirp

N_PREAMBULO = config.LORA_PREAMBULO_UPCHIRPS * config.LORA_MUESTRAS_SIMBOLO


def gaussiana_de_banda_limitada(rng, forma, corte=1 / config.LORA_OS):
    """Ruido gaussiano complejo estacionario, blanco en ±BW/2 y de potencia 1: el espectro medio del chirp."""
    g = signal.firwin(129, corte)
    w = (rng.standard_normal(forma[:-1] + (forma[-1] + g.size,))
         + 1j * rng.standard_normal(forma[:-1] + (forma[-1] + g.size,))) / np.sqrt(2)
    x = signal.lfilter(g, 1, w, axis=-1)[..., g.size:]
    return x / np.sqrt(np.mean(np.abs(x) ** 2))


def recibir(x, canal, snr_db, rng):
    return agregar_awgn(aplicar_canal(x, CANALES[canal]), snr_db, rng, potencia_senal=1.0)


# ---- Convenciones ------------------------------------------------------------------

def test_el_regresor_tiene_la_muestra_actual_primero_y_ceros_antes_del_inicio():
    y = np.arange(1, 6) * (1 + 1j)

    x = regresores(y, 3)

    assert x.shape == (5, 3)
    np.testing.assert_array_equal(x[0], [y[0], 0, 0])
    np.testing.assert_array_equal(x[4], [y[4], y[3], y[2]])


def test_la_salida_es_w_hermitica_por_x_un_fir_de_coeficientes_conjugados(rng):
    y = rng.standard_normal(50) + 1j * rng.standard_normal(50)
    w = rng.standard_normal(4) + 1j * rng.standard_normal(4)

    np.testing.assert_allclose(filtrar(y, w), regresores(y, 4) @ np.conj(w))
    np.testing.assert_allclose(filtrar(y, w), np.convolve(y, np.conj(w))[: y.size])


def test_la_senal_deseada_es_la_transmitida_retrasada_delta():
    x = np.arange(1, 11) + 0j

    d = senal_deseada(x, retardo=3)

    np.testing.assert_array_equal(d, np.concatenate([np.zeros(3), x[:7]]))
    assert config.EQ_DELTA == config.EQ_L // 2


def test_la_respuesta_del_ecualizador_es_la_de_su_fir():
    w = np.array([0.5 + 0.5j, 0.0, -0.2j])

    f, w_f = respuesta(w)
    f_ref, ref = respuesta_en_frecuencia(np.conj(w))

    np.testing.assert_allclose(f, f_ref)
    np.testing.assert_allclose(w_f, ref)


# ---- Ecuaciones (12) y (13) paso a paso -------------------------------------------

def test_lms_complejo_sigue_la_ec_12():
    y = np.array([1 + 1j, 2 - 1j, -1 + 0.5j])
    d = np.array([0.5j, 1 + 0j, -1j])
    mu = 0.1
    w = np.zeros(2, dtype=complex)
    salidas = []
    for n in range(3):
        x = np.array([y[n], y[n - 1] if n else 0])
        salidas.append(np.vdot(w, x))                  # w^H x
        w = w + mu * x * np.conj(d[n] - salidas[-1])

    resultado = lms(y, d, mu, largo=2)

    np.testing.assert_allclose(resultado.salida, salidas)
    np.testing.assert_allclose(resultado.error, d - np.array(salidas))
    np.testing.assert_allclose(resultado.w, w)


def test_nlms_sigue_la_ec_13_con_la_regularizacion():
    y = np.array([1 + 1j, 2 - 1j, -1 + 0.5j, 0.3 + 0j])
    d = np.array([0.5j, 1 + 0j, -1j, 2 + 0j])
    mu, reg = 0.5, 0.1
    w = np.array([0.1 + 0j, -0.2j])
    for n in range(4):
        x = np.array([y[n], y[n - 1] if n else 0])
        e = d[n] - np.vdot(w, x)
        w = w + mu / (reg + np.vdot(x, x).real) * x * np.conj(e)

    resultado = nlms(y, d, mu, largo=2, reg=reg, w0=[0.1, -0.2j])

    np.testing.assert_allclose(resultado.w, w)


def test_los_valores_por_defecto_son_los_de_diseno():
    # μ̃ = 0,02 y no el 0,05 de la sección 7: el barrido de #8 dio la mitad de errores entre
    # −9 y −4 dB. Con ese paso ecualizar siempre conviene en la grilla, y el umbral queda debajo.
    assert (config.EQ_L, config.EQ_DELTA, config.EQ_MU) == (16, 8, 0.02)
    assert config.EQ_SNR_MIN_DB < -14
    assert 0 < config.EQ_REG < 1e-2 * config.EQ_L       # despreciable frente a ||x||² ≈ L con potencia 1


@pytest.mark.parametrize("algoritmo", ["lms", "nlms"])
def test_procesa_varias_realizaciones_a_la_vez_sin_mezclarlas(algoritmo, rng):
    y = rng.standard_normal((3, 200)) + 1j * rng.standard_normal((3, 200))
    d = senal_deseada(rng.standard_normal((3, 200)) + 0j)
    adaptar = (lambda y, d: lms(y, d, 0.01)) if algoritmo == "lms" else (lambda y, d: nlms(y, d))

    lote = adaptar(y, d)

    for k in range(3):
        sola = adaptar(y[k], d[k])
        np.testing.assert_allclose(lote.w[k], sola.w)
        np.testing.assert_allclose(lote.error[k], sola.error)


def test_nlms_en_precision_simple_se_aparta_poco_de_la_doble(rng):
    y = recibir(np.tile(upchirp(), 8), "C1", 10.0, rng)
    d = senal_deseada(np.tile(upchirp(), 8))

    doble = nlms(y, d)
    simple = nlms(y.astype(np.complex64), d.astype(np.complex64), dtipo=np.complex64)

    assert simple.w.dtype == np.complex64
    assert np.max(np.abs(simple.w - doble.w)) / np.max(np.abs(doble.w)) < 1e-4


# ---- Convergencia y solución de Wiener ---------------------------------------------

def test_sin_canal_ni_ruido_el_nlms_aprende_el_retardo_puro(rng):
    x = gaussiana_de_banda_limitada(rng, (4000,), corte=0.99)

    w = nlms(x, senal_deseada(x), mu=0.05).w                 # τ ≈ L/(2μ̃) = 160 muestras: 4000 sobran

    esperado = np.zeros(config.EQ_L)
    esperado[config.EQ_DELTA] = 1
    np.testing.assert_allclose(w, esperado, atol=1e-3)


def test_wiener_minimiza_el_mse_y_j_min_es_el_error_de_w_o(rng):
    x = gaussiana_de_banda_limitada(rng, (4, 3000))
    y, d = recibir(x, "C2", 15.0, rng), senal_deseada(x)

    sol = wiener(y, d)

    mse = lambda w: np.mean(np.abs(d - filtrar(y, w)) ** 2)  # noqa: E731
    assert sol.j_min == pytest.approx(mse(sol.w), rel=1e-9)
    for _ in range(5):
        perturbado = sol.w + 0.05 * (rng.standard_normal(sol.w.size) + 1j * rng.standard_normal(sol.w.size))
        assert mse(perturbado) > sol.j_min
    np.testing.assert_allclose(sol.R, sol.R.conj().T)


def test_con_entrada_estacionaria_y_entrenamiento_largo_el_nlms_llega_a_wiener(rng):
    # A 10 dB: con más SNR los modos fuera de banda (λ ≈ σ²) tardan demasiado.
    x = gaussiana_de_banda_limitada(rng, (40_000,))
    y, d = recibir(x, "C1", 10.0, rng), senal_deseada(x)

    w = nlms(y, d, mu=0.02).w
    sol = wiener(y, d)

    mse = lambda w: np.mean(np.abs(d - filtrar(y, w)) ** 2)  # noqa: E731
    assert mse(w) < 1.05 * sol.j_min        # desajuste esperado: μ̃/2 = 1 %


# ---- Teoría: autovalores, cota de μ, desajuste y constante de tiempo ----------------

def matriz_r(y, largo=config.EQ_L):
    x = regresores(y, largo)[..., largo:, :].reshape(-1, largo)
    return x.T @ x.conj() / x.shape[0]


def test_a_t_el_chirp_tiene_autovalores_casi_iguales():
    # El anteproyecto (sección 3.4): R ≈ P·I y dispersión ≈ 1. Vale con una muestra por chip.
    teoria = teoria_lms(matriz_r(np.tile(upchirp(os=1), 8)), mu=0.01)

    assert teoria.dispersion < 1.2
    assert teoria.autovalores == pytest.approx(np.ones(config.EQ_L), abs=0.12)


def test_a_t_medios_el_chirp_deja_media_matriz_casi_singular():
    # A T/2 (OS = 2) el chirp ocupa la mitad de la banda de fs: la mitad de los
    # autovalores son casi nulos y sólo el ruido fuera de banda los levanta.
    lam = teoria_lms(matriz_r(np.tile(upchirp(), 8)), mu=0.01).autovalores
    assert np.sum(lam < 0.05 * lam.max()) >= config.EQ_L // 2 - 2
    assert lam.max() == pytest.approx(config.LORA_OS, rel=0.05)

    rng = np.random.default_rng(1)
    snr_db = 10.0
    ruidosa = teoria_lms(matriz_r(recibir(np.tile(upchirp(), 8), "C1", snr_db, rng)), mu=0.01)
    sigma2 = config.LORA_OS / 10 ** (snr_db / 10)
    assert ruidosa.autovalores[0] == pytest.approx(sigma2, rel=0.2)
    assert 10 < ruidosa.dispersion < 30


def test_teoria_lms_en_la_convencion_de_la_ec_12():
    R = np.diag([0.5, 1.0, 2.0, 4.0]).astype(complex)

    t = teoria_lms(R, mu=0.01)

    assert t.dispersion == pytest.approx(8.0)
    assert t.mu_max == pytest.approx(2 / 7.5)
    assert t.desajuste == pytest.approx(0.01 * 7.5 / 2)
    assert t.tau_mse == pytest.approx(1 / (2 * 0.01 * 0.5))
    assert mu_equivalente_nlms(0.05, R) == pytest.approx(0.05 / 7.5)


def test_la_constante_de_tiempo_del_lms_complejo_es_1_sobre_2_mu_lambda(rng):
    # Entrada blanca: R = λ·I, un solo modo. Sin el 2 del LMS real de Widrow,
    # τ_mse = 1/(2μλ) y no 1/(4μλ).
    n, mu = 2500, 0.004
    x = (rng.standard_normal((200, n)) + 1j * rng.standard_normal((200, n))) / np.sqrt(2)
    y = x + 0.1 * (rng.standard_normal(x.shape) + 1j * rng.standard_normal(x.shape)) / np.sqrt(2)

    curva = np.mean(np.abs(lms(y, senal_deseada(x), mu).error) ** 2, axis=0)

    exceso = curva[50:1200] - np.mean(curva[-600:])
    validos = exceso > 0.05 * exceso[0]
    pendiente = np.polyfit(np.arange(50, 1200)[validos], np.log(exceso[validos]), 1)[0]
    tau = teoria_lms(matriz_r(y), mu).tau_mse
    assert -1 / pendiente == pytest.approx(tau, rel=0.1)


def test_el_desajuste_es_mu_por_traza_sobre_2_con_entrada_estacionaria(rng):
    # Entrada gaussiana con el espectro medio del chirp, por C1 a 10 dB.
    x = gaussiana_de_banda_limitada(rng, (100, 8000))
    y, d = recibir(x, "C1", 10.0, rng), senal_deseada(x)
    sol = wiener(y, d, desde=4000)
    medido = {}
    for k in (0.05, 0.1):
        mu = k / np.trace(sol.R).real
        mse = np.mean(np.abs(lms(y, d, mu).error[:, 4000:]) ** 2)
        medido[k] = (mse - sol.j_min) / sol.j_min
        teorico = teoria_lms(sol.R, mu).desajuste
        assert 0.5 * teorico < medido[k] < 1.2 * teorico      # y la expresión de Widrow tal cual (μ·trR) da el doble
    assert medido[0.1] / medido[0.05] == pytest.approx(2, rel=0.25)


def test_con_entrada_correlacionada_a_t_medios_el_lms_diverge_antes_de_2_sobre_traza(rng):
    # La teoría de independencia da 2/tr(R), pero con regresores de una línea de
    # retardo muy correlacionados (banda limitada a T/2) el MSE ya diverge con
    # 1/tr(R): el borde medido está entre 0,7/tr(R) y 0,8/tr(R). La cota práctica
    # μ < 1/tr(R) de la sección 3.4 queda justo en el borde.
    x = gaussiana_de_banda_limitada(rng, (10, 8000))
    y, d = recibir(x, "C1", 20.0, rng), senal_deseada(x)
    traza = np.trace(matriz_r(y)).real

    with np.errstate(over="ignore", invalid="ignore"):
        estable = np.mean(np.abs(lms(y, d, 0.5 / traza).error[:, -1000:]) ** 2)
        inestable = np.mean(np.abs(lms(y, d, 1.0 / traza).error[:, -1000:]) ** 2)

    assert estable < 0.1
    assert not np.isfinite(inestable) or inestable > 1.0     # peor que no ecualizar (|d|² = 1)


# ---- Entrenamiento con el preámbulo --------------------------------------------------

def trama_con_payload(rng, n_simbolos=8):
    return np.concatenate([np.tile(upchirp(), 8), modular(rng.integers(0, config.LORA_M, n_simbolos)).ravel()])


def error_en_payload(rx, tx, w):
    payload = slice(N_PREAMBULO, None)
    return np.mean(np.abs(filtrar(rx, w)[payload] - senal_deseada(tx)[payload]) ** 2)


def test_entrenado_con_el_preambulo_y_congelado_ecualiza_el_payload(rng):
    tx = trama_con_payload(rng)
    rx = recibir(tx, "C2", 20.0, rng)

    entrenado = entrenar_con_preambulo(rx, tx)

    sin_ecualizar = np.mean(np.abs(rx[N_PREAMBULO:] - tx[N_PREAMBULO:]) ** 2)
    assert entrenado.error.shape == (N_PREAMBULO,)
    assert error_en_payload(rx, tx, entrenado.w) < 0.75 * sin_ecualizar


def test_con_chirps_el_nlms_no_llega_a_wiener_y_el_paso_por_bloque_si(rng):
    # El NLMS divide por la potencia instantánea ‖x[n]‖², que con un chirp sigue
    # a |H(f_inst)|: pesa más las frecuencias que el canal atenúa y converge a
    # un LS ponderado. Normalizar con la potencia media del preámbulo (un LMS
    # de paso μ̃ / tr(R̂)) llega a Wiener. En C2 a 20 dB la diferencia es 2×.
    tx = trama_con_payload(rng)
    rx = recibir(tx, "C2", 20.0, rng)
    optimo = error_en_payload(rx, tx, wiener(rx[:N_PREAMBULO], senal_deseada(tx)[:N_PREAMBULO]).w)

    instantanea = error_en_payload(rx, tx, entrenar_con_preambulo(rx, tx).w)
    bloque = error_en_payload(rx, tx, entrenar_con_preambulo(rx, tx, normalizacion="bloque").w)

    assert instantanea > 1.5 * optimo
    assert bloque < 1.15 * optimo


def test_la_respuesta_conjunta_con_c1_es_plana_en_el_centro_de_la_banda():
    # Criterio de #8: |H·W| plana dentro de ±1 dB en el centro de la banda útil
    # (|f| < BW/4) para C1, a 10 dB. La ganancia no importa (la detección es no
    # coherente): se mide el rizado pico a pico, que tiene que ser ≤ 2 dB.
    # Wiener con el preámbulo lo cumple siempre; el NLMS de la sección 7 queda
    # en el borde (mediana ≈ 2,1 dB) por el ruido de gradiente de μ̃ = 0,05.
    f, h = respuesta_en_frecuencia(CANALES["C1"])
    centro = np.abs(f) < config.LORA_BW_HZ / 4

    def rizado(w):
        conjunta_db = 20 * np.log10(np.abs(h * respuesta(w)[1])[centro])
        return conjunta_db.max() - conjunta_db.min()

    nlms_, optimo = [], []
    for semilla in range(10):
        rng = np.random.default_rng(semilla)
        preambulo = np.tile(upchirp(), 8)
        rx = recibir(preambulo, "C1", 10.0, rng)
        nlms_.append(rizado(entrenar_con_preambulo(rx, preambulo).w))
        optimo.append(rizado(wiener(rx, senal_deseada(preambulo)).w))

    assert max(optimo) < 2.0
    assert np.median(nlms_) < 2.5
    assert max(nlms_) < 3.5


# ---- Criterio para desactivar el ecualizador ------------------------------------------

def ventanas_preambulo(canal, snr_db, rng, n=200):
    """Upchirps del preámbulo a OS = 1 (como quedan tras el FIR y el diezmado)."""
    x = np.tile(upchirp(os=1), (n, 8))
    return agregar_awgn(aplicar_canal(x, CANALES[canal][::config.LORA_OS]), snr_db, rng,
                        os=1, potencia_senal=1.0).reshape(n, 8, config.LORA_M)


@pytest.mark.parametrize("canal", ["C1", "C2"])
@pytest.mark.parametrize("snr_db, tolerancia_db", [(-14.0, 2.5), (-10.0, 1.5), (-8.0, 1.0), (0.0, 1.0), (10.0, 1.0)])
def test_la_snr_estimada_con_el_preambulo_es_la_referida_a_bw(canal, snr_db, tolerancia_db, rng):
    estimada = snr_preambulo(ventanas_preambulo(canal, snr_db, rng))

    assert estimada.shape == (200,)
    assert np.median(estimada) == pytest.approx(snr_db, abs=0.3)         # sin sesgo
    assert np.percentile(np.abs(estimada - snr_db), 90) < tolerancia_db


def test_el_ecualizador_se_desactiva_por_debajo_del_umbral():
    snr = np.array([config.EQ_SNR_MIN_DB - 6, config.EQ_SNR_MIN_DB - 0.1, config.EQ_SNR_MIN_DB, 0.0])

    np.testing.assert_array_equal(usar_ecualizador(snr), [False, False, True, True])
    assert not usar_ecualizador(-5.0, umbral_db=-4.0)
