# 0003 — El FDE estima los 9 coeficientes del canal en lugar de Ĥ por bin

- **Estado:** Aceptada
- **Issue:** #9 · **Commits:** e4829ee, 529708a, 5a896e3 · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.5, Ec. 10 (Ĥ_LS[m] como promedio de Y_p[m]/X_p[m] sobre P ventanas)

## Contexto

La Ec. 10 estima el canal bin por bin: 128 incógnitas en la banda útil, cada una promediada sobre solo P = 7 ventanas del preámbulo. La primera ventana se descarta porque hace de prefijo. A la SNR de trabajo de LoRa (−12 a −6 dB), el error de esa estimación es comparable al propio canal: a −8 dB su MSE es ≈ 0 dB respecto de |H|². El ZF divide por esa estimación ruidosa y la MMSE la usa como si fuera exacta.

## Decisión

Estimar por mínimos cuadrados los L = 9 coeficientes del canal (a T/2) con los 128 bins de la banda, y obtener Ĥ[m] como su DFT de 256 puntos. Es la estimación DFT de OFDM. La pseudoinversa (9 × 128) es fija y en C va precalculada. Se ecualiza con MMSE.

## Alternativas consideradas

- **Ĥ por bin (Ec. 10):** es la del anteproyecto y tiene el mismo costo. Falla a SNR baja, como muestra la evidencia.
- **Promediar más ventanas:** el preámbulo tiene 8 upchirps y alargarlo cambia la trama.
- **LMMSE en frecuencia:** necesita la correlación del canal (perfil de retardos), que no se conoce a priori. No se evaluó.
- **Menos coeficientes (L = 5, la memoria de C2):** queda sesgado para canales más largos como C4 (test `test_con_menos_coeficientes_que_el_canal_la_estimacion_queda_sesgada`).
- **Estimación por dechirp (§3.6):** la evalúa #10.

## Evidencia

- **Calidad de la estimación** (C2, MSE de Ĥ en la banda, `python simulacion_fde.py --estudio`, 500 realizaciones):

  | SNR | Por bin | L = 9 |
  |---|---|---|
  | −12 dB | +4,0 dB | −6,9 dB |
  | −8 dB | 0,0 dB | −11,0 dB |
  | −4 dB | −4,0 dB | −14,8 dB |
  | 0 dB | −8,0 dB | −18,9 dB |

  La ganancia es de 10,8 a 11,0 dB; la teoría da 10·log₁₀(128/9) = 11,5 dB. Test: `tests/test_fde.py::test_estimar_l_coeficientes_promedia_m_sobre_l_veces_mas_que_por_bin`.
- **SER** (`ser_fde.json` / `ser_fde.pdf`, 1000 tramas × 32 símbolos por punto):
  - **Con Ĥ por bin, el ZF pierde contra no ecualizar en todo el rango,** incluso en AWGN (SER 0,19 a −6 dB, donde sin ecualizar no hay errores). La MMSE pierde a −7 dB o menos en C1/C3, y a −9 dB o menos en C2.
  - **Con L = 9, la MMSE queda a 0,2–0,5 dB del canal conocido.** El NLMS queda a 0,3–0,6 dB. Entre −12 y −8 dB comete 7–23 % menos errores que el NLMS.
- **En C2 el ZF falla aun con el canal verdadero** (SER 0,84 a −6 dB): C2 tiene un nulo de 40 dB en la banda. Por eso se ecualiza con MMSE.

## Consecuencias

- El texto de la §3.5 del anteproyecto debería describir este estimador. La Ec. 10 queda como el estimador por bin que se descartó.
- En C: una pseudoinversa compleja de 9 × 128 (9,2 kB en float32) y un producto matriz-vector por trama. `tv_fde.h` trae los dos estimadores.
- Más de 9 coeficientes a T/2 no son identificables en la banda: con 17 el ruido crece 57 dB (#12). La memoria del canal que se puede tratar queda limitada a 8 muestras.

## Referencias

`savaux2021` (estimación con el preámbulo); `proakis2008` (estimación de canal en OFDM); issue #9 y su comentario de cierre.
