"""Ventilador en el backend: órdenes a la zona VENTILADOR, campo opcional "ventilador"
de la telemetría v2 y su estado en /api/estado, sin cambiar las tres luces.

    python -m unittest backend.test_ventilador -v
"""
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .main import Servicio, crear_handler
from .receptor import validar_comando, validar_instantanea, validar_ventilador

PREFIJO = "utp/ds8/1gs133/sls-smart-lighting"
DISPOSITIVO = "demo-sala-francesco"


def instantanea(**extra):
    dato = {"version": 2, "dispositivo": DISPOSITIVO, "sesion": "s1", "secuencia": 1,
            "intervalo_ms": 2000, "lecturas": {"pir": 0, "ldr_adc": 500, "distancia_cm": 60},
            "luces": {"SALA": False, "HABITACION_1": True, "HABITACION_2": False},
            "modos": {"SALA": "auto", "HABITACION_1": "manual", "HABITACION_2": "auto"},
            "ordenes": {"HABITACION_1": "luz-1"}}
    dato.update(extra)
    return dato


class Validacion(unittest.TestCase):
    def test_comando_acepta_el_ventilador_con_las_tres_acciones(self):
        for accion in ("encender", "apagar", "auto"):
            self.assertEqual(validar_comando({"zona": "VENTILADOR", "accion": accion}),
                             {"zona": "VENTILADOR", "accion": accion})

    def test_comando_sigue_rechazando_zonas_y_acciones_desconocidas(self):
        for comando in ({"zona": "ventilador", "accion": "encender"},
                        {"zona": "COCINA", "accion": "encender"},
                        {"zona": "VENTILADOR", "accion": "girar"}):
            with self.subTest(comando=comando), self.assertRaises(ValueError):
                validar_comando(comando)

    def test_instantanea_con_y_sin_ventilador(self):
        self.assertEqual(len(validar_instantanea(instantanea(), DISPOSITIVO)), 3)
        con = instantanea(ventilador={"encendido": True, "modo": "manual", "orden_id": "v1"})
        self.assertEqual(len(validar_instantanea(con, DISPOSITIVO)), 3)
        self.assertEqual(validar_ventilador(con["ventilador"]),
                         {"encendido": True, "modo": "manual", "orden_id": "v1"})
        self.assertIsNone(validar_ventilador(None))

    def test_ventilador_mal_formado_rechaza_toda_la_instantanea(self):
        for malo in ([], {"encendido": 1, "modo": "auto"}, {"encendido": True, "modo": "otro"},
                     {"encendido": True, "modo": "auto", "orden_id": ""},
                     {"encendido": True, "modo": "auto", "orden_id": 7}, {"modo": "auto"}):
            with self.subTest(ventilador=malo), self.assertRaises(ValueError):
                validar_instantanea(instantanea(ventilador=malo), DISPOSITIVO)


class ServicioYApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent / "datos")
        self.addCleanup(self.tmp.cleanup)
        self.servicio = Servicio(self.tmp.name)
        self.servicio.dispositivo_comandos = DISPOSITIVO
        self.servicio.mqtt = MagicMock()
        self.servicio.mqtt.publish.return_value.rc = 0
        self.servicio.conectado = True
        self.servicio.topico_comandos = f"{PREFIJO}/{DISPOSITIVO}/comandos"
        servidor = ThreadingHTTPServer(("127.0.0.1", 0), crear_handler(self.servicio, "http://localhost:5173"))
        hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
        hilo.start()
        self.base = f"http://127.0.0.1:{servidor.server_port}"
        self.addCleanup(hilo.join)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)

    def telemetria(self, dato):
        return self.servicio.recibir_mqtt(f"{PREFIJO}/{DISPOSITIVO}/telemetria",
                                          json.dumps(dato).encode(), PREFIJO)

    def estado(self):
        with urlopen(self.base + "/api/estado") as r:
            return json.load(r)

    def test_estado_null_sin_telemetria_del_ventilador(self):
        self.assertIsNone(self.estado()["ventilador"])
        self.telemetria(instantanea())                    # firmware sin ventilador
        self.assertIsNone(self.estado()["ventilador"])

    def test_estado_del_ventilador_sin_cambiar_las_luces(self):
        self.telemetria(instantanea())
        antes = self.estado()["zonas"]
        self.telemetria(instantanea(secuencia=2, ventilador={"encendido": True, "modo": "manual",
                                                             "orden_id": "v1"}))
        estado = self.estado()
        self.assertEqual(estado["ventilador"], {"encendido": True, "modo": "manual", "orden_id": "v1"})
        for zona in ("SALA", "HABITACION_1", "HABITACION_2"):
            for campo in ("luz", "modo", "orden_id"):
                self.assertEqual(estado["zonas"][zona][campo], antes[zona][campo])
        self.assertNotIn("VENTILADOR", estado["zonas"])

    def test_instantanea_con_ventilador_mal_formado_no_guarda_nada(self):
        self.telemetria(instantanea())
        lecturas = self.servicio.estado["lecturas"]
        with self.assertRaises(ValueError):
            self.telemetria(instantanea(secuencia=2, luces={"SALA": True, "HABITACION_1": True,
                                                             "HABITACION_2": True},
                                        ventilador={"encendido": "si", "modo": "auto"}))
        self.assertEqual(self.servicio.estado["lecturas"], lecturas)
        self.assertFalse(self.servicio.estado["zonas"]["SALA"]["luz"])

    def test_api_comandos_publica_la_orden_al_ventilador(self):
        for accion in ("encender", "apagar", "auto"):
            pedido = Request(self.base + "/api/comandos",
                             data=json.dumps({"zona": "VENTILADOR", "accion": accion}).encode())
            with urlopen(pedido) as r:
                self.assertEqual(r.status, 202)
            topico, cuerpo = self.servicio.mqtt.publish.call_args.args
            self.assertEqual(topico, f"{PREFIJO}/{DISPOSITIVO}/comandos")
            publicado = json.loads(cuerpo)
            self.assertEqual((publicado["zona"], publicado["accion"]), ("VENTILADOR", accion))
            self.assertTrue(publicado["id"])
        with self.assertRaises(HTTPError) as error:
            urlopen(Request(self.base + "/api/comandos",
                            data=json.dumps({"zona": "ventilador", "accion": "encender"}).encode()))
        self.assertEqual(error.exception.code, 400)
        error.exception.close()


if __name__ == "__main__":
    unittest.main()
