# TP Final: ecualizador de canal para un transceptor LoRa (FSCM)

Transceptor LoRa simplificado distribuido entre dos FRDM-MCXN947 (placa 1 transmite, placa 2 recibe), con un ecualizador de canal adaptativo en el receptor. La propuesta completa está en [`documentacion/TPFinal/anteproyecto.tex`](../documentacion/TPFinal/anteproyecto.tex) y el plan de trabajo en la issue de seguimiento #39. Las decisiones de diseño que el anteproyecto no fijaba o que se apartan de él están en el [registro de decisiones](../documentacion/TPFinal/decisiones/README.md), cada una con su evidencia y cómo reproducirla.

## Estructura

```
TPFinal/
  firmware/common/   Código C compartido por los proyectos (carpeta enlazada "common")
  TPFinal_tx/        Proyecto MCUXpresso de la placa 1 (TX), core0
  TPFinal_rx/        Proyecto MCUXpresso de la placa 2 (RX), core0
  TPFinal_core1/     Proyecto MCUXpresso del core1, el mismo en las dos placas
  python/            Prototipo, simulación, vectores de prueba y scripts HIL
  mediciones/        Datos crudos de simulación y de laboratorio
```

### Un core procesa, el otro comunica

El core1 del MCXN947 no tiene FPU ni extensiones DSP (ver TP4), así que en **las dos placas** el core0 hace todo el procesamiento y el core1 sólo atiende la UART del MCU-Link:

```
PC <──VCOM 115200 8N1──> core1 (TPFinal_core1) <──memoria compartida──> core0 (TPFinal_tx o TPFinal_rx)
                                                  0x2004C000, 8 KB
```

- `TPFinal_tx` y `TPFinal_rx` son proyectos **maestros**: cada uno embebe la imagen de `TPFinal_core1` (región `SRAM_CORE1`, `0x2004E000`) y lo arranca con el MCMGR.
- `TPFinal_core1` es un solo proyecto **esclavo** que usan las dos placas. Hacer un core1 por placa duplicaría código que es idéntico.
- La estructura de la memoria compartida está definida **una sola vez**, en `firmware/common/compartida.h`. En el TP4 estaba copiada en los dos núcleos y había que mantenerlas iguales a mano.

### Código compartido: `firmware/common/`

Los tres proyectos lo ven como la carpeta enlazada `common`, configurada en el `.project` con `PARENT-1-PROJECT_LOC/firmware/common`. Está en el *include path* de los tres, pero **sólo se compila en `TPFinal_tx` y `TPFinal_rx`**: el core1 usa únicamente `compartida.h`. Un archivo nuevo en `firmware/common/` entra automáticamente en el build de TX y RX.

| Archivo | Qué hay |
|---|---|
| `lora_params.h` | Parámetros de diseño (Tabla 5 del anteproyecto). Única fuente de verdad para el firmware. |
| `compartida.h` | Memoria compartida core0 ↔ core1: direcciones y estructura de las dos colas. |
| `com_core0.c/.h` | Lado core0: arranque del core1, `com_enviar()` (printf hacia la PC), `com_leer_comando()`. |
| `test_vectors/tv_*.h` | Vectores de prueba generados desde Python, uno por bloque del port a C. **No se editan a mano.** |

### Parámetros: C y Python sincronizados

`firmware/common/lora_params.h` y `python/config.py` definen los mismos parámetros con los mismos nombres. El test `python/tests/test_config.py` falla si no coinciden, así que **un cambio se hace en los dos archivos**:

```
cd TPFinal/python
python -m pip install -r requirements.txt
python -m pytest
```

### Vectores de prueba

Cada bloque en C se valida contra su par de Python con los headers de `firmware/common/test_vectors/`. Se regeneran todos con un solo comando, y hay que hacerlo después de cambiar `lora_params.h` o el simulador:

```
cd TPFinal/python
python gen_test_vectors.py
```

Cada header comprueba con `#error` que `lora_params.h` no cambió desde que se generó, y `pytest` falla si los headers del repositorio no coinciden con los que produce el generador. Los complejos van intercalados (re, im), como en CMSIS-DSP, y los `float` se comparan con error relativo menor que `TV_TOL_F32` (1e-5).

### Resultados de simulación del anteproyecto (sección 7)

`python/simulacion.py` reescribe el script de la sección 7, que se había perdido (#8): la SER de C1–C3 con y sin el NLMS entrenado con el preámbulo. Escribe `ser.json` y `ser_resultados.tex` en `documentacion/TPFinal/figuras/`, y `figuras.py` dibuja las figuras a partir de ellos:

```
cd TPFinal/python
python simulacion.py             # ≈ 3 min: ser.json y ser_resultados.tex
python figuras.py                # resp_canales, aprendizaje_nlms, hw_c3, ser_snr y picos_mse
python simulacion.py --estudio   # estudio de μ̃: perfiles de MSE y SER a −6 dB, por consola
python barrido_mu.py             # barrido de μ̃ y del umbral sobre las mismas tramas: barrido_mu.json
```

`pytest` comprueba que `ser_resultados.tex` sale del `ser.json` del repositorio y que este es compatible estadísticamente con el del anteproyecto. El ecualizador está en `python/equalizer.py` (LMS y NLMS complejos, Wiener, teoría y el criterio para desactivarlo por SNR). `python/barrido_mu.py` repite las tramas y el ruido de `ser.json` con μ̃ = 0,01, 0,02 y 0,05 y con el paso por bloque, y compara el receptor que desactiva el ecualizador por SNR estimada para cada umbral: de ahí salen `EQ_MU = 0,02` y `EQ_SNR_MIN_DB = −20` dB, y `pytest` comprueba que `barrido_mu.json` las sigue sustentando.

### Ecualizador en frecuencia (FDE)

`python/fde.py` estima el canal con el preámbulo (LS por bin, Ec. 10, o LS de los L = N_cp + 1 coeficientes del canal) y ecualiza con ZF o MMSE; el payload lleva un prefijo cíclico de `FDE_N_CP` muestras por símbolo. `simulacion_fde.py` compara, sobre las mismas tramas, sin ecualizar, el NLMS, ZF y MMSE con cada estimador y la cota con el canal conocido (#9):

```
cd TPFinal/python
python simulacion_fde.py             # ≈ 12 min: ser_fde.json
python figuras.py ser_fde            # ser_fde.pdf
python simulacion_fde.py --estudio   # calidad de la estimación y efecto del prefijo, por consola
```

#### FDE sin prefijo cíclico (variante (b))

`python/fde_sin_cp.py` y `python/simulacion_fde_sin_cp.py` (#12) ecualizan el payload de la trama estándar, sin prefijo: ignorando la ISI (b0), cancelando la cola del símbolo anterior con las decisiones y ĥ (b1), restaurando además la cola propia (b1r) y con un FIR derivado de la MMSE aplicado por overlap-save (b2). Los comparan, sobre las mismas tramas y el mismo ruido, con la variante (a) de `N_cp = 8` y con el NLMS:

```
cd TPFinal/python
python simulacion_fde_sin_cp.py --procesos 7   # ≈ 8 min con 7 procesos: ser_fde_sin_cp.json
python figuras.py ser_fde_sin_cp               # ser_fde_sin_cp.pdf
python simulacion_fde_sin_cp.py --tramas 50    # prueba rápida, no escribe nada
python simulacion_fde_sin_cp.py --estudio      # eco largo, estimación de coeficientes y costo, por consola
```

La ISI cambia poco a la SNR de LoRa: ignorarla cuesta 0,5 a 8 % más de errores que con prefijo entre −12 y −10 dB (a lo sumo unos 0,10 dB, en C4), menos que los 0,13 dB de Eb/N0 y el 3 % de tasa del prefijo; la cancelación con restauración recupera 1 a 3 % de los errores a doble costo, y el FIR de 17 coeficientes falla en C4. **Recomendación para el port a C (#23), pendiente de confirmación:** portar b0, el FDE-MMSE con Ĥ de 9 coeficientes sobre la trama estándar. El detalle, con el costo por símbolo, está en el docstring de `fde_sin_cp.py`.

### Estimación por dechirp e inicialización del NLMS (issue #10)

`python/canal_dechirp.py` estima el canal con la DFT del dechirp del preámbulo (sección 3.6, α̂ₖ = R̃[−k] / (M·c₀[M−k])), calcula con Ĥ y σ̂² el inverso de Wiener de L = 16 coeficientes (retardo Δ = 8) y lo usa como `w0` del NLMS (`entrenar_con_preambulo(..., w0=...)`; por defecto sigue siendo ceros). `simulacion_dechirp.py` mide, con el mismo preámbulo, el error de Ĥ de cada estimador, el aprendizaje, |H·W| y la SER sobre las mismas tramas y el mismo ruido:

```
cd TPFinal/python
python simulacion_dechirp.py              # ≈ 20 min: estimacion_dechirp.json y ser_dechirp.json (1500 tramas por punto)
python figuras.py estimacion_dechirp aprendizaje_dechirp hw_dechirp ser_dechirp
python simulacion_dechirp.py --tramas 50  # prueba rápida de la SER, no escribe nada
python simulacion_dechirp.py --estudio    # μ̃ de la identificación de planta y C4 (ecos a chip entero y a medio chip)
```

Decisiones, con lo medido (error de Ĥ = error cuadrático medio en los 128 bins de la banda útil relativo a |H|², 300 realizaciones por punto):

- **OS = 2.** La fórmula pide ecos a chip entero. Se diezma el preámbulo a T (pasabajos ideal + ↓2) y se estima el canal a T con los primeros 5 retardos (0 a 4 chips = 8 muestras, lo que cubre el prefijo del FDE). C1–C3 tienen los ecos a chip entero, y entonces el canal a T es ralo. Un eco a medio chip (C4 con `separacion=1`) se reparte como un sinc por todos los retardos: con 5 retardos queda un piso de ≈ −9 dB aun sin ruido (C4 de 5 trayectos, 60 canales, a −8 dB: error −14,4 dB con ecos a chip entero y −9,8 dB a medio chip, donde empata con la LS de 9 coeficientes, −9,8 dB; con los 128 retardos el error vuelve a ≈ 0 dB, el de la LS por bin, porque ya no hay reducción de ruido). Tomar sólo las muestras pares es exacto en C1–C3 sin ruido, pero cuesta 3 dB de ruido y no sirve con ecos a medio chip.
- **Piso sin ruido.** −21 a −31 dB en C1–C3: el upchirp a OS = 2 no es de banda limitada. Está por debajo del error por ruido hasta ≈ −4 dB de SNR en C2.
- **Error vs SNR** (dB; C1 / C2 / C3). A −8 dB: dechirp −14,6 / −14,1 / −14,4 (teoría −14,5), LS con 9 coeficientes −11,0 / −10,9 / −11,0, LMS −11,2 / −11,0 / −11,8, LS por bin 0,0 / −0,1 / 0,0. A −14 dB: dechirp −8,7 / −8,6 / −8,7, LS con 9 coeficientes −5,0, LMS −5,9 / −5,9 / −6,1, LS por bin +5,9 / +5,9 / +6,0. La ventaja de 3 a 4 dB sobre la LS de 9 coeficientes sale de usar la estructura de chips enteros (5 incógnitas en vez de 9) y el pasabajos ideal. La identificación de planta con LMS (μ̃ = 0,01, el mejor a −8 dB del barrido de `--estudio`) es 3 dB peor que el dechirp a SNR baja y se satura en −15,7 dB (desajuste), y es peor que la LS de 9 coeficientes desde −4 dB en C1 y C2.
- **Inverso para la inicialización.** Wiener de 16 coeficientes y Δ = 8 para el modelo estacionario del preámbulo (R y p desde los espectros de potencia de Ĥ·X y σ̂²). Con el canal conocido llega al MSE del Wiener empírico (test).
- **Aprendizaje** (200 realizaciones, μ̃ = 0,02; tiempo = primera ventana de un símbolo (256 muestras) con ≤ 10 % del MSE removible, media ± desvío entre 10 grupos). A 10 dB desde ceros 687 ± 7 / 685 ± 6 / 696 ± 5 muestras (C1 / C2 / C3, ≈ 2,7 símbolos); inicializado, 255 en los tres: ya está en régimen en la primera ventana (el piso de la medida). A −8 dB (el MSE removible es sólo 0,6 dB) desde ceros 922 ± 109 / 1038 ± 120 / 837 ± 110. El MSE del primer símbolo en C1 a 10 dB baja de −1,9 a −8,7 dB. Además, el MSE inicializado *sube* hacia el de régimen del NLMS (−8,1 dB): el NLMS converge a un LS ponderado, no a Wiener (#8), y adaptar aleja a w de la solución de Wiener.
- **|H·W|.** En el centro de la banda (|f| < BW/4, mediana de 50 realizaciones, a 10 dB), pico a pico en C1: Wiener con el canal conocido 0,96 dB; w₀ con la estimación 1,07; NLMS desde ceros 2,05; NLMS inicializado 1,64. C3: 0,45 / 0,58 / 0,90 / 0,93. C2 tiene un nulo de 40 dB y su Wiener ya tiene 5,2 dB de rizado. Respecto de |H·W| del Wiener con el canal conocido (|f| < 0,9·BW/2) w₀ se desvía 0,13 / 0,54 / 0,15 dB rms (C1 / C2 / C3) y el NLMS inicializado 0,75 / 1,52 / 0,72. A −8 dB el Wiener no es plano (rizado 4,3 dB en C1: el mínimo error cuadrático atenúa lo que el canal atenúa) y w₀ lo sigue a 0,9 dB rms.
- **SER** (1500 tramas × 32 símbolos = 48 000 símbolos por punto; errores, receptores sobre las mismas tramas; ΔSER es inicializado − sin ecualizar, en puntos porcentuales con su IC 95 % apareado por trama):

| Canal | SNR | sin | NLMS desde ceros | NLMS inicializado | w₀ sin adaptar | ΔSER inicializado − sin |
|---|---|---|---|---|---|---|
| C1 | −12 | 16 642 | 14 940 | 14 536 | 12 010 | −4,39 ± 0,46 |
| C1 | −11 | 10 758 | 8 063 | 7 846 | 6 317 | −6,07 ± 0,39 |
| C1 | −10 | 6 070 | 3 518 | 3 394 | 2 567 | −5,58 ± 0,30 |
| C2 | −12 | 25 014 | 15 567 | 15 279 | 13 182 | −20,28 ± 0,55 |
| C2 | −11 | 19 127 | 8 718 | 8 491 | 7 038 | −22,16 ± 0,52 |
| C2 | −10 | 13 824 | 3 941 | 3 832 | 3 043 | −20,82 ± 0,47 |
| C3 | −12 | 17 176 | 15 060 | 14 728 | 12 203 | −5,10 ± 0,46 |
| C3 | −11 | 11 379 | 8 203 | 7 975 | 6 328 | −7,09 ± 0,40 |
| C3 | −10 | 6 593 | 3 451 | 3 329 | 2 582 | −6,80 ± 0,31 |
| AWGN | −12 | 10 436 | 15 134 | 14 766 | 12 590 | +9,02 ± 0,38 |
| AWGN | −11 | 5 426 | 8 405 | 8 139 | 6 765 | +5,65 ± 0,28 |
| AWGN | −10 | 2 047 | 3 600 | 3 463 | 2 701 | +2,95 ± 0,19 |

  En C1–C3 el NLMS inicializado es mejor que no ecualizar de −13 a −6 dB (IC 95 % siempre por debajo de 0), y a −14 dB queda empatado en C1 (0,00 ± 0,50) y C3 (−0,36 ± 0,50). Es mejor que el NLMS desde ceros en los 9 puntos de cada canal. En el canal plano (AWGN) el NLMS, inicializado o no, queda peor que no ecualizar en todo el rango (a −6 dB la diferencia es +0,01 pp; la conmutación por SNR no lo evita: la SNR no distingue canal plano de selectivo). El `w₀` sin adaptar tiene menos errores que el NLMS (desde ceros o inicializado) en todos los puntos y canales, porque adaptar lo aleja del Wiener (el NLMS converge a un LS ponderado); en AWGN sigue siendo peor que no ecualizar, pero por menos (+4,49 ± 0,28 pp a −12 dB).

`pytest` comprueba, entre otras cosas, que Ĥ sin ruido recupera los ecos de C1–C3, que el error sigue a la teoría y que σ̂² no tiene sesgo, que el inverso alcanza el MSE de Wiener y respeta la convención ŷ = wᴴ·x, y que el NLMS inicializado converge antes. Las cifras de arriba salen de `estimacion_dechirp.json` y `ser_dechirp.json`.

## Importar y compilar en MCUXpresso

1. *File → Import → Existing Projects into Workspace* y elegir la carpeta `TPFinal/`. Importar los tres proyectos **sin** marcar *Copy projects into workspace*, porque la carpeta enlazada se resuelve de forma relativa a `TPFinal/`.
2. Compilar `TPFinal_tx` o `TPFinal_rx`. Como referencian a `TPFinal_core1`, el IDE compila el core1 primero y embebe su `.axf` en la imagen del maestro.
3. Grabar y depurar con la *launch configuration* del maestro (`TPFinal_tx LinkServer Debug` o `TPFinal_rx LinkServer Debug`).

> **Con las dos placas conectadas a la vez:** las dos `.launch` heredaron del TP4 el número de serie de la misma sonda MCU-Link. Antes de grabar, revisar en *Debug Configurations → Probe* que cada proyecto apunte a su placa; si no, los dos se graban en la misma.

### Prueba del esqueleto

Abrir una terminal serie en el VCOM de la placa (115200 8N1) y resetear:

```
#TPFinal core1: UART lista (115200 8N1)

#TPFinal TX core0: listo
#CFG,placa=TX,SF=7,M=128,BW=25000,OS=2,fs=50000,fs_conv=400000,fIF=100000,L=16,mu=0.020
# ? ayuda y configuracion | P ping
```

| Comando | Respuesta |
|---|---|
| `?` | Vuelve a mandar el saludo y la configuración. |
| `P` | `PONG,TX` o `PONG,RX`. |

El LED azul parpadea si el core1 arrancó y queda fijo si no respondió.

## Estado de la configuración de ConfigTools

Los proyectos se crearon a partir de los del TP4 para heredar una configuración que ya funcionaba: relojes (PLL a 150 MHz), CMSIS-DSP, MCMGR, mapa de memoria multicore y la UART del core1. Se les agregó el driver de PowerQuad.

- Los **periféricos** de ConfigTools de `TPFinal_tx` y `TPFinal_rx` siguen siendo los del TP4 (CTIMER0 a 8 kHz, ADC0 con interrupción, DAC0/DAC1 y botones). Por eso los `main` todavía **no** llaman a `BOARD_InitBootPeripherals()`. Se reconfiguran en las issues #27 (DAC14) y #28 (LPADC).
- PowerQuad está incluido sólo con su API nativa (`PQ_*`). El *wrapper* `fsl_powerquad_cmsis.c` del SDK **no** está incluido a propósito: por defecto reemplaza funciones de CMSIS-DSP con el mismo nombre (`arm_cfft_q31`, `arm_fir_q31`...), lo que choca con CMSIS-DSP compilado completo e impide comparar las dos implementaciones (#5, #33).
