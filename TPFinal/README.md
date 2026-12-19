# TP Final: ecualizador de canal para un transceptor LoRa (FSCM)

Transceptor LoRa simplificado distribuido entre dos FRDM-MCXN947 (placa 1 transmite, placa 2 recibe), con un ecualizador de canal adaptativo en el receptor. La propuesta completa está en [`documentacion/TPFinal/anteproyecto.tex`](../documentacion/TPFinal/anteproyecto.tex) y el plan de trabajo en la issue de seguimiento #39.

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
```

`pytest` comprueba que `ser_resultados.tex` sale del `ser.json` del repositorio y que este es compatible estadísticamente con el del anteproyecto. El ecualizador está en `python/equalizer.py` (LMS y NLMS complejos, Wiener, teoría y el criterio para desactivarlo por SNR).

### Ecualizador en frecuencia (FDE)

`python/fde.py` estima el canal con el preámbulo (LS por bin, Ec. 14, o LS de los L = N_cp + 1 coeficientes del canal) y ecualiza con ZF o MMSE; el payload lleva un prefijo cíclico de `FDE_N_CP` muestras por símbolo. `simulacion_fde.py` compara, sobre las mismas tramas, sin ecualizar, el NLMS, ZF y MMSE con cada estimador y la cota con el canal conocido (#9):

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
#CFG,placa=TX,SF=7,M=128,BW=25000,OS=2,fs=50000,fs_conv=400000,fIF=100000,L=16,mu=0.050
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
