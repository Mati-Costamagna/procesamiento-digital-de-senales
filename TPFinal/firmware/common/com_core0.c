/*
 * com_core0.c - Comunicacion del core0 con la PC a traves del core1.
 * Ver com_core0.h y compartida.h.
 */

#include "com_core0.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "fsl_device_registers.h"
#include "mcmgr.h"

#define ESPERA_COLA_MS 2000U

static memoria_compartida_t *const compartida = COMPARTIDA;
static char linea[512];   /* buffer para armar el texto de com_enviar */


/*******************************************************************************
 * Tiempo: contador de ciclos
 ******************************************************************************/
static void contador_habilitar(void)
{
    DCB->DEMCR |= DCB_DEMCR_TRCENA_Msk;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

/* Funciona aunque CYCCNT de la vuelta, mientras la espera dure menos de
 * 2^32 ciclos (28 s a 150 MHz). */
static bool vencido(uint32_t inicio, uint32_t espera_ms)
{
    const uint32_t ciclos_por_ms = SystemCoreClock / 1000U;
    return (DWT->CYCCNT - inicio) >= (espera_ms * ciclos_por_ms);
}


/*******************************************************************************
 * Arranque del core1
 ******************************************************************************/
bool com_iniciar(uint32_t espera_ms)
{
    contador_habilitar();

    memset(compartida, 0, sizeof(memoria_compartida_t));
    __DMB();
    compartida->magico = COMPARTIDA_MAGICO;

    MCMGR_Init();
    (void)MCMGR_StartCore(kMCMGR_Core1, (void *)CORE1_DIRECCION, COMPARTIDA_DIRECCION, kMCMGR_Start_Asynchronous);

    const uint32_t inicio = DWT->CYCCNT;
    while ((compartida->core1_listo == 0U) && !vencido(inicio, espera_ms))
    {
    }
    return com_core1_listo();
}

bool com_core1_listo(void)
{
    return compartida->core1_listo != 0U;
}


/*******************************************************************************
 * Cola de texto hacia el core1
 ******************************************************************************/
/* Si el core1 todavia no arranco, el texto queda en la cola y sale cuando
 * arranque: asi no se pierde el saludo si el core1 tarda (por ejemplo, con
 * el depurador). Solo se descarta si la cola esta llena y nadie la vacia. */
static void poner_en_cola(const char *texto, uint32_t largo)
{
    if (largo > COMPARTIDA_TX_TAMANO)
    {
        return;
    }

    const uint32_t inicio = DWT->CYCCNT;
    while ((COMPARTIDA_TX_TAMANO - (compartida->tx_escritos - compartida->tx_leidos)) < largo)
    {
        if (!com_core1_listo() || vencido(inicio, ESPERA_COLA_MS))
        {
            return;   /* nadie vacia la cola: se descarta el texto */
        }
    }

    const uint32_t posicion = compartida->tx_escritos;
    for (uint32_t i = 0U; i < largo; i++)
    {
        compartida->tx[(posicion + i) % COMPARTIDA_TX_TAMANO] = texto[i];
    }
    __DMB();   /* los datos tienen que estar escritos antes de avisar */
    compartida->tx_escritos = posicion + largo;
}

void com_enviar(const char *formato, ...)
{
    va_list args;
    va_start(args, formato);
    const int largo = vsnprintf(linea, sizeof(linea), formato, args);
    va_end(args);

    if (largo > 0)
    {
        /* si no entro, vsnprintf devuelve el largo que hubiera tenido */
        const uint32_t escritos = ((uint32_t)largo < sizeof(linea)) ? (uint32_t)largo : (uint32_t)(sizeof(linea) - 1U);
        poner_en_cola(linea, escritos);
    }
}


/*******************************************************************************
 * Cola de comandos desde el core1
 ******************************************************************************/
bool com_leer_comando(char comando[COMPARTIDA_CMD_LARGO])
{
    const uint32_t leidos = compartida->cmd_leidos;
    if (leidos == compartida->cmd_escritos)
    {
        return false;
    }
    __DMB();   /* leer el contador antes que los datos */
    memcpy(comando, compartida->cmd[leidos % COMPARTIDA_CMD_CANTIDAD], COMPARTIDA_CMD_LARGO);
    comando[COMPARTIDA_CMD_LARGO - 1U] = '\0';
    __DMB();   /* terminar de copiar antes de devolverle el lugar al core1 */
    compartida->cmd_leidos = leidos + 1U;
    return true;
}

bool com_cancelacion_pedida(void)
{
    if (compartida->cancelar != 0U)
    {
        compartida->cancelar = 0U;
        return true;
    }
    return false;
}
