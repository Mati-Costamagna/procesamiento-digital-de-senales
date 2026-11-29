/*
 * TP Final: ecualizador de canal para un transceptor LoRa (FSCM).
 * PLACA 2 (RX), NUCLEO 0 (cm33_core0): PROCESAMIENTO.
 *
 * Esqueleto (issue #3): arranca el core1 (proyecto TPFinal_core1), que
 * atiende la UART del MCU-Link, y responde comandos basicos por el VCOM
 * (115200 8N1). La cadena de recepcion (ADC, DDC, sincronizacion,
 * ecualizador y demodulador) se agrega en las issues siguientes.
 *
 * Pines y relojes: ConfigTools (TPFinal_rx.mex -> board/). Los perifericos de
 * ConfigTools siguen siendo los heredados del TP4 (CTIMER0 a 8 kHz, ADC0 con
 * interrupcion, DAC0/DAC1, botones): por eso todavia NO se llama a
 * BOARD_InitBootPeripherals(). Se reconfiguran en las issues #27 y #28.
 *
 * LED azul: parpadea si el core1 respondio; queda fijo si no arranco.
 */

#include <stdbool.h>
#include <stdint.h>

#include "board.h"
#include "pin_mux.h"
#include "clock_config.h"
#include "fsl_gpio.h"
#include "com_core0.h"
#include "lora_params.h"

#define PLACA           "RX"
#define ESPERA_CORE1_MS 1000U
#define PARPADEO_MS     250U
#define LED_ENCENDIDO   0U   /* LEDs activos en bajo */
#define LED_APAGADO     1U


static void enviar_saludo(void)
{
    com_enviar("\r\n#TPFinal " PLACA " core0: listo\r\n");
    com_enviar("#CFG,placa=" PLACA ",SF=%u,M=%u,BW=%u,OS=%u,fs=%u,fs_conv=%u,fIF=%u,L=%u,mu=%.3f\r\n", LORA_SF,
               LORA_M, LORA_BW_HZ, LORA_OS, LORA_FS_HZ, CONV_FS_HZ, CONV_FIF_HZ, EQ_L, (double)EQ_MU);
    com_enviar("# ? ayuda y configuracion | P ping\r\n");
}

static void ejecutar_comando(const char *comando)
{
    switch (comando[0])
    {
        case '?':
            enviar_saludo();
            break;
        case 'P':
        case 'p':
            com_enviar("PONG," PLACA "\r\n");
            break;
        default:
            com_enviar("#ERR,comando desconocido: %s\r\n", comando);
            break;
    }
}


int main(void)
{
    BOARD_InitBootPins();
    BOARD_InitBootClocks();

    /* Si el core1 tarda mas que ESPERA_CORE1_MS, el saludo queda en la cola
     * de la memoria compartida y sale cuando el core1 arranque. */
    (void)com_iniciar(ESPERA_CORE1_MS);
    enviar_saludo();

    const uint32_t ciclos_parpadeo = PARPADEO_MS * (SystemCoreClock / 1000U);
    uint32_t ultimo_parpadeo       = DWT->CYCCNT;

    while (1)
    {
        char comando[COMPARTIDA_CMD_LARGO];
        while (com_leer_comando(comando))
        {
            ejecutar_comando(comando);
        }

        if (!com_core1_listo())
        {
            GPIO_PinWrite(BOARD_LED_BLUE_GPIO, BOARD_LED_BLUE_GPIO_PIN, LED_ENCENDIDO);   /* fijo */
            ultimo_parpadeo = DWT->CYCCNT;
        }
        else if ((DWT->CYCCNT - ultimo_parpadeo) >= ciclos_parpadeo)
        {
            ultimo_parpadeo = DWT->CYCCNT;
            GPIO_PortToggle(BOARD_LED_BLUE_GPIO, 1UL << BOARD_LED_BLUE_GPIO_PIN);
        }
    }
}
