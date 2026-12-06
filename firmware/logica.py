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


# ==================== VENTILADOR (Sala) ====================
def decidir_ventilador(estado, disparo, presencia, encendido, ahora):
    """Sala: decide si el ventilador debe encenderse o apagarse.
    - Se enciende si se cumple cualquiera de los dos criterios:
      a) DISPAROS_VENTILADOR disparos confirmados del PIR dentro de VENTANA_VENTILADOR_S
         segundos (los disparos más viejos se descartan), o
      b) presencia continua: el PIR (ya filtrado) lleva PRESENCIA_VENTILADOR_S segundos
         seguidos en alto. Cubre el PIR en modo "H", que no da flancos nuevos.
    - Se apaga tras APAGADO_VENTILADOR_S segundos sin presencia en la Sala; cada
      presencia o disparo nuevo reinicia esa cuenta (con el PIR en alto no se apaga).
    'estado' es zonas.ventilador; 'encendido' viene de actuador_ventilador.
    Devuelve "ENCENDER_DISPAROS", "ENCENDER_PRESENCIA", "APAGAR" o None (sin cambio)."""
    disparos = estado["disparos"]
    if disparo:
        disparos.append(ahora)
    ventana = config.VENTANA_VENTILADOR_S * 1000
    while disparos and time.ticks_diff(ahora, disparos[0]) >= ventana:
        disparos.pop(0)
    if presencia or disparo:
        estado["ultima_presencia"] = ahora
    if presencia:
        if estado["desde_presencia"] is None:
            estado["desde_presencia"] = ahora   # empieza una presencia continua
    else:
        estado["desde_presencia"] = None
    if not encendido:
        if len(disparos) >= config.DISPAROS_VENTILADOR:
            del disparos[:]   # para volver a encenderlo hacen falta disparos nuevos
            return "ENCENDER_DISPAROS"
        desde = estado["desde_presencia"]
        if desde is not None and time.ticks_diff(ahora, desde) >= config.PRESENCIA_VENTILADOR_S * 1000:
            del disparos[:]
            return "ENCENDER_PRESENCIA"
        return None
    if time.ticks_diff(ahora, estado["ultima_presencia"]) >= config.APAGADO_VENTILADOR_S * 1000:
        del disparos[:]
        return "APAGAR"
    return None


def decidir_ventilador_distancia(estado, distancia, encendido, ahora):
    """Modo "ultrasonico": decide el ventilador con el HC-SR04 de la Habitación 1.
    - Se enciende si la distancia (ya filtrada) es <= DISTANCIA_VENTILADOR_US_CM.
    - Se apaga cuando pasan APAGADO_VENTILADOR_US_S segundos SEGUIDOS sin un objeto
      tan cerca (más lejos o sin eco); si el objeto vuelve, la cuenta se reinicia.
    'estado' es zonas.ventilador (usa "lejos_desde"); 'encendido' viene de actuador_ventilador.
    Devuelve "ENCENDER_DISTANCIA", "APAGAR_DISTANCIA" o None (sin cambio)."""
    cerca = distancia is not None and distancia <= config.DISTANCIA_VENTILADOR_US_CM
    if cerca:
        estado["lejos_desde"] = None
        return None if encendido else "ENCENDER_DISTANCIA"
    if not encendido:
        estado["lejos_desde"] = None
        return None
    if estado["lejos_desde"] is None:
        estado["lejos_desde"] = ahora      # empieza la cuenta sin objeto cercano
    if time.ticks_diff(ahora, estado["lejos_desde"]) >= config.APAGADO_VENTILADOR_US_S * 1000:
        estado["lejos_desde"] = None
        return "APAGAR_DISTANCIA"
    return None


def reiniciar_ventilador(estado, ahora):
    """Al volver a modo automático: olvida los disparos y la presencia de antes, para
    que el criterio empiece de cero (el apagado cuenta 30 s desde este momento en modo
    "pir" y 5 s en modo "ultrasonico")."""
    del estado["disparos"][:]
    estado["ultima_presencia"] = ahora
    estado["desde_presencia"] = None
    estado["lejos_desde"] = None
