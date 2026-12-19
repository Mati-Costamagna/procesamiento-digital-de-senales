/*
 * lora_params.h - Parametros de diseno del TP Final.
 *
 * UNICA fuente de verdad de los parametros para el firmware (TX, RX y core1).
 * Su espejo en Python es TPFinal/python/config.py, con los mismos nombres:
 * TPFinal/python/tests/test_config.py falla si los dos archivos no coinciden.
 *
 * Valores: Tabla 5 del anteproyecto ("Parametros de diseno propuestos"). Solo
 * estan los que el anteproyecto fija; los que da como rango (coeficientes del
 * FIR multitasa, upchirps usados por el FDE, etc.) los agrega la issue que
 * los decide.
 *
 * Para que el test de Python lo pueda leer:
 *   - una macro por linea: #define NOMBRE expresion
 *   - solo literales enteros (sufijo U) o float (sufijo f), parentesis,
 *     + - * / << y macros de este archivo definidas mas arriba
 */

#ifndef LORA_PARAMS_H
#define LORA_PARAMS_H

/* ---- Modulacion FSCM (seccion 3.1) ---- */
#define LORA_SF                 7U                          /* spreading factor (8 como variante) */
#define LORA_M                  (1U << LORA_SF)             /* simbolos posibles: 2^SF = 128 */
#define LORA_BW_HZ              25000U                      /* ancho de banda escalado */
#define LORA_OS                 2U                          /* sobremuestreo en banda base: fs / BW */
#define LORA_FS_HZ              (LORA_BW_HZ * LORA_OS)      /* banda base: 50 kS/s */
#define LORA_MUESTRAS_SIMBOLO   (LORA_M * LORA_OS)          /* 256 muestras complejas por simbolo */
#define LORA_ZP                 8U                          /* zero padding de la FFT del dechirp. Provisorio: */
                                                            /* 256 * 8 = 2048 puntos supera la cota de 512 del */
                                                            /* presupuesto (seccion 6.7); lo decide #18 / #19 */

/* ---- Trama (igual que en el trabajo previo) ---- */
#define LORA_PREAMBULO_UPCHIRPS 8U
#define LORA_SFD_CUARTOS        9U                          /* 2,25 downchirps = 9 cuartos de simbolo */
#define LORA_PAYLOAD_SIMBOLOS   32U                         /* 16 a 32; 32 en la simulacion preliminar */

/* ---- Conversion DAC/ADC y DUC/DDC (secciones 5.2 y 6.2) ---- */
#define CONV_FACTOR             8U                          /* interpolacion L = diezmado M_d */
#define CONV_FS_HZ              (LORA_FS_HZ * CONV_FACTOR)  /* DAC14 y ADC: 400 kS/s */
#define CONV_FIF_HZ             (CONV_FS_HZ / 4U)           /* IF = fs/4 = 100 kHz: mezclador {1,0,-1,0} */

/* ---- Ecualizador NLMS (seccion 3.4; la seccion 7 uso mu = 0,05: ver #8) ---- */
#define EQ_L                    16U                         /* coeficientes complejos a T/2 */
#define EQ_DELTA                (EQ_L / 2U)                 /* retardo de la senal deseada d[n] */
#define EQ_MU                   0.02f                       /* paso normalizado, 0 < mu < 2: con 0,05, el doble */
                                                            /* de errores entre -9 y -4 dB (barrido de #8) */
#define EQ_REG                  1e-3f                       /* delta de la Ec. 13: evita dividir por cero con la */
                                                            /* linea de retardo vacia (||x||^2 ~ L con potencia 1) */
#define EQ_SNR_MIN_DB           (-20.0f)                    /* debajo de esta SNR estimada no se ecualiza (#8): */
                                                            /* con mu = 0,02 ecualizar conviene en -14..-4 dB */

/* ---- Ecualizador en frecuencia (seccion 3.5) ---- */
#define FDE_N_FFT               LORA_MUESTRAS_SIMBOLO       /* una FFT de 256 puntos por simbolo */
#define FDE_UPCHIRPS            (LORA_PREAMBULO_UPCHIRPS - 1U) /* promedia H_LS: el primer upchirp hace de prefijo */
#define FDE_N_CP                8U                          /* prefijo ciclico del payload, variante (a) (#9): cubre */
                                                            /* la memoria de C1-C4 (C4 tiene 9 coeficientes) */

#endif /* LORA_PARAMS_H */
