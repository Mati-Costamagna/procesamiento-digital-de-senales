"""Canales de prueba C1-C4, AWGN referida a BW y deterioros de sincronización (issue #7)."""
import numpy as np
import pytest

import config
from channels import (
    CANALES,
    agregar_awgn,
    aplicar_canal,
    aplicar_canal_variante,
    awgn,
    canal_c4,
    cfo_por_sfo,
    deteriorar_sincronismo,
    respuesta_en_frecuencia,
)
from frame import demodular_trama, generar_trama

FS, BW = config.LORA_FS_HZ, config.LORA_BW_HZ


# ---- Canales multitrayecto -------------------------------------------------

def test_c1_c2_y_c3_son_los_del_anteproyecto():
    c2 = np.array([0.8, 0, 0.5 * np.exp(1j * np.pi / 3), 0, 0.3 * np.exp(-1j * np.pi / 4)])

    np.testing.assert_allclose(CANALES["C1"], [np.sqrt(0.8), 0, np.sqrt(0.2)])
    np.testing.assert_allclose(CANALES["C2"], c2 / np.linalg.norm(c2))
    np.testing.assert_allclose(CANALES["C3"], [np.sqrt(0.2), 0, np.sqrt(0.8)])


@pytest.mark.parametrize("semilla", [None, 1, 2, 3])
def test_todos_los_canales_tienen_energia_unitaria(semilla):
    canales = list(CANALES.values()) if semilla is None else [canal_c4(np.random.default_rng(semilla))]
    for h in canales:
        assert np.sum(np.abs(h) ** 2) == pytest.approx(1.0)


def test_c4_tiene_cinco_trayectos_separados_un_chip_con_perfil_exponencial(rng):
    tau = 2.0

    h = canal_c4(rng, tau=tau)

    trayectos = h[:: config.LORA_OS]
    assert h.size == 4 * config.LORA_OS + 1 and np.count_nonzero(h) == 5
    potencias = np.abs(trayectos) ** 2
    np.testing.assert_allclose(potencias / potencias[0], np.exp(-np.arange(5) / tau))


def test_c4_es_reproducible_con_la_semilla_y_cambia_de_fases_entre_realizaciones():
    a = canal_c4(np.random.default_rng(7))
    b = canal_c4(np.random.default_rng(7))
    c = canal_c4(np.random.default_rng(8))

    np.testing.assert_array_equal(a, b)
    np.testing.assert_allclose(np.abs(a), np.abs(c))
    assert not np.allclose(a, c)


def test_c1_y_c3_tienen_el_mismo_modulo_y_un_minimo_de_7_db_en_el_borde_de_la_banda():
    f, h1 = respuesta_en_frecuencia(CANALES["C1"])
    _, h3 = respuesta_en_frecuencia(CANALES["C3"])
    en_banda = np.abs(f) <= BW / 2

    np.testing.assert_allclose(np.abs(h1), np.abs(h3))
    db = 20 * np.log10(np.abs(h1[en_banda]))
    assert db.min() == pytest.approx(-7.0, abs=0.05)
    assert abs(f[en_banda][np.argmin(db)]) == pytest.approx(BW / 2)


def test_c2_tiene_un_nulo_profundo_dentro_de_la_banda():
    f, h2 = respuesta_en_frecuencia(CANALES["C2"])
    en_banda = np.abs(f) <= BW / 2

    db = 20 * np.log10(np.abs(h2[en_banda]))
    assert db.min() < -30
    assert f[en_banda][np.argmin(db)] == pytest.approx(-8.05e3, abs=100)


def test_aplicar_canal_es_un_fir_causal_que_conserva_el_largo():
    impulso = np.zeros(10, dtype=complex)
    impulso[2] = 1
    h = CANALES["C2"]

    y = aplicar_canal(impulso, h)

    assert y.shape == impulso.shape
    np.testing.assert_allclose(y[2:2 + h.size], h)
    np.testing.assert_allclose(y[:2], 0)


def test_aplicar_canal_filtra_cada_trama_de_un_lote_por_separado(rng):
    tramas = rng.standard_normal((3, 40)) + 1j * rng.standard_normal((3, 40))

    y = aplicar_canal(tramas, CANALES["C2"])

    assert y.shape == tramas.shape
    for fila, trama in zip(y, tramas):
        np.testing.assert_allclose(fila, aplicar_canal(trama, CANALES["C2"]))


# ---- AWGN referida a BW ------------------------------------------------------

def potencia_en_banda(x, fs, bw):
    espectro = np.abs(np.fft.fft(x)) ** 2 / x.size ** 2
    f = np.fft.fftfreq(x.size, 1 / fs)
    return np.sum(espectro[np.abs(f) < bw / 2])


@pytest.mark.parametrize("os", [1, 2])
@pytest.mark.parametrize("snr_db", [-10.0, 0.0, 10.0])
def test_la_snr_medida_en_la_banda_util_es_la_pedida(os, snr_db, rng):
    ruido = awgn(1 << 20, snr_db, rng, os=os)

    snr_medida = 10 * np.log10(1.0 / potencia_en_banda(ruido, os * BW, BW))

    assert snr_medida == pytest.approx(snr_db, abs=0.1)


def test_con_os_2_la_varianza_total_es_os_veces_la_de_la_banda_util(rng):
    ruido = awgn(1 << 18, 0.0, rng, os=2)

    assert np.mean(np.abs(ruido) ** 2) == pytest.approx(2.0, rel=0.02)


def test_agregar_awgn_estima_la_potencia_de_la_senal_como_el_trabajo_previo(rng):
    x = 3.0 * np.exp(2j * np.pi * 0.1 * np.arange(1 << 18))

    ruido = agregar_awgn(x, 6.0, rng, os=2) - x

    assert np.mean(np.abs(ruido) ** 2) == pytest.approx(2 * 9.0 / 10 ** 0.6, rel=0.02)


def test_agregar_awgn_acepta_la_potencia_de_referencia(rng):
    x = np.zeros(1 << 18, dtype=complex)      # silencio: no se puede estimar la potencia

    ruido = agregar_awgn(x, 0.0, rng, os=2, potencia_senal=1.0)

    assert np.mean(np.abs(ruido) ** 2) == pytest.approx(2.0, rel=0.02)


# ---- STO, CFO y SFO ----------------------------------------------------------

def tono(f, n):
    return np.exp(2j * np.pi * f * np.arange(n))


def test_un_sto_entero_es_un_corrimiento_exacto(rng):
    x = rng.standard_normal(500) + 1j * rng.standard_normal(500)

    y = deteriorar_sincronismo(x, sto_muestras=7)

    np.testing.assert_allclose(y[7:], x[:-7], atol=1e-12)
    np.testing.assert_allclose(y[:7], 0, atol=1e-12)


def test_un_sto_fraccionario_retrasa_un_tono_de_la_banda_util():
    f, d, n = 0.2, 0.37, 2000                  # 0,2 ciclos/muestra < BW/2 = 0,25 con OS = 2

    y = deteriorar_sincronismo(tono(f, n), sto_muestras=d)

    centro = slice(100, n - 100)
    np.testing.assert_allclose(y[centro], tono(f, n)[centro] * np.exp(-2j * np.pi * f * d), atol=1e-3)


def test_el_cfo_rota_la_fase_linealmente():
    y = deteriorar_sincronismo(np.ones(1000, dtype=complex), cfo_hz=100.0)

    np.testing.assert_allclose(y, np.exp(2j * np.pi * 100.0 / FS * np.arange(1000)), atol=1e-9)


def test_con_sfo_el_receptor_muestrea_mas_rapido_y_el_tono_baja_de_frecuencia():
    # Reloj del receptor (1 + ε) veces más rápido: la muestra m cae en el
    # instante m / (1 + ε) del transmisor.
    f, n, ppm = 0.2, 4000, 1000.0
    eps = ppm * 1e-6

    y = deteriorar_sincronismo(tono(f, n), sfo_ppm=ppm)

    centro = slice(100, n - 100)
    np.testing.assert_allclose(y[centro], tono(f / (1 + eps), n)[centro], atol=1e-3)


def test_en_la_if_el_cfo_acompana_al_sfo():
    # 50 ppm sobre la IF de 100 kHz: 5 Hz (anteproyecto, sección 5.2).
    assert cfo_por_sfo(50.0) == pytest.approx(-5.0)
    assert cfo_por_sfo(-50.0, f_portadora_hz=1e6) == pytest.approx(50.0)


@pytest.mark.parametrize("semilla", range(6))
def test_la_sincronizacion_tolera_los_relojes_del_enlace(semilla):
    # ±50 ppm deriva ≈0,5 muestras en una trama de 32 símbolos: alcanza la
    # sincronización del trabajo previo sin compensar SFO.
    rng = np.random.default_rng(semilla)
    simbolos = rng.integers(0, config.LORA_M, 32)
    trama = np.concatenate([np.zeros(int(rng.integers(0, 600))), generar_trama(simbolos), np.zeros(600)])
    ppm = rng.choice([-50.0, 50.0])

    x = deteriorar_sincronismo(trama, sto_muestras=rng.uniform(0, 1), cfo_hz=cfo_por_sfo(ppm), sfo_ppm=ppm)
    x = agregar_awgn(x, 10.0, rng, potencia_senal=1.0)

    np.testing.assert_array_equal(demodular_trama(x, 32), simbolos)


# ---- Canal de variación lenta ------------------------------------------------

def test_con_coherencia_infinita_es_el_canal_estatico(rng):
    x = rng.standard_normal(300) + 1j * rng.standard_normal(300)

    y, h_t = aplicar_canal_variante(x, CANALES["C2"], rng, muestras_coherencia=np.inf)

    np.testing.assert_allclose(y, aplicar_canal(x, CANALES["C2"]))
    np.testing.assert_allclose(h_t, np.tile(CANALES["C2"], (300, 1)))


def test_el_canal_variante_filtra_con_el_coeficiente_de_cada_instante(rng):
    x = rng.standard_normal(50) + 1j * rng.standard_normal(50)

    y, h_t = aplicar_canal_variante(x, CANALES["C1"], rng, muestras_coherencia=10)

    esperado = [sum(h_t[n, k] * x[n - k] for k in range(3) if n - k >= 0) for n in range(50)]
    np.testing.assert_allclose(y, esperado)


def test_el_canal_variante_arranca_en_el_dado_y_se_decorrela_conservando_la_energia():
    # Gauss-Markov por coeficiente: E[h(n)] = ρ^n h(0) con ρ = e^(-1/N), y
    # cada coeficiente conserva su potencia media.
    n_coh, h0 = 200, CANALES["C1"]
    rng = np.random.default_rng(11)
    trayectorias = np.array([aplicar_canal_variante(np.zeros(2 * n_coh), h0, rng, n_coh)[1] for _ in range(2000)])

    np.testing.assert_allclose(trayectorias[:, 0], np.tile(h0, (2000, 1)))
    np.testing.assert_allclose(trayectorias[:, n_coh].mean(axis=0), h0 / np.e, atol=0.06)      # ≈4,5 desvíos de la media
    energia = np.sum(np.abs(trayectorias[:, -1]) ** 2, axis=1)
    assert energia.mean() == pytest.approx(1.0, abs=0.08)   # ≈4,5 desvíos
