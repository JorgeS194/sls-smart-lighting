"""Reproduce en CPython los pasos manuales de Wokwi del HC-SR04 (Habitación 1).

Ejecuta el main.py REAL con el ESP32 simulado de prueba_main.py; la prueba
controla la distancia en cada vuelta (100 ms) igual que el deslizador de Wokwi:

    1. 300 cm  -> sin presencia, LED verde apagado.
    2. 50 cm   -> "Presencia detectada" y LED verde encendido en menos de 1 s.
    3. 300 cm  -> "Sin presencia" en menos de 1 s y el LED se apaga
                  TIEMPO_APAGADO segundos después.
    4. Ida y vuelta rápida a 50 cm (2 vueltas = 0,2 s) -> no pasa nada.

Revisa los mensajes de consola, los eventos del historial (con su tiempo) y el
bit del LED verde (Q6) en el 74HC595. No reemplaza la prueba visual en Wokwi.

    python -m unittest tests.test_firmware_pasos_wokwi -v
"""
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))

import prueba_main   # noqa: E402

FIRMWARE = CARPETA.parent / "firmware"
PAUSA_MS = 100            # PAUSA_CICLO_MS de config.py: una vuelta del ciclo principal
UN_SEGUNDO = 1000

# Vuelta (ciclo) en que empieza cada paso.
PASO_50_CM = 30           # 3 s a 300 cm
PASO_300_CM = 80          # 5 s a 50 cm
PASO_RAPIDO = 200         # 12 s a 300 cm (incluye el apagado)
FIN = 260


def escenario(vueltas_rapidas):
    def distancia(ciclo):
        if PASO_50_CM <= ciclo < PASO_300_CM:
            return 50.0
        if PASO_RAPIDO <= ciclo < PASO_RAPIDO + vueltas_rapidas:
            return 50.0
        return 300.0
    return distancia


def correr(vueltas_rapidas=2):
    fuente = (FIRMWARE / "main.py").read_text(encoding="utf-8")
    salida, ns = prueba_main.ejecutar(fuente, "main.py", distancia_cm=escenario(vueltas_rapidas),
                                      ciclos=FIN)
    hab1 = [(t, e) for t, zona, e, _ in ns["historial"].eventos() if zona == "HABITACION 1"]
    bit = ns["config"].BIT_HAB1
    # verde[c]: LED al terminar la vuelta c (ns["_leds"][0] es la pausa de arranque).
    verde = [bool(byte >> bit & 1) for byte in ns["_leds"]]
    lineas = [l for l in salida.splitlines() if l.startswith("[HABITACION 1]")]
    return hab1, verde, lineas, ns["config"]


def ms(ciclo):
    """Tiempo simulado durante la vuelta 'ciclo' (60 ms de arranque + 100 ms por vuelta)."""
    return 60 + (ciclo - 1) * PAUSA_MS


def vuelta(t):
    """Vuelta en la que ocurrió un evento registrado en el tiempo t."""
    return (t - 60) // PAUSA_MS + 1


class PasosManualesWokwi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hab1, cls.verde, cls.lineas, cls.config = correr()
        cls.tiempos = {}
        for t, evento in cls.hab1:
            cls.tiempos.setdefault(evento, []).append(t)

    def test_consola_muestra_los_mensajes_en_orden(self):
        self.assertEqual(self.lineas, [
            "[HABITACION 1] Presencia detectada (a 49 cm)",
            "[HABITACION 1] Luz ENCENDIDA",
            "[HABITACION 1] Sin presencia",
            "[HABITACION 1] Luz APAGADA",
        ])

    def test_paso_1_300_cm_sin_presencia(self):
        self.assertFalse(any(self.verde[:PASO_50_CM]))
        self.assertTrue(all(t >= ms(PASO_50_CM) for t, _ in self.hab1))

    def test_paso_2_50_cm_enciende_en_menos_de_1_s(self):
        (encendido,) = self.tiempos["LUZ_ENCENDIDA"]
        self.assertEqual(self.tiempos["PRESENCIA"], [encendido])
        self.assertLess(encendido - ms(PASO_50_CM), UN_SEGUNDO)
        self.assertTrue(all(self.verde[vuelta(encendido):PASO_300_CM]))

    def test_paso_3_300_cm_apaga_tras_tiempo_apagado(self):
        (sin_presencia,) = self.tiempos["SIN_PRESENCIA"]
        (apagado,) = self.tiempos["LUZ_APAGADA"]
        self.assertLess(sin_presencia - ms(PASO_300_CM), UN_SEGUNDO)
        # El temporizador cuenta desde la última vuelta con presencia, una vuelta antes
        # de SIN_PRESENCIA: la diferencia queda dentro de una vuelta de TIEMPO_APAGADO.
        espera = apagado - sin_presencia
        self.assertGreaterEqual(espera, self.config.TIEMPO_APAGADO * 1000 - PAUSA_MS)
        self.assertLessEqual(espera, self.config.TIEMPO_APAGADO * 1000)
        self.assertTrue(all(self.verde[PASO_300_CM:vuelta(apagado)]))
        self.assertFalse(any(self.verde[vuelta(apagado):PASO_RAPIDO]))

    def test_paso_4_ida_y_vuelta_rapida_no_hace_nada(self):
        self.assertTrue(all(t < ms(PASO_RAPIDO) for t, _ in self.hab1))
        self.assertFalse(any(self.verde[PASO_RAPIDO:]))


class LimiteDeLaIdaYVuelta(unittest.TestCase):
    """Con ventana 5, mínimo 2 y 3 confirmaciones, 3 vueltas seguidas a 50 cm (0,3 s)
    ya mueven la mediana el tiempo suficiente para encender: lo que se ignora es una
    ida y vuelta de hasta 2 vueltas. Sirve de referencia para la prueba manual."""

    def test_dos_vueltas_se_ignoran_y_tres_encienden(self):
        self.assertEqual(correr(vueltas_rapidas=2)[0][-1][1], "LUZ_APAGADA")
        eventos = [e for t, e in correr(vueltas_rapidas=3)[0] if t >= ms(PASO_RAPIDO)]
        self.assertEqual(eventos[:2], ["PRESENCIA", "LUZ_ENCENDIDA"])


if __name__ == "__main__":
    unittest.main()
