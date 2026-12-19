# 0004 — Prefijo cíclico de 8 muestras en el payload (variante (a) del FDE)

- **Estado:** Aceptada en #9; en revisión: [0009](0009-fde-sin-prefijo-para-el-port.md) propone reemplazarla
- **Issue:** #9 · **Commits:** e4829ee, 529708a · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.5, variante (a): prefijo cíclico de N_cp muestras por símbolo, como IQCSS

## Contexto

El FDE supone que cada bloque de 256 muestras es la convolución circular del símbolo con el canal. El preámbulo cumple esa condición sin ayuda, porque sus upchirps se repiten. El payload de LoRa estándar no la cumple: la cola del símbolo anterior entra en las primeras muestras del bloque. La variante (a) agrega un prefijo cíclico a cada símbolo. La trama deja de ser LoRa estándar.

## Decisión

`FDE_N_CP = 8` muestras (`config.py` / `lora_params.h`). Cubre la memoria de C1–C4: C4 tiene 9 coeficientes. El estimador de [0003](0003-estimacion-del-canal-con-9-coeficientes.md) usa L = N_cp + 1 = 9.

## Alternativas consideradas

- **Sin prefijo, variante (b):** la estudia #12 en la decisión 0009.
- **N_cp = 4:** cubre C1–C3 pero no C4.
- **N_cp = 16:** cuesta el doble de tasa y no cambia la SER en C1–C3 (ver la evidencia).

## Evidencia

- **Costo:** 3,0 % de tasa y 0,13 dB de Eb/N0 (`simulacion_fde.perdida_por_prefijo`, test `tests/test_simulacion_fde.py::test_la_perdida_por_el_prefijo`).
- **Efecto en la SER**, de `python simulacion_fde.py --estudio` (500 tramas, MMSE con L = 9, C1–C3 a −10 y −8 dB): N_cp = 0, 4, 8 y 16 dan la misma SER dentro del ruido estadístico. A −8 dB, sumando los tres canales, N_cp = 0 tiene 210 errores y N_cp = 16 tiene 180, una diferencia de 1,5 desvíos.
- **Sin prefijo y con el mismo ruido** (#12, `ser_fde_sin_cp.json`), ignorar la ISI aumenta los errores entre −12 y −10 dB:

  | Canal | Errores de más | Equivalente en SNR (interpolando la curva de (a)) |
  |---|---|---|
  | C1 | +0,5 a +1,1 % | ≈ 0,01 dB |
  | C2 | +1,4 a +3,2 % | 0,03–0,04 dB |
  | C3 | +2,6 a +5,6 % | 0,06–0,07 dB |
  | C4 | +3,4 a +7,6 % | 0,09–0,10 dB |

  Todos los casos quedan por debajo de los 0,13 dB que cuesta el prefijo.

## Consecuencias

- Mientras esté vigente, el transmisor en C tiene que agregar el prefijo, y la trama deja de ser compatible con LoRa estándar.
- Si se acepta 0009, esta decisión queda reemplazada. `L = 9` se mantiene, pero ligado a la memoria del canal y no a `FDE_N_CP`.

## Referencias

`almeida2020` (IQCSS, prefijo cíclico en CSS); `proakis2008`; issues #9 y #12.
