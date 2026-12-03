"""La Habitación 2 (LDR) enciende y apaga dos LEDs juntos: Q5 (azul) y Q4 (amarillo).

Ejecuta el main.py REAL con el ESP32 simulado de prueba_main.py; la prueba controla
el ADC del LDR en cada vuelta (100 ms) y entrega órdenes del dashboard como si
llegaran por MQTT. Revisa el byte del 74HC595 después de cada vuelta.

    python -m unittest tests.test_firmware_ldr_dos_leds -v
"""
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
FIRMWARE = CARPETA.parent / "firmware"
sys.path.insert(0, str(CARPETA))

import prueba_main   # noqa: E402

CLARO, OSCURO = 500, 3000
Q5, Q4 = 5, 4
SIN_USO = 0b1111   # Q0-Q3


def ms(ciclo):
    """Tiempo simulado durante la vuelta 'ciclo' (60 ms de arranque + 100 ms por vuelta)."""
    return 60 + (ciclo - 1) * 100


def correr(ldr, ordenes=(), ciclos=200):
    """ordenes: (ciclo, accion) que el dashboard envía para HABITACION_2."""
    lista = [(ms(c), {"id": "o{}".format(i), "zona": "HABITACION_2", "accion": a})
             for i, (c, a) in enumerate(ordenes)]
    prefijo = (
        "import red, time\n"
        "_ordenes = {!r}\n"
        "def _tomar_orden():\n"
        "    if _ordenes and time.ticks_ms() >= _ordenes[0][0]:\n"
        "        return _ordenes.pop(0)[1]\n"
        "    return None\n"
        "red.tomar_orden = _tomar_orden\n"
    ).format(lista)
    fuente = prefijo + (FIRMWARE / "main.py").read_text(encoding="utf-8")
    _, ns = prueba_main.ejecutar(fuente, "main.py", ldr=ldr, ciclos=ciclos)
    return ns["_leds"], ns   # _leds[c]: byte del 74HC595 al terminar la vuelta c


def bit(byte, n):
    return bool(byte >> n & 1)


class Configuracion(unittest.TestCase):
    def test_habitacion_2_tiene_q5_y_q4(self):
        _, ns = correr(lambda c: CLARO, ciclos=5)
        self.assertEqual(ns["config"].BIT_HAB2, Q5)
        self.assertEqual(ns["config"].BIT_HAB2_EXTRA, Q4)
        self.assertEqual(ns["zonas"].hab2["bit"], Q5)
        self.assertEqual(ns["zonas"].hab2["bits_extra"], (Q4,))


class Automatico(unittest.TestCase):
    """Oscuro de la vuelta 30 a la 79; con 1 s de confirmación cambia en la 40 y en la 90."""

    @classmethod
    def setUpClass(cls):
        cls.leds, cls.ns = correr(lambda c: OSCURO if 30 <= c < 80 else CLARO, ciclos=120)

    def test_al_oscurecer_se_encienden_q5_y_q4(self):
        self.assertTrue(all(bit(b, Q5) and bit(b, Q4) for b in self.leds[40:90]))

    def test_al_aclarar_se_apagan_los_dos(self):
        self.assertFalse(any(bit(b, Q5) or bit(b, Q4) for b in self.leds[:40]))
        self.assertFalse(any(bit(b, Q5) or bit(b, Q4) for b in self.leds[90:]))

    def test_q5_y_q4_siempre_juntos_y_el_resto_apagado(self):
        self.assertTrue(all(bit(b, Q5) == bit(b, Q4) for b in self.leds))
        self.assertTrue(all(b & SIN_USO == 0 for b in self.leds))

    def test_un_solo_evento_por_cambio(self):
        eventos = [e for _, z, e, _ in self.ns["historial"].eventos() if z == "HABITACION 2"]
        self.assertEqual(eventos, ["OSCURIDAD", "LUZ_ENCENDIDA", "LUZ_SUFICIENTE", "LUZ_APAGADA"])


class ControlManual(unittest.TestCase):
    """Órdenes del dashboard para HABITACION_2: encender, apagar y volver a automático."""

    @classmethod
    def setUpClass(cls):
        # Claro hasta la vuelta 120; oscuro después (para ver el modo automático).
        cls.leds, cls.ns = correr(lambda c: OSCURO if c >= 120 else CLARO,
                                  ordenes=[(30, "encender"), (60, "apagar"), (90, "auto")],
                                  ciclos=160)

    def test_encender_enciende_los_dos(self):
        self.assertFalse(any(bit(b, Q5) or bit(b, Q4) for b in self.leds[:30]))
        self.assertTrue(all(bit(b, Q5) and bit(b, Q4) for b in self.leds[30:60]))

    def test_apagar_apaga_los_dos(self):
        self.assertFalse(any(bit(b, Q5) or bit(b, Q4) for b in self.leds[60:130]))

    def test_automatico_vuelve_a_seguir_al_ldr_con_los_dos(self):
        self.assertTrue(all(bit(b, Q5) and bit(b, Q4) for b in self.leds[130:]))
        self.assertEqual(self.ns["zonas"].hab2["modo"], "auto")

    def test_q5_y_q4_siempre_juntos_y_el_resto_apagado(self):
        self.assertTrue(all(bit(b, Q5) == bit(b, Q4) for b in self.leds))
        self.assertTrue(all(b & SIN_USO == 0 for b in self.leds))


if __name__ == "__main__":
    unittest.main()
