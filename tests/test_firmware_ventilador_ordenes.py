"""Órdenes del dashboard al ventilador (zona VENTILADOR) con el main.py real.

Comprueba que una orden al ventilador no cambia ninguna luz, que una orden a una
luz no cambia el ventilador, que en modo manual el PIR no lo cambia, que volver a
automático reinicia el criterio y cómo queda la telemetría ("ventilador" aparte;
"luces", "modos" y "ordenes" solo con las tres luces).

    python -m unittest tests.test_firmware_ventilador_ordenes -v
"""
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

CARPETA = Path(__file__).resolve().parent
FIRMWARE = CARPETA.parent / "firmware"
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(FIRMWARE))

import mensajes      # noqa: E402
import prueba_main   # noqa: E402
import red           # noqa: E402

REPOSO = 1638        # duty del servo en 0° (ventilador apagado en Wokwi)
LUCES = ("SALA", "HABITACION_1", "HABITACION_2")


def ms(ciclo):
    """Tiempo simulado durante la vuelta 'ciclo' (60 ms de arranque + 100 ms por vuelta)."""
    return 60 + (ciclo - 1) * 100


def correr(ordenes=(), pir=None, ciclos=200, modo="pir", distancia_cm=None):
    """ordenes: (ciclo, zona, accion); modo: MODO_VENTILADOR de la corrida. Devuelve un
    objeto con la consola, el historial, los LEDs, el servo y la telemetría que se habría
    publicado."""
    lista = [(ms(c), {"id": "o{}".format(i), "zona": z, "accion": a})
             for i, (c, z, a) in enumerate(ordenes)]
    prefijo = (
        "import config\n"
        "config.MODO_VENTILADOR = {!r}\n"
        "import red, time, json, mensajes\n"
        "_ordenes = {!r}\n"
        "def _tomar_orden():\n"
        "    if _ordenes and time.ticks_ms() >= _ordenes[0][0]:\n"
        "        return _ordenes.pop(0)[1]\n"
        "    return None\n"
        "red.tomar_orden = _tomar_orden\n"
        "_telemetria, _confirmadas = [], {{}}\n"
        "def _muestrear(pir, ldr, dist, sala, h1, h2, modos=None, ordenes=None, ventilador=None):\n"
        "    _confirmadas.update(ordenes or {{}})   # como ServicioRed.confirmadas\n"
        "    luces = {{'SALA': sala, 'HABITACION_1': h1, 'HABITACION_2': h2}}\n"
        "    _telemetria.append(json.loads(mensajes.telemetria('s', 1, pir, ldr, dist, luces,\n"
        "                                                     modos, _confirmadas, ventilador)))\n"
        "red.muestrear = _muestrear\n"
    ).format(modo, lista)
    fuente = prefijo + (FIRMWARE / "main.py").read_text(encoding="utf-8")
    salida, ns = prueba_main.ejecutar(fuente, "main.py", pir=pir, ciclos=ciclos,
                                      distancia_cm=distancia_cm)
    lineas = salida.splitlines()

    class R:
        pass
    r = R()
    r.ventilador = [l for l in lineas if l.startswith("[VENTILADOR]")
                    and not l.startswith("[VENTILADOR] Modo ")]   # aviso del modo al arrancar
    r.otras = [l for l in lineas if not l.startswith("[VENTILADOR]")]
    r.historial = ns["historial"].eventos()
    r.leds, r.pwm, r.telemetria = ns["_leds"], ns["_pwm"], ns["_telemetria"]
    r.zona_ventilador = ns["zonas"].ventilador
    return r


class Independencia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = correr()

    def test_orden_al_ventilador_no_cambia_ninguna_luz(self):
        r = correr(ordenes=[(30, "VENTILADOR", "encender"), (60, "VENTILADOR", "apagar"),
                            (90, "VENTILADOR", "auto")])
        self.assertEqual(r.leds, self.base.leds)              # mismo byte del 74HC595 en cada vuelta
        self.assertEqual(r.historial, self.base.historial)    # mismos eventos de las luces
        self.assertEqual(r.otras, self.base.otras)            # misma consola fuera del ventilador
        self.assertEqual(r.ventilador, [
            "[VENTILADOR] Orden MQTT aplicada: encender", "[VENTILADOR] Encendido (orden manual)",
            "[VENTILADOR] Orden MQTT aplicada: apagar", "[VENTILADOR] Apagado (orden manual)",
            "[VENTILADOR] Orden MQTT aplicada: auto"])
        self.assertTrue(all(t["luces"] == b["luces"] and t["modos"] == b["modos"]
                            for t, b in zip(r.telemetria, self.base.telemetria)))

    def test_orden_a_una_luz_no_cambia_el_ventilador(self):
        r = correr(ordenes=[(30, "SALA", "encender"), (40, "HABITACION_1", "apagar"),
                            (50, "HABITACION_2", "encender")])
        self.assertEqual(r.pwm, self.base.pwm)                 # el servo no se movió
        self.assertEqual(r.ventilador, self.base.ventilador)
        self.assertEqual(r.zona_ventilador["modo"], "auto")
        self.assertTrue(all(t["ventilador"] == b["ventilador"]
                            for t, b in zip(r.telemetria, self.base.telemetria)))


class ManualYAutomatico(unittest.TestCase):
    PULSOS = (60, 110, 160, 210, 260)    # 5 disparos, uno cada 5 s

    @staticmethod
    def pulsos(inicios):
        return lambda c: int(any(a <= c < a + 10 for a in inicios))

    def test_en_manual_el_pir_no_cambia_el_ventilador(self):
        r = correr(ordenes=[(20, "VENTILADOR", "apagar")], pir=self.pulsos(self.PULSOS), ciclos=400)
        self.assertNotIn("[VENTILADOR] Encendido (5 disparos del PIR en 60 s)", r.ventilador)
        self.assertEqual({d for _, d in r.pwm}, {REPOSO})
        self.assertEqual(r.telemetria[-1]["ventilador"]["modo"], "manual")
        self.assertFalse(r.telemetria[-1]["ventilador"]["encendido"])

    def test_el_mismo_pir_en_automatico_si_lo_enciende(self):
        r = correr(pir=self.pulsos(self.PULSOS), ciclos=400)
        self.assertIn("[VENTILADOR] Encendido (5 disparos del PIR en 60 s)", r.ventilador)

    def test_volver_a_auto_reinicia_el_criterio(self):
        # 3 disparos en automático, luego manual y otra vez automático, y 2 disparos más:
        # todos caben en 60 s, pero al volver a auto el conteo empieza de cero (2 < 5).
        r = correr(ordenes=[(150, "VENTILADOR", "apagar"), (170, "VENTILADOR", "auto")],
                   pir=self.pulsos((30, 80, 130, 200, 250)), ciclos=400)
        self.assertNotIn("[VENTILADOR] Encendido (5 disparos del PIR en 60 s)", r.ventilador)

    def test_encendido_a_mano_y_vuelta_a_auto_se_apaga_30_s_despues(self):
        r = correr(ordenes=[(20, "VENTILADOR", "encender"), (50, "VENTILADOR", "auto")], ciclos=400)
        self.assertEqual(r.ventilador[-1], "[VENTILADOR] Apagado (30 s sin presencia en la Sala)")
        self.assertEqual(r.pwm[-1], (ms(50) + 30000, REPOSO))   # 30 s desde la orden "auto"


class ManualYAutomaticoUltrasonico(unittest.TestCase):
    """Modo "ultrasonico" (el de config.py): las órdenes mandan igual que con el PIR."""

    def test_encendido_a_mano_sigue_lejos_y_al_volver_a_auto_se_apaga_5_s_despues(self):
        r = correr(ordenes=[(20, "VENTILADOR", "encender"), (50, "VENTILADOR", "auto")],
                   modo="ultrasonico", distancia_cm=lambda c: 50.0)
        self.assertEqual(r.ventilador, [
            "[VENTILADOR] Orden MQTT aplicada: encender", "[VENTILADOR] Encendido (orden manual)",
            "[VENTILADOR] Orden MQTT aplicada: auto", "[VENTILADOR] Apagado (sin objeto cercano por 5 s)"])
        self.assertEqual(r.pwm[-1], (ms(50) + 5000, REPOSO))    # 5 s desde la orden "auto"

    def test_apagado_a_mano_no_se_enciende_aunque_haya_objeto_cerca(self):
        r = correr(ordenes=[(30, "VENTILADOR", "apagar")], ciclos=300,
                   modo="ultrasonico", distancia_cm=lambda c: 5.0)
        tras_orden = r.ventilador[r.ventilador.index("[VENTILADOR] Apagado (orden manual)") + 1:]
        self.assertEqual(tras_orden, [])
        self.assertEqual(r.telemetria[-1]["ventilador"],
                         {"encendido": False, "modo": "manual", "orden_id": "o0"})

    def test_volver_a_auto_reinicia_la_cuenta_sin_objeto_cercano(self):
        # Objeto cerca entre los ciclos 20 y 39 (se enciende solo); se aleja y, ya con la
        # cuenta de apagado empezada, pasa a manual. Al volver a auto en el ciclo 200 no
        # debe apagarse de golpe por la cuenta vieja: espera 5 s desde la orden "auto".
        r = correr(ordenes=[(45, "VENTILADOR", "encender"), (200, "VENTILADOR", "auto")],
                   ciclos=300, modo="ultrasonico",
                   distancia_cm=lambda c: 5.0 if 20 <= c < 40 else 50.0)
        self.assertEqual(r.ventilador[-1], "[VENTILADOR] Apagado (sin objeto cercano por 5 s)")
        self.assertEqual(r.pwm[-1], (ms(200) + 5000, REPOSO))


class Telemetria(unittest.TestCase):
    def test_ventilador_va_aparte_y_ordenes_solo_tiene_luces(self):
        r = correr(ordenes=[(30, "VENTILADOR", "encender"), (40, "SALA", "encender")], ciclos=80)
        ultima = r.telemetria[-1]
        self.assertEqual(ultima["ventilador"], {"encendido": True, "modo": "manual", "orden_id": "o0"})
        self.assertEqual(ultima["ordenes"], {"SALA": "o1"})
        self.assertEqual(set(ultima["modos"]), set(LUCES))
        self.assertEqual(set(ultima["luces"]), set(LUCES))

    def test_sin_ventilador_el_json_no_cambia(self):
        luces = dict.fromkeys(LUCES, False)
        dato = json.loads(mensajes.telemetria("s", 1, 0, 500, None, luces))
        self.assertNotIn("ventilador", dato)
        self.assertEqual(dato["ordenes"], {})

    def test_no_modifica_las_ordenes_confirmadas(self):
        confirmadas = {"SALA": "a", "VENTILADOR": "b"}
        dato = json.loads(mensajes.telemetria("s", 1, 0, 500, None, dict.fromkeys(LUCES, False),
                                              None, confirmadas, {"encendido": False, "modo": "auto"}))
        self.assertEqual(confirmadas, {"SALA": "a", "VENTILADOR": "b"})
        self.assertEqual(dato["ordenes"], {"SALA": "a"})
        self.assertEqual(dato["ventilador"]["orden_id"], "b")


class RecepcionDeOrdenes(unittest.TestCase):
    def setUp(self):
        parche = patch.object(time, "ticks_ms", lambda: 0, create=True)
        parche.start()
        self.addCleanup(parche.stop)
        self.servicio = red.ServicioRed(None, None, threading.Lock(), "s")

    def recibir(self, **orden):
        self.servicio._recibir_orden(self.servicio.topico_comandos, json.dumps(orden).encode())

    def test_acepta_el_ventilador_con_las_tres_acciones(self):
        for accion in ("encender", "apagar", "auto"):
            self.recibir(id="v-" + accion, zona="VENTILADOR", accion=accion)
            self.assertEqual(self.servicio.tomar_orden()["accion"], accion)

    def test_sigue_rechazando_zonas_y_acciones_desconocidas(self):
        for orden in (dict(id="x", zona="COCINA", accion="encender"),
                      dict(id="x", zona="ventilador", accion="encender"),
                      dict(id="x", zona="VENTILADOR", accion="girar")):
            self.recibir(**orden)
        self.assertIsNone(self.servicio.tomar_orden())


if __name__ == "__main__":
    unittest.main()
