"""Pruebas del procesamiento local del PIR (Sala): calentamiento y confirmación.

Ejecuta el main.py REAL con el ESP32 simulado de prueba_main.py; la prueba
controla el nivel del PIR en cada vuelta (100 ms) y la interrupción se dispara
en cada flanco de subida, como en Wokwi. Revisa la consola, los eventos del
historial con su tiempo, el LED rojo (Q7) y el valor de "pir" que se publica.

    python -m unittest tests.test_firmware_pir -v
"""
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

CARPETA = Path(__file__).resolve().parent
FIRMWARE = CARPETA.parent / "firmware"
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(FIRMWARE))

import filtros       # noqa: E402
import prueba_main   # noqa: E402

PAUSA_MS = 100


def ms(ciclo):
    """Tiempo simulado durante la vuelta 'ciclo' (60 ms de arranque + 100 ms por vuelta)."""
    return 60 + (ciclo - 1) * PAUSA_MS


def tramos(*intervalos):
    """Nivel del PIR: 1 dentro de algún intervalo [inicio, fin), 0 fuera."""
    return lambda ciclo: int(any(a <= ciclo < b for a, b in intervalos))


def correr(pir, calentamiento_s=0, confirmar_ms=0, ciclos=260, debug=False):
    """Ejecuta main.py con los valores de PIR indicados (los demás, los de Wokwi).
    Además de lo que devuelve, deja en correr.debug las líneas "[DEBUG] PIR" y en
    correr.encolados los eventos de la Sala que se enviarían por MQTT."""
    prefijo = (
        "import config\n"
        "config.PIR_CALENTAMIENTO_S = {}\n"
        "config.PIR_CONFIRMAR_MS = {}\n"
        "config.DEBUG_SENSORES = {}\n"
        "import red\n"
        "_pir_publicado = []\n"
        "_encolados = []\n"
        "red.muestrear = lambda pir, *a, **k: _pir_publicado.append(pir)\n"
        "red.encolar = lambda zona, evento, *a, **k: _encolados.append((zona, evento))\n"
    ).format(calentamiento_s, confirmar_ms, debug)
    fuente = prefijo + (FIRMWARE / "main.py").read_text(encoding="utf-8")
    salida, ns = prueba_main.ejecutar(fuente, "main.py", pir=pir, ciclos=ciclos)
    sala = [(t, e) for t, zona, e, _ in ns["historial"].eventos() if zona == "SALA"]
    bit = ns["config"].BIT_SALA
    rojo = [bool(byte >> bit & 1) for byte in ns["_leds"]]   # rojo[c]: al terminar la vuelta c
    lineas = [l for l in salida.splitlines() if l.startswith("[SALA]")]
    correr.debug = [l for l in salida.splitlines() if l.startswith("[DEBUG] PIR")]
    correr.encolados = [e for zona, e in ns["_encolados"] if zona == "SALA"]
    return sala, rojo, lineas, ns["_pir_publicado"]           # publicado[c - 1]: vuelta c


def eventos(sala):
    return [e for _, e in sala]


class ValoresPorEntorno(unittest.TestCase):
    """Hardware real: 30 s de calentamiento y 300 ms de confirmación; Wokwi: 0 y 0."""

    def cargar(self, entorno):
        fuente = (FIRMWARE / "config.py").read_text(encoding="utf-8")
        self.assertIn('ENTORNO = "wokwi"', fuente)
        modulo = types.ModuleType("config_" + entorno)
        exec(fuente.replace('ENTORNO = "wokwi"', 'ENTORNO = "{}"'.format(entorno), 1),
             modulo.__dict__)
        return modulo

    def test_real(self):
        c = self.cargar("real")
        self.assertEqual((c.PIR_CALENTAMIENTO_S, c.PIR_CONFIRMAR_MS), (30, 300))

    def test_wokwi(self):
        c = self.cargar("wokwi")
        self.assertEqual((c.PIR_CALENTAMIENTO_S, c.PIR_CONFIRMAR_MS), (0, 0))


class PruebasConfirmacionNivel(unittest.TestCase):
    def setUp(self):
        parche = patch.object(time, "ticks_diff", lambda a, b: a - b, create=True)
        parche.start()
        self.addCleanup(parche.stop)

    def test_cero_devuelve_el_nivel_tal_cual(self):
        c = filtros.ConfirmacionNivel(0)
        self.assertEqual([c.actualizar(n, t) for t, n in enumerate([0, 1, 0, 1, 1])],
                         [False, True, False, True, True])

    def test_exige_el_tiempo_minimo_seguido_en_alto(self):
        c = filtros.ConfirmacionNivel(300)
        salida = [c.actualizar(True, t) for t in (0, 100, 200, 300, 400)]
        self.assertEqual(salida, [False, False, False, True, True])

    def test_si_el_nivel_baja_el_conteo_empieza_de_nuevo(self):
        c = filtros.ConfirmacionNivel(300)
        entrada = [(0, 1), (100, 1), (200, 1), (250, 0), (300, 1), (500, 1), (600, 1)]
        self.assertEqual([c.actualizar(n, t) for t, n in entrada],
                         [False, False, False, False, False, False, True])


class ComoHoyEnWokwi(unittest.TestCase):
    """Valores de Wokwi (0 y 0): el PIR se comporta igual que antes de este PR."""

    def test_movimiento_enciende_al_instante_y_apaga_tras_tiempo_apagado(self):
        sala, rojo, lineas, publicado = correr(tramos((20, 50)))
        self.assertEqual(eventos(sala),
                         ["IRQ_PIR", "PRESENCIA", "LUZ_ENCENDIDA", "SIN_PRESENCIA", "LUZ_APAGADA"])
        self.assertEqual(sala[2][0], ms(20))
        self.assertTrue(all(rojo[20:50]))
        self.assertFalse(any(rojo[:20]))
        self.assertTrue(all(publicado[19:49]))
        self.assertNotIn("[SALA] PIR listo", lineas)

    def test_pulso_corto_sigue_contando_sin_confirmacion(self):
        sala, _, _, _ = correr(tramos((20, 21)))
        self.assertIn("PRESENCIA", eventos(sala))


class Calentamiento(unittest.TestCase):
    """PIR_CALENTAMIENTO_S = 10: movimiento a los 2 s se ignora; a los 15 s, enciende."""

    @classmethod
    def setUpClass(cls):
        cls.sala, cls.rojo, cls.lineas, cls.publicado = correr(
            tramos((20, 50), (150, 180)), calentamiento_s=10)

    def test_avisa_inicio_y_fin_del_calentamiento(self):
        self.assertEqual(self.lineas[0], "[SALA] PIR calentando 10 s (se ignora su señal)")
        self.assertIn("[SALA] PIR listo", self.lineas)

    def test_durante_el_calentamiento_no_hay_eventos_ni_luz(self):
        self.assertTrue(all(t >= ms(150) for t, _ in self.sala))
        self.assertFalse(any(self.rojo[:150]))
        self.assertFalse(any(self.publicado[:149]))   # pir publicado = 0 aunque el nivel esté en 1

    def test_despues_del_calentamiento_funciona_normal(self):
        self.assertEqual(eventos(self.sala)[:3], ["IRQ_PIR", "PRESENCIA", "LUZ_ENCENDIDA"])
        self.assertEqual(self.sala[0], (ms(150), "IRQ_PIR"))
        self.assertTrue(all(self.rojo[150:180]))


class Confirmacion(unittest.TestCase):
    """PIR_CONFIRMAR_MS = 300: un pulso de 100 ms no enciende, no se registra en el
    historial ni se publica; un nivel sostenido enciende y su interrupción se registra
    en el momento en que se confirma."""

    @classmethod
    def setUpClass(cls):
        cls.sala, cls.rojo, cls.lineas, cls.publicado = correr(
            tramos((20, 21), (60, 90)), confirmar_ms=300)
        cls.encolados = correr.encolados
        cls.debug = correr.debug

    def test_pulso_corto_no_enciende_ni_se_registra(self):
        self.assertEqual([e for t, e in self.sala if t < ms(60)], [])
        self.assertFalse(any(self.rojo[:60]))
        self.assertFalse(any(self.publicado[:59]))
        self.assertNotIn("[SALA] Interrupcion de hardware del PIR (IRQ #1)", self.lineas)

    def test_pulso_corto_no_se_publica_por_mqtt(self):
        self.assertEqual(self.encolados.count("IRQ_PIR"), 1)   # solo la confirmada

    def test_nivel_sostenido_enciende_a_los_300_ms_y_registra_la_irq(self):
        # 60, 61, 62, 63: 300 ms en alto. La IRQ #1 fue el pulso descartado.
        self.assertEqual(self.sala[:3], [(ms(63), "IRQ_PIR"), (ms(63), "PRESENCIA"),
                                         (ms(63), "LUZ_ENCENDIDA")])
        self.assertIn("[SALA] Interrupcion de hardware del PIR (IRQ #2)", self.lineas)
        self.assertTrue(all(self.rojo[63:90]))
        self.assertFalse(any(self.rojo[:63]))
        self.assertEqual(self.publicado[59:63], [False, False, False, True])

    def test_sin_debug_no_se_imprime_el_descarte(self):
        self.assertEqual(self.debug, [])


class DescartesConDebug(unittest.TestCase):
    """Con DEBUG_SENSORES, cada pulso no confirmado se imprime con el total acumulado."""

    def test_imprime_cada_descarte(self):
        sala, _, _, _ = correr(tramos((20, 21), (40, 42), (60, 90)), confirmar_ms=300, debug=True)
        self.assertEqual(correr.debug, [
            "[DEBUG] PIR: pulso no confirmado descartado (total 1)",
            "[DEBUG] PIR: pulso no confirmado descartado (total 2)",
        ])
        self.assertEqual(eventos(sala).count("IRQ_PIR"), 1)


class SinConfirmacionTodoIgual(unittest.TestCase):
    """Con PIR_CONFIRMAR_MS = 0 (Wokwi), cada interrupción se registra y publica como antes."""

    def test_cada_interrupcion_se_registra_y_publica(self):
        sala, _, lineas, _ = correr(tramos((20, 21), (40, 42), (60, 90)))
        self.assertEqual(eventos(sala).count("IRQ_PIR"), 3)
        self.assertEqual(correr.encolados.count("IRQ_PIR"), 3)
        self.assertEqual(sala[0], (ms(20), "IRQ_PIR"))
        self.assertIn("[SALA] Interrupcion de hardware del PIR (IRQ #3)", lineas)


if __name__ == "__main__":
    unittest.main()
