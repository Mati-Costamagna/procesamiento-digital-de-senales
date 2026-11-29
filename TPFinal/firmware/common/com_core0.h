/*
 * com_core0.h - Comunicacion del core0 con la PC a traves del core1.
 *
 * El core0 nunca espera a la UART: deja el texto en la cola de la memoria
 * compartida y sigue. El core1 (TPFinal_core1) la vacia hacia el VCOM del
 * MCU-Link (115200 8N1) y le pasa al core0 las lineas que llegan de la PC.
 *
 * Mide los tiempos con el contador de ciclos (DWT->CYCCNT) para dejarle el
 * SysTick libre a la aplicacion. Lo habilita, pero no lo pone a cero.
 */

#ifndef COM_CORE0_H
#define COM_CORE0_H

#include <stdbool.h>
#include <stdint.h>

#include "compartida.h"

/* Inicializa la memoria compartida, arranca el core1 con el MCMGR y espera
 * hasta espera_ms (maximo 20000) a que avise que la UART esta lista.
 * Devuelve true si el core1 respondio a tiempo. Hay que llamarla antes que
 * a las demas funciones. */
bool com_iniciar(uint32_t espera_ms);

/* true si hay un core1 atendiendo la UART. Puede pasar a true despues de
 * com_iniciar si el core1 tardo mas que espera_ms. */
bool com_core1_listo(void);

/* printf hacia la PC (hasta 511 caracteres por llamada). El texto queda en
 * la cola aunque el core1 todavia no haya arrancado y sale cuando arranque.
 * Si la cola esta llena espera hasta 2 s a que el core1 la vacie; si no hay
 * core1, descarta. Usa un buffer estatico: no llamarla desde interrupciones. */
void com_enviar(const char *formato, ...) __attribute__((format(printf, 1, 2)));

/* Saca la proxima linea de comando de la cola. Devuelve false si no hay. */
bool com_leer_comando(char comando[COMPARTIDA_CMD_LARGO]);

/* true, una sola vez, si llego una linea que empieza con X. */
bool com_cancelacion_pedida(void);

#endif /* COM_CORE0_H */
