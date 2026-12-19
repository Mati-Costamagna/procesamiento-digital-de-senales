"""Estimación de canal por dechirp del preámbulo e inicialización del NLMS (issue #10)."""
import numpy as np
import pytest

import canal_dechirp as cd
import config
import fde
from channels import CANALES, agregar_awgn, aplicar_canal, canal_c4, respuesta_en_frecuencia
from equalizer import entrenar_con_preambulo, filtrar, nlms, respuesta, senal_deseada, wiener
from waveform import upchirp

N = config.FDE_N_FFT
M = config.LORA_M
PREAMBULO = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)


def preambulo_recibido(h, snr_db, rng, realizaciones=1):
    rx = aplicar_canal(np.tile(PREAMBULO, (realizaciones, 1)), h)
    return rx if snr_db is None else agregar_awgn(rx, snr_db, rng, potencia_senal=1.0)


def estimar(rx, **kw):
    return cd.estimar_canal_dechirp(fde.ventanas_preambulo(rx), **kw)


def test_la_formula_del_dechirp_es_la_correlacion_ciclica_con_el_upchirp(rng):
    c0 = upchirp(config.LORA_SF, 1)
    alfa = np.zeros(M, dtype=complex)
    alfa[[0, 3, 17]] = rng.standard_normal(3) + 1j * rng.standard_normal(3)
    ventana = np.fft.ifft(np.fft.fft(alfa) * np.fft.fft(c0))            # r[n] = Σ αₖ c₀[n − k]  (cíclica)

    por_dechirp = cd.dechirp_alfa(ventana)
    por_correlacion = np.fft.ifft(np.fft.fft(ventana) * np.conj(np.fft.fft(c0))) / M

    np.testing.assert_allclose(por_dechirp, alfa, atol=1e-12)
    np.testing.assert_allclose(por_correlacion, alfa, atol=1e-12)


@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_sin_ruido_recupera_los_ecos_a_chip_entero_y_el_canal_en_banda(canal):
    h = CANALES[canal]
    rx = preambulo_recibido(h, None, None)

    e = estimar(rx)

    np.testing.assert_allclose(e.coeficientes[0, : (h.size + 1) // 2], h[::2], atol=0.05)
    assert cd.error_estimacion_db(e.h, h) < -20.0                       # piso: el chirp a OS = 2 no es de banda limitada
    assert e.coeficientes.shape[-1] == cd.N_CHIPS
    assert not np.any(e.h[..., ~fde.banda_util()])                           # nada fuera de la banda útil


def test_el_estimador_no_tiene_sesgo_y_su_error_sigue_a_la_teoria(rng):
    snr_db = -8.0
    rx = preambulo_recibido(CANALES["C1"], snr_db, rng, realizaciones=400)

    e = estimar(rx)

    medido = cd.error_estimacion_db(e.h, CANALES["C1"])
    teoria = 10 * np.log10(cd.varianza_teorica(snr_db))
    assert medido == pytest.approx(teoria, abs=0.7)                     # ≈ −14,5 dB; el piso sin ruido es −31 dB
    sesgo = np.abs(np.mean(e.coeficientes[:, 0]) - np.sqrt(0.8))
    assert sesgo < 4 * np.std(e.coeficientes[:, 0]) / np.sqrt(400)


@pytest.mark.parametrize("snr_db", [-14.0, 0.0])
def test_la_varianza_del_ruido_estimada_con_las_ventanas_no_tiene_sesgo(snr_db, rng):
    rx = preambulo_recibido(CANALES["C2"], snr_db, rng, realizaciones=300)

    sigma2 = config.LORA_OS * 10 ** (-snr_db / 10)

    assert np.mean(estimar(rx).ruido) == pytest.approx(sigma2, rel=0.02)


def test_con_un_eco_a_medio_chip_la_estimacion_acotada_pierde_la_cola_y_la_completa_no():
    h = np.array([0.6, 0.8])                                            # eco a 1 muestra = medio chip
    rx = preambulo_recibido(h, None, None)

    acotada = estimar(rx)
    completa = estimar(rx, n_chips=None)

    assert cd.error_estimacion_db(acotada.h, h) > -14.0                 # pierde la cola del sinc
    assert cd.error_estimacion_db(completa.h, h) < -17.0
    assert completa.coeficientes.shape[-1] == M


def test_el_c4_con_ecos_a_medio_chip_se_estima_con_el_soporte_completo(rng):
    h = canal_c4(rng, separacion=1)
    rx = preambulo_recibido(h, None, None)

    assert cd.error_estimacion_db(estimar(rx, n_chips=None).h, h) < -12.0


def test_el_diezmado_en_pares_es_exacto_en_c1_pero_deja_pasar_el_doble_de_ruido(rng):
    h = CANALES["C1"]

    sin_ruido = estimar(preambulo_recibido(h, None, None), diezmado="pares")
    pares = estimar(preambulo_recibido(h, -8.0, np.random.default_rng(1), 200), diezmado="pares")
    pasabajos = estimar(preambulo_recibido(h, -8.0, np.random.default_rng(1), 200))

    assert cd.error_estimacion_db(sin_ruido.h, h) < -35.0
    assert cd.error_estimacion_db(pares.h, h) - cd.error_estimacion_db(pasabajos.h, h) == pytest.approx(3.0, abs=1.0)
    with pytest.raises(ValueError):
        estimar(preambulo_recibido(h, None, None), diezmado="otro")


def test_las_estimaciones_aceptan_dimensiones_adelante(rng):
    rx = preambulo_recibido(CANALES["C3"], 0.0, rng, realizaciones=6).reshape(2, 3, -1)

    e = estimar(rx)

    assert e.h.shape == (2, 3, N) and e.ruido.shape == (2, 3) and e.alfa.shape == (2, 3, M)
    assert cd.inicializacion_dechirp(rx).shape == (2, 3, config.EQ_L)


def test_la_identificacion_de_planta_con_lms_converge_al_canal_sin_ruido():
    h = CANALES["C1"]
    rx = preambulo_recibido(h, None, None)

    estimacion = cd.identificar_planta_lms(rx, PREAMBULO, mu=0.1)

    assert cd.error_estimacion_db(estimacion.h, h) < -20.0


def test_la_identificacion_de_planta_mejora_con_la_snr(rng):
    h = CANALES["C2"]
    errores = []
    for snr_db in (-12.0, -4.0):
        rx = preambulo_recibido(h, snr_db, rng, realizaciones=30)
        errores.append(cd.error_estimacion_db(cd.identificar_planta_lms(rx, PREAMBULO).h, h))

    assert errores[1] < errores[0] - 3.0


# ---- Inverso de Wiener ---------------------------------------------------------------------

def mse(rx, w, d, ultimas=1024):
    return float(np.mean(np.abs((d - filtrar(rx, w))[..., -ultimas:]) ** 2))


@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_el_inverso_calculado_del_canal_conocido_alcanza_el_mse_de_wiener(canal, rng):
    snr_db = 10.0
    h = CANALES[canal]
    rx = preambulo_recibido(h, snr_db, rng, realizaciones=200)
    d = senal_deseada(np.tile(PREAMBULO, (200, 1)))
    H = fde.respuesta_canal(h) * fde.banda_util()

    w = cd.inverso_wiener(H, config.LORA_OS * 10 ** (-snr_db / 10))
    optimo = wiener(rx, d, desde=2048 - 4 * N)

    assert 10 * np.log10(mse(rx, w, d) / mse(rx, optimo.w, d)) < 0.2     # Wiener empírico: el mínimo posible


def test_el_inverso_respeta_la_convencion_wh_x_y_no_es_el_conjugado(rng):
    h = np.array([0.8, 0, 0.5 * np.exp(1j * np.pi / 3), 0.3j])         # coeficientes complejos: w y conj(w) difieren
    rx = preambulo_recibido(h, 30.0, rng, realizaciones=20)
    d = senal_deseada(np.tile(PREAMBULO, (20, 1)))
    w = cd.inverso_wiener(fde.respuesta_canal(h) * fde.banda_util(), config.LORA_OS * 1e-3)

    assert mse(rx, w, d) < 0.1
    assert mse(rx, np.conj(w), d) > 1.0


def respuesta_hw(h, w, recorte=0.9):
    """|H·W| en dB dentro de la banda útil (|f| < recorte·BW/2: el borde tiene el salto del chirp)."""
    f, hf = respuesta_en_frecuencia(h)
    _, wf = respuesta(w)
    return 20 * np.log10(np.abs(hf * wf)[np.abs(f) < recorte * config.LORA_BW_HZ / 2])


def test_el_producto_h_por_w_es_plano_en_la_banda_util_con_la_estimacion_a_snr_alta(rng):
    h = CANALES["C1"]
    w = cd.inicializacion_dechirp(preambulo_recibido(h, 30.0, rng))[0]

    db = respuesta_hw(h, w)

    assert np.ptp(db) < 1.5 and abs(np.mean(db)) < 0.3


def test_a_snr_baja_h_por_w_con_la_estimacion_sigue_al_wiener_del_canal_conocido(rng):
    h = CANALES["C1"]
    snr_db = -8.0
    w = cd.inicializacion_dechirp(preambulo_recibido(h, snr_db, rng))[0]
    genie = cd.inverso_wiener(fde.respuesta_canal(h) * fde.banda_util(), config.LORA_OS * 10 ** (-snr_db / 10))

    desvio = respuesta_hw(h, w) - respuesta_hw(h, genie)

    assert np.sqrt(np.mean(desvio ** 2)) < 1.5                          # dB; el Wiener no es plano: |H·W| < 1


def test_el_nlms_inicializado_converge_antes_que_desde_ceros(rng):
    h = CANALES["C2"]
    snr_db = 10.0
    rx = preambulo_recibido(h, snr_db, rng, realizaciones=60)
    d = senal_deseada(np.tile(PREAMBULO, (60, 1)))

    ceros = nlms(rx, d)
    inicializado = nlms(rx, d, w0=cd.inicializacion_dechirp(rx))

    primer_simbolo = slice(0, N)
    assert np.mean(np.abs(inicializado.error[:, primer_simbolo]) ** 2) < 0.5 * np.mean(np.abs(ceros.error[:, primer_simbolo]) ** 2)


def test_entrenar_con_preambulo_acepta_w0_y_por_defecto_arranca_de_ceros(rng):
    rx = preambulo_recibido(CANALES["C1"], 5.0, rng, realizaciones=2)
    w0 = cd.inicializacion_dechirp(rx)

    por_defecto = entrenar_con_preambulo(rx, PREAMBULO)
    con_ceros = entrenar_con_preambulo(rx, PREAMBULO, w0=np.zeros(config.EQ_L))
    con_w0 = entrenar_con_preambulo(rx, PREAMBULO, w0=w0)
    en_bloque = entrenar_con_preambulo(rx, PREAMBULO, normalizacion="bloque", w0=w0)

    np.testing.assert_array_equal(por_defecto.w, con_ceros.w)
    np.testing.assert_allclose(con_w0.salida[:, 0], 0.0 * con_w0.salida[:, 0] + np.conj(w0[:, 0]) * rx[:, 0], atol=1e-12)
    np.testing.assert_allclose(en_bloque.salida[:, 0], con_w0.salida[:, 0], atol=1e-12)
