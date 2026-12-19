"""Figuras de depuración y del informe: se generan sin errores (sin mirar el dibujo)."""
import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402

import figuras  # noqa: E402
from frame import generar_trama  # noqa: E402
from graficos import espectrograma  # noqa: E402


def test_la_figura_de_respuesta_de_los_canales_se_guarda(tmp_path):
    destino = tmp_path / "resp_canales.pdf"

    figuras.respuesta_canales(destino)

    assert destino.stat().st_size > 0


def test_el_espectrograma_de_una_trama_se_dibuja():
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots()
    espectrograma(ax, generar_trama(np.arange(16)))

    assert ax.images or ax.collections
    plt.close(fig)


# ---- Figuras de la sección 7 (#8) ----------------------------------------------------

def test_las_curvas_de_aprendizaje_se_guardan(tmp_path):
    destino = tmp_path / "aprendizaje_nlms.pdf"

    figuras.aprendizaje_nlms(destino, realizaciones=3)

    assert destino.stat().st_size > 0


def test_la_respuesta_conjunta_de_c3_se_guarda(tmp_path):
    destino = tmp_path / "hw_c3.pdf"

    figuras.hw_c3(destino)

    assert destino.stat().st_size > 0


def test_las_curvas_de_ser_se_dibujan_desde_los_datos_omitiendo_los_ceros(tmp_path):
    from test_simulacion import ANTEPROYECTO

    destino = tmp_path / "ser_snr.pdf"
    datos = {**ANTEPROYECTO, "tramas": 1000, "simbolos_por_trama": 32}

    figura = figuras.ser_snr(destino, datos)

    assert destino.stat().st_size > 0
    ejes = figura.axes
    assert [ax.get_title() for ax in ejes] == ["Canal C1", "Canal C2", "Canal C3"]
    for ax in ejes:
        for linea in ax.get_lines():
            assert np.all(np.asarray(linea.get_ydata()) > 0)       # en escala log, sin ceros


def test_los_perfiles_de_mse_en_el_simbolo_se_guardan(tmp_path):
    destino = tmp_path / "picos_mse.pdf"

    figuras.picos_mse(destino, realizaciones=3)

    assert destino.stat().st_size > 0


def test_el_registro_tiene_todas_las_figuras_de_la_seccion_7():
    assert {"resp_canales", "aprendizaje_nlms", "hw_c3", "ser_snr", "picos_mse"} <= set(figuras.FIGURAS)


def test_las_curvas_del_fde_se_dibujan_por_estimador_omitiendo_los_ceros(tmp_path):
    import simulacion_fde as sf

    datos = {"snr": [-8.0, -6.0, -4.0], "tramas": 10, "simbolos_por_trama": 32, "n_cp": 8}
    for canal in sf.CANALES_SIM:
        for receptor in sf.RECEPTORES:
            datos[f"{canal}_{receptor}"] = [0.1, 0.01, 0.0]
    destino = tmp_path / "ser_fde.pdf"

    figura = figuras.ser_fde(destino, datos)

    assert destino.stat().st_size > 0
    assert len(figura.axes) == 6                                   # fila 1: Ĥ por bin; fila 2: L coeficientes
    assert [ax.get_title() for ax in figura.axes[:3]] == ["Canal C1", "Canal C2", "Canal C3"]
    for ax in figura.axes:
        for linea in ax.get_lines():
            assert np.all(np.asarray(linea.get_ydata()) > 0)
    assert "ser_fde" in figuras.FIGURAS


def test_las_curvas_del_fde_sin_prefijo_llevan_la_diferencia_relativa_a_la_variante_a(tmp_path):
    import simulacion_fde_sin_cp as ss

    datos = {"snr": [-10.0, -8.0, -6.0], "tramas": 10, "simbolos_por_trama": 32}
    for canal in ss.CANALES_SIM:
        for receptor in ss.RECEPTORES:
            datos[f"{canal}_{receptor}"] = [0.1, 0.01, 0.0]
            datos[f"{canal}_{receptor}_errores"] = [100, 60, 3]
        for receptor in ("bloque", "cancelacion_restauracion", "overlap_save"):
            datos.setdefault("pares", {})[f"{canal}|{receptor}|cp"] = [[10, 4.0], [-6, 3.0], [1, 1.0]]
    destino = tmp_path / "ser_fde_sin_cp.pdf"

    figura = figuras.ser_fde_sin_cp(destino, datos)

    assert destino.stat().st_size > 0
    assert len(figura.axes) == 8
    assert [ax.get_title() for ax in figura.axes[:4]] == [f"Canal C{i}" for i in (1, 2, 3, 4)]
    for ax in figura.axes[:4]:
        for linea in ax.get_lines():
            assert np.all(np.asarray(linea.get_ydata()) > 0)
    for ax in figura.axes[4:]:
        con_datos = [l for l in ax.get_lines() if len(l.get_xdata()) == 2 and np.all(np.asarray(l.get_ydata()) == 0)]
        assert con_datos                                           # la recta en 0
        curvas = [l for l in ax.get_lines() if len(l.get_xdata()) == 2 and np.any(np.asarray(l.get_ydata()) != 0)]
        assert len(curvas) == 3                                    # b0, b1r, b2 en los 2 SNR con >= 50 errores de (a)
        assert list(curvas[0].get_xdata()) == [-10.0, -8.0]
        np.testing.assert_allclose(curvas[0].get_ydata(), [10.0, -10.0])        # 100 * dif / errores de (a)
        assert len(ax.collections) == 3                            # bandas de ±2 errores estándar
    assert "ser_fde_sin_cp" in figuras.FIGURAS


def test_las_figuras_de_la_estimacion_por_dechirp_se_dibujan_desde_los_datos(tmp_path):
    import simulacion_dechirp as sd

    snr = [-8.0, -4.0]
    error = {"snr": snr, "teoria_dechirp": [-14.0, -18.0]}
    for canal in ("C1", "C2", "C3"):
        error[canal] = {nombre: [-5.0, -9.0] for nombre in sd.ESTIMADORES}
    destino = tmp_path / "estimacion_dechirp.pdf"

    figura = figuras.estimacion_dechirp(destino, error)

    assert destino.stat().st_size > 0 and len(figura.axes) == 3
    assert [ax.get_title() for ax in figura.axes] == ["Canal C1", "Canal C2", "Canal C3"]

    curva = {n: [-1.0, -3.0, -4.0] for n in ("ceros", "ini")}
    entrada = {"C1": {"regimen_db": -4.0, "curva_db": curva}, "paso_muestras": 16}
    aprendizaje = figuras.aprendizaje_dechirp(tmp_path / "aprendizaje_dechirp.pdf", {"10": entrada, "-8": entrada})

    assert (tmp_path / "aprendizaje_dechirp.pdf").stat().st_size > 0 and len(aprendizaje.axes) == 2


def test_la_respuesta_conjunta_con_dechirp_y_las_curvas_de_ser_se_guardan(tmp_path):
    import simulacion_dechirp as sd

    figuras.hw_dechirp(tmp_path / "hw_dechirp.pdf")
    datos = {"snr": [-10.0, -8.0], "tramas": 10, "simbolos_por_trama": 32}
    for canal in sd.CANALES_SIM:
        for receptor in sd.RECEPTORES:
            datos[f"{canal}_{receptor}"] = [0.1, 0.0]
    figura = figuras.ser_dechirp(tmp_path / "ser_dechirp.pdf", datos)

    assert (tmp_path / "hw_dechirp.pdf").stat().st_size > 0 and (tmp_path / "ser_dechirp.pdf").stat().st_size > 0
    assert len(figura.axes) == 4
    for ax in figura.axes:
        for linea in ax.get_lines():
            assert np.all(np.asarray(linea.get_ydata()) > 0)
    assert {"estimacion_dechirp", "aprendizaje_dechirp", "hw_dechirp", "ser_dechirp"} <= set(figuras.FIGURAS)


def test_la_figura_de_ser_dechirp_usa_marcas_enteras_titulos_cortos_y_la_paleta_del_repositorio(tmp_path):
    import simulacion_dechirp as sd
    from graficos import SERIES

    datos = {"snr": [-14.0, -13.0, -12.0, -11.0, -10.0, -9.0, -8.0, -7.0, -6.0], "tramas": 1500,
             "simbolos_por_trama": 32}
    for canal in sd.CANALES_SIM:
        for receptor in sd.RECEPTORES:
            datos[f"{canal}_{receptor}"] = [0.1] * 9

    figura = figuras.ser_dechirp(tmp_path / "ser_dechirp.pdf", datos)

    for ax in figura.axes:
        assert all(float(t).is_integer() for t in ax.get_xticks() if -15 < t < -5)
        assert ax.get_ylim()[0] <= 3e-5
    assert [ax.get_title() for ax in figura.axes] == ["AWGN", "Canal C1", "Canal C2", "Canal C3"]
    colores = {l.get_label(): l.get_color() for l in figura.axes[0].get_lines()}
    assert colores["NLMS desde ceros"] == SERIES[0]["color"]
    assert colores["Sin ecualizar"] == SERIES[1]["color"]
    assert colores["NLMS inicializado"] not in (SERIES[0]["color"], SERIES[2]["color"])
    assert colores["w₀ sin adaptar"] not in (SERIES[2]["color"], colores["NLMS inicializado"])
