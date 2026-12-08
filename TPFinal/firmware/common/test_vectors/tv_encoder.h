/*
 * tv_encoder.h - Vectores del codificador bits -> simbolos.
 *
 * GENERADO por TPFinal/python/gen_test_vectors.py: no editar a mano.
 * Regenerar con: cd TPFinal/python && python gen_test_vectors.py
 *
 * Parametros: SF = 7, OS = 2, ZP = 8, BW = 25000 Hz.
 * Semilla: [2026, 0] (numpy.random.default_rng).
 * Complejos intercalados (re, im), como los usa CMSIS-DSP.
 * float: comparar con error relativo max|c - ref| / max|ref| < TV_TOL_F32.
 * Q15/Q31: redondeo al mas cercano con saturacion; tolerancia de 1 LSB.
 * Bloque en C: lora_mod.c, codificador (#17).
 */

#ifndef TV_ENCODER_H
#define TV_ENCODER_H

#include <stdint.h>
#include "lora_params.h"

#if (LORA_SF != 7U) || (LORA_OS != 2U) || (LORA_ZP != 8U) || \
    (LORA_BW_HZ != 25000U) || (LORA_PREAMBULO_UPCHIRPS != 8U) || \
    (LORA_SFD_CUARTOS != 9U)
#error "tv_encoder.h se genero con otros parametros de lora_params.h: regenerar con gen_test_vectors.py"
#endif

#ifndef TV_DATO
#define TV_DATO static const __attribute__((unused))   /* cada test usa solo algunos arreglos */
#endif
#ifndef TV_TOL_F32
#define TV_TOL_F32 1e-05f   /* error relativo maximo en float32 (etapa E2) */
#endif

#define TV_ENCODER_BYTES 234U   /* total de los arreglos en flash */
#define TV_ENC_HOLA_MUNDO "Hola Mundo"   /* criterio de aceptacion de #17 */
#define TV_ENC_HOLA_MUNDO_CARACTERES 10U   /* un simbolo por caracter con SF = 7 u 8 */
#define TV_ENC_ALEATORIOS 16U   /* simbolos del bloque aleatorio */

/* bits de "Hola Mundo", SF por caracter, MSB primero */
TV_DATO uint8_t tv_enc_hola_mundo_bits[70] = {
    1, 0, 0, 1, 0, 0, 0, 1,
    1, 0, 1, 1, 1, 1, 1, 1,
    0, 1, 1, 0, 0, 1, 1, 0,
    0, 0, 0, 1, 0, 1, 0, 0,
    0, 0, 0, 1, 0, 0, 1, 1,
    0, 1, 1, 1, 1, 0, 1, 0,
    1, 1, 1, 0, 1, 1, 1, 0,
    1, 1, 0, 0, 1, 0, 0, 1,
    1, 0, 1, 1, 1, 1,
};

/* simbolos de "Hola Mundo" */
TV_DATO uint16_t tv_enc_hola_mundo_simbolos[10] = {
    72, 111, 108, 97, 32, 77, 117, 110,
    100, 111,
};

/* bits aleatorios */
TV_DATO uint8_t tv_enc_bits[112] = {
    1, 0, 0, 1, 0, 0, 0, 0,
    1, 0, 1, 1, 1, 1, 1, 0,
    1, 1, 0, 0, 0, 1, 1, 1,
    0, 1, 1, 1, 0, 1, 1, 1,
    1, 0, 0, 0, 0, 0, 0, 0,
    1, 1, 0, 0, 0, 1, 1, 0,
    0, 0, 1, 0, 0, 0, 0, 1,
    0, 0, 1, 0, 1, 0, 1, 1,
    1, 1, 1, 1, 0, 0, 0, 1,
    1, 1, 1, 0, 0, 1, 0, 0,
    0, 1, 0, 0, 0, 0, 0, 1,
    0, 0, 1, 0, 0, 1, 1, 0,
    0, 1, 1, 1, 0, 1, 0, 0,
    0, 0, 1, 0, 1, 0, 0, 1,
};

/* simbolos de tv_enc_bits */
TV_DATO uint16_t tv_enc_simbolos[16] = {
    72, 47, 88, 119, 60, 3, 12, 33,
    21, 124, 60, 68, 9, 25, 104, 41,
};

#endif /* TV_ENCODER_H */
