# logica.py: las DECISIONES del sistema (cuándo hay presencia, cuándo está oscuro,
# cuándo se enciende o se apaga una luz).
# Este archivo NO toca hardware, NO imprime y NO guarda historial: solo recibe
# valores, decide y devuelve qué pasó. Ejecutar esas decisiones (LEDs, print,
# historial) es responsabilidad de controlador.py.

import time
import config


# ==================== CLASIFICACIÓN DE LECTURAS ====================
def hay_presencia_distancia(distancia):
    """Habitación 1: True si el HC-SR04 midió algo más cerca que DISTANCIA_PRESENCIA."""
    return distancia is not None and distancia < config.DISTANCIA_PRESENCIA


def esta_oscuro(valor, estaba_oscuro):
    """Habitación 2: clasifica la lectura del LDR con histéresis.
    El umbral cambia según el estado actual para evitar parpadeos cerca del límite."""
    if config.OSCURO_ES_VALOR_ALTO:
        if estaba_oscuro:
            return valor > config.UMBRAL_LUZ - config.HISTERESIS_LUZ
        return valor > config.UMBRAL_LUZ + config.HISTERESIS_LUZ
    if estaba_oscuro:
        return valor < config.UMBRAL_LUZ + config.HISTERESIS_LUZ
    return valor < config.UMBRAL_LUZ - config.HISTERESIS_LUZ


def compensar_aporte_led(valor, led_encendido):
    """Habitación 2: quita del valor del LDR la luz que agregan sus propios LEDs (azul y
    amarillo; LDR_APORTE_LED cuentas de ADC), para que la luz encendida no parezca luz ambiente."""
    if not led_encendido or not config.LDR_APORTE_LED:
        return valor
    if config.OSCURO_ES_VALOR_ALTO:
        return valor + config.LDR_APORTE_LED   # la luz baja el valor: se devuelve lo que bajó
    return valor - config.LDR_APORTE_LED       # la luz sube el valor: se resta


# ==================== DECISIÓN POR ZONA ====================
# Cada función actualiza el estado de la zona (el diccionario "zona") y devuelve
# una lista con los EVENTOS que ocurrieron en esta vuelta (puede estar vacía).

def evaluar_zona_presencia(zona, hay_presencia, ahora, manual_apagado=False):
    """Sala y Habitación 1: enciende con presencia y apaga tras TIEMPO_APAGADO.
    Eventos posibles: PRESENCIA, SIN_PRESENCIA, LUZ_ENCENDIDA, LUZ_APAGADA."""
    eventos = []

    # Evento solo cuando cambia el estado del sensor
    if hay_presencia and not zona["presencia"]:
        eventos.append("PRESENCIA")
    elif not hay_presencia and zona["presencia"]:
        eventos.append("SIN_PRESENCIA")
    zona["presencia"] = hay_presencia

    if manual_apagado or zona.get("modo", "auto") == "manual":
        objetivo = False if manual_apagado else zona["manual"]
        if zona["luz"] != objetivo:
            zona["luz"] = objetivo
            eventos.append("LUZ_ENCENDIDA" if objetivo else "LUZ_APAGADA")
        return eventos

    if hay_presencia:
        zona["ultima"] = ahora   # reinicia el contador de apagado
        if not zona["luz"]:
            zona["luz"] = True
            eventos.append("LUZ_ENCENDIDA")
    elif zona["luz"]:
        if time.ticks_diff(ahora, zona["ultima"]) >= config.TIEMPO_APAGADO * 1000:
            zona["luz"] = False
            eventos.append("LUZ_APAGADA")

    return eventos


def evaluar_zona_ldr(zona, valor, oscuro=None):
    """Habitación 2: enciende con poca luz y apaga con luz suficiente.
    'oscuro' es la clasificación ya confirmada; si no se da, se calcula con esta_oscuro().
    Eventos posibles: OSCURIDAD, LUZ_ENCENDIDA, LUZ_SUFICIENTE, LUZ_APAGADA."""
    eventos = []
    if oscuro is None:
        oscuro = esta_oscuro(valor, zona["oscuro"])

    if oscuro != zona["oscuro"]:
        eventos.append("OSCURIDAD" if oscuro else "LUZ_SUFICIENTE")
    zona["oscuro"] = oscuro
    objetivo = zona["manual"] if zona.get("modo", "auto") == "manual" else oscuro
    if zona["luz"] != objetivo:
        zona["luz"] = objetivo
        eventos.append("LUZ_ENCENDIDA" if objetivo else "LUZ_APAGADA")
    return eventos
