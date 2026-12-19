# Registro de decisiones del TP Final

El anteproyecto (`../anteproyecto.tex`) es el proyecto original. Este registro sirve como libro de obra: anota cada decisión de diseño que el anteproyecto no fijaba o que se aparta de él, por qué se tomó y con qué evidencia. Es el material de respaldo para el informe final.

## Reglas

- **Una decisión por archivo**, `NNNN-titulo-corto.md`, de una página.
- **La evidencia es reproducible desde el repositorio.** Cada número va con el comando, el test, el dato (`../figuras/*.json`) o la figura que lo produce. Lo medido fuera del repositorio se marca como tal.
- **Una decisión aceptada no se reescribe.** Si cambia, se escribe otra que la reemplaza y se actualiza el estado de las dos. Sí se pueden agregar notas fechadas al final.
- **Las propuestas esperan la confirmación del usuario.** Una decisión en estado *Propuesta* no se implementa en C hasta pasar a *Aceptada*.
- **Cerrar una issue que toma una decisión** incluye agregar su registro aquí y una fila en el índice.

Estados: *Propuesta*, *Aceptada*, *Provisoria* (vale hasta que la issue indicada la cierre), *Reemplazada por NNNN*.

## Índice

| N.º | Decisión | Estado | Issue |
|---|---|---|---|
| [0001](0001-paso-del-nlms.md) | Paso normalizado del NLMS μ̃ = 0,02, sin desactivar el ecualizador en la grilla | Aceptada; se revisa con [0008](0008-coeficientes-del-ecualizador-en-c.md) | #8 |
| [0002](0002-seccion-7-con-sus-propios-parametros.md) | La sección 7 se reproduce con sus propios parámetros (μ̃ = 0,05, umbral −12 dB) | Aceptada | #8 |
| [0003](0003-estimacion-del-canal-con-9-coeficientes.md) | El FDE estima los 9 coeficientes del canal en lugar de Ĥ por bin (Ec. 10) | Aceptada | #9 |
| [0004](0004-prefijo-ciclico-del-payload.md) | Prefijo cíclico de 8 muestras en el *payload* (variante (a) del FDE) | Aceptada; [0009](0009-fde-sin-prefijo-para-el-port.md) propone reemplazarla | #9 |
| [0005](0005-tolerancias-y-tamano-de-los-vectores-de-prueba.md) | Tolerancias en float32 y tamaño de los vectores de prueba | Aceptada | #15, #8, #9 |
| [0006](0006-snr-referida-a-bw-y-ser-de-referencia.md) | SNR referida a BW y SER teórica de la señalización ortogonal no coherente | Aceptada | #6, #7 |
| [0007](0007-zero-padding-provisorio.md) | `LORA_ZP = 8` en la simulación | Provisoria | #6 → #18, #19 |
| [0008](0008-coeficientes-del-ecualizador-en-c.md) | Cómo obtener en C los coeficientes del ecualizador temporal: NLMS, paso por bloque, inicializado o w0 sin adaptar | Propuesta | #8, #10 → #22 |
| [0009](0009-fde-sin-prefijo-para-el-port.md) | Portar el FDE por bloque sin prefijo cíclico (b0) | Propuesta | #12 → #23 |
| [0010](0010-estimacion-por-dechirp-e-inicializacion.md) | Estimar el canal por dechirp a un chip por muestra e inicializar el NLMS con su Wiener | Aceptada (simulación) | #10 |

## Plantilla

```markdown
# NNNN — Título: verbo + qué se decidió

- **Estado:** Propuesta | Aceptada | Provisoria (hasta #N) | Reemplazada por NNNN
- **Issue:** #N · **Commits:** abc1234 · **Fecha:** AAAA-MM-DD
- **Anteproyecto:** §x.y (qué decía)

## Contexto
Qué problema había, qué decía el anteproyecto y qué restricción manda.

## Decisión
Una o dos oraciones, con los valores (y dónde viven: config.py, lora_params.h).

## Alternativas consideradas
Cada una con lo que gana y lo que cuesta, medido si se pudo.

## Evidencia
Números con su incertidumbre (cantidad de errores, IC) y cómo reproducirlos:
comando, test, dato o figura.

## Consecuencias
Qué cambia en C, en el informe y en otras issues; qué queda abierto.

## Referencias
Claves de la bibliografía del anteproyecto, issues y commits.
```
