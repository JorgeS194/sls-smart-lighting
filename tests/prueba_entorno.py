"""Detección del entorno en config.py: "real" si existe secrets.py, "wokwi" si no.

Ejecuta el config.py real en una carpeta temporal (con y sin secrets.py) y
comprueba la red, las órdenes y el dispositivo de cada entorno. También prueba
que, con la configuración de la placa real, red.py se suscribe a las órdenes de
casa-01 y las entrega al ciclo principal.

Uso (desde la raíz del repo):  python tests/prueba_entorno.py
"""
import contextlib
import importlib
import io
import os
import re
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

CARPETA_TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, CARPETA_TESTS)

from prueba_main import ejecutar, FIRMWARE   # noqa: E402
from prueba_red import BrokerFalso, WiFiFalso   # noqa: E402

FUENTE_CONFIG = (FIRMWARE / "config.py").read_text(encoding="utf-8")


@contextlib.contextmanager
def carpeta(con_secrets):
    """Carpeta de trabajo temporal, como la raíz de la placa: con o sin secrets.py."""
    anterior = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        if con_secrets:
            with open(os.path.join(tmp, "secrets.py"), "w", encoding="utf-8") as f:
                f.write('WIFI_SSID = "red-de-prueba"\nWIFI_PASS = "clave-de-prueba"\n')
        os.chdir(tmp)
        try:
            yield
        finally:
            os.chdir(anterior)


def cargar_config(con_secrets):
    ns = {}
    with carpeta(con_secrets):
        exec(compile(FUENTE_CONFIG, "config.py", "exec"), ns)
    return ns


class DeteccionEntorno(unittest.TestCase):
    def test_sin_secrets_es_wokwi(self):
        c = cargar_config(False)
        self.assertEqual((c["ENTORNO"], c["SECRETS_PY"], c["REAL"]), ("wokwi", False, False))
        self.assertEqual(c["MQTT_DISPOSITIVO"], "demo-sala-francesco")
        self.assertEqual((c["PIR_CALENTAMIENTO_S"], c["PIR_CONFIRMAR_MS"]), (0, 0))

    def test_con_secrets_es_real(self):
        c = cargar_config(True)
        self.assertEqual((c["ENTORNO"], c["SECRETS_PY"], c["REAL"]), ("real", True, True))
        self.assertEqual(c["MQTT_DISPOSITIVO"], "casa-01")
        self.assertEqual((c["PIR_CALENTAMIENTO_S"], c["PIR_CONFIRMAR_MS"]), (30, 300))

    def test_red_broker_y_ordenes_activos_en_los_dos_entornos(self):
        for con_secrets in (False, True):
            c = cargar_config(con_secrets)
            self.assertIs(c["HABILITAR_RED"], True, con_secrets)
            self.assertIs(c["HABILITAR_ORDENES_MQTT"], True, con_secrets)
            self.assertEqual(c["MQTT_SERVIDOR"], "broker.emqx.io", con_secrets)
            self.assertEqual(c["MQTT_PREFIJO_TELEMETRIA"], "utp/ds8/1gs133/sls-smart-lighting")

    def test_espera_mqtt_3_s_en_wokwi_y_10_s_en_la_placa_real(self):
        # Con el hotspot del celular, 3 s cortaban la conexión (ETIMEDOUT) en la placa.
        self.assertEqual(cargar_config(False)["RED_TIMEOUT_S"], 3)
        self.assertEqual(cargar_config(True)["RED_TIMEOUT_S"], 10)

    def test_no_importa_secrets(self):
        # El Python del PC trae un módulo "secrets": importarlo daría siempre "real".
        self.assertIsNone(re.search(r"^\s*(import secrets|from secrets)", FUENTE_CONFIG, re.M))

    def test_las_pruebas_pueden_seguir_forzando_el_entorno(self):
        # test_firmware_ldr.py y test_firmware_pir.py reemplazan esta línea exacta.
        self.assertIn('ENTORNO = "wokwi"', FUENTE_CONFIG)


class OrdenesPlacaReal(unittest.TestCase):
    """red.py real con el config.py de la placa (secrets.py presente)."""

    def setUp(self):
        self.ms = 0
        pila = contextlib.ExitStack()
        self.addCleanup(pila.close)
        pila.enter_context(patch.dict(sys.modules))
        pila.enter_context(patch.object(sys, "path", [str(FIRMWARE)] + sys.path))
        pila.enter_context(contextlib.redirect_stdout(io.StringIO()))
        reloj = types.ModuleType("time")
        reloj.ticks_ms = lambda: self.ms
        reloj.ticks_diff = lambda a, b: a - b
        for nombre in ("config", "mensajes", "red"):
            sys.modules.pop(nombre, None)
        sys.modules["time"] = reloj
        with carpeta(True):
            self.config = importlib.import_module("config")
        self.red = importlib.import_module("red")
        self.broker = BrokerFalso()
        self.servicio = self.red.ServicioRed(WiFiFalso(True), self.broker.cliente,
                                            threading.Lock(), "placa")

    def test_se_suscribe_a_las_ordenes_de_casa_01_y_las_entrega(self):
        self.assertEqual(self.config.ENTORNO, "real")
        self.broker.entrantes.append(b'{"id":"o1","zona":"HABITACION_1","accion":"encender"}')
        self.servicio.paso()   # conecta y se suscribe
        self.assertEqual(self.broker.clientes[0].suscripcion,
                         b"utp/ds8/1gs133/sls-smart-lighting/casa-01/comandos")
        self.servicio.paso()   # lee la orden
        orden = self.servicio.tomar_orden()
        self.assertEqual((orden["zona"], orden["accion"]), ("HABITACION_1", "encender"))

    def test_publica_la_telemetria_como_casa_01(self):
        self.assertEqual(self.servicio.topico_telemetria,
                         b"utp/ds8/1gs133/sls-smart-lighting/casa-01/telemetria")


class AvisoAlArrancar(unittest.TestCase):
    def test_main_imprime_el_entorno_detectado(self):
        fuente = (FIRMWARE / "main.py").read_text(encoding="utf-8")
        with carpeta(False):
            salida, _ = ejecutar(fuente, "main.py", ciclos=5)
        self.assertIn("[CONFIG] Entorno: wokwi (sin secrets.py), dispositivo demo-sala-francesco",
                      salida)


if __name__ == "__main__":
    unittest.main(verbosity=2)
