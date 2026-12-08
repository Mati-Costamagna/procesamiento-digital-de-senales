"""Codificador bits <-> símbolos: SF bits por símbolo, el primero es el MSB.

Igual que el trabajo previo: sin header, CRC, Hamming, whitening,
interleaving ni Gray (alcance del anteproyecto, sección 2.3).
"""
import numpy as np
import pytest

from encoder import bits_a_texto, codificar, decodificar, texto_a_bits


@pytest.mark.parametrize("sf", [7, 8])
def test_ida_y_vuelta_bits_simbolos_bits(sf, rng):
    bits = rng.integers(0, 2, 40 * sf)

    simbolos = codificar(bits, sf)

    assert simbolos.shape == (40,)
    assert simbolos.min() >= 0 and simbolos.max() < 2**sf
    np.testing.assert_array_equal(decodificar(simbolos, sf), bits)


def test_el_primer_bit_de_cada_bloque_es_el_mas_significativo():
    bits = [1, 0, 0, 0, 0, 0, 1,
            0, 0, 0, 0, 0, 0, 1]

    np.testing.assert_array_equal(codificar(bits, 7), [65, 1])
    np.testing.assert_array_equal(decodificar([65, 1], 7), bits)


def test_rechaza_una_cantidad_de_bits_que_no_es_multiplo_de_sf():
    with pytest.raises(ValueError):
        codificar(np.ones(10, dtype=int), 7)


def test_rechaza_bits_que_no_son_cero_o_uno():
    with pytest.raises(ValueError):
        codificar([0, 1, 2, 0, 0, 0, 0], 7)


def test_rechaza_simbolos_fuera_de_rango():
    with pytest.raises(ValueError):
        decodificar([128], 7)
    with pytest.raises(ValueError):
        decodificar([-1], 7)


def test_cada_caracter_ascii_ocupa_sf_bits_y_es_un_simbolo():
    # Igual que ascii_a_bits del trabajo previo: con SF = 7 el símbolo de cada
    # carácter es su código ASCII ("Hola Mundo" del criterio de #17).
    bits = texto_a_bits("Hola Mundo", 7)

    assert bits.size == 10 * 7
    np.testing.assert_array_equal(codificar(bits, 7), [ord(c) for c in "Hola Mundo"])
    assert bits_a_texto(bits, 7) == "Hola Mundo"


def test_rechaza_caracteres_que_no_entran_en_sf_bits():
    with pytest.raises(ValueError):
        texto_a_bits("ñ", 7)        # 241 >= 2^7
