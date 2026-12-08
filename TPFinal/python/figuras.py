"""Regenera las figuras de `documentacion/TPFinal/figuras/` que salen de la simulación.

    python figuras.py                  # todas
    python figuras.py resp_canales     # una sola

Reemplaza al script de la sección 7 del anteproyecto, que se perdió: cada
issue agrega acá las figuras de su bloque (#7: canales; #8: NLMS y SER).
"""
import sys
from pathlib import Path

import matplotlib
from matplotlib.figure import Figure

from channels import CANALES
from graficos import ESTILO, respuesta_de_canales

CARPETA = Path(__file__).resolve().parents[2] / "documentacion" / "TPFinal" / "figuras"


def respuesta_canales(destino=CARPETA / "resp_canales.pdf"):
    """Figura 7 del anteproyecto: |H(f)| de C1-C3 en banda base."""
    with matplotlib.rc_context(ESTILO):
        figura = Figure(figsize=(6.4, 3.0))
        respuesta_de_canales(figura.subplots(), CANALES)
        figura.savefig(destino)
    return destino


FIGURAS = {"resp_canales": respuesta_canales}


def main(nombres):
    for nombre in nombres or FIGURAS:
        print(FIGURAS[nombre]())


if __name__ == "__main__":
    main(sys.argv[1:])
