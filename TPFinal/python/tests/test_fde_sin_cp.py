"""FDE del payload sin prefijo cíclico: cancelación de ISI y overlap-save (issue #12)."""
import numpy as np
import pytest

import config
import fde
import fde_sin_cp as fsc
import simulacion
from channels import CANALES, aplicar_canal, canal_c4
from frame import generar_trama
from waveform import modular

N = config.FDE_N_FFT
INICIO = simulacion.INICIO_PAYLOAD
CABECERA = generar_trama(np.empty(0, dtype=np.int64))[-N:]         # el final del SFD: lo que precede al payload


def trama_sin_ruido(simbolos, h):
    tx = simulacion.tramas(simbolos)
    return tx, aplicar_canal(tx, h)


def bloques(senal, n):
    return senal[..., INICIO: INICIO + n * N].reshape(senal.shape[:-1] + (n, N))


CANALES_PRUEBA = {**CANALES, "C4": canal_c4(np.random.default_rng(4))}


# ---- Cola de ISI -------------------------------------------------------------------

@pytest.mark.parametrize("canal", sorted(CANALES_PRUEBA))
def test_la_cola_del_bloque_anterior_es_el_exceso_de_su_convolucion_lineal(canal, rng):
    h = CANALES_PRUEBA[canal]
    simbolos = rng.integers(0, config.LORA_M, (1, 3))
    tx, rx = trama_sin_ruido(simbolos, h)
    s = bloques(tx, 3)[0]

    exceso = np.convolve(s[0], h)[N:]                              # lo que el bloque 0 derrama sobre el 1
    cola = fsc.cola_isi(s[0], h)

    assert cola.shape == (h.size - 1,)
    np.testing.assert_allclose(cola, exceso, atol=1e-12)
    # y es exactamente lo que el bloque recibido 1 trae de más
    lineal = np.convolve(s[1], h)[:N]
    np.testing.assert_allclose(bloques(rx, 3)[0][1, : h.size - 1] - lineal[: h.size - 1], cola, atol=1e-12)


@pytest.mark.parametrize("canal", sorted(CANALES_PRUEBA))
def test_cancelar_y_restaurar_deja_cada_bloque_circular_y_la_ecualizacion_es_exacta(canal, rng):
    h = CANALES_PRUEBA[canal]
    simbolos = rng.integers(0, config.LORA_M, (1, 4))
    tx, rx = trama_sin_ruido(simbolos, h)
    s, r = bloques(tx, 4)[0], bloques(rx, 4)[0]
    previos = np.concatenate([CABECERA[None, :], s[:-1]])

    for k in range(4):
        y = fsc.cancelar_y_restaurar(r[k], previos[k], s[k], h)
        np.testing.assert_allclose(np.fft.fft(y), fde.respuesta_canal(h) * np.fft.fft(s[k]), atol=1e-9)


def test_el_primer_bloque_cancela_la_cola_del_final_del_sfd(rng):
    h = CANALES["C2"]
    tx, rx = trama_sin_ruido(rng.integers(0, config.LORA_M, (1, 2)), h)
    s0 = bloques(tx, 2)[0, 0]

    y = fsc.cancelar_y_restaurar(bloques(rx, 2)[0, 0], CABECERA, s0, h)

    np.testing.assert_allclose(np.fft.fft(y), fde.respuesta_canal(h) * np.fft.fft(s0), atol=1e-9)


def test_un_simbolo_previo_equivocado_solo_perturba_las_primeras_muestras_del_bloque(rng):
    h = CANALES["C2"]
    s = modular(rng.integers(0, config.LORA_M, 2))
    bloque = rng.standard_normal(N) + 0j

    bien = fsc.cancelar_y_restaurar(bloque, s[0], None, h)
    mal = fsc.cancelar_y_restaurar(bloque, s[1], None, h)

    diferencia = np.abs(bien - mal)
    assert np.all(diferencia[h.size - 1:] == 0)
    assert diferencia.max() <= np.sum(np.abs(h[1:])) * 2 * np.max(np.abs(s))      # acotado por Σ|h_k|·|Δs|


def test_la_cola_es_lineal_y_por_trama(rng):
    h = np.stack([CANALES["C1"], CANALES["C3"]]).astype(complex)
    s = rng.standard_normal((2, N)) + 1j * rng.standard_normal((2, N))

    cola = fsc.cola_isi(s, h)

    assert cola.shape == (2, 2)
    for i in range(2):
        np.testing.assert_allclose(cola[i], fsc.cola_isi(s[i], h[i]))
    np.testing.assert_allclose(fsc.cola_isi(2 * s, h), 2 * cola)


# ---- Overlap-save ------------------------------------------------------------------

@pytest.mark.parametrize("largo_fir,n_fft", [(17, 64), (33, 128), (5, 32)])
def test_overlap_save_es_la_convolucion_lineal_causal_con_el_fir(largo_fir, n_fft, rng):
    x = rng.standard_normal((3, 1000)) + 1j * rng.standard_normal((3, 1000))
    b = rng.standard_normal(largo_fir) + 1j * rng.standard_normal(largo_fir)

    y = fsc.overlap_save(x, b, n_fft)

    esperado = np.stack([np.convolve(f, b)[:1000] for f in x])
    np.testing.assert_allclose(y, esperado, atol=1e-10)


def test_overlap_save_exige_una_fft_mayor_que_el_fir():
    with pytest.raises(ValueError):
        fsc.overlap_save(np.zeros(100, dtype=complex), np.ones(16, dtype=complex), 16)


def test_el_fir_de_la_mmse_sin_ruido_invierte_el_canal_en_la_banda(rng):
    h = CANALES["C1"]
    w = fde.ecualizador_mmse(fde.respuesta_canal(h), 1e-9)

    b, retardo = fsc.fir_desde_w(w, largo=65, ventana=None)

    assert b.size == 65 and retardo == 32
    conjunto = np.fft.fft(np.convolve(h, b), 1024)
    f = np.fft.fftfreq(1024)
    en_banda = np.abs(f) < 0.2                                     # lejos del borde de la banda (|f| < 0,25)
    asiento = np.abs(conjunto[en_banda])
    assert np.all(np.abs(asiento - 1) < 0.1)


# ---- Receptores sin ruido ----------------------------------------------------------

@pytest.mark.parametrize("canal", ["C1", "C2", "C3", "C4"])
@pytest.mark.parametrize("receptor", fsc.RECEPTORES_SIN_CP)
def test_sin_ruido_todos_los_receptores_sin_cp_detectan_sin_errores_con_el_canal_conocido(canal, receptor, rng):
    h = CANALES_PRUEBA[canal]
    simbolos = rng.integers(0, config.LORA_M, (3, 12))
    tx, rx = trama_sin_ruido(simbolos, h)

    detectados = fsc.demodular_sin_cp(rx, h, 1e-9, simbolos.shape[1], receptor=receptor, oraculo=simbolos)

    np.testing.assert_array_equal(detectados, simbolos)


def test_la_cancelacion_con_restauracion_corrige_la_ISI_de_un_canal_largo(rng):
    h = CANALES_PRUEBA["C4"]
    simbolos = rng.integers(0, config.LORA_M, (3, 12))
    tx, rx = trama_sin_ruido(simbolos, h)
    canc = fsc.demodular_sin_cp(rx, h, 1e-9, 12, receptor="cancelacion_restauracion")

    assert np.sum(canc != simbolos) == 0


def test_el_w_suavizado_es_el_fir_ventaneado_circular(rng):
    w = fde.ecualizador_mmse(fde.respuesta_canal(CANALES["C3"]), 1.0)

    b, retardo = fsc.fir_desde_w(w, largo=17)
    ws = fsc.suavizar_w(w, largo=17)

    assert retardo == 8 and b.size == 17
    h = np.fft.ifft(ws)
    np.testing.assert_allclose(h[(np.arange(17) - retardo) % N], b, atol=1e-12)
    assert np.all(np.abs(np.delete(h, (np.arange(17) - retardo) % N)) < 1e-12)


def test_el_costo_por_simbolo_ordena_las_variantes():
    c = {k: v["multiplicaciones"] for k, v in fsc.costo_por_simbolo().items()}

    assert c["cp (a), bloque (b0)"] == 1024 + 128 + 448 + 128 + 448          # FFT256, W, IFFT128, dechirp, FFT128
    assert c["cancelacion (b1)"] == c["cp (a), bloque (b0)"] + 36            # Σ_{j=1}^{8} j
    assert c["cancelacion_restauracion"] == 2 * c["cancelacion (b1)"]
    assert c["overlap_save (b2)"] > c["cancelacion_restauracion"] > c["cancelacion (b1)"] > c["cp (a), bloque (b0)"]
