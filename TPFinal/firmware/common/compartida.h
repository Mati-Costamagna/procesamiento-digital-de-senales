/*
 * compartida.h - Memoria compartida entre el core0 y el core1.
 *
 * La usan los dos nucleos de las dos placas: el core0 de TPFinal_tx o de
 * TPFinal_rx (procesamiento) y TPFinal_core1 (puente con la UART del
 * MCU-Link). Es el esquema del TP4, pero la estructura se define una sola vez
 * aca en lugar de estar copiada en cada nucleo.
 *
 *   PC -> UART -> core1 arma la linea -> cola de comandos -> core0
 *   PC <- UART <- core1 vacia la cola <- cola de texto    <- core0
 *
 * Cada contador lo escribe un solo nucleo y crece sin limite; la posicion en
 * el buffer es contador % tamano. Con un solo productor y un solo consumidor
 * por cola no hacen falta semaforos: alcanza con __DMB() antes de publicar un
 * contador.
 *
 * Las direcciones tienen que coincidir con el mapa de memoria de los
 * proyectos (Properties > C/C++ Build > MCU settings): SHMEM en 0x2004C000
 * (8 KB) y SRAM_CORE1 en 0x2004E000.
 */

#ifndef COMPARTIDA_H
#define COMPARTIDA_H

#include <stdint.h>

#define COMPARTIDA_DIRECCION    0x2004C000UL   /* region SHMEM */
#define COMPARTIDA_TAMANO       0x2000UL       /* 8 KB */
#define CORE1_DIRECCION         0x2004E000UL   /* region SRAM_CORE1: imagen del core1 */
#define COMPARTIDA_MAGICO       0x5446494EUL   /* "TFIN": el core0 termino de inicializar */

#define COMPARTIDA_TX_TAMANO    4096U          /* cola de texto core0 -> core1, en bytes */
#define COMPARTIDA_CMD_CANTIDAD 8U             /* cola de comandos core1 -> core0, en lineas */
#define COMPARTIDA_CMD_LARGO    64U            /* largo maximo de una linea, con el '\0' */

typedef struct
{
    volatile uint32_t magico;        /* el core0 lo escribe cuando termina de inicializar */
    volatile uint32_t core1_listo;   /* el core1 lo pone en 1 cuando la UART esta lista */
    volatile uint32_t tx_escritos;   /* bytes escritos por el core0 */
    volatile uint32_t tx_leidos;     /* bytes mandados por el core1 */
    char tx[COMPARTIDA_TX_TAMANO];
    volatile uint32_t cmd_escritos;  /* lineas escritas por el core1 */
    volatile uint32_t cmd_leidos;    /* lineas consumidas por el core0 */
    char cmd[COMPARTIDA_CMD_CANTIDAD][COMPARTIDA_CMD_LARGO];
    volatile uint32_t cancelar;      /* el core1 lo pone en 1 si una linea empieza con X */
} memoria_compartida_t;

_Static_assert(sizeof(memoria_compartida_t) <= COMPARTIDA_TAMANO, "la memoria compartida no entra en SHMEM");

#define COMPARTIDA ((memoria_compartida_t *)COMPARTIDA_DIRECCION)

#endif /* COMPARTIDA_H */
