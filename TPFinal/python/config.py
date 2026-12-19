"""Parámetros de diseño del TP Final.

Espejo de `firmware/common/lora_params.h`, con los mismos nombres y valores.
`tests/test_config.py` falla si los dos archivos no coinciden: cualquier cambio
se hace en los dos a la vez.

Valores: Tabla 5 del anteproyecto. Sólo están los que el anteproyecto fija; los
que da como rango los agrega la issue que los decide.
"""

# ---- Modulación FSCM (sección 3.1) ----
LORA_SF = 7                                   # spreading factor (8 como variante)
LORA_M = 1 << LORA_SF                         # símbolos posibles: 2^SF = 128
LORA_BW_HZ = 25_000                           # ancho de banda escalado
LORA_OS = 2                                   # sobremuestreo en banda base: fs / BW
LORA_FS_HZ = LORA_BW_HZ * LORA_OS             # banda base: 50 kS/s
LORA_MUESTRAS_SIMBOLO = LORA_M * LORA_OS      # 256 muestras complejas por símbolo
LORA_ZP = 8                                   # zero padding de la FFT del dechirp. Provisorio:
                                              # 256 * 8 = 2048 puntos supera la cota de 512 del
                                              # presupuesto (sección 6.7); lo decide #18 / #19

# ---- Trama (igual que en el trabajo previo) ----
LORA_PREAMBULO_UPCHIRPS = 8
LORA_SFD_CUARTOS = 9                          # 2,25 downchirps = 9 cuartos de símbolo
LORA_PAYLOAD_SIMBOLOS = 32                    # 16 a 32; 32 en la simulación preliminar

# ---- Conversión DAC/ADC y DUC/DDC (secciones 5.2 y 6.2) ----
CONV_FACTOR = 8                               # interpolación L = diezmado M_d
CONV_FS_HZ = LORA_FS_HZ * CONV_FACTOR         # DAC14 y ADC: 400 kS/s
CONV_FIF_HZ = CONV_FS_HZ // 4                 # IF = fs/4 = 100 kHz: mezclador {1,0,-1,0}

# ---- Ecualizador NLMS (sección 3.4; la sección 7 usó mu = 0,05: ver #8) ----
EQ_L = 16                                     # coeficientes complejos a T/2
EQ_DELTA = EQ_L // 2                          # retardo de la señal deseada d[n]
EQ_MU = 0.02                                  # paso normalizado, 0 < mu < 2: con 0,05, el doble
                                              # de errores entre -9 y -4 dB (barrido de #8)
EQ_REG = 1e-3                                 # delta de la Ec. 13: evita dividir por cero con la
                                              # linea de retardo vacia (||x||^2 ~ L con potencia 1)
EQ_SNR_MIN_DB = -20.0                         # debajo de esta SNR estimada no se ecualiza (#8):
                                              # con mu = 0,02 ecualizar conviene en -14..-4 dB

# ---- Ecualizador en frecuencia (sección 3.5) ----
FDE_N_FFT = LORA_MUESTRAS_SIMBOLO             # una FFT de 256 puntos por símbolo
FDE_UPCHIRPS = LORA_PREAMBULO_UPCHIRPS - 1    # promedia H_LS: el primer upchirp hace de prefijo
FDE_N_CP = 8                                  # prefijo cíclico del payload, variante (a) (#9): cubre
                                              # la memoria de C1-C4 (C4 tiene 9 coeficientes)
