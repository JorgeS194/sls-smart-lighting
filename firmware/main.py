import time
import config
import logica
import zonas
import controlador
import sensor_pir
import sensor_ldr
import sensor_ultrasonico
import filtros
import actuador_leds
import actuador_ventilador
import historial
import red

# main.py SOLO arma el ciclo principal: lee sensores y le pasa los valores al controlador.
# Dónde vive cada cosa:
#   config.py              -> constantes y números de pin
#   sensor_pir.py          -> PIR + interrupción (hubo_interrupcion(), hay_movimiento())
#   sensor_ultrasonico.py  -> HC-SR04 (medir_cm())
#   sensor_ldr.py          -> LDR (leer())
#   logica.py              -> decisiones (hay_presencia_distancia(), evaluar_zona_*())
#   zonas.py               -> estado de cada zona (zonas.sala, zonas.hab1, zonas.hab2)
#   controlador.py         -> ejecuta los eventos (procesar_presencia(), procesar_ldr())
#   actuador_leds.py       -> 74HC595 (poner(bit, encendido), apagar_todos())
#   actuador_ventilador.py -> ventilador: servo en Wokwi, motor DC en la placa real
#   historial.py           -> historial de eventos y CSV (registrar_evento())
#   red.py                 -> cola de eventos y WiFi/MQTT en otro hilo
#   mensajes.py            -> contrato JSON de eventos (usado por red.py)

# ==================== INICIO ====================
actuador_leds.apagar_todos()   # todos los LEDs apagados al iniciar

print("=================================")
print(" CASA INTELIGENTE - ESP32")
print("=================================")
print("Sistema iniciado correctamente")
print("[CONFIG] Entorno: {} ({}), dispositivo {}".format(
    config.ENTORNO, "secrets.py encontrado" if config.SECRETS_PY else "sin secrets.py",
    config.MQTT_DISPOSITIVO))
print("Lectura inicial del LDR: {} (UMBRAL_LUZ = {})\n".format(sensor_ldr.leer(), config.UMBRAL_LUZ))
if config.MODO_VENTILADOR == "ultrasonico":
    print("[VENTILADOR] Modo ultrasonico: objeto a <= {} cm en la Habitacion 1".format(
        config.DISTANCIA_VENTILADOR_US_CM))
elif config.MODO_VENTILADOR == "pir":
    print("[VENTILADOR] Modo pir: disparos o presencia continua en la Sala")
else:
    print("[VENTILADOR] MODO_VENTILADOR desconocido ({!r}): ventilador desactivado".format(
        config.MODO_VENTILADOR))

ultimo_debug = time.ticks_ms()
inicio_pir = time.ticks_ms()   # el PIR real necesita calentarse: sus disparos iniciales se ignoran
if config.PIR_CALENTAMIENTO_S:
    print("[SALA] PIR calentando {} s (se ignora su señal)".format(config.PIR_CALENTAMIENTO_S))

# Calentamiento del HC-SR04: se descarta la primera medición y se espera
# a que termine cualquier eco pendiente (el sensor necesita ~60 ms entre mediciones).
sensor_ultrasonico.medir_cm()
time.sleep_ms(60)
red.iniciar()  # WiFi/MQTT en otro hilo; no espera la conexión para leer sensores

# Habitación 1: la presencia solo cambia tras US_CONFIRMACIONES vueltas seguidas que coinciden.
confirmacion_hab1 = filtros.Confirmacion(config.US_CONFIRMACIONES)
# Sala: el nivel del PIR solo cuenta si sigue en alto PIR_CONFIRMAR_MS (0 = sin confirmación).
confirmacion_pir = filtros.ConfirmacionNivel(config.PIR_CONFIRMAR_MS)
# Habitación 2: la clase oscuro/claro solo cambia si se mantiene LDR_CONFIRMAR_MS.
confirmacion_ldr = filtros.ConfirmacionTiempo(config.LDR_CONFIRMAR_MS, zonas.hab2["oscuro"])
pir_listo = not config.PIR_CALENTAMIENTO_S   # para avisar UNA vez cuando termina el calentamiento
irq_pendiente = False   # con confirmación: interrupción que espera a que el pulso se confirme
pir_descartados = 0     # pulsos no confirmados: solo se cuentan aquí (no van al historial ni a MQTT)


def registrar_irq_pir():
    """Consola, historial y MQTT de una interrupción del PIR que cuenta."""
    print("[SALA] Interrupcion de hardware del PIR (IRQ #{})".format(sensor_pir.contador()))
    historial.registrar_evento("SALA", "IRQ_PIR", sensor_pir.contador())
    red.encolar("SALA", "IRQ_PIR", sensor_pir.contador(), zonas.sala["luz"])


# ==================== CICLO PRINCIPAL ====================
zonas_luces = {"SALA": zonas.sala, "HABITACION_1": zonas.hab1, "HABITACION_2": zonas.hab2}
zonas_orden = dict(zonas_luces, VENTILADOR=zonas.ventilador)   # el dashboard también ordena al ventilador
ventilador_modo_antes = "auto"
while True:
    # Sala: PIR (por interrupción de hardware + lectura del nivel)
    calentando = time.ticks_diff(time.ticks_ms(), inicio_pir) < config.PIR_CALENTAMIENTO_S * 1000
    if calentando:
        sensor_pir.descartar_interrupcion()
        hubo_irq = False
    else:
        hubo_irq = sensor_pir.hubo_interrupcion()   # True una sola vez por interrupción
    disparo_pir = False   # True si en esta vuelta se registró un disparo confirmado (ventilador)
    if not calentando and not pir_listo:
        print("[SALA] PIR listo")
        pir_listo = True
    nivel_pir = sensor_pir.hay_movimiento() and not calentando
    pir = confirmacion_pir.actualizar(nivel_pir, time.ticks_ms())
    if hubo_irq and config.PIR_CONFIRMAR_MS == 0:
        registrar_irq_pir()        # sin confirmación: cada interrupción se registra, como antes
        disparo_pir = True
    elif hubo_irq:
        irq_pendiente = True       # con confirmación: se registra solo si el pulso se confirma
    if irq_pendiente and pir:
        irq_pendiente = False
        registrar_irq_pir()
        disparo_pir = True
    elif irq_pendiente and not nivel_pir:
        irq_pendiente = False      # pulso no confirmado: solo se cuenta localmente
        pir_descartados += 1
        if config.DEBUG_SENSORES:
            print("[DEBUG] PIR: pulso no confirmado descartado (total {})".format(pir_descartados))
    ordenes = {}
    orden = red.tomar_orden()
    while orden is not None:
        controlador.aplicar_orden(zonas_orden[orden["zona"]], orden)
        ordenes[orden["zona"]] = orden["id"]
        orden = red.tomar_orden()
    # Sin confirmación, una interrupción cuenta aunque el nivel ya haya bajado (pulso corto);
    # con confirmación, solo cuenta el nivel sostenido.
    irq_cuenta = hubo_irq and config.PIR_CONFIRMAR_MS == 0
    controlador.procesar_presencia(zonas.sala, irq_cuenta or pir)

    # Sala: ventilador. En modo manual (orden del dashboard) manda la orden; en automático
    # decide MODO_VENTILADOR: "pir" aquí (DISPAROS_VENTILADOR disparos confirmados del PIR en
    # VENTANA_VENTILADOR_S o PRESENCIA_VENTILADOR_S de presencia continua; se apaga tras
    # APAGADO_VENTILADOR_S sin presencia) o "ultrasonico" más abajo, tras medir la Habitación 1.
    if zonas.ventilador["modo"] == "auto" and ventilador_modo_antes == "manual":
        logica.reiniciar_ventilador(zonas.ventilador, time.ticks_ms())
    ventilador_modo_antes = zonas.ventilador["modo"]
    if zonas.ventilador["modo"] == "manual":
        if zonas.ventilador["manual"] != actuador_ventilador.esta_encendido():
            if zonas.ventilador["manual"]:
                actuador_ventilador.encender()
                print("[VENTILADOR] Encendido (orden manual)")
            else:
                actuador_ventilador.apagar()
                print("[VENTILADOR] Apagado (orden manual)")
    elif config.MODO_VENTILADOR == "pir":
        accion = logica.decidir_ventilador(zonas.ventilador, disparo_pir, zonas.sala["presencia"],
                                           actuador_ventilador.esta_encendido(), time.ticks_ms())
        if accion == "ENCENDER_DISPAROS":
            actuador_ventilador.encender()
            print("[VENTILADOR] Encendido ({} disparos del PIR en {} s)".format(
                config.DISPAROS_VENTILADOR, config.VENTANA_VENTILADOR_S))
        elif accion == "ENCENDER_PRESENCIA":
            actuador_ventilador.encender()
            print("[VENTILADOR] Encendido (presencia continua {} s en la Sala)".format(
                config.PRESENCIA_VENTILADOR_S))
        elif accion == "APAGAR":
            actuador_ventilador.apagar()
            print("[VENTILADOR] Apagado ({} s sin presencia en la Sala)".format(config.APAGADO_VENTILADOR_S))

    # Habitación 1: HC-SR04
    distancia = sensor_ultrasonico.medir_filtrado_cm()
    hay_alguien = confirmacion_hab1.actualizar(logica.hay_presencia_distancia(distancia))
    dato_hab1 = int(distancia) if hay_alguien and distancia is not None else ""
    controlador.procesar_presencia(zonas.hab1, hay_alguien, dato_hab1)

    # Ventilador en modo "ultrasonico": usa la misma distancia filtrada que el LED verde,
    # con su propio umbral (DISTANCIA_VENTILADOR_US_CM) y su propio apagado (APAGADO_VENTILADOR_US_S).
    if zonas.ventilador["modo"] == "auto" and config.MODO_VENTILADOR == "ultrasonico":
        accion = logica.decidir_ventilador_distancia(zonas.ventilador, distancia,
                                                     actuador_ventilador.esta_encendido(), time.ticks_ms())
        if accion == "ENCENDER_DISTANCIA":
            actuador_ventilador.encender()
            print("[VENTILADOR] Encendido (objeto a {:.1f} cm <= {} cm)".format(
                distancia, config.DISTANCIA_VENTILADOR_US_CM))
        elif accion == "APAGAR_DISTANCIA":
            actuador_ventilador.apagar()
            print("[VENTILADOR] Apagado (sin objeto cercano por {} s)".format(config.APAGADO_VENTILADOR_US_S))
    actuador_ventilador.actualizar()   # un paso del barrido del servo, si toca (no bloquea)

    # Habitación 2: LDR
    valor_ldr = sensor_ldr.leer()   # promedio de 8 lecturas: es lo que se publica (ldr_adc)
    valor_decision = logica.compensar_aporte_led(valor_ldr, zonas.hab2["luz"])
    candidato = logica.esta_oscuro(valor_decision, zonas.hab2["oscuro"])
    oscuro = confirmacion_ldr.actualizar(candidato, time.ticks_ms())
    controlador.procesar_ldr(zonas.hab2, valor_ldr, oscuro)
    modos = {nombre: zona["modo"] for nombre, zona in zonas_luces.items()}   # solo las luces
    ventilador = {"encendido": actuador_ventilador.esta_encendido(), "modo": zonas.ventilador["modo"]}
    red.muestrear(pir, valor_ldr, distancia, zonas.sala["luz"],
                  zonas.hab1["luz"], zonas.hab2["luz"], modos, ordenes, ventilador)

    # Ayuda de calibración (opcional): valores CRUDOS por consola serial, nunca por MQTT
    if config.DEBUG_SENSORES:
        cruda = sensor_ultrasonico.ultima_cruda_cm()
        print("[DEBUG] crudo: pir={} distancia_cm={} ldr_adc={}".format(
            int(sensor_pir.hay_movimiento()),
            "sin eco" if cruda is None else "{:.1f}".format(cruda), valor_ldr))

    # Ayuda de calibración del LDR (opcional)
    if config.DEPURAR_LDR and time.ticks_diff(time.ticks_ms(), ultimo_debug) >= 1000:
        print("[DEBUG] LDR = {}".format(valor_ldr))
        ultimo_debug = time.ticks_ms()

    time.sleep_ms(config.PAUSA_CICLO_MS)
