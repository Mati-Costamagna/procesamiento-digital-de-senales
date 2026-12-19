# 0008 — Cómo obtener en C los coeficientes del ecualizador temporal

- **Estado:** Propuesta (decide el usuario antes de #22)
- **Issue:** #8, #10 → #22 · **Commits:** — (evidencia en `barrido_mu.json` y `ser_dechirp.json`) · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.4, Ec. 9 (NLMS con normalización instantánea); §3.6 (inicialización por dechirp); §6.7 (presupuesto de cómputo)

## Contexto

En la simulación, el ecualizador de 16 coeficientes (Δ = 8) se entrena con los 8 upchirps del preámbulo (2048 muestras) y se congela durante el *payload*. Hay cuatro maneras de llegar a ese w congelado, y #8 y #10 las midieron. Antes de portar `eq_nlms.c` hay que elegir una, porque cambian el costo y el código.

## Opciones

| Opción | Errores contra A | Rizado de \|H·W\| en C1, +10 dB (mediana) | Costo por trama (estimado, no medido) | ¿Se aparta del anteproyecto? |
|---|---|---|---|---|
| **A.** NLMS de la Ec. 9, μ̃ = 0,02, desde ceros | referencia | 2,04 / 2,05 dB | ≈ 2·16·2048 ≈ 6,6·10⁴ mult. complejas + 2048 divisiones | No |
| **B.** NLMS con paso por bloque μ̃ / (δ + L·P̂), con P̂ medida una vez en el preámbulo | 0,99 [0,98, 0,99] a −14..−10 dB; 0,95 [0,90, 1,00] a −9..−4 dB | 1,39 dB | A sin las 2048 divisiones | Sí: la normalización |
| **C.** NLMS inicializado con w0 por dechirp | −1,9 a −3,5 % (−12..−10 dB) | 1,64 dB | A + estimación + Wiener | No: §3.6 lo prevé |
| **D.** w0 sin adaptar (Wiener calculado con Ĥ y σ̂²) | **−15 a −27 %** (−12..−10 dB) | 1,07 dB | estimación (≈ 7 FFT de 256) + sistema Toeplitz de 16×16; del orden de 10⁴ | Sí: deja de ser adaptativo |

Referencias de la tabla:
- **Rizado:** el Wiener con H conocido da 1,04 dB en `barrido_mu` y 0,96 dB en #10.
- **Fuentes:** B sale de `barrido_mu.json` (1000 tramas, IC del 95 % de la razón de errores). C y D salen de `ser_dechirp.json` (1500 tramas). En los dos casos la comparación es apareada contra A sobre las mismas tramas.

## Lo que dice la evidencia

- **B frente a A:**
  - La SER es igual o apenas mejor.
  - El rizado baja de 2,04 a 1,39 dB. Es el único NLMS cuya mediana entra en ±1 dB, aunque el máximo (2,19 dB pico a pico) no entra.
  - El MSE del *payload* es mixto: a +10 dB es 0,1–0,2 dB peor en C1/C3 y 0,2 dB mejor en C2.
  - Es más barato porque no divide en cada muestra.
- **C frente a A:** gana entre 2 y 4 % porque arranca convergido (en régimen en la primera ventana medible, contra ≈ 690 muestras desde ceros). Pero el NLMS se aleja de w0 hacia su propio LS ponderado y pierde parte de la ventaja. Paga los dos costos.
- **D frente a A:**
  - Es la mejor en SER en todos los puntos de C1–C3 y de AWGN: de −10 a −37 % en la grilla de −14 a −8 dB.
  - Es la más plana (1,07 dB).
  - Probablemente es la más barata. Si la sincronización ya calcula las FFT del preámbulo ([0007](0007-zero-padding-provisorio.md), #19), solo queda el sistema de 16×16.
  - El motivo: con 2048 muestras de entrenamiento, el ruido de gradiente del NLMS cuesta más que el error de estimar el canal por dechirp ([0010](0010-estimacion-por-dechirp-e-inicializacion.md)).

## Propuesta

1. **Para #22, portar B.** Mantiene el algoritmo adaptativo del anteproyecto, empata o mejora la SER de A y cuesta menos. Además, el rizado de A es un artefacto de la normalización instantánea, no del paso.
2. **Antes de cerrar la elección, comparar sobre las mismas tramas D, B, el FDE b0 ([0009](0009-fde-sin-prefijo-para-el-port.md)) y b0 con W suavizado** (#13). Ninguno de esos pares se midió apareado. Comparando simulaciones distintas, en C1 a −12 dB:
   - D da SER 0,250, contra 0,287 de b0, pero b0 con W suavizado da 0,237.
   - Esas simulaciones usan tramas distintas: el receptor sin ecualizar da 0,347, 0,358 y 0,361 según la corrida. Diferencias de pocos por ciento entre ellas no significan nada.
   - Lo que sí se repite es que los receptores que suavizan la respuesta del ecualizador (D, b0 suave, b2) ganan.
3. **C no se recomienda:** lleva el estimador por dechirp y el NLMS completos para ganar 2–4 %.

**Pregunta para el usuario:** si D gana la comparación apareada, ¿el trabajo puede reemplazar el ecualizador adaptativo por uno calculado a partir del canal estimado? Técnicamente es mejor, pero el título y la §3.4 del anteproyecto prometen un ecualizador adaptativo. Una salida intermedia es conservar el NLMS como modo de seguimiento para canales que varían durante el *payload* (#7: Gauss-Markov), que hoy ninguna opción aprovecha porque w se congela.

## Consecuencias

- Si se elige B, cambian la Ec. 9 en el C y `tv_nlms.h` (vectores con el paso por bloque), y hay que justificar en el informe que la normalización se aparta del anteproyecto.
- Si se elige D, `eq_nlms.c` pasa a ser un solver de Wiener. El estimador por dechirp se porta a C y [0001](0001-paso-del-nlms.md) solo vale para la sección 7.
- En cualquier caso, en AWGN todo ecualizador empeora la SER y conviene un criterio para desactivarlo ([0010](0010-estimacion-por-dechirp-e-inicializacion.md)).

## Referencias

`haykin2014` (NLMS, Wiener, desajuste); `savaux2021` (estimación por dechirp); `cmsis` (`arm_cfft_f32`); issues #8, #10 y #22.
