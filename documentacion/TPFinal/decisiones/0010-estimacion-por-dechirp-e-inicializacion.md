# 0010 — Estimar el canal por dechirp a un chip por muestra e inicializar el NLMS con su Wiener

- **Estado:** Aceptada para la simulación; la implementación en C depende de [0008](0008-coeficientes-del-ecualizador-en-c.md)
- **Issue:** #10 · **Commits:** c82c96e, 7ca9c74, 028f4fe · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.6, Ec. 11 (α̂_i = R̃[−k_i] / (M c₀[M−k_i])); riesgo "entrenamiento deficiente a SNR muy baja"

## Contexto

En el preámbulo, la DFT del dechirp tiene un pico por cada trayecto. La Ec. 11 supone retardos de chips enteros, pero el receptor trabaja a OS = 2. Además había que definir:
- qué inverso calcular con ĥ para inicializar el NLMS;
- cómo medir si la inicialización acorta la convergencia.

## Decisión

- **Estimación** (`canal_dechirp.py`): sobre las 7 ventanas con prefijo, pasabajos ideal en la FFT de 256 y ↓2 a un chip por muestra. Se estiman los primeros 5 retardos (0 a 4 chips = 8 muestras, lo que cubre el prefijo del FDE).
- **Inicialización:** w0 = Wiener de 16 coeficientes con retardo Δ = 8, calculado con Ĥ y σ̂² (R y p desde los espectros de potencia, convención y = wᴴx). `entrenar_con_preambulo` acepta `w0`; por omisión son ceros y el comportamiento no cambia.

## Alternativas consideradas

- **Tomar solo las muestras pares en lugar del pasabajos:** es exacto en estructura para C1–C3, pero 3 dB más ruidoso (−11,7 contra −14,6 dB a −8 dB en C1).
- **Estimar los 128 retardos:** recupera ecos a medio chip, pero vuelve al ruido de la LS por bin.
- **Identificación de planta con LMS:** a −4 dB o más queda peor que la LS de 9 coeficientes y se estanca en ≈ −15,7 dB por desajuste.

## Evidencia

`estimacion_dechirp.json`, `ser_dechirp.json` y sus figuras (`estimacion_dechirp`, `aprendizaje_dechirp`, `hw_dechirp`, `ser_dechirp`). Reproducir con `python simulacion_dechirp.py`, ≈ 22 min.

- **Error de Ĥ en la banda** (dB respecto de |H|², 300 realizaciones):

  | Estimador | C1 / C2 / C3 a −8 dB | C1 / C2 / C3 a −14 dB |
  |---|---|---|
  | Dechirp | −14,6 / −14,1 / −14,4 (teoría −14,5) | −8,7 / −8,6 / −8,7 |
  | LS de 9 coeficientes | −11,0 / −10,9 / −11,0 | −5,0 / −4,9 / −5,0 |
  | LS por bin | 0,0 / −0,1 / 0,0 | — |

  Con ecos a medio chip (C4, `--estudio`) el dechirp empata con la LS de 9 coeficientes (−9,8 dB).
- **Convergencia** (200 realizaciones, μ̃ = 0,02, tiempo hasta dejar el 10 % del MSE removible):
  - A 10 dB, desde ceros tarda 687 / 685 / 696 muestras (≈ 2,7 símbolos). Inicializado está en régimen en la primera ventana medible (255 muestras).
  - Inicializar no baja el MSE de régimen: el NLMS se aleja de w0 hacia su LS ponderado (hallazgo de #8).
- **SER** (1500 tramas × 32 símbolos, receptores apareados):
  - El NLMS inicializado mejora a no ecualizar de −13 a −6 dB en C1–C3 (IC 95 % < 0) y empata a −14 dB en C1/C3. **El criterio de la issue (≤ −11 dB) se cumple en C1–C3.**
  - En AWGN cualquier ecualizador pierde contra no ecualizar (+3 a +9 puntos porcentuales).
- **Hallazgo:** w0 sin adaptar tiene **15–27 % menos errores que el NLMS desde ceros** entre −12 y −10 dB en C1–C3 (por ejemplo, C1 a −10 dB: 2567 contra 3518). Inicializar el NLMS solo recorta entre 1,9 y 3,5 % en ese mismo tramo.

## Consecuencias

- Esto cambia la pregunta de #22: ya no es solo cómo normalizar el NLMS, sino si conviene adaptar ([0008](0008-coeficientes-del-ecualizador-en-c.md)).
- **No tiene comparación apareada** contra el FDE ([0009](0009-fde-sin-prefijo-para-el-port.md)). Comparando simulaciones distintas, en C1 a −12 dB w0 (SER 0,250) parece mejor que el FDE b0 con Ĥ de 9 coeficientes (0,287). Puede deberse a que su Ĥ es 3,5 dB mejor o a que un ecualizador corto suaviza W, pero b0 con W suavizado da 0,237. Hace falta una corrida apareada (#13).
- **En AWGN el ecualizador empeora la SER** y la SNR estimada no distingue un canal plano de uno selectivo. ĥ sí lo distingue: sirve como criterio para desactivar el ecualizador.
- El estimador no es exacto: tiene un piso sin ruido de −21 a −31 dB, porque el upchirp a OS = 2 no es de banda limitada. A las SNR de LoRa no se nota.

## Referencias

`savaux2021`; `haykin2014` (Wiener, identificación de planta); issue #10.
