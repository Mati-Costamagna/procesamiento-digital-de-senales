# 0007 — `LORA_ZP = 8` en la simulación

- **Estado:** Provisoria (hasta #18 y #19)
- **Issue:** #6 · **Commits:** 6d2a558 · **Fecha:** 2026-12-08
- **Anteproyecto:** §6.7 (presupuesto de cómputo: FFT de hasta 512 puntos), Tabla 6

## Contexto

El simulador del trabajo previo usaba *zero padding* ZP = 10 en la FFT del dechirp, para la sincronización (resolver desfasajes de fracción de bin) y el *peak merging* CPA. `arm_cfft_f32` necesita potencias de 2. Con OS = 2, ZP = 8 da una FFT de 2048 puntos, que supera la cota de 512 del presupuesto y el máximo de PowerQuad (16 a 512 puntos).

## Decisión

Por ahora `LORA_ZP = 8` en `config.py` / `lora_params.h`, marcado como provisorio, para que el port Python reproduzca al trabajo previo. Lo definen #18 (demodulador) y #19 (sincronización).

## Alternativas consideradas

- **ZP = 1 (sin *zero padding*):** con OS = 2 un bin son dos muestras y no se resuelven desfasajes impares.
- **ZP = 2 (512 puntos, dentro del presupuesto):** falla con retardos de media muestra (ver la evidencia).
- **Propuesta a evaluar en #18/#19:** *zero padding* solo en la sincronización (una vez por trama) y FFT de 256 sin *zero padding* (o ↓2 + FFT de 128) para el *payload*. Esa es la FFT que reutiliza el FDE.

## Evidencia

Medido en #6 y registrado en el cuerpo de la issue #18:
- **ZP = 1:** fallan 7 tests de `test_sync.py` y `test_frame.py` (desfasajes de una cantidad impar de muestras).
- **ZP = 2:** con retardos de media muestra a SNR alta salen 19 de 50 tramas correctas, contra 50 de 50 con ZP = 1 y ZP = 8. La causa no se investigó; puede ser un empate al redondear picos que caen en x,5.
- **ZP > 1 empeora la detección del payload** (≈ 0,3 dB con OS = 1): el *zero padding* sirve para sincronizar, no para detectar.

Para reproducirlo hay que cambiar `LORA_ZP` en `config.py` y correr `pytest tests/test_sync.py tests/test_frame.py`.

## Consecuencias

- `tv_lora_demod.h` y `tv_sync.h` se generaron con ZP = 8: hay que regenerarlos si #18/#19 lo cambian ([0005](0005-tolerancias-y-tamano-de-los-vectores-de-prueba.md)).
- La resolución del estimador de CFO es BW/(M·ZP) = 24 Hz con ZP = 8. Está por encima del CFO del enlace por IF (≈ 5 Hz), así que la compensación de SFO del trabajo previo no sirve tal cual (nota en #19).

## Referencias

`costamagna2025` (trabajo previo); `cmsis`, `nxp_rm` (FFT de CMSIS-DSP y PowerQuad); issues #18 y #19.
