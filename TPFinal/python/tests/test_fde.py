"""Ecualizador en frecuencia: estimación LS con el preámbulo, ZF y MMSE (issue #9)."""
import numpy as np
import pytest

import config
import fde
from channels import CANALES, agregar_awgn, aplicar_canal, canal_c4
from metricas import ser_teorica_awgn
from waveform import modular, upchirp

N = config.FDE_N_FFT
PREAMBULO = np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)


def ruido_por_bin(snr_db):
    """E|N[m]|² de la FFT de N muestras con la AWGN referida a BW: σ² = OS/SNR por muestra."""
    return N * config.LORA_OS * 10 ** (-snr_db / 10)


def preambulo_recibido(h, snr_db, rng, realizaciones=1):
    rx = aplicar_canal(np.tile(PREAMBULO, (realizaciones, 1)), h)
    return rx if snr_db is None else agregar_awgn(rx, snr_db, rng, potencia_senal=1.0)


def trama_recibida(simbolos, h, snr_db, rng, n_cp=config.FDE_N_CP):
    """Preámbulo + payload con prefijo cíclico por el canal: (ventanas del preámbulo, bloques del payload)."""
    simbolos = np.atleast_2d(simbolos)
    payload = fde.agregar_prefijo(modular(simbolos.ravel()).reshape(simbolos.shape + (N,)), n_cp)
    tx = np.concatenate([np.tile(PREAMBULO, (simbolos.shape[0], 1)), payload], axis=-1)
    rx = aplicar_canal(tx, h)
    if snr_db is not None:
        rx = agregar_awgn(rx, snr_db, rng, potencia_senal=1.0)
    ventanas = rx[..., : PREAMBULO.size].reshape(simbolos.shape[0], -1, N)
    return ventanas, fde.quitar_prefijo(rx, simbolos.shape[1], n_cp, inicio=PREAMBULO.size)


# ---- Parámetros, espectro del chirp y prefijo cíclico ------------------------------

def test_los_parametros_del_fde():
    assert config.FDE_N_FFT == config.LORA_MUESTRAS_SIMBOLO == 256
    assert config.FDE_UPCHIRPS == config.LORA_PREAMBULO_UPCHIRPS - 1     # el primero hace de prefijo
    # El prefijo cubre la memoria de todos los canales de prueba, C4 incluido.
    largos = [h.size for h in CANALES.values()] + [canal_c4(np.random.default_rng(0)).size]
    assert config.FDE_N_CP >= max(largos) - 1


def test_todos_los_simbolos_tienen_el_espectro_del_upchirp():
    # Los símbolos son desplazamientos cíclicos del chirp base: el mismo |X[m]|,
    # así que la σ_x² por bin de la MMSE es conocida.
    x = fde.espectro_upchirp()
    np.testing.assert_allclose(x, np.fft.fft(upchirp()))
    for s in (1, 37, 127):
        np.testing.assert_allclose(np.abs(np.fft.fft(modular(np.array([s]))[0])), np.abs(x), atol=1e-9)


def test_la_banda_util_son_m_bins_con_casi_toda_la_energia():
    banda = fde.banda_util()
    potencia = np.abs(fde.espectro_upchirp()) ** 2

    assert banda.sum() == config.LORA_M
    np.testing.assert_array_equal(np.flatnonzero(banda), fde.BINS_BANDA[np.argsort(fde.BINS_BANDA)])
    assert potencia[banda].sum() / potencia.sum() > 0.97


def test_el_prefijo_se_agrega_y_se_quita():
    bloques = np.arange(2 * 3 * N).reshape(2, 3, N).astype(complex)

    senal = fde.agregar_prefijo(bloques, 8)

    assert senal.shape == (2, 3 * (N + 8))
    np.testing.assert_array_equal(senal[:, :8], bloques[:, 0, -8:])
    np.testing.assert_array_equal(fde.quitar_prefijo(senal, 3, 8), bloques)
    np.testing.assert_array_equal(fde.quitar_prefijo(np.concatenate([np.zeros((2, 5)), senal], axis=1), 3, 8,
                                                     inicio=5), bloques)


@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_con_prefijo_ciclico_el_canal_es_un_producto_por_bin(canal, rng):
    simbolos = rng.integers(0, config.LORA_M, (1, 6))
    _, bloques = trama_recibida(simbolos, CANALES[canal], None, rng)

    esperado = fde.respuesta_canal(CANALES[canal]) * np.fft.fft(modular(simbolos[0]), axis=-1)
    np.testing.assert_allclose(np.fft.fft(bloques[0], axis=-1), esperado, atol=1e-9)


def test_sin_prefijo_el_producto_por_bin_no_es_exacto(rng):
    simbolos = rng.integers(0, config.LORA_M, (1, 6))
    _, bloques = trama_recibida(simbolos, CANALES["C2"], None, rng, n_cp=0)

    esperado = fde.respuesta_canal(CANALES["C2"]) * np.fft.fft(modular(simbolos[0]), axis=-1)
    assert np.max(np.abs(np.fft.fft(bloques[0, 1:], axis=-1) - esperado[1:])) > 1.0


# ---- Estimación LS con el preámbulo --------------------------------------------------

@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_sin_ruido_la_estimacion_ls_es_el_canal(canal):
    ventanas = fde.ventanas_preambulo(preambulo_recibido(CANALES[canal], None, None))

    estimacion = fde.estimar_canal_ls(ventanas)

    assert ventanas.shape == (1, config.FDE_UPCHIRPS, N)
    np.testing.assert_allclose(estimacion.h[0], fde.respuesta_canal(CANALES[canal]), atol=1e-9)
    assert estimacion.ruido[0] < 1e-20


def test_el_primer_upchirp_no_sirve_porque_no_tiene_prefijo():
    rx = preambulo_recibido(CANALES["C2"], None, None)

    con_el_primero = fde.estimar_canal_ls(fde.ventanas_preambulo(rx, descartar=0))

    error = np.abs(con_el_primero.h[0] - fde.respuesta_canal(CANALES["C2"]))[fde.banda_util()]
    assert error.max() > 1e-2


def test_la_estimacion_ls_es_insesgada_con_la_varianza_teorica(rng):
    snr_db, h = 0.0, CANALES["C2"]
    rx = preambulo_recibido(h, snr_db, rng, realizaciones=400)

    estimacion = fde.estimar_canal_ls(fde.ventanas_preambulo(rx))

    banda = fde.banda_util()
    error = (estimacion.h - fde.respuesta_canal(h))[:, banda]
    teorica = ruido_por_bin(snr_db) / (config.FDE_UPCHIRPS * np.abs(fde.espectro_upchirp()[banda]) ** 2)
    assert np.max(np.abs(error.mean(axis=0))) < 4 * np.sqrt(teorica.max() / 400)      # sin sesgo
    assert np.mean(np.abs(error) ** 2) == pytest.approx(teorica.mean(), rel=0.05)
    # σ̂² sale de la dispersión entre los upchirps: insesgada, y con 7 × 256 bins, precisa.
    assert np.mean(estimacion.ruido) == pytest.approx(ruido_por_bin(snr_db), rel=0.01)
    assert np.std(estimacion.ruido) / ruido_por_bin(snr_db) < 0.05


# ---- LS con L coeficientes: el canal es corto -------------------------------------

@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_sin_ruido_la_estimacion_con_l_coeficientes_es_el_canal(canal):
    ventanas = fde.ventanas_preambulo(preambulo_recibido(CANALES[canal], None, None))

    estimacion = fde.estimar_canal_ls_coeficientes(ventanas)

    largo = config.FDE_N_CP + 1
    esperado = np.zeros(largo, dtype=complex)
    esperado[: CANALES[canal].size] = CANALES[canal]
    np.testing.assert_allclose(estimacion.coeficientes[0], esperado, atol=1e-9)
    np.testing.assert_allclose(estimacion.h[0], fde.respuesta_canal(CANALES[canal]), atol=1e-9)
    assert estimacion.ruido[0] < 1e-20


def test_con_menos_coeficientes_que_el_canal_la_estimacion_queda_sesgada():
    ventanas = fde.ventanas_preambulo(preambulo_recibido(CANALES["C2"], None, None))   # 5 coeficientes

    estimacion = fde.estimar_canal_ls_coeficientes(ventanas, largo=3)

    error = np.abs(estimacion.h[0] - fde.respuesta_canal(CANALES["C2"]))[fde.banda_util()]
    assert error.max() > 0.1


def test_estimar_l_coeficientes_promedia_m_sobre_l_veces_mas_que_por_bin(rng):
    # 128 bins para 9 incógnitas: el error baja ≈ 10·log10(128/9) = 11,5 dB (algo
    # menos, porque |X[m]| no es plano en los bordes de la banda).
    h = CANALES["C2"]
    ventanas = fde.ventanas_preambulo(preambulo_recibido(h, -8.0, rng, realizaciones=200))

    por_bin = fde.estimar_canal_ls(ventanas)
    con_l = fde.estimar_canal_ls_coeficientes(ventanas)

    banda = fde.banda_util()
    def mse(e): return np.mean(np.abs(e.h - fde.respuesta_canal(h))[:, banda] ** 2)
    assert 10 < 10 * np.log10(mse(por_bin) / mse(con_l)) < 12
    np.testing.assert_allclose(con_l.ruido, por_bin.ruido)          # σ̂² es el mismo


# ---- ZF, MMSE y la referencia con el canal conocido ---------------------------------

def test_zf_invierte_el_canal_en_la_banda_y_anula_el_resto():
    h = fde.respuesta_canal(CANALES["C2"])

    w = fde.ecualizador_zf(h)

    banda = fde.banda_util()
    np.testing.assert_allclose((w * h)[banda], 1.0)
    assert not np.any(w[~banda])


def test_mmse_es_la_ec_14():
    h = fde.respuesta_canal(CANALES["C2"])
    ruido = ruido_por_bin(-6.0)

    w = fde.ecualizador_mmse(h, ruido)

    banda = fde.banda_util()
    x2 = np.abs(fde.espectro_upchirp()) ** 2
    np.testing.assert_allclose(w[banda], (np.conj(h) / (np.abs(h) ** 2 + ruido / x2))[banda])
    assert not np.any(w[~banda])


def test_mmse_tiende_a_zf_sin_ruido_y_acota_la_ganancia_en_el_nulo():
    h = fde.respuesta_canal(CANALES["C2"])
    banda = fde.banda_util()
    ruido = ruido_por_bin(-6.0)

    np.testing.assert_allclose(fde.ecualizador_mmse(h, 0.0), fde.ecualizador_zf(h))
    w = fde.ecualizador_mmse(h, ruido)
    nulo = np.argmin(np.where(banda, np.abs(h), np.inf))
    assert abs(w[nulo]) < abs(fde.ecualizador_zf(h)[nulo])
    # |W| = |H| / (|H|² + λ) nunca pasa de 1 / (2 √λ).
    cota = 1 / (2 * np.sqrt(ruido / np.abs(fde.espectro_upchirp()) ** 2))
    assert np.all(np.abs(w)[banda] <= cota[banda] + 1e-12)


def test_la_referencia_con_el_canal_conocido_es_su_dft():
    h = CANALES["C2"]

    np.testing.assert_allclose(fde.respuesta_canal(h), np.fft.fft(h, N))
    assert fde.respuesta_canal(np.tile(h, (3, 1))).shape == (3, N)


# ---- Demodulación por bloque en frecuencia -------------------------------------------

def test_el_diezmado_en_frecuencia_es_el_chirp_a_un_chip_por_muestra():
    z = fde.diezmar(np.fft.fft(modular(np.array([0, 5]))))

    assert z.shape == (2, config.LORA_M)
    # El chirp a OS = 2 recortado a ±BW/2: casi el chirp a OS = 1 (pierde el 2 % de la energía).
    correlacion = np.abs(np.vdot(z[0], upchirp(config.LORA_SF, 1))) / (np.linalg.norm(z[0]) * np.sqrt(config.LORA_M))
    assert correlacion > 0.98


@pytest.mark.parametrize("canal", ["C1", "C2", "C3"])
def test_sin_ruido_zf_y_mmse_demodulan_sin_errores(canal, rng):
    simbolos = rng.integers(0, config.LORA_M, (4, 32))
    ventanas, bloques = trama_recibida(simbolos, CANALES[canal], None, rng)
    estimacion = fde.estimar_canal_ls(fde.ventanas_preambulo(ventanas.reshape(4, -1)))

    for w in (fde.ecualizador_zf(estimacion.h), fde.ecualizador_mmse(estimacion.h, ruido_por_bin(10.0))):
        np.testing.assert_array_equal(fde.demodular_bloques(bloques, ventanas, w), simbolos)


def test_sin_ecualizar_en_awgn_sigue_la_teoria(rng):
    snr_db = -10.0
    simbolos = rng.integers(0, config.LORA_M, (100, 32))
    ventanas, bloques = trama_recibida(simbolos, np.ones(1), snr_db, rng)

    detectados = fde.demodular_bloques(bloques, ventanas, fde.banda_util().astype(complex))

    ser = np.mean(detectados != simbolos)
    assert 0.5 * ser_teorica_awgn(snr_db) < ser < ser_teorica_awgn(snr_db - 0.5)


def test_sin_ecualizar_el_bin_del_preambulo_corrige_el_retardo_del_canal(rng):
    # C3 tiene el trayecto fuerte a un chip: sin ecualizar, todos los picos se corren un bin.
    simbolos = rng.integers(0, config.LORA_M, (2, 32))
    ventanas, bloques = trama_recibida(simbolos, CANALES["C3"], 20.0, rng)

    detectados = fde.demodular_bloques(bloques, ventanas, fde.banda_util().astype(complex))

    assert np.mean(detectados != simbolos) < 0.05
