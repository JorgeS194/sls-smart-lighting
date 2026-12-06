# config.py: todo lo que se puede ajustar vive aquí.

# ENTORNO se detecta solo: "real" si en la placa existe secrets.py (credenciales del
# WiFi, obligatorio en la placa física) y "wokwi" si no existe (el repo nunca lo
# incluye: .gitignore). No hace falta editarlo a mano.
ENTORNO = "wokwi"   # "wokwi" o "real" (red.py carga secrets.py al iniciar)
import os as _os
try:
    # os.stat y no "import secrets": el Python del PC trae un módulo con ese nombre.
    _os.stat("secrets.py")
    SECRETS_PY = True
    ENTORNO = "real"
except OSError:
    SECRETS_PY = False

# ==================== COMUNICACIÓN (ETAPA 3) ====================
HABILITAR_RED = True           # WiFi/MQTT en Wokwi y en la placa real
HABILITAR_ORDENES_MQTT = True  # órdenes del dashboard (encender/apagar/auto) en los dos entornos
WIFI_SSID = "Wokwi-GUEST"
WIFI_PASS = ""
MQTT_SERVIDOR = "broker.emqx.io"  # broker público de prueba, sin autenticación (solo demo con LEDs)
MQTT_PUERTO = 1883
MQTT_PREFIJO = "utp-sls/jorge-s194"
MQTT_DISPOSITIVO = "demo-sala-francesco" if ENTORNO == "wokwi" else "casa-01"
MQTT_PREFIJO_TELEMETRIA = "utp/ds8/1gs133/sls-smart-lighting"
TELEMETRIA_INTERVALO_MS = 2000
MQTT_KEEPALIVE = 30
# Espera máxima de cada operación MQTT (conectar, PUBACK). En la placa real, una red
# móvil (hotspot) tiene picos de varios segundos: con 3 s la conexión se caía (ETIMEDOUT).
RED_TIMEOUT_S = 3 if ENTORNO == "wokwi" else 10
RED_REINTENTO_MS = 2000
RED_REINTENTO_MAX_MS = 60000
RED_WIFI_TIMEOUT_MS = 15000
RED_LATIDO_MS = 10000
RED_MAX_PENDIENTES = 50
RED_VIGILANCIA_MS = 5000   # si main.py no muestrea en este tiempo (Ctrl+C, error), la red se detiene

# ==================== CONFIGURACIÓN (puedes modificarla) ====================
TIEMPO_APAGADO = 5          # segundos que la luz sigue encendida tras perder la presencia (Sala y Habitación 1)
DISTANCIA_PRESENCIA = 100   # cm: si el HC-SR04 mide menos que esto, hay presencia
UMBRAL_LUZ = 2000           # valor del ADC (0-4095) que separa "oscuro" de "claro" (PENDIENTE DE CALIBRAR)
HISTERESIS_LUZ = 150        # margen para evitar parpadeos cerca del umbral (PENDIENTE DE CALIBRAR)
OSCURO_ES_VALOR_ALTO = True # True: oscuridad = valor ADC alto | False: oscuridad = valor ADC bajo (depende del módulo: PENDIENTE DE CALIBRAR)
DEPURAR_LDR = False         # True: imprime el valor del LDR cada segundo (para calibrar el umbral)
DEBUG_SENSORES = False      # True: imprime por consola serial los valores CRUDOS de cada vuelta (calibración; nunca se publica por MQTT)
PAUSA_CICLO_MS = 100        # pausa entre cada revisión de los sensores
ARCHIVO_CSV = "historial.csv"   # archivo donde se guarda el historial (solo ESP32 real)
MAX_HISTORIAL = 50              # eventos que se conservan en memoria RAM

# ==================== FILTRADO DE SENSORES (el hardware real es ruidoso) ====================
# El filtro del HC-SR04 está activo también en Wokwi, para probar en la simulación lo mismo
# que correrá en la placa (con valores limpios solo agrega una demora de menos de 1 s).
REAL = ENTORNO == "real"
US_VENTANA = 5                       # lecturas del HC-SR04 que se combinan (mediana)
US_MIN_VALIDAS = 2                   # mínimo de lecturas buenas en la ventana; si no, None
US_MIN_CM = 2                        # el HC-SR04 no mide bien por debajo de 2 cm
US_MAX_CM = 400                      # ni por encima de 4 m (mismo rango que valida el backend)
US_CONFIRMACIONES = 3                # vueltas seguidas que deben coincidir para cambiar la presencia
PIR_CALENTAMIENTO_S = 30 if REAL else 0   # el PIR real da disparos falsos al encender
PIR_CONFIRMAR_MS = 300 if REAL else 0     # ms que la salida del PIR debe seguir en alto para contar (0 = sin confirmación)
# LDR (Habitación 2). PENDIENTE DE CALIBRAR con el módulo real: UMBRAL_LUZ, HISTERESIS_LUZ,
# OSCURO_ES_VALOR_ALTO y LDR_APORTE_LED (medirlos con DEBUG_SENSORES = True).
LDR_CONFIRMAR_MS = 3000 if REAL else 1000  # ms que la nueva clase (oscuro/claro) debe mantenerse: una sombra breve no cambia nada
LDR_APORTE_LED = 0                          # cuentas de ADC de luz que los LEDs de la Habitación 2 (azul y amarillo) agregan al LDR (0 = sin compensar)

# ==================== PINES (según tu circuito) ====================
PIN_PIR = 13            # Sala: salida del PIR
PIN_TRIG = 14          # Habitación 1: TRIG del HC-SR04
PIN_ECHO = 12           # Habitación 1: ECHO del HC-SR04
PIN_LDR = 34               # Habitación 2: salida analógica (AO) del LDR

PIN_DS = 21            # 74HC595: DS   (datos)
PIN_STCP = 22          # 74HC595: STCP (latch)
PIN_SHCP = 23          # 74HC595: SHCP (reloj)

# Salidas del 74HC595 asignadas a cada LED
BIT_SALA = 7   # Q7 -> LED rojo
BIT_HAB1 = 6   # Q6 -> LED verde
BIT_HAB2 = 5   # Q5 -> LED azul
BIT_HAB2_EXTRA = 4   # Q4 -> LED amarillo: segunda luz de la Habitación 2 (se enciende junto con Q5)

# ==================== VENTILADOR (Sala) ====================
PIN_VENTILADOR = 25          # Wokwi: PWM del servo | real: base del 2N2222 (a través de 1 kΩ)
MOTOR_ACTIVO_EN_ALTO = True  # real: True si el motor gira con el pin en 1 (NPN del lado de tierra)
VENTILADOR_ANGULO_REPOSO = 0     # Wokwi: ángulo del servo con el ventilador apagado
VENTILADOR_ANGULO_A = 30         # Wokwi: extremos del barrido mientras está encendido
VENTILADOR_ANGULO_B = 150
VENTILADOR_PASO_MS = 400         # Wokwi: ms entre cada paso del barrido (no bloquea el ciclo)
# Qué sensor decide el ventilador:
#   "ultrasonico": HC-SR04 de la Habitación 1 (objeto cercano, ver DISTANCIA_VENTILADOR_US_CM)
#   "pir"        : PIR de la Sala (disparos o presencia continua)
MODO_VENTILADOR = "ultrasonico"
# --- modo "pir" ---
DISPAROS_VENTILADOR = 5      # modo "pir": disparos confirmados del PIR que encienden el ventilador...
VENTANA_VENTILADOR_S = 60    # modo "pir": ...si ocurren dentro de esta ventana (s)
PRESENCIA_VENTILADOR_S = 30  # modo "pir": o si el PIR lleva este tiempo seguido en alto (presencia continua, s)
APAGADO_VENTILADOR_S = 30    # modo "pir": se apaga tras este tiempo sin presencia en la Sala (s)
# --- modo "ultrasonico" ---
DISTANCIA_VENTILADOR_US_CM = 10  # modo "ultrasonico": se enciende si el HC-SR04 mide <= esta distancia (cm)
APAGADO_VENTILADOR_US_S = 5      # modo "ultrasonico": se apaga tras este tiempo seguido sin objeto tan cerca (s)
