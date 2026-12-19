# 0009 — Portar el FDE por bloque sin prefijo cíclico (b0)

- **Estado:** Propuesta (espera la confirmación del usuario); si se acepta, reemplaza a [0004](0004-prefijo-ciclico-del-payload.md)
- **Issue:** #12 → #23 · **Commits:** 864aff2, 7a5942d, 78acd22, 0566a69 · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.5, variantes (a) con prefijo y (b) sin prefijo (cancelación de ISI + *overlap-save*)

## Contexto

La variante (a) ([0004](0004-prefijo-ciclico-del-payload.md)) cambia el formato de la trama y cuesta 3 % de tasa. La variante (b) mantiene la trama estándar, pero el bloque deja de ser una convolución circular. #12 comparó cinco receptores sin prefijo sobre las mismas tramas y el mismo ruido, con la variante (a) y el NLMS:
- **b0:** FDE por bloque que ignora la ISI.
- **b1:** cancela la cola del símbolo anterior con la decisión y ĥ.
- **b1r:** además restaura la cola propia, con lo que el bloque queda exactamente circular.
- **b2:** FIR de 17 coeficientes por *overlap-save*.
- **Oráculo:** b1r con las decisiones correctas.

## Decisión propuesta

Portar a `eq_fde.c` (#23) **b0**: FDE-MMSE con Ĥ de 9 coeficientes ([0003](0003-estimacion-del-canal-con-9-coeficientes.md)) sobre la trama estándar, sin prefijo y sin tratar la ISI.

## Alternativas consideradas

| Receptor | Errores contra (a), −12/−10 dB | Mult. complejas por símbolo | Observaciones |
|---|---|---|---|
| (a) con N_cp = 8 | — | 2176 | 3 % de tasa, 0,13 dB de Eb/N0, trama no estándar |
| **b0** | +0,5 a +7,6 % | 2176 | Misma cadena que valida `tv_fde.h` |
| b1 | +0,7 a +7,9 % (como b0) | 2212 | Sin la cola propia no gana nada |
| b1r | +0,1 a +4,3 % | 4424 | Dos pasadas y decisiones en serie, sin propagación visible |
| b2 | −20 a −12 % en C1/C3; +34 a +101 % en C4 | 4517 | No es robusto en C4 |
| NLMS | b0 tiene 6–20 % menos errores | 6144 | Referencia |

## Evidencia

`ser_fde_sin_cp.json` / `ser_fde_sin_cp.pdf` (1000 tramas × 32 símbolos por punto, −14 a −2 dB, AWGN, C1–C3 y una realización fija de C4). La fila inferior de la figura muestra los errores de cada receptor respecto de (a), con bandas de ±2 errores estándar apareados por trama.

- **b0 frente a (a)** entre −12 y −10 dB: C1 +0,5 a +1,1 %, C2 +1,4 a +3,2 %, C3 +2,6 a +5,6 %, C4 +3,4 a +7,6 %. En SNR equivale a 0,01 / 0,03–0,04 / 0,06–0,07 / 0,09–0,10 dB, menos que los 0,13 dB de Eb/N0 del prefijo. Esto se recalculó desde el JSON al escribir esta decisión.
- **b0 frente al NLMS:** de −5,9 % (C3, −12 dB) a −20,2 % (C4, −10 dB) de errores.
- **b2:** gana en C1/C3 porque suaviza W, no por tratar la ISI. Con W suavizado y sin tratar la ISI (`bloque_suave`) se gana casi lo mismo, incluso en AWGN (≈ 15 % menos errores).
- **Reproducir:** `python simulacion_fde_sin_cp.py --procesos 7` (≈ 8 min) y `--estudio` (eco largo y costo). Tests: `tests/test_fde_sin_cp.py` y `tests/test_simulacion_fde_sin_cp.py`.

## Consecuencias

- **La trama queda en LoRa estándar.** El TX no cambia y `FDE_N_CP` deja de usarse en el payload. `L = 9` se mantiene, ligado a la memoria del canal.
- **Mejora barata pendiente:** suavizar W (truncarlo en el tiempo). Habría que evaluarla sobre b0 con su propio test pareado.
- **Abierto:** #10 encontró un estimador por dechirp 3,5 dB mejor que la LS de 9 coeficientes en canales con ecos a chip entero ([0010](0010-estimacion-por-dechirp-e-inicializacion.md)). b0 con esa Ĥ no se evaluó.
- **C4 es una sola realización.** Con canales reales de memoria larga convendría revisar b1r.

## Referencias

`almeida2020`, `almeida2021` (CSS con prefijo); `proakis2008` (*overlap-save*, ecualización por bloques); issue #12.
