# Mediciones

Datos crudos de las campañas, en CSV o JSON. Las figuras del informe se generan desde estos archivos, nunca a mano.

| Carpeta | Contenido |
|---|---|
| `sim/` | Resultados de la simulación en Python (curvas SER/BER, curvas de aprendizaje). |
| `lab/` | Mediciones sobre las placas (loopbacks, enlace SPI, enlace analógico). |

Cada archivo indica en su nombre o en su encabezado la fecha, el enlace, el canal, el ecualizador y el formato numérico.
