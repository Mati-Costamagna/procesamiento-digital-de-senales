# 0001 — Paso normalizado del NLMS μ̃ = 0,02, sin desactivar el ecualizador en la grilla

- **Estado:** Aceptada; se revisa si [0008](0008-coeficientes-del-ecualizador-en-c.md) cambia el algoritmo
- **Issue:** #8 · **Commits:** 8bf0b02, 41303d8 · **Fecha:** 2026-12-19
- **Anteproyecto:** §3.4, Ec. 9; §7 (μ̃ = 0,05 y ecualizador desactivado por debajo de −12 dB de SNR estimada)

## Contexto

El anteproyecto fijó μ̃ = 0,05 y un umbral de −12 dB sin haber barrido ninguno de los dos. #8 los midió con las mismas tramas y el mismo ruido que `ser.json` (1000 tramas × 32 símbolos por punto, C1–C3, −14 a −4 dB). Así cada configuración se compara con las otras trama por trama.

## Decisión

`EQ_MU = 0,02` y `EQ_SNR_MIN_DB = −20` dB en `config.py` / `lora_params.h`. El umbral queda por debajo de la grilla, así que en la práctica el ecualizador está siempre activo. La sección 7 conserva 0,05 y −12 dB para reproducir el anteproyecto ([0002](0002-seccion-7-con-sus-propios-parametros.md)).

## Alternativas consideradas

| μ̃ | Errores / errores con 0,02 a −14..−10 dB | a −9..−4 dB | SER sumada en la grilla (siempre / mejor umbral) | Rizado de \|H·W\|, mediana / máx. | MSE del *payload*, C1 a +10 dB |
|---|---|---|---|---|---|
| 0,01 | 0,94 [0,93, 0,94] | 0,85 [0,81, 0,90] | 4,740 / 4,800 | 2,08 / 2,75 dB | −7,91 dB |
| **0,02** | 1 | 1 | **5,062** / 5,097 | 2,04 / 3,31 dB | **−8,04 dB** |
| 0,05 (anteproyecto) | 1,26 [1,25, 1,27] | 1,99 [1,90, 2,08] | 6,458 / 6,159 (−12 dB) | 2,02 / 4,27 dB | −7,83 dB |
| 0,02 con paso por bloque | 0,99 [0,98, 0,99] | 0,95 [0,90, 1,00] | 4,985 / 5,025 | 1,39 / 2,19 dB | −7,93 dB |
| Wiener con H conocido | — | — | — | 1,04 / 1,57 dB | — |

Los corchetes son el IC del 95 % de la razón de errores (binomial condicional). El rizado es pico a pico en |f| < BW/4, en C1 a +10 dB, sobre 60 realizaciones.

- **μ̃ = 0,05:** con 0,02 los errores se reducen a la mitad entre −9 y −4 dB (≈ 0,6–0,8 dB). Su umbral de −12 dB sí ayuda (6,46 → 6,16), pero solo porque compensa el exceso de paso.
- **μ̃ = 0,01:** **tiene menos errores que 0,02 en toda la grilla:** 6 % menos a −14..−10 dB y 15 % menos a −9..−4 dB. Entre −14 y −10 dB gana en 7244 tramas y pierde en 1988. Se descartó por margen de convergencia:
  - Con τ ∝ 1/μ̃, debería tardar el doble en converger: ≈ 1400 de las 2048 muestras del preámbulo a +10 dB, estimado a partir de las 687 medidas con 0,02 en #10.
  - El MSE del *payload* con w congelado es 0,13 dB peor a +10 dB, señal de que no termina de converger.

  **Es un juicio sobre robustez, no lo que dice la SER medida.**
- **Desactivar el ecualizador por SNR estimada:** con 0,02, ningún umbral entre −15 y −11 dB mejora a ecualizar siempre. El oráculo por punto solo ganaría un 0,3 % (5,046).
- **Paso por bloque:** ver [0008](0008-coeficientes-del-ecualizador-en-c.md).

## Evidencia

`barrido_mu.json`, generado con `python barrido_mu.py`. Corre las 4 configuraciones sobre las tramas de `ser.json` y tarda bastante; `--tramas 50` es una prueba rápida que no escribe nada.

`tests/test_barrido_mu.py` comprueba con el JSON del repositorio que:
- reproduce la rama NLMS de `ser.json`;
- la cota inferior de la razón 0,05/0,02 a −9..−4 dB es mayor que 1,5;
- con `EQ_MU` ningún umbral mejora a ecualizar siempre, y `EQ_SNR_MIN_DB` queda por debajo de todos.

## Consecuencias

- `tv_nlms.h` se generó con μ̃ = 0,02.
- **El rizado de |H·W| (≈ 2 dB) no depende de μ̃** (2,08 / 2,04 / 2,02): lo causa la normalización instantánea, no el ruido de gradiente. El paso por bloque lo baja a 1,39 dB ([0008](0008-coeficientes-del-ecualizador-en-c.md)).
- **La grilla no incluye AWGN, y ahí ecualizar empeora la SER** (#10: +3 a +9 puntos entre −12 y −10 dB). Un umbral de SNR no distingue un canal plano de uno selectivo; ĥ sí puede hacerlo ([0010](0010-estimacion-por-dechirp-e-inicializacion.md)).
- **Hay que revisarla:**
  - si se adopta el paso por bloque, μ̃ = 0,01 merece un barrido propio;
  - si se adopta w0 sin adaptar, μ̃ deja de importar para el *payload*.

## Referencias

`haykin2014` (NLMS: compromiso entre desajuste y velocidad); `widrow1985`; issue #8 (comentario con el barrido).
