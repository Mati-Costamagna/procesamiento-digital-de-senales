# 0006 — SNR referida a BW y SER teórica de la señalización ortogonal no coherente

- **Estado:** Aceptada
- **Issue:** #6, #7 · **Commits:** 6d2a558, c516574 · **Fecha:** 2026-12-08
- **Anteproyecto:** §3.1–3.2 (FSCM, dechirp + DFT), §6.4 (canal y AWGN), §7 (SNR de −14 a −4 dB)

## Contexto

Con OS = 2 la señal ocupa BW = 25 kHz y se muestrea a fs = 50 kS/s. Si el ruido se agrega blanco en fs, "SNR por muestra" y "SNR en la banda útil" difieren en un factor OS. Todas las curvas de SER del proyecto necesitan una definición única de SNR y una curva teórica contra la cual validar el simulador.

## Decisión

- **SNR referida a BW:** el ruido es blanco en fs con varianza total OS·P/SNR, de modo que en la banda útil la relación señal/ruido es la pedida (`channels.awgn` / `agregar_awgn`).
- **Referencia en AWGN:** FSCM es una modulación ortogonal (Vangelista), así que su SER es la de la señalización M-aria ortogonal no coherente, con γ = Es/N0 = M·SNR_BW (`metricas.ser_teorica_awgn`).

## Alternativas consideradas

- **SNR por muestra en fs:** con OS = 2 corre todas las curvas 3 dB respecto de la referencia y de la literatura de LoRa, que usa la SNR en BW.
- **Una fórmula aproximada de la SER de LoRa:** las que circulan son aproximaciones. La expresión de la señalización ortogonal es exacta para el detector dechirp + DFT con OS = 1 (ver la evidencia).

## Evidencia

- **El detector coincide con la teoría:** con OS = 1 y sin *zero padding*, dechirp + FFT es exactamente ese detector. La SER simulada cae dentro de 4 desvíos de la binomial a −10 y −9 dB (20 000 símbolos): `tests/test_demod.py::test_en_awgn_la_ser_coincide_con_la_teorica`. Con M = 2 la fórmula se reduce a la FSK binaria no coherente (`tests/test_metricas.py`).
- **La SNR que se mide es la pedida:** en la banda útil coincide con la pedida, y con OS = 2 la varianza total es OS veces la de la banda: `tests/test_channels.py::test_la_snr_medida_en_la_banda_util_es_la_pedida` y `::test_con_os_2_la_varianza_total_es_os_veces_la_de_la_banda_util`.
- **La cadena con OS = 2 se acerca a la teoría** (FIR de 33 coeficientes, ↓2 y FFT de 128): pierde menos de 0,5 dB (`tests/test_simulacion.py::test_en_awgn_la_cadena_pierde_menos_de_medio_db_frente_a_la_teoria`). El diezmado en frecuencia del FDE también sigue la teoría (`tests/test_fde.py::test_sin_ecualizar_en_awgn_sigue_la_teoria`).
- **Medido en #6 sin script versionado:** la CPA a OS = 2 con ruido blanco en fs pierde ≈ 3 dB. Por eso la simulación diezma a una muestra por chip antes de la FFT de 128.

## Consecuencias

- Todas las SNR del proyecto (simulación, `tv_canal.h`, el emulador en C de #20) están referidas a BW.
- El demodulador del *payload* en C debería diezmar y usar la FFT de 128 en lugar de la CPA a OS = 2. Lo decide #18.

## Referencias

`vangelista2017` (FSCM ortogonal, curva de SER); `proakis2008` (señalización ortogonal no coherente); issues #6 y #7.
