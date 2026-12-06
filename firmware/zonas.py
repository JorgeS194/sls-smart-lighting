# zonas.py: el ESTADO de cada zona de la casa (qué está pasando en cada una ahora mismo).
# Este archivo SOLO guarda datos: no lee sensores, no decide y no toca LEDs.
#   - logica.py actualiza estos diccionarios (presencia, luz, oscuro, ultima).
#   - main.py los pasa a controlador.py, que aplica los eventos y usa "bit" (y "bits_extra",
#     si la zona tiene más de un LED) para encender o apagar su luz.
# Los diccionarios se comparten por referencia: todos los archivos ven los mismos
# objetos, así que NUNCA hay que reasignarlos (zonas.sala = ...), solo modificar sus claves.

import config

# Sala (PIR): presencia + temporizador de apagado.
sala = {"nombre": "SALA", "bit": config.BIT_SALA,
        "presencia": False, "luz": False, "ultima": 0, "modo": "auto", "manual": False}

# Habitación 1 (HC-SR04): presencia por distancia + temporizador de apagado.
hab1 = {"nombre": "HABITACION 1", "bit": config.BIT_HAB1,
        "presencia": False, "luz": False, "ultima": 0, "modo": "auto", "manual": False}

# Habitación 2 (LDR): oscuridad con histéresis (no usa temporizador). Su luz son dos LEDs: Q5 y Q4.
hab2 = {"nombre": "HABITACION 2", "bit": config.BIT_HAB2, "bits_extra": (config.BIT_HAB2_EXTRA,),
        "oscuro": False, "luz": False, "modo": "auto", "manual": False}

# Ventilador de la Sala: tiempos (ticks_ms) de los últimos disparos confirmados del PIR,
# de la última vez que hubo presencia y de cuándo empezó la presencia continua actual
# (None si ahora no hay presencia). Si está encendido lo dice actuador_ventilador.
# "lejos_desde" (modo "ultrasonico"): desde cuándo no hay un objeto cercano (None = hay uno).
# "modo" y "manual" funcionan igual que en las luces (órdenes del dashboard).
ventilador = {"nombre": "VENTILADOR", "disparos": [], "ultima_presencia": 0,
              "desde_presencia": None, "lejos_desde": None, "modo": "auto", "manual": False}
