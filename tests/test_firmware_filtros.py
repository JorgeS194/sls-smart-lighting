"""Pruebas de firmware/filtros.py y de su efecto sobre logica.py (sin hardware).

Verifica la robustez ante lecturas reales del HC-SR04: valores falsos aislados,
pérdidas de eco y lecturas fuera de rango. Ajustar el número de RF/RNF que
corresponda en la matriz de verificación del informe.

    python -m unittest tests.test_firmware_filtros -v
"""
import random
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

FIRMWARE = Path(__file__).resolve().parents[1] / "firmware"
sys.path.insert(0, str(FIRMWARE))

import filtros   # noqa: E402
import logica    # noqa: E402

CICLO_MS = 130   # ~100 ms de pausa + medición


def contar_eventos(lecturas, filtro=None):
    """Pasa las lecturas por (opcional) filtro y por logica.py; cuenta los eventos."""
    reloj = {"ms": 0}
    zona = {"nombre": "H1", "presencia": False, "luz": False,
            "ultima": 0, "modo": "auto", "manual": False}
    eventos = []
    with patch.object(time, "ticks_ms", lambda: reloj["ms"], create=True), \
         patch.object(time, "ticks_diff", lambda a, b: a - b, create=True):
        for cm in lecturas:
            reloj["ms"] += CICLO_MS
            if filtro is not None:
                cm = filtro.agregar(cm)
            presente = logica.hay_presencia_distancia(cm)
            eventos += logica.evaluar_zona_presencia(zona, presente, reloj["ms"])
    return eventos


def filtro_real():
    return filtros.FiltroDistancia(ventana=5, min_validas=2, minimo=2, maximo=400)


class PruebasMediana(unittest.TestCase):
    def test_impar_y_par(self):
        self.assertEqual(filtros.mediana([9, 1, 5]), 5)
        self.assertEqual(filtros.mediana([4, 1, 3, 2]), 2.5)


class PruebasFiltroDistancia(unittest.TestCase):
    def test_valor_falso_aislado_no_mueve_la_mediana(self):
        f = filtro_real()
        salida = [f.agregar(x) for x in (250, 250, 40, 250, 250)]
        self.assertEqual(salida[-1], 250)

    def test_perdida_aislada_de_eco_no_borra_el_dato(self):
        f = filtro_real()
        salida = [f.agregar(x) for x in (60, 61, None, 60, 59)]
        self.assertIsNotNone(salida[-1])

    def test_fuera_de_rango_se_descarta(self):
        f = filtro_real()
        salida = [f.agregar(x) for x in (0.5, 1.0, 450, 600, 700)]
        self.assertIsNone(salida[-1])

    def test_sin_suficientes_validas_devuelve_none(self):
        f = filtro_real()
        self.assertIsNone(f.agregar(60))          # solo 1 válida (< min_validas=2)
        self.assertEqual(f.agregar(62), 61)       # ya hay 2

    def test_ventana_1_equivale_a_lectura_cruda_en_wokwi(self):
        f = filtros.FiltroDistancia(ventana=1, min_validas=1, minimo=2, maximo=400)
        for cm in (50.0, None, 99.0, 150.0, 2.0, 400.0):
            self.assertEqual(f.agregar(cm), cm)


class PruebasEscenariosRuidosos(unittest.TestCase):
    N = 1500   # ~3 minutos

    def test_persona_quieta_con_20_por_ciento_sin_eco(self):
        rnd = random.Random(1)
        lecturas = [None if rnd.random() < .20 else rnd.gauss(60, 2) for _ in range(self.N)]
        crudo = contar_eventos(lecturas)
        limpio = contar_eventos(lecturas, filtro_real())
        self.assertGreater(len(crudo), 400)             # sin filtro: ráfagas de eventos
        self.assertLess(len(limpio), len(crudo) // 10)  # con filtro: >10 veces menos
        self.assertEqual(limpio.count("LUZ_ENCENDIDA"), 1)

    def test_cuarto_vacio_con_lecturas_falsas(self):
        rnd = random.Random(1)

        def vacio():
            r = rnd.random()
            if r < .01:
                return rnd.uniform(0, 1.5)     # glitch por debajo del mínimo del sensor
            if r < .04:
                return rnd.uniform(10, 90)     # eco falso corto
            return rnd.gauss(250, 2)           # pared lejana

        lecturas = [vacio() for _ in range(self.N)]
        crudo = contar_eventos(lecturas)
        limpio = contar_eventos(lecturas, filtro_real())
        self.assertGreater(crudo.count("LUZ_ENCENDIDA"), 5)   # luz fantasma sin filtro
        self.assertLessEqual(limpio.count("LUZ_ENCENDIDA"), 2)


if __name__ == "__main__":
    unittest.main()
