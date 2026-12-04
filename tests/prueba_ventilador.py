"""Prueba del ventilador sin hardware: `machine` y `config` son falsos.

Comprueba que Wokwi (servo) y real (motor DC) cumplen el MISMO contrato
(encender / apagar / actualizar / esta_encendido) aunque por dentro hagan
cosas muy distintas con el pin, y prueba los dos criterios de activación
(modo "pir": logica.decidir_ventilador(); modo "ultrasonico":
logica.decidir_ventilador_distancia()) y su integración con el main.py real.

Cada prueba restaura `time`, `sys.modules` (machine, config, actuador_ventilador)
y `sys.path` al terminar, así que no afecta a las demás pruebas.

Uso (desde la raíz del repo):  python tests/prueba_ventilador.py
"""
import importlib
import os
import sys
import time
import types
import unittest
from unittest.mock import patch

CARPETA_TESTS = os.path.dirname(os.path.abspath(__file__))
CARPETA_FIRMWARE = os.path.join(CARPETA_TESTS, "..", "firmware")
sys.path.insert(0, CARPETA_TESTS)
sys.path.insert(0, CARPETA_FIRMWARE)

import logica        # noqa: E402  (usa el config.py real del firmware)
import prueba_main   # noqa: E402


class Reloj:
    """Reemplaza time.ticks_ms/ticks_diff para controlar el tiempo en la prueba."""
    ms = 0


class Prohibido(AssertionError):
    pass


def _dormir(*args):
    raise Prohibido("el ventilador no debe usar sleep: bloquearía el ciclo principal")


class BaseVentilador(unittest.TestCase):
    def cargar_ventilador(self, entorno, registro, activo_en_alto=True):
        """Importa actuador_ventilador con un `machine` falso y el ENTORNO indicado.
        Todo lo que se cambia aquí se deshace solo al terminar la prueba (addCleanup)."""
        Reloj.ms = 0
        for parche in (patch.object(time, "ticks_ms", lambda: Reloj.ms, create=True),
                       patch.object(time, "ticks_diff", lambda a, b: a - b, create=True),
                       patch.object(time, "sleep", _dormir),
                       patch.object(time, "sleep_ms", _dormir, create=True),
                       patch.dict(sys.modules),
                       patch.object(sys, "path", [CARPETA_FIRMWARE] + sys.path)):
            parche.start()
            self.addCleanup(parche.stop)

        machine = types.ModuleType("machine")

        class Pin:
            OUT = 1

            def __init__(self, numero, modo=None, value=None):
                self.numero = numero
                registro.append(("Pin", numero, modo, value))

            def value(self, v):
                registro.append(("value", self.numero, v))

        class PWM:
            def __init__(self, pin, freq):
                self.pin = pin
                registro.append(("PWM", pin.numero, freq))

            def duty_u16(self, d):
                registro.append(("duty_u16", self.pin.numero, d))

        machine.Pin, machine.PWM = Pin, PWM

        config = types.ModuleType("config")
        config.ENTORNO = entorno
        config.PIN_VENTILADOR = 25          # GPIO25 en Wokwi y en la placa real
        config.MOTOR_ACTIVO_EN_ALTO = activo_en_alto
        config.VENTILADOR_PASO_MS = 400
        config.VENTILADOR_ANGULO_REPOSO = 0
        config.VENTILADOR_ANGULO_A = 30
        config.VENTILADOR_ANGULO_B = 150

        sys.modules["machine"] = machine
        sys.modules["config"] = config
        sys.modules.pop("actuador_ventilador", None)
        return importlib.import_module("actuador_ventilador")


def guion_comun(v):
    """El MISMO código que usaría el resto del proyecto, sin saber el entorno."""
    Reloj.ms = 0
    v.encender()
    for _ in range(20):          # 2 s de ciclo principal a 100 ms
        Reloj.ms += 100
        v.actualizar()
    estaba_encendido = v.esta_encendido()
    v.apagar()
    return estaba_encendido, v.esta_encendido()


# ==================== ACTUADOR (pruebas de Jorge, aisladas) ====================
class PruebaVentilador(BaseVentilador):
    def test_mismo_contrato_en_los_dos_entornos(self):
        for entorno in ("wokwi", "real"):
            with self.subTest(entorno=entorno):
                v = self.cargar_ventilador(entorno, [])
                self.assertEqual(guion_comun(v), (True, False))

    def test_wokwi_usa_pwm_50hz_con_pulsos_validos_y_barre(self):
        reg = []
        v = self.cargar_ventilador("wokwi", reg)
        guion_comun(v)
        self.assertIn(("PWM", 25, 50), reg)
        duties = [d for (t, _, d) in [r for r in reg if r[0] == "duty_u16"]]
        # 500 us -> 1638 ; 2500 us -> 8191 sobre 20 000 us
        self.assertTrue(all(1638 <= d <= 8192 for d in duties), duties)
        self.assertGreaterEqual(len(set(duties)), 3, "debe haber reposo y dos extremos")
        self.assertEqual(duties[-1], 1638, "al apagar vuelve a reposo (0 grados)")
        self.assertFalse([r for r in reg if r[0] == "value"], "el servo no usa 0/1")

    def test_real_usa_pin_digital_y_no_crea_pwm(self):
        reg = []
        v = self.cargar_ventilador("real", reg)
        guion_comun(v)
        self.assertIn(("Pin", 25, 1, 0), reg, "arranca apagado")
        self.assertFalse([r for r in reg if r[0] in ("PWM", "duty_u16")])
        self.assertEqual([r for r in reg if r[0] == "value"],
                         [("value", 25, 1), ("value", 25, 0)])

    def test_repetir_encender_no_repite_la_salida(self):
        reg = []
        v = self.cargar_ventilador("real", reg)
        v.encender(); v.encender(); v.encender()
        self.assertEqual(len([r for r in reg if r[0] == "value"]), 1)


class NivelActivoReal(BaseVentilador):
    """Modo real: el pin arranca en el nivel inactivo; encender pone el activo."""

    def test_activo_en_alto(self):
        reg = []
        v = self.cargar_ventilador("real", reg, activo_en_alto=True)
        v.encender(); v.apagar()
        self.assertEqual(reg[0], ("Pin", 25, 1, 0))
        self.assertEqual([r for r in reg if r[0] == "value"], [("value", 25, 1), ("value", 25, 0)])

    def test_activo_en_bajo(self):
        reg = []
        v = self.cargar_ventilador("real", reg, activo_en_alto=False)
        v.encender(); v.apagar()
        self.assertEqual(reg[0], ("Pin", 25, 1, 1))
        self.assertEqual([r for r in reg if r[0] == "value"], [("value", 25, 0), ("value", 25, 1)])


class BarridoNoBloquea(BaseVentilador):
    """actualizar() hace a lo sumo un paso por llamada, según ticks_ms, sin sleep."""

    def test_sin_que_pase_el_tiempo_no_hay_pasos_nuevos(self):
        reg = []
        v = self.cargar_ventilador("wokwi", reg)
        v.encender()
        antes = len(reg)
        for _ in range(1000):        # mil vueltas sin avanzar el reloj
            v.actualizar()
        self.assertEqual(len(reg), antes)

    def test_un_paso_por_llamada_cuando_toca(self):
        reg = []
        v = self.cargar_ventilador("wokwi", reg)
        v.encender()
        for paso in range(1, 6):
            Reloj.ms += 400
            v.actualizar()
            v.actualizar()           # una segunda llamada en el mismo instante no avanza
            self.assertEqual(len([r for r in reg if r[0] == "duty_u16"]), 2 + paso)

    def test_no_usa_sleep(self):
        v = self.cargar_ventilador("wokwi", [])
        v.encender()
        for _ in range(50):          # time.sleep y sleep_ms lanzan Prohibido si se usan
            Reloj.ms += 100
            v.actualizar()
        v.apagar()


class Aislamiento(unittest.TestCase):
    """Después de cargar el actuador, time, sys.modules y sys.path quedan como estaban."""

    def test_restaura_todo_al_terminar(self):
        config_antes = sys.modules.get("config")
        path_antes = list(sys.path)
        prueba = BaseVentilador("run")
        prueba.cargar_ventilador("wokwi", [])
        self.assertIn("actuador_ventilador", sys.modules)
        prueba.doCleanups()
        self.assertFalse(hasattr(time, "ticks_ms"))
        self.assertFalse(hasattr(time, "sleep_ms"))
        self.assertNotIn("actuador_ventilador", sys.modules)
        self.assertNotIn("machine", sys.modules)
        self.assertIs(sys.modules.get("config"), config_antes)
        self.assertEqual(sys.path, path_antes)


# ==================== CRITERIO DE ACTIVACIÓN (logica.py) ====================
class Criterio(unittest.TestCase):
    """decidir_ventilador() con el config.py real: 5 disparos en 60 s, 30 s de
    presencia continua y 30 s sin presencia para apagar. Una vuelta = 100 ms."""

    def setUp(self):
        parche = patch.object(time, "ticks_diff", lambda a, b: a - b, create=True)
        parche.start()
        self.addCleanup(parche.stop)
        c = logica.config
        self.assertEqual((c.DISPAROS_VENTILADOR, c.VENTANA_VENTILADOR_S,
                          c.PRESENCIA_VENTILADOR_S, c.APAGADO_VENTILADOR_S), (5, 60, 30, 30))

    @staticmethod
    def simular(nivel, disparos=(), hasta=200000):
        """nivel(t): presencia del PIR en el instante t (ms); disparos: instantes con
        disparo confirmado. Devuelve [(t, accion)] con cada cambio del ventilador."""
        estado = {"disparos": [], "ultima_presencia": 0, "desde_presencia": None}
        encendido, acciones = False, []
        for t in range(0, hasta + 1, 100):
            accion = logica.decidir_ventilador(estado, t in disparos, nivel(t), encendido, t)
            if accion:
                acciones.append((t, accion))
                encendido = accion != "APAGAR"
        return acciones

    @staticmethod
    def pulsos(inicios, dura=100):
        """PIR en alto 'dura' ms a partir de cada inicio (modo L: pulsos)."""
        return lambda t: any(a <= t < a + dura for a in inicios)

    def test_4_disparos_no_enciende(self):
        inicios = (0, 5000, 10000, 15000)
        self.assertEqual(self.simular(self.pulsos(inicios), inicios), [])

    def test_5_disparos_en_60_s_enciende_al_quinto(self):
        inicios = (0, 5000, 10000, 15000, 20000)
        acciones = self.simular(self.pulsos(inicios), inicios)
        self.assertEqual(acciones[0], (20000, "ENCENDER_DISPAROS"))

    def test_disparos_fuera_de_la_ventana_no_cuentan(self):
        # Cada 20 s: al quinto (80 s) el primero ya salió de la ventana de 60 s.
        inicios = (0, 20000, 40000, 60000, 80000)
        self.assertEqual(self.simular(self.pulsos(inicios), inicios), [])

    def test_presencia_continua_29_s_no_enciende(self):
        nivel = lambda t: 1000 <= t <= 30000           # 29 s seguidos en alto
        self.assertEqual(self.simular(nivel, (1000,)), [])

    def test_presencia_continua_30_s_enciende(self):
        nivel = lambda t: 1000 <= t <= 31000           # 30 s seguidos en alto
        acciones = self.simular(nivel, (1000,))
        self.assertEqual(acciones[0], (31000, "ENCENDER_PRESENCIA"))

    def test_no_se_apaga_mientras_el_pir_siga_en_alto(self):
        nivel = lambda t: 1000 <= t <= 120000          # casi 2 minutos en alto
        acciones = self.simular(nivel, (1000,))
        self.assertEqual(acciones[0], (31000, "ENCENDER_PRESENCIA"))
        self.assertTrue(all(t > 120000 for t, a in acciones if a == "APAGAR"))

    def test_se_apaga_a_los_30_s_sin_presencia(self):
        nivel = lambda t: 1000 <= t <= 120000
        acciones = self.simular(nivel, (1000,))
        self.assertEqual(acciones[-1], (150000, "APAGAR"))   # último alto en 120 s + 30 s

    def test_una_presencia_nueva_reinicia_el_conteo_de_apagado(self):
        inicios = (0, 5000, 10000, 15000, 20000)        # enciende a los 20 s
        nueva = 45000                                    # 25 s después, un movimiento breve
        acciones = self.simular(self.pulsos(inicios + (nueva,)), inicios + (nueva,))
        self.assertEqual(acciones, [(20000, "ENCENDER_DISPAROS"), (nueva + 30000, "APAGAR")])


# ==================== CRITERIO MODO "ultrasonico" (logica.py) ====================
class CriterioDistancia(unittest.TestCase):
    """decidir_ventilador_distancia() con el config.py real: <= 10 cm enciende y
    5 s seguidos sin objeto cercano apagan. Una vuelta = 100 ms."""

    def setUp(self):
        parche = patch.object(time, "ticks_diff", lambda a, b: a - b, create=True)
        parche.start()
        self.addCleanup(parche.stop)
        c = logica.config
        self.assertEqual((c.MODO_VENTILADOR, c.DISTANCIA_VENTILADOR_US_CM, c.APAGADO_VENTILADOR_US_S),
                         ("ultrasonico", 10, 5))

    @staticmethod
    def simular(distancia, hasta=30000):
        """distancia(t): cm medidos en el instante t (ms) o None (sin eco).
        Devuelve [(t, accion)] con cada cambio del ventilador."""
        estado = {"disparos": [], "ultima_presencia": 0, "desde_presencia": None, "lejos_desde": None}
        encendido, acciones = False, []
        for t in range(0, hasta + 1, 100):
            accion = logica.decidir_ventilador_distancia(estado, distancia(t), encendido, t)
            if accion:
                acciones.append((t, accion))
                encendido = accion == "ENCENDER_DISTANCIA"
        return acciones

    def test_lejos_o_sin_eco_no_enciende(self):
        self.assertEqual(self.simular(lambda t: 50.0), [])
        self.assertEqual(self.simular(lambda t: None), [])

    def test_10_cm_justos_enciende(self):
        self.assertEqual(self.simular(lambda t: 10.0)[0], (0, "ENCENDER_DISTANCIA"))

    def test_10_1_cm_no_enciende(self):
        self.assertEqual(self.simular(lambda t: 10.1), [])

    def test_led_verde_no_basta(self):
        # 50 cm enciende el LED verde (< DISTANCIA_PRESENCIA) pero no el ventilador.
        self.assertTrue(logica.hay_presencia_distancia(50.0))
        self.assertEqual(self.simular(lambda t: 50.0), [])

    def test_se_apaga_a_los_5_s_sin_objeto_cercano(self):
        acciones = self.simular(lambda t: 8.0 if t < 2000 else 40.0)
        self.assertEqual(acciones, [(0, "ENCENDER_DISTANCIA"), (2000 + 5000, "APAGAR_DISTANCIA")])

    def test_4_9_s_lejos_no_apaga(self):
        # Se aleja 4,9 s y vuelve: sigue encendido.
        acciones = self.simular(lambda t: 40.0 if 2000 <= t < 6900 else 8.0, hasta=20000)
        self.assertEqual(acciones, [(0, "ENCENDER_DISTANCIA")])

    def test_si_vuelve_el_objeto_la_cuenta_se_reinicia(self):
        # Lejos 3 s, cerca otra vez en 5 s, lejos desde 6 s: apaga a los 11 s, no a los 7 s.
        acciones = self.simular(lambda t: 8.0 if t < 2000 or 5000 <= t < 6000 else 40.0)
        self.assertEqual(acciones, [(0, "ENCENDER_DISTANCIA"), (6000 + 5000, "APAGAR_DISTANCIA")])

    def test_sin_eco_cuenta_como_lejos(self):
        acciones = self.simular(lambda t: 8.0 if t < 2000 else None)
        self.assertEqual(acciones[-1], (7000, "APAGAR_DISTANCIA"))

    def test_puede_volver_a_encender_tras_apagarse(self):
        acciones = self.simular(lambda t: 8.0 if t < 1000 or t >= 10000 else 40.0)
        self.assertEqual(acciones, [(0, "ENCENDER_DISTANCIA"), (6000, "APAGAR_DISTANCIA"),
                                    (10000, "ENCENDER_DISTANCIA")])


# ==================== INTEGRACIÓN CON main.py ====================
class IntegracionMain(unittest.TestCase):
    """main.py real con el ESP32 simulado, en modo "pir": mensajes y servo de Wokwi."""

    def correr(self, pir, ciclos, modo="pir", distancia_cm=None):
        with open(os.path.join(CARPETA_FIRMWARE, "main.py"), encoding="utf-8") as f:
            fuente = f.read()
        # Fija el modo sin tocar config.py: el simulador importa un config nuevo en cada corrida.
        fuente = "import config\nconfig.MODO_VENTILADOR = {!r}\n".format(modo) + fuente
        salida, ns = prueba_main.ejecutar(fuente, "main.py", pir=pir, ciclos=ciclos,
                                          distancia_cm=distancia_cm)
        lineas = [l for l in salida.splitlines() if l.startswith("[VENTILADOR]")]
        return lineas[1:], ns["_pwm"], lineas[0]   # lineas[0]: aviso del modo al iniciar

    def test_avisa_el_modo_al_iniciar(self):
        self.assertEqual(self.correr(lambda c: 0, 5)[2],
                         "[VENTILADOR] Modo pir: disparos o presencia continua en la Sala")
        self.assertEqual(self.correr(lambda c: 0, 5, modo="ultrasonico")[2],
                         "[VENTILADOR] Modo ultrasonico: objeto a <= 10 cm en la Habitacion 1")
        self.assertEqual(self.correr(lambda c: 0, 5, modo="otro")[2],
                         "[VENTILADOR] MODO_VENTILADOR desconocido ('otro'): ventilador desactivado")

    def test_cinco_pulsos_encienden_y_el_servo_barre(self):
        pir = lambda c: int(any(a <= c < a + 10 for a in (20, 70, 120, 170, 220)))
        lineas, pwm, _ = self.correr(pir, 700)
        self.assertEqual(lineas, ["[VENTILADOR] Encendido (5 disparos del PIR en 60 s)",
                                  "[VENTILADOR] Apagado (30 s sin presencia en la Sala)"])
        self.assertEqual({d for _, d in pwm}, {1638, 2729, 7097})   # reposo, 30° y 150°
        self.assertEqual(pwm[-1][1], 1638)                           # termina en reposo

    def test_presencia_continua_enciende_y_no_se_apaga_mientras_siga(self):
        lineas, pwm, _ = self.correr(lambda c: int(20 <= c < 920), 1300)
        self.assertEqual(lineas, ["[VENTILADOR] Encendido (presencia continua 30 s en la Sala)",
                                  "[VENTILADOR] Apagado (30 s sin presencia en la Sala)"])
        encendido = next(t for t, d in pwm if d != 1638)
        apagado = pwm[-1][0]
        self.assertEqual(encendido, 31960)       # PIR en alto desde 1,96 s + 30 s
        self.assertEqual(apagado, 121860)        # PIR baja tras 91,86 s + 30 s

    def test_modo_ultrasonico_objeto_cercano_enciende_y_se_apaga_a_los_5_s(self):
        # Objeto a 8 cm entre los ciclos 20 y 99; antes y después, a 50 cm (LED verde sí, ventilador no).
        lineas, pwm, _ = self.correr(lambda c: 0, 300, modo="ultrasonico",
                                     distancia_cm=lambda c: 8.0 if 20 <= c < 100 else 50.0)
        self.assertEqual(lineas, ["[VENTILADOR] Encendido (objeto a 8.0 cm <= 10 cm)",
                                  "[VENTILADOR] Apagado (sin objeto cercano por 5 s)"])
        encendido = next(t for t, d in pwm if d != 1638)
        self.assertEqual(encendido, 2160)        # la mediana de 5 lecturas ya da 8 cm
        self.assertEqual(pwm[-1], (15160, 1638)) # la mediana vuelve a 50 cm a los 10,16 s + 5 s

    def test_modo_ultrasonico_a_50_cm_no_enciende(self):
        lineas, pwm, _ = self.correr(lambda c: 0, 300, modo="ultrasonico",
                                     distancia_cm=lambda c: 50.0)
        self.assertEqual(lineas, [])
        self.assertEqual(pwm, [(0, 1638)])       # el servo queda en reposo

    def test_modo_pir_ignora_el_ultrasonico(self):
        lineas, _, _ = self.correr(lambda c: 0, 300, modo="pir", distancia_cm=lambda c: 5.0)
        self.assertEqual(lineas, [])

    def test_modo_ultrasonico_ignora_el_pir(self):
        pir = lambda c: int(any(a <= c < a + 10 for a in (20, 70, 120, 170, 220)))
        lineas, _, _ = self.correr(pir, 700, modo="ultrasonico", distancia_cm=lambda c: 50.0)
        self.assertEqual(lineas, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
