# 0002 — La sección 7 se reproduce con sus propios parámetros

- **Estado:** Aceptada
- **Issue:** #8 · **Commits:** dfd5e4d, 8bf0b02, 41303d8 · **Fecha:** 2026-12-19
- **Anteproyecto:** §7 (resultados preliminares, Tabla 8 y figuras de SER, aprendizaje y |H·W|)

## Contexto

El script que generó los resultados de la §7 se perdió y #8 lo reescribió (`simulacion.py`). Al principio entrenaba el NLMS con `config.EQ_MU`, el mismo valor que va al firmware y a `tv_nlms.h`. Cuando el barrido de μ̃ cambió el paso de diseño ([0001](0001-paso-del-nlms.md)), la reproducción de la §7 cambió con él sin que nada lo advirtiera. Las figuras dejaban de corresponder al texto del anteproyecto.

## Decisión

`simulacion.py` usa constantes propias: `MU_SECCION_7 = 0,05` y `UMBRAL_SECCION_7_DB = −12 dB`, las condiciones con las que se hizo la §7. Los valores de diseño viven solo en `config.py` / `lora_params.h` (`EQ_MU`, `EQ_SNR_MIN_DB`).

## Alternativas consideradas

- **Un solo μ̃ para todo:** al cambiar el diseño se pierde la reproducción de un resultado ya entregado, y las figuras de la §7 cambian en silencio.
- **Regenerar la §7 con el μ̃ nuevo:** mezcla dos cosas, reproducir lo entregado y mostrar el diseño final. Lo segundo va al informe con sus propios datos (`barrido_mu.json`, `ser_fde.json`).

## Evidencia

- **La reconstrucción coincide con el `ser.json` original** (misma semilla por punto, dfd5e4d):
  - La rama NLMS y el canal plano quedan a menos de 0,3 dB en toda la grilla.
  - Se reproduce la Tabla 8 a −7/−6 dB, con mejoras de 12 a 270 veces.
- **Lo que no coincide:** sin ecualizar, C1 y C3 dan 0,2–0,5 dB mejor (hasta 0,9 dB a −14 dB). No se encontró qué detalle del script original lo causa (ver el docstring de `simulacion.py`).
- **El umbral de −12 dB es el óptimo** del receptor conmutado con μ̃ = 0,05 entre los umbrales de la grilla: lo da `barrido_mu.json` (configuración `0.05`, campo `umbrales`).
- **Test:** `tests/test_simulacion.py::test_la_seccion_7_usa_su_propio_mu_y_no_el_de_diseno`.
- **Reproducir:** `python simulacion.py` (≈ 3 min) y `python figuras.py`.

## Consecuencias

- `ser.json`, `ser_resultados.tex`, `ser_snr.pdf`, `aprendizaje_nlms.pdf` y `hw_c3.pdf` muestran μ̃ = 0,05, no el diseño. El informe tiene que decirlo cuando las use.
- Los resultados con el diseño final salen de `barrido_mu.json` y de `ser_fde.json`, que usa `config.EQ_MU`.
- Queda abierta la diferencia sin ecualizar en C1/C3 contra el script perdido.

## Referencias

`widrow1985` y `haykin2014` (NLMS); issue #8 y sus comentarios.
