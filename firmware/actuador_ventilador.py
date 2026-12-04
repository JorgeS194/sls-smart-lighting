# actuador_ventilador.py: ventilador de la casa inteligente.
# Este archivo SOLO enciende y apaga el ventilador. Decidir CUÁNDO hacerlo
# (temperatura, orden del dashboard...) NO es responsabilidad de este archivo.
#
# El resto del proyecto usa siempre las mismas 4 funciones, sin saber qué hay detrás:
#   encender()      -> el ventilador debe estar funcionando
#   apagar()        -> el ventilador debe estar detenido
#   actualizar()    -> llamarla en cada vuelta del ciclo principal (ver nota abajo)
#   esta_encendido()-> True / False
#
# Lo único que cambia entre Wokwi y la placa real es el HARDWARE, y eso vive aquí:
#   Wokwi : servo (no existe un motor DC en Wokwi). Señal PWM de 50 Hz.
#   Real  : motor DC de 5 V detrás de un transistor NPN. Señal digital: el nivel que
#           enciende el motor lo fija MOTOR_ACTIVO_EN_ALTO en config.py.

import time
from machine import Pin, PWM
import config

_encendido = False
_ultimo_paso = 0       # solo lo usa el servo (barrido)
_lado_a = True         # solo lo usa el servo: en qué extremo está el barrido

if config.ENTORNO == "wokwi":
    # ---------- SERVO (Wokwi) ----------
    # Un servo no entiende "1" o "0": necesita pulsos cada 20 ms (50 Hz) y el ANCHO
    # del pulso es el ángulo (0.5 ms = 0°, 2.5 ms = 180°).
    _FREQ_HZ = 50
    _PERIODO_US = 1_000_000 // _FREQ_HZ          # 20 000 us
    _servo = PWM(Pin(config.PIN_VENTILADOR), freq=_FREQ_HZ)

    def _mover(angulo):
        pulso_us = 500 + (angulo * 2000) // 180             # 0° -> 500 us, 180° -> 2500 us
        _servo.duty_u16(pulso_us * 65535 // _PERIODO_US)    # 16 bits: 65535 = 100 % del periodo

    _mover(config.VENTILADOR_ANGULO_REPOSO)

    def _salida(encendido):
        global _ultimo_paso, _lado_a
        if encendido:
            _lado_a = True
            _ultimo_paso = time.ticks_ms()
            _mover(config.VENTILADOR_ANGULO_A)
        else:
            _mover(config.VENTILADOR_ANGULO_REPOSO)

    def _barrido():
        """Mientras está encendido, el servo va y viene para que se vea que 'gira'."""
        global _ultimo_paso, _lado_a
        if time.ticks_diff(time.ticks_ms(), _ultimo_paso) >= config.VENTILADOR_PASO_MS:
            _ultimo_paso = time.ticks_ms()
            _lado_a = not _lado_a
            _mover(config.VENTILADOR_ANGULO_A if _lado_a else config.VENTILADOR_ANGULO_B)

else:
    # ---------- MOTOR DC 5 V (placa real) ----------
    # El GPIO NO alimenta el motor: solo maneja la base del transistor (con resistencia).
    # Nivel activo = transistor conduce = motor gira. Nivel inactivo = motor parado.
    _ACTIVO = 1 if config.MOTOR_ACTIVO_EN_ALTO else 0
    _INACTIVO = 1 - _ACTIVO
    _pin = Pin(config.PIN_VENTILADOR, Pin.OUT, value=_INACTIVO)   # arranca apagado

    def _salida(encendido):
        _pin.value(_ACTIVO if encendido else _INACTIVO)

    def _barrido():
        pass   # el motor no necesita nada más: se queda girando solo


def encender():
    global _encendido
    if not _encendido:          # repetir la orden no repite el movimiento
        _encendido = True
        _salida(True)


def apagar():
    global _encendido
    if _encendido:
        _encendido = False
        _salida(False)


def actualizar():
    """Llamar en cada vuelta de main.py. En la placa real no hace nada."""
    if _encendido:
        _barrido()


def esta_encendido():
    return _encendido
