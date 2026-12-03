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


def contar_eventos_confirmados(lecturas, n=3):
    """Como contar_eventos, pero con el filtro real y N confirmaciones seguidas
    (la misma cadena que usa main.py para la Habitación 1)."""
    filtro = filtro_real_firmware()
    confirmacion = filtros.Confirmacion(n)
    reloj = {"ms": 0}
    zona = {"nombre": "H1", "presencia": False, "luz": False,
            "ultima": 0, "modo": "auto", "manual": False}
    eventos = []
    with patch.object(time, "ticks_ms", lambda: reloj["ms"], create=True),          patch.object(time, "ticks_diff", lambda a, b: a - b, create=True):
        for cm in lecturas:
            reloj["ms"] += CICLO_MS
            presente = confirmacion.actualizar(logica.hay_presencia_distancia(filtro.agregar(cm)))
            eventos += logica.evaluar_zona_presencia(zona, presente, reloj["ms"])
    return eventos


def filtro_real_firmware():
    """Filtro con los valores por defecto del firmware (ventana 5, mínimo 2 válidas)."""
    return filtros.FiltroDistancia(ventana=5, min_validas=2, minimo=2, maximo=400)


class PruebasConfirmacion(unittest.TestCase):
    def test_cambia_solo_tras_n_seguidas(self):
        c = filtros.Confirmacion(3)
        self.assertEqual([c.actualizar(x) for x in (True, True, True, True)],
                         [False, False, True, True])

    def test_un_candidato_aislado_reinicia_el_conteo(self):
        c = filtros.Confirmacion(3)
        salida = [c.actualizar(x) for x in (True, True, False, True, True, False)]
        self.assertEqual(salida, [False] * 6)

    def test_n_1_es_la_decision_cruda(self):
        c = filtros.Confirmacion(1)
        entrada = [True, False, False, True, False]
        self.assertEqual([c.actualizar(x) for x in entrada], entrada)

    def test_tambien_confirma_la_ausencia(self):
        c = filtros.Confirmacion(3, inicial=True)
        self.assertEqual([c.actualizar(False) for _ in range(3)], [True, True, False])


class PruebasCadenaHabitacion1(unittest.TestCase):
    """Filtro (ventana 5, mínimo 2) + 3 confirmaciones, con valores del firmware."""

    def test_eco_falso_aislado_no_enciende(self):
        lecturas = [None] * 10 + [40] + [None] * 10
        self.assertEqual(contar_eventos_confirmados(lecturas), [])

    def test_rafaga_corta_de_ecos_falsos_no_enciende(self):
        lecturas = [250] * 10 + [40, 40] + [250] * 10
        self.assertEqual(contar_eventos_confirmados(lecturas), [])

    def test_eco_perdido_aislado_no_genera_rafagas(self):
        lecturas = [60] * 10 + [None] + [60] * 10 + [None, None] + [60] * 10
        self.assertEqual(contar_eventos_confirmados(lecturas), ["PRESENCIA", "LUZ_ENCENDIDA"])

    def test_menos_de_2_cm_nunca_es_presencia(self):
        self.assertEqual(contar_eventos_confirmados([1.0] * 30), [])
        self.assertEqual(contar_eventos_confirmados([0.5, 1.9] * 15), [])

    def test_mas_de_400_cm_nunca_es_presencia(self):
        self.assertEqual(contar_eventos_confirmados([450] * 30), [])

    def test_presencia_real_enciende_y_apaga_tras_el_tiempo(self):
        # 2 s con alguien a 50 cm y luego 10 s sin eco: enciende una vez y apaga una vez.
        lecturas = [50] * 16 + [None] * 80
        eventos = contar_eventos_confirmados(lecturas)
        self.assertEqual(eventos, ["PRESENCIA", "LUZ_ENCENDIDA", "SIN_PRESENCIA", "LUZ_APAGADA"])

    # Escenario (3 semillas, 1500 vueltas = unos 3 minutos a 130 ms por vuelta):
    #   - persona quieta a 60 cm (desviación 2 cm) con un 20 % de ecos perdidos;
    #   - cuarto vacío: pared a 250 cm, 3 % de ecos falsos (10-90 cm) y 1 % de lecturas < 1,5 cm.
    # Valores medidos (eventos PRESENCIA/SIN_PRESENCIA/LUZ_* con la persona quieta;
    # encendidos falsos con el cuarto vacío), semillas 1 / 2 / 3:
    #   mínimo 2, sin confirmación (versión anterior): 18 / 14 / 18 eventos; 0 / 2 / 0 encendidos falsos
    #   mínimo 2 + N=3 (valores elegidos):              8 /  4 /  8 eventos; 0 / 0 / 0
    #   mínimo 3 + N=3:                                 40 / 28 / 28 eventos; 0 / 0 / 0
    #   mínimo 3 + N=5:                                  8 /  6 / 14 eventos; 0 / 0 / 0
    # La prueba no fija un límite: exige que la confirmación MEJORE a la versión sin ella
    # con la misma semilla y que el cuarto vacío no encienda nunca la luz.
    SEMILLAS = (1, 2, 3)

    @staticmethod
    def persona_quieta(semilla):
        rnd = random.Random(semilla)
        return [None if rnd.random() < .20 else rnd.gauss(60, 2) for _ in range(1500)]

    @staticmethod
    def cuarto_vacio(semilla):
        rnd = random.Random(semilla)

        def lectura():
            r = rnd.random()
            if r < .01:
                return rnd.uniform(0, 1.5)
            if r < .04:
                return rnd.uniform(10, 90)
            return rnd.gauss(250, 2)
        return [lectura() for _ in range(1500)]

    def test_persona_quieta_menos_eventos_que_sin_confirmacion(self):
        for semilla in self.SEMILLAS:
            with self.subTest(semilla=semilla):
                lecturas = self.persona_quieta(semilla)
                sin_confirmar = contar_eventos(lecturas, filtro_real_firmware())
                confirmados = contar_eventos_confirmados(lecturas)
                self.assertLess(len(confirmados), len(sin_confirmar))
                self.assertEqual(confirmados.count("LUZ_ENCENDIDA"), 1)

    def test_cuarto_vacio_sin_encendidos_falsos(self):
        for semilla in self.SEMILLAS:
            with self.subTest(semilla=semilla):
                eventos = contar_eventos_confirmados(self.cuarto_vacio(semilla))
                self.assertEqual(eventos.count("LUZ_ENCENDIDA"), 0)

class PruebasDebugSensores(unittest.TestCase):
    """DEBUG_SENSORES imprime los valores crudos por consola; apagado no imprime nada."""

    def correr_main(self, debug):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import prueba_main
        fuente = (FIRMWARE / "main.py").read_text(encoding="utf-8")
        prefijo = "import config\nconfig.DEBUG_SENSORES = {}\n".format(debug)
        salida, _ = prueba_main.ejecutar(prefijo + fuente, "main_debug.py")
        return [l for l in salida.splitlines() if l.startswith("[DEBUG] crudo:")]

    def test_apagado_por_defecto(self):
        self.assertEqual(self.correr_main(False), [])

    def test_encendido_imprime_los_crudos_de_cada_vuelta(self):
        lineas = self.correr_main(True)
        import prueba_main
        # Una por vuelta: prueba_main corta en CICLOS pausas y la primera es la del arranque (60 ms).
        self.assertEqual(len(lineas), prueba_main.CICLOS - 1)
        self.assertIn("distancia_cm=sin eco", lineas[0])
        self.assertTrue(any("distancia_cm=50.0" in l for l in lineas))
        self.assertTrue(any("pir=1" in l for l in lineas))
        self.assertTrue(any("ldr_adc=3000" in l for l in lineas))


if __name__ == "__main__":
    unittest.main()
