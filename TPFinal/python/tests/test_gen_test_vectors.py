"""Generador de vectores de prueba Python -> headers C (issue #15)."""
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import config
import fde
import gen_test_vectors as gtv
from channels import aplicar_canal
from demod import dechirp, demodular
from encoder import texto_a_bits
from equalizer import filtrar, nlms, senal_deseada
from frame import demodular_trama, generar_trama
from sync import alinear_ventana, detectar_preambulo
from waveform import downchirp, upchirp

COMMON = gtv.DESTINO.parent                    # firmware/common, donde está lora_params.h

_ARREGLO = re.compile(r"TV_DATO\s+(\w+)\s+(\w+)\[[^\]]*\]\s*=\s*\{(.*?)\};", re.S)
_DEFINE = re.compile(r"^#define\s+(TV_\w+)\s+(.+?)\s*(?:/\*.*)?$", re.M)


def leer_header(ruta):
    """Arreglos (float32 o enteros) y macros TV_ de un header generado."""
    texto = ruta.read_text(encoding="ascii")
    arreglos = {}
    for tipo, nombre, cuerpo in _ARREGLO.findall(texto):
        valores = [v.strip() for v in cuerpo.split(",") if v.strip()]
        if tipo == "float":
            arreglos[nombre] = np.array([float(v.rstrip("f")) for v in valores], dtype=np.float32)
        else:
            arreglos[nombre] = np.array([eval(v, {"__builtins__": {}}) for v in valores], dtype=np.int64)
    return arreglos, dict(_DEFINE.findall(texto))


def complejo(intercalado):
    return intercalado[0::2].astype(np.float64) + 1j * intercalado[1::2]


@pytest.fixture(scope="module")
def generados(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("test_vectors")
    gtv.generar(carpeta)
    return carpeta


@pytest.fixture(scope="module")
def tv(generados):
    return {ruta.stem: leer_header(ruta)[0] for ruta in generados.glob("*.h")}


@pytest.fixture(scope="module")
def macros(generados):
    return {ruta.stem: leer_header(ruta)[1] for ruta in generados.glob("*.h")}


def numero(literal):
    return float(literal.rstrip("Uf"))


# ---- El generador ------------------------------------------------------------

def test_un_solo_comando_genera_todos_los_headers(generados):
    assert sorted(p.stem for p in generados.glob("*.h")) == sorted(gtv.HEADERS)


def test_los_headers_del_repositorio_estan_al_dia(generados):
    # Si cambia el simulador o lora_params.h hay que regenerar. Se compara en
    # forma numérica: la FFT puede diferir en el último bit entre plataformas.
    for nuevo in sorted(generados.glob("*.h")):
        commiteado = gtv.DESTINO / nuevo.name
        assert commiteado.exists(), f"falta {nuevo.name}: correr python gen_test_vectors.py"
        esperado, macros_esperadas = leer_header(nuevo)
        actual, macros = leer_header(commiteado)
        assert macros == macros_esperadas, nuevo.name
        assert actual.keys() == esperado.keys(), nuevo.name
        for nombre, valores in esperado.items():
            escala = max(1.0, float(np.max(np.abs(valores))))
            np.testing.assert_allclose(actual[nombre], valores, rtol=0, atol=1e-6 * escala, err_msg=nombre)


def test_el_escritor_conserva_float32_y_redondea_q15_y_q31_como_cmsis(tmp_path):
    flotantes = np.array([1.0, -1.0, 0.5, 1 / 3, -2.5e-7, 0.0, 3.0], dtype=np.float32)
    header = gtv.Header("tv_prueba", "#15", "Prueba del escritor.", macros=[], arreglos=[
        gtv.Arreglo("tv_f", flotantes, "float", "flotantes"),
        gtv.Arreglo("tv_q15", gtv.a_q15([1.0, -1.0, 0.5, -0.5, 1 / 3, -1 / 3]), "int16_t", "Q15"),
        gtv.Arreglo("tv_q31", gtv.a_q31([1.0, -1.0, 0.25]), "int32_t", "Q31"),
    ])

    gtv.escribir(header, tmp_path)
    leidos, _ = leer_header(tmp_path / "tv_prueba.h")

    np.testing.assert_array_equal(leidos["tv_f"], flotantes)
    np.testing.assert_array_equal(leidos["tv_q15"], [32767, -32768, 16384, -16384, 10923, -10923])
    np.testing.assert_array_equal(leidos["tv_q31"], [2**31 - 1, -(2**31), 2**29])


def test_cada_header_verifica_los_parametros_con_los_que_se_genero(generados):
    for ruta in generados.glob("*.h"):
        texto = ruta.read_text(encoding="ascii")
        assert '#include "lora_params.h"' in texto
        assert f"LORA_SF != {config.LORA_SF}U" in texto and "#error" in texto
        assert "gen_test_vectors.py" in texto
        k = list(gtv.HEADERS).index(ruta.stem)
        assert f"Semilla: [{gtv.SEMILLA}, {k}]" in texto


def test_el_total_entra_holgado_en_la_flash(generados):
    total = 0
    for ruta in generados.glob("*.h"):
        _, macros = leer_header(ruta)
        total += int(macros[f"{ruta.stem.upper()}_BYTES"].rstrip("U"))

    # Una app de prueba que incluya todos en Debug (-O0 conserva los static const
    # sin usar) ocupa menos del 13 % de los 2 MB de flash del MCXN947.
    assert total < 256 * 1024


# ---- Los vectores son los del simulador -------------------------------------------

def test_encoder_hola_mundo(tv):
    enc = tv["tv_encoder"]

    np.testing.assert_array_equal(enc["tv_enc_hola_mundo_bits"], texto_a_bits("Hola Mundo", config.LORA_SF))
    np.testing.assert_array_equal(enc["tv_enc_hola_mundo_simbolos"], [ord(c) for c in "Hola Mundo"])


def test_lora_mod_lut_y_trama(tv):
    mod = tv["tv_lora_mod"]

    np.testing.assert_allclose(complejo(mod["tv_mod_upchirp"]), upchirp(), atol=1e-7)
    np.testing.assert_allclose(mod["tv_mod_upchirp_q15"] / 32768, mod["tv_mod_upchirp"], atol=1.0 / 32768)
    np.testing.assert_allclose(mod["tv_mod_upchirp_q31"] / 2**31, mod["tv_mod_upchirp"], atol=1e-7)
    trama = generar_trama(mod["tv_mod_simbolos"])
    np.testing.assert_allclose(complejo(mod["tv_mod_trama"]), trama, atol=1e-6)


def test_lora_demod_espectro_picos_y_simbolos(tv):
    dem = tv["tv_lora_demod"]
    m, largo = config.LORA_M, config.LORA_MUESTRAS_SIMBOLO
    ventanas = complejo(dem["tv_demod_ventanas"]).reshape(-1, largo)

    fft0 = np.fft.fft(ventanas[0] * np.conj(upchirp()), largo * config.LORA_ZP)
    np.testing.assert_allclose(complejo(dem["tv_demod_fft0"]), fft0, atol=1e-6 * np.abs(fft0).max())
    picos, _ = dechirp(ventanas)
    np.testing.assert_array_equal(dem["tv_demod_picos"], picos)
    np.testing.assert_array_equal(dem["tv_demod_simbolos"], demodular(ventanas))
    assert dem["tv_demod_cpa"].size == ventanas.shape[0] * m * config.LORA_ZP


def test_sync_indices_cfo_y_simbolos(tv, macros):
    sin, m = tv["tv_sync"], macros["tv_sync"]
    x = complejo(sin["tv_sync_senal"])

    inicio = detectar_preambulo(x)
    idx, cfo_hz, bin_preambulo = alinear_ventana(x, inicio)
    assert numero(m["TV_SYNC_INICIO_PREAMBULO"]) == inicio
    assert numero(m["TV_SYNC_INICIO_PAYLOAD"]) == idx
    assert numero(m["TV_SYNC_BIN_PREAMBULO"]) == bin_preambulo
    assert numero(m["TV_SYNC_CFO_HZ"]) == pytest.approx(cfo_hz, rel=1e-6)
    np.testing.assert_array_equal(demodular_trama(x, sin["tv_sync_simbolos"].size), sin["tv_sync_simbolos"])


def test_canal_fir_y_ruido_pregenerado(tv, macros):
    can = tv["tv_canal"]
    x = complejo(can["tv_canal_entrada"])

    for nombre in ("c1", "c2", "c3", "c4"):
        y = aplicar_canal(x, complejo(can[f"tv_canal_{nombre}"]))
        np.testing.assert_allclose(complejo(can[f"tv_canal_salida_{nombre}"]), y, atol=1e-6)
    ruido = complejo(can["tv_canal_ruido"])
    assert np.mean(np.abs(ruido) ** 2) == pytest.approx(1.0, rel=0.1)
    salida = complejo(can["tv_canal_salida_c1"])
    potencia = np.mean(np.abs(salida) ** 2)             # estimada como el trabajo previo
    snr = 10 ** (numero(macros["tv_canal"]["TV_CANAL_SNR_DB"]) / 10)
    sigma = np.sqrt(config.LORA_OS * potencia / snr)
    assert numero(macros["tv_canal"]["TV_CANAL_SIGMA"]) == pytest.approx(sigma, rel=1e-6)
    np.testing.assert_allclose(complejo(can["tv_canal_ruidosa_c1"]),
                               complejo(can["tv_canal_salida_c1"]) + sigma * ruido, atol=1e-6)


def test_nlms_entrada_referencia_salida_y_coeficientes(tv, macros):
    eq, m = tv["tv_nlms"], macros["tv_nlms"]
    x, d = complejo(eq["tv_nlms_entrada"]), complejo(eq["tv_nlms_deseada"])
    assert numero(m["TV_NLMS_MUESTRAS"]) == x.size == config.LORA_PREAMBULO_UPCHIRPS * config.LORA_MUESTRAS_SIMBOLO
    assert (numero(m["TV_NLMS_L"]), numero(m["TV_NLMS_DELTA"])) == (config.EQ_L, config.EQ_DELTA)
    assert numero(m["TV_NLMS_MU"]) == pytest.approx(config.EQ_MU)
    assert numero(m["TV_NLMS_REG"]) == pytest.approx(config.EQ_REG)

    np.testing.assert_allclose(d, senal_deseada(np.tile(upchirp(), config.LORA_PREAMBULO_UPCHIRPS)), atol=1e-7)
    entrenado = nlms(x, d)
    w = complejo(eq["tv_nlms_w"])
    np.testing.assert_allclose(w, entrenado.w, atol=1e-6 * np.abs(w).max())
    salida = complejo(eq["tv_nlms_salida"])
    np.testing.assert_allclose(salida, entrenado.salida[: salida.size], atol=1e-6)
    congelada = complejo(eq["tv_nlms_congelada"])
    np.testing.assert_allclose(congelada, filtrar(x, w)[-congelada.size:], atol=1e-6)


def test_el_nlms_en_float32_entra_en_la_tolerancia_del_header(tv):
    eq = tv["tv_nlms"]
    x, d = complejo(eq["tv_nlms_entrada"]), complejo(eq["tv_nlms_deseada"])
    w = complejo(eq["tv_nlms_w"])

    simple = nlms(x.astype(np.complex64), d.astype(np.complex64), dtipo=np.complex64)

    assert np.max(np.abs(simple.w - w)) / np.max(np.abs(w)) < gtv.TOLERANCIA_F32 / 5


def test_tv_nlms_verifica_tambien_los_parametros_del_ecualizador(generados):
    texto = (generados / "tv_nlms.h").read_text(encoding="ascii")

    assert f"(EQ_L != {config.EQ_L}U) || (EQ_DELTA != {config.EQ_DELTA}U)" in texto
    otro = (generados / "tv_lora_mod.h").read_text(encoding="ascii")
    assert "EQ_L" not in otro                   # los demás no dependen del ecualizador


def test_fde_estimacion_ecualizadores_y_un_bloque_del_payload(tv, macros):
    v, m = tv["tv_fde"], macros["tv_fde"]
    n, p, largo = (int(numero(m[k])) for k in ("TV_FDE_N", "TV_FDE_P", "TV_FDE_L"))
    assert (n, p, largo) == (config.FDE_N_FFT, config.FDE_UPCHIRPS, config.FDE_N_CP + 1)
    ventanas = complejo(v["tv_fde_entrada"]).reshape(p, n)
    por_bin = fde.estimar_canal_ls(ventanas)
    con_l = fde.estimar_canal_ls_coeficientes(ventanas)

    def igual(nombre, referencia):
        c = complejo(v[nombre])
        np.testing.assert_allclose(c, referencia, atol=1e-6 * np.abs(referencia).max(), err_msg=nombre)

    igual("tv_fde_h", por_bin.h)
    assert numero(m["TV_FDE_RUIDO"]) == pytest.approx(por_bin.ruido, rel=1e-6)
    igual("tv_fde_w_zf", fde.ecualizador_zf(por_bin.h))
    igual("tv_fde_w_mmse", fde.ecualizador_mmse(por_bin.h, por_bin.ruido))
    igual("tv_fde_coeficientes", con_l.coeficientes)
    igual("tv_fde_h_l", con_l.h)
    w = fde.ecualizador_mmse(con_l.h, con_l.ruido)
    igual("tv_fde_w_mmse_l", w)
    ecualizado = fde.diezmar(np.fft.fft(complejo(v["tv_fde_bloque"])) * w)
    igual("tv_fde_ecualizado", ecualizado)
    simbolo = np.argmax(np.abs(np.fft.fft(ecualizado * downchirp(config.LORA_SF, 1))))
    assert simbolo == numero(m["TV_FDE_SIMBOLO"])


def test_el_fde_en_float32_entra_en_las_tolerancias_del_header(tv, macros):
    v, m = tv["tv_fde"], macros["tv_fde"]
    ventanas = complejo(v["tv_fde_entrada"]).reshape(config.FDE_UPCHIRPS, config.FDE_N_FFT)

    simple = gtv.fde_float32(ventanas, complejo(v["tv_fde_bloque"]))

    tol_w = numero(m["TV_FDE_TOL_W"])
    assert gtv.TOLERANCIA_F32 < tol_w <= 20 * gtv.TOLERANCIA_F32
    for nombre, tolerancia in (("tv_fde_h", gtv.TOLERANCIA_F32), ("tv_fde_coeficientes", gtv.TOLERANCIA_F32),
                               ("tv_fde_h_l", gtv.TOLERANCIA_F32), ("tv_fde_w_zf", tol_w),
                               ("tv_fde_w_mmse", tol_w), ("tv_fde_w_mmse_l", tol_w), ("tv_fde_ecualizado", tol_w)):
        referencia = complejo(v[nombre])
        desvio = np.max(np.abs(simple[nombre] - referencia)) / np.max(np.abs(referencia))
        assert desvio < tolerancia / 5, (nombre, desvio)


def test_tv_fde_verifica_tambien_los_parametros_del_fde(generados):
    texto = (generados / "tv_fde.h").read_text(encoding="ascii")

    assert f"(FDE_UPCHIRPS != {config.FDE_UPCHIRPS}U) || (FDE_N_CP != {config.FDE_N_CP}U)" in texto


# ---- Compilan para el Cortex-M33 --------------------------------------------------

def compilador():
    candidatos = [shutil.which("arm-none-eabi-gcc"),
                  *sorted(Path("C:/nxp").glob("MCUXpressoIDE*/ide/tools/bin/arm-none-eabi-gcc.exe"))]
    return next((str(c) for c in candidatos if c), None)


def compilar(fuente, *incluir):
    banderas = ["-mcpu=cortex-m33", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-sp-d16",
                "-std=gnu17", "-Wall", "-Wextra", "-Werror", "-fsyntax-only"]
    opciones = [arg for carpeta in incluir for arg in ("-I", str(carpeta))]
    return subprocess.run([compilador(), *banderas, *opciones, str(fuente)], capture_output=True, text=True)


@pytest.mark.skipif(compilador() is None, reason="no se encontró arm-none-eabi-gcc")
def test_los_headers_del_repositorio_compilan_sin_advertencias(tmp_path):
    fuente = tmp_path / "todos.c"
    incluidos = "".join(f'#include "test_vectors/{p.name}"\n' for p in sorted(gtv.DESTINO.glob("*.h")))
    fuente.write_text(incluidos + "int main(void) { return 0; }\n", encoding="ascii")

    resultado = compilar(fuente, COMMON)

    assert resultado.returncode == 0, resultado.stderr


@pytest.mark.skipif(compilador() is None, reason="no se encontró arm-none-eabi-gcc")
def test_no_compilan_con_otros_parametros(tmp_path):
    texto = (COMMON / "lora_params.h").read_text(encoding="utf-8")
    (tmp_path / "lora_params.h").write_text(texto.replace(f"LORA_SF                 {config.LORA_SF}U",
                                                          "LORA_SF                 8U"), encoding="utf-8")
    fuente = tmp_path / "uno.c"
    fuente.write_text(f'#include "{(gtv.DESTINO / "tv_lora_mod.h").as_posix()}"\nint main(void) {{ return 0; }}\n',
                      encoding="ascii")

    resultado = compilar(fuente, tmp_path)

    assert resultado.returncode != 0
    assert "regenerar" in resultado.stderr
