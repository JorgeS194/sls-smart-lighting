"""Pruebas del procesamiento local del LDR (Habitación 2): confirmación temporal,
aporte del propio LED y orientación claro/oscuro.

Ejecuta el main.py REAL con el ESP32 simulado de prueba_main.py; la prueba
controla el valor del ADC en cada vuelta (100 ms), como el deslizador de Wokwi.
Revisa la consola, los eventos con su tiempo, el LED azul (Q5) y el ldr_adc publicado.

    python -m unittest tests.test_firmware_ldr -v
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
import logica        # noqa: E402
import prueba_main   # noqa: E402

PAUSA_MS = 100
CLARO, OSCURO = 500, 3000     # con OSCURO_ES_VALOR_ALTO = True (valor alto = oscuro)


def ms(ciclo):
    """Tiempo simulado durante la vuelta 'ciclo' (60 ms de arranque + 100 ms por vuelta)."""
    return 60 + (ciclo - 1) * PAUSA_MS


def tramos(base, *intervalos):
    """Valor del ADC: 'base' fuera de los intervalos y el valor indicado dentro.
    intervalos: (inicio, fin, valor) con fin excluido."""
    def valor(ciclo):
        for a, b, v in intervalos:
            if a <= ciclo < b:
                return v
        return base
    return valor


def led_azul_encendido():
    """Estado actual del LED azul (Q5) dentro de la simulación en curso."""
    return bool(sys.modules["actuador_leds"]._estado >> 5 & 1)


def correr(ldr, ciclos=200, **valores):
    """Ejecuta main.py con los valores de config indicados (los demás, los de Wokwi)."""
    prefijo = "import config\n"
    for nombre, valor in valores.items():
        prefijo += "config.{} = {!r}\n".format(nombre, valor)
    prefijo += (
        "import red\n"
        "_ldr_publicado = []\n"
        "red.muestrear = lambda pir, ldr, *a, **k: _ldr_publicado.append(ldr)\n"
    )
    fuente = prefijo + (FIRMWARE / "main.py").read_text(encoding="utf-8")
    salida, ns = prueba_main.ejecutar(fuente, "main.py", ldr=ldr, ciclos=ciclos)
    hab2 = [(t, e) for t, zona, e, _ in ns["historial"].eventos() if zona == "HABITACION 2"]
    bit = ns["config"].BIT_HAB2
    azul = [bool(byte >> bit & 1) for byte in ns["_leds"]]    # azul[c]: al terminar la vuelta c
    lineas = [l for l in salida.splitlines() if l.startswith("[HABITACION 2]")]
    return hab2, azul, lineas, ns["_ldr_publicado"]           # publicado[c - 1]: vuelta c


def eventos(hab2):
    return [e for _, e in hab2]


class ValoresPorEntorno(unittest.TestCase):
    """Placa real: 3 s de confirmación; Wokwi: 1 s. Aporte del LED: 0 (pendiente de calibrar)."""

    def cargar(self, entorno):
        fuente = (FIRMWARE / "config.py").read_text(encoding="utf-8")
        self.assertIn('ENTORNO = "wokwi"', fuente)
        modulo = types.ModuleType("config_" + entorno)
        exec(fuente.replace('ENTORNO = "wokwi"', 'ENTORNO = "{}"'.format(entorno), 1),
             modulo.__dict__)
        return modulo

    def test_real(self):
        c = self.cargar("real")
        self.assertEqual((c.LDR_CONFIRMAR_MS, c.LDR_APORTE_LED), (3000, 0))

    def test_wokwi(self):
        c = self.cargar("wokwi")
        self.assertEqual((c.LDR_CONFIRMAR_MS, c.LDR_APORTE_LED), (1000, 0))

    def test_calibracion_sin_cambios(self):
        c = self.cargar("real")
        self.assertEqual((c.UMBRAL_LUZ, c.HISTERESIS_LUZ, c.OSCURO_ES_VALOR_ALTO), (2000, 150, True))


class PruebasConfirmacionTiempo(unittest.TestCase):
    def setUp(self):
        parche = patch.object(time, "ticks_diff", lambda a, b: a - b, create=True)
        parche.start()
        self.addCleanup(parche.stop)

    def test_cambia_tras_el_tiempo_minimo(self):
        c = filtros.ConfirmacionTiempo(1000)
        salida = [c.actualizar(True, t) for t in (0, 500, 999, 1000, 1100)]
        self.assertEqual(salida, [False, False, False, True, True])

    def test_si_vuelve_antes_de_tiempo_la_espera_se_reinicia(self):
        c = filtros.ConfirmacionTiempo(1000)
        entrada = [(0, True), (800, True), (900, False), (1000, True), (1900, True), (2000, True)]
        self.assertEqual([c.actualizar(v, t) for t, v in entrada],
                         [False, False, False, False, False, True])

    def test_cero_cambia_en_la_misma_vuelta(self):
        c = filtros.ConfirmacionTiempo(0, inicial=True)
        self.assertEqual([c.actualizar(v, t) for t, v in enumerate([False, True, False])],
                         [False, True, False])


class PruebasAporteLed(unittest.TestCase):
    def test_sin_aporte_no_cambia_nada(self):
        with patch.object(logica.config, "LDR_APORTE_LED", 0):
            self.assertEqual(logica.compensar_aporte_led(1800, True), 1800)

    def test_led_apagado_no_se_compensa(self):
        with patch.object(logica.config, "LDR_APORTE_LED", 500):
            self.assertEqual(logica.compensar_aporte_led(1800, False), 1800)

    def test_compensa_segun_la_orientacion(self):
        with patch.object(logica.config, "LDR_APORTE_LED", 500):
            with patch.object(logica.config, "OSCURO_ES_VALOR_ALTO", True):
                self.assertEqual(logica.compensar_aporte_led(1800, True), 2300)
            with patch.object(logica.config, "OSCURO_ES_VALOR_ALTO", False):
                self.assertEqual(logica.compensar_aporte_led(1800, True), 1300)


class PasosManualesWokwi(unittest.TestCase):
    """Valores de Wokwi (1 s): oscuro, claro, sombra breve y parpadeo."""

    @classmethod
    def setUpClass(cls):
        escenario = tramos(CLARO, (30, 80, OSCURO), (120, 125, OSCURO),
                           *[(c, c + 1, OSCURO) for c in range(150, 170, 2)])
        cls.hab2, cls.azul, cls.lineas, cls.publicado = correr(escenario)

    def test_consola_muestra_los_mensajes_en_orden(self):
        self.assertEqual(self.lineas, [
            "[HABITACION 2] Oscuridad detectada (LDR = 3000)",
            "[HABITACION 2] Luz ENCENDIDA",
            "[HABITACION 2] Luz ambiente suficiente (LDR = 500)",
            "[HABITACION 2] Luz APAGADA",
        ])

    def test_oscuro_enciende_tras_1_s(self):
        self.assertEqual(self.hab2[:2], [(ms(40), "OSCURIDAD"), (ms(40), "LUZ_ENCENDIDA")])
        self.assertEqual(ms(40) - ms(30), 1000)
        self.assertFalse(any(self.azul[:40]))
        self.assertTrue(all(self.azul[40:90]))

    def test_claro_apaga_tras_1_s(self):
        self.assertEqual(self.hab2[2:], [(ms(90), "LUZ_SUFICIENTE"), (ms(90), "LUZ_APAGADA")])
        self.assertFalse(any(self.azul[90:]))

    def test_sombra_breve_y_parpadeo_no_hacen_nada(self):
        self.assertTrue(all(t <= ms(90) for t, _ in self.hab2))   # nada después del paso 2

    def test_ldr_adc_publica_el_promedio_sin_confirmar(self):
        self.assertEqual(self.publicado[29], OSCURO)    # vuelta 30: ya publica 3000
        self.assertEqual(self.publicado[119], OSCURO)   # la sombra breve también se publica


class OrientacionInvertida(unittest.TestCase):
    """OSCURO_ES_VALOR_ALTO = False: oscuridad = valor bajo."""

    def test_valor_bajo_es_oscuro(self):
        hab2, azul, _, _ = correr(tramos(OSCURO, (30, 80, CLARO)), ciclos=120,
                                  OSCURO_ES_VALOR_ALTO=False)
        self.assertEqual(eventos(hab2),
                         ["OSCURIDAD", "LUZ_ENCENDIDA", "LUZ_SUFICIENTE", "LUZ_APAGADA"])
        self.assertEqual(hab2[0][0], ms(40))


class AporteDelLed(unittest.TestCase):
    """Ambiente oscuro (2300) y el LED azul agrega luz al LDR (-500 cuando está encendido).
    Sin compensar, el LED se apaga a sí mismo una y otra vez; con LDR_APORTE_LED = 500, no."""

    @staticmethod
    def con_led(ciclo):
        return 2300 - (500 if led_azul_encendido() else 0)

    def test_sin_compensar_el_led_oscila(self):
        hab2, _, _, publicado = correr(self.con_led, ciclos=200)
        self.assertGreater(eventos(hab2).count("LUZ_ENCENDIDA"), 3)
        self.assertIn(1800, publicado)

    def test_con_aporte_calibrado_queda_encendido(self):
        hab2, azul, _, publicado = correr(self.con_led, ciclos=200, LDR_APORTE_LED=500)
        self.assertEqual(eventos(hab2), ["OSCURIDAD", "LUZ_ENCENDIDA"])
        self.assertTrue(all(azul[hab2[0][0] // PAUSA_MS + 1:]))
        self.assertEqual(publicado[-1], 1800)   # ldr_adc publica la lectura real, sin compensar


if __name__ == "__main__":
    unittest.main()
