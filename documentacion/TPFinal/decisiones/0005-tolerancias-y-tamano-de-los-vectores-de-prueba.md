# 0005 — Tolerancias en float32 y tamaño de los vectores de prueba

- **Estado:** Aceptada
- **Issue:** #15, ampliada en #8 y #9 · **Commits:** 3babacf, 073027b, 5a896e3 · **Fecha:** 2026-12-08 / 2026-12-19
- **Anteproyecto:** metodología de la etapa E2: cada bloque en C se valida contra su gemelo en Python

## Contexto

Cada bloque del firmware se compara con vectores que genera `gen_test_vectors.py` en `firmware/common/test_vectors/tv_*.h`. Hacía falta fijar dos cosas:
- **Cuánto puede apartarse el C del Python.** El firmware calcula en float32 (Cortex-M33 con FPU de simple precisión); la referencia, en float64.
- **Cuánta flash pueden ocupar los vectores** en una aplicación de prueba.

## Decisión

- **Error relativo máximo:** `TV_TOL_F32 = 1e-5`, medido como max|c − ref| / max|ref|.
- **Excepción para el FDE:** los ecualizadores W y el bloque ecualizado tienen `TV_FDE_TOL_W = 2e-4`.
- **Referencia redondeada:** se calcula con la entrada ya redondeada a float32, que es lo que lee el C.
- **Verificación al generar:** el generador repite el cálculo en complex64 y exige que el desvío quede por debajo de la tolerancia / 5.
- **Tamaño:** todos los headers juntos deben ocupar menos de 256 kB.

## Alternativas consideradas

- **Una sola tolerancia para todo:** el W del FDE no la cumple (ver la evidencia). Relajarla para todos los bloques escondería errores reales en los demás.
- **Comparar contra la referencia en float64 sin redondear la entrada:** mezcla el error de cuantificar la entrada con el error del algoritmo.
- **Mantener el tope en 200 kB:** obliga a recortar vectores útiles. En Debug (−O0) GCC conserva los `static const` aunque no se usen (`-fkeep-static-consts` está activo por defecto), así que el tamaño hay que contarlo entero.

## Evidencia

- **NLMS en float32:** se aparta ~5e-7, 20 veces por debajo de la tolerancia (073027b). El NLMS es contractivo.
- **FDE:** la MMSE con la Ĥ de 9 coeficientes se acerca al ZF en el nulo de 40 dB de C2, y ahí amplifica el redondeo. En float32 se aparta 1,6e-5, más que `TV_TOL_F32`; Ĥ y los coeficientes quedan por debajo de 1e-6.
- **Tamaño acumulado:** 153 kB (#15) → 189 kB (#8) → 216 kB (#9). Una aplicación de prueba con todos los headers usa menos del 13 % de los 2 MB de flash del MCXN947.
- **Tests** (`tests/test_gen_test_vectors.py`):
  - `test_el_nlms_en_float32_entra_en_la_tolerancia_del_header`
  - `test_el_fde_en_float32_entra_en_las_tolerancias_del_header`
  - `test_el_total_entra_holgado_en_la_flash`
  - `test_los_headers_del_repositorio_compilan_sin_advertencias` (arm-none-eabi-gcc con −Werror)

## Consecuencias

- Los tests en C comparan con `TV_TOL_F32`, salvo los W y el bloque ecualizado del FDE, que usan `TV_FDE_TOL_W`.
- **Si se agregan vectores** (por ejemplo, `tv_ddc.h` de #14), revisar el tope. Si se acerca a 256 kB, conviene partir la aplicación de prueba por bloque en lugar de seguir subiéndolo.
- Los vectores de demodulación y sincronismo dependen de `LORA_ZP` ([0007](0007-zero-padding-provisorio.md)): hay que regenerarlos si cambia.

## Referencias

`cmsis` (formato complejo intercalado de CMSIS-DSP); issues #15, #8 y #9.
