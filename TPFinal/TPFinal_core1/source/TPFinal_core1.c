/*
 * TP Final: ecualizador de canal para un transceptor LoRa (FSCM).
 * NUCLEO 1 (cm33_core1): COMUNICACION. Es la misma imagen en las dos placas:
 * la embeben TPFinal_tx y TPFinal_rx.
 *
 * El core1 no tiene FPU ni extensiones DSP, asi que no procesa nada: atiende
 * la UART del MCU-Link (LP_FLEXCOMM4, 115200 8N1) para que el core0 se
 * dedique al procesamiento. Mismo esquema que el TP4, con la memoria
 * compartida definida una sola vez en firmware/common/compartida.h.
 *
 *   PC -> UART -> core1 arma la linea -> cola de comandos -> core0
 *   PC <- UART <- core1 vacia la cola <- cola de texto    <- core0
 *
 * Si una linea empieza con X, avisa enseguida al core0 (campo cancelar), sin
 * esperar el Enter, para cortar una corrida larga.
 *
 * Pines y UART: ConfigTools (TPFinal_core1.mex -> board/). Los relojes los
 * configura el core0, que ademas arranca a este nucleo con el MCMGR.
 */

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "board.h"
#include "peripherals.h"
#include "pin_mux.h"
#include "clock_config.h"
#include "fsl_lpuart.h"
#include "mcmgr.h"
#include "compartida.h"

#define UART         LP_FLEXCOMM4_PERIPHERAL
#define UART_FIFO_TX 8U

static memoria_compartida_t *const compartida = COMPARTIDA;

static char linea_recibida[COMPARTIDA_CMD_LARGO];
static uint32_t largo_linea;
static bool linea_muy_larga;


/*******************************************************************************
 * Recepcion: bytes de la PC -> lineas de comando para el core0
 ******************************************************************************/
static void entregar_comando(void)
{
    const uint32_t escritos = compartida->cmd_escritos;
    if ((escritos - compartida->cmd_leidos) >= COMPARTIDA_CMD_CANTIDAD)
    {
        return;   /* la cola esta llena: se pierde el comando */
    }
    memcpy(compartida->cmd[escritos % COMPARTIDA_CMD_CANTIDAD], linea_recibida, COMPARTIDA_CMD_LARGO);
    __DMB();   /* la linea completa antes de avisar */
    compartida->cmd_escritos = escritos + 1U;
}

static void recibir(void)
{
    /* errores de la UART (overrun, ruido, framing): se limpian y se sigue */
    const uint32_t errores = kLPUART_RxOverrunFlag | kLPUART_NoiseErrorFlag | kLPUART_FramingErrorFlag;
    LPUART_ClearStatusFlags(UART, LPUART_GetStatusFlags(UART) & errores);

    while (LPUART_GetRxFifoCount(UART) > 0U)
    {
        const char letra = (char)LPUART_ReadByte(UART);

        if ((letra == '\r') || (letra == '\n'))
        {
            if ((largo_linea > 0U) && !linea_muy_larga)
            {
                linea_recibida[largo_linea] = '\0';
                entregar_comando();
            }
            largo_linea     = 0U;
            linea_muy_larga = false;
        }
        else if (largo_linea < (COMPARTIDA_CMD_LARGO - 1U))
        {
            if ((largo_linea == 0U) && ((letra == 'X') || (letra == 'x')))
            {
                compartida->cancelar = 1U;   /* avisar ya, sin esperar el Enter */
            }
            linea_recibida[largo_linea++] = letra;
        }
        else
        {
            linea_muy_larga = true;   /* se descarta entera */
        }
    }
}


/*******************************************************************************
 * Transmision: cola de texto del core0 -> UART, sin bloquear
 ******************************************************************************/
static void transmitir(void)
{
    const uint32_t leidos     = compartida->tx_leidos;
    const uint32_t pendientes = compartida->tx_escritos - leidos;
    uint32_t lugar            = UART_FIFO_TX - LPUART_GetTxFifoCount(UART);
    uint32_t mandados         = 0U;

    __DMB();   /* leer el contador antes que los datos */
    while ((mandados < pendientes) && (lugar > 0U))
    {
        LPUART_WriteByte(UART, (uint8_t)compartida->tx[(leidos + mandados) % COMPARTIDA_TX_TAMANO]);
        mandados++;
        lugar--;
    }
    if (mandados > 0U)
    {
        __DMB();   /* terminar de leer antes de devolverle el lugar al core0 */
        compartida->tx_leidos = leidos + mandados;
    }
}


/*******************************************************************************
 * main
 ******************************************************************************/
int main(void)
{
    uint32_t direccion = 0U;

    /* Como el ejemplo multicore hello_world del SDK: el core1 no toca los
     * relojes, solo actualiza SystemCoreClock. */
    BOARD_InitBootPins();   /* P1_8 = RX, P1_9 = TX (FC4) */
    SystemCoreClock = CLOCK_GetCoreSysClkFreq();

    /* MCMGR: avisa al core0 que arranco y recibe la direccion de la memoria
     * compartida, que tiene que ser la de compartida.h */
    MCMGR_Init();
    while (MCMGR_GetStartupData(kMCMGR_Core0, &direccion) != kStatus_MCMGR_Success)
    {
    }
    if (direccion != COMPARTIDA_DIRECCION)
    {
        while (1)
        {
            /* core0 y core1 compilados con distinto compartida.h: el core0
             * lo detecta porque core1_listo nunca se pone en 1 */
        }
    }
    while (compartida->magico != COMPARTIDA_MAGICO)
    {
        /* el core0 la inicializa antes de arrancarnos */
    }

    BOARD_InitBootPeripherals();   /* LP_FLEXCOMM4 como LPUART */

    const char *saludo = "\r\n#TPFinal core1: UART lista (115200 8N1)\r\n";
    LPUART_WriteBlocking(UART, (const uint8_t *)saludo, strlen(saludo));
    compartida->core1_listo = 1U;

    while (1)
    {
        recibir();
        transmitir();
    }
}
