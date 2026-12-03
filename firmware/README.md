# firmware/

Código MicroPython del ESP32. **Esta carpeta es plana a propósito**: Wokwi web mantiene los archivos en un solo nivel, así que lo que hay aquí se pega tal cual en Wokwi y se copia igual a la placa física. Los módulos se distinguen por prefijo (`sensor_`, `actuador_`), no por subcarpeta.

## Estado actual
- El firmware ya está dividido en módulos, con la lógica y los umbrales de la Etapa 2. `main.py` coordina sensores y controlador; `zonas.py` guarda el estado, `logica.py` decide, `controlador.py` aplica eventos y `historial.py` registra en RAM con escritura CSV comentada. Copia todos los `.py` al mismo nivel en Wokwi o la placa.

## Módulos actuales y previstos
| Archivo | Contenido |
|---|---|
| `main.py` | Solo el ciclo principal (orquesta) |
| `config.py` | `ENTORNO` ("wokwi" / "real"), pines, umbrales, tiempos, tópicos MQTT |
| `secrets_example.py` | Plantilla de credenciales. El `secrets.py` real **no se sube** |
| `logica.py` | Clasificación, histéresis y decisiones que actualizan el estado (sin `machine`) |
| `filtros.py` | Filtros puros de lecturas: mediana del HC-SR04, confirmación de N vueltas, de nivel (PIR) y de tiempo (LDR) (sin `machine`) |
| `zonas.py` | Estado de Sala, Habitación 1 y Habitación 2 |
| `controlador.py` | Ejecuta eventos: LEDs, consola e historial |
| `historial.py` | Registro en RAM y CSV opcional para placa real |
| `sensor_pir.py` | PIR e interrupción |
| `sensor_ultrasonico.py` | HC-SR04 |
| `sensor_ldr.py` | LDR |
| `actuador_leds.py` | 74HC595 |
| `actuador_ventilador.py` | Servo (Wokwi) / motor 5V con driver (real) |
| `red.py` | WiFi, MQTT y reintentos (Etapa 3) |
| `mensajes.py` | Arma el JSON de cada mensaje |

## Zonas y LEDs

| Zona | Sensor (GPIO) | LED (salida del 74HC595) |
|---|---|---|
| Sala | PIR (13) | Rojo (Q7) |
| Habitación 1 | HC-SR04 (TRIG 14 / ECHO 12) | Verde (Q6) |
| Habitación 2 | LDR (AO 34) | **Azul (Q5) y amarillo (Q4)**, siempre juntos |

Q0 a Q3 quedan apagados. La Habitación 2 maneja sus dos LEDs a la vez en modo
automático y con las órdenes del dashboard (encender, apagar y automático):
`zonas.hab2` tiene `"bit"` (Q5) y `"bits_extra"` (Q4), y `controlador.poner_luz()`
enciende o apaga todos los LEDs de la zona. En `config.py`: `BIT_HAB2 = 5` y
`BIT_HAB2_EXTRA = 4`. El contrato MQTT y la telemetría no cambian: la zona sigue
teniendo una sola luz (`HABITACION_2`).

Regla: después de **cada** corte de módulo se prueba en Wokwi que el comportamiento sea idéntico antes de seguir.

`red.py` y `mensajes.py` ya están implementados; la comunicación está desactivada
por defecto. `actuador_ventilador.py` sigue previsto para la Etapa 3.

## Procesamiento local de sensores

El ESP32 limpia las lecturas **antes** de decidir y publicar. La base del filtrado
(`filtros.py`, mediana del HC-SR04 y calentamiento del PIR) es de Jorge Sarmiento.

> **Wokwi:** agrega `filtros.py` al proyecto: en el editor, menú junto a las pestañas
> de archivos → *New file...*, nómbralo `filtros.py` y pega su contenido (al mismo nivel
> que `main.py`). Sin ese archivo, `sensor_ultrasonico.py` no puede importarlo y la
> simulación se detiene con `ImportError`.

### HC-SR04 (Habitación 1)
Cadena de cada vuelta: lectura cruda → rango válido → mediana móvil → confirmación.

| Constante (`config.py`) | Valor | Qué hace |
|---|---|---|
| `US_MIN_CM` / `US_MAX_CM` | 2 / 400 | Fuera de ese rango, o sin eco, la lectura es inválida y no vota |
| `US_VENTANA` | 5 | Mediana de las últimas 5 lecturas (una por vuelta; no bloquea el ciclo) |
| `US_MIN_VALIDAS` | 2 | Con menos lecturas válidas en la ventana, el resultado es "sin lectura" |
| `US_CONFIRMACIONES` | 3 | La presencia cambia solo tras 3 vueltas seguidas que piden lo mismo |

Los mismos valores rigen en Wokwi y en la placa real. En Wokwi, con valores limpios,
solo se nota una demora menor de 1 s; un eco falso o perdido aislado ya no cambia
el estado, y una lectura menor de 2 cm nunca cuenta como presencia.

### PIR (Sala)

| Constante (`config.py`) | Placa real | Wokwi | Qué hace |
|---|---|---|---|
| `PIR_CALENTAMIENTO_S` | 30 | 0 | Tras arrancar se ignoran las interrupciones y el nivel del PIR. La consola avisa `[SALA] PIR calentando N s (se ignora su señal)` y, al terminar, `[SALA] PIR listo` |
| `PIR_CONFIRMAR_MS` | 300 | 0 | La salida del PIR debe seguir en alto ese tiempo para contar como presencia; un pulso más corto (disparo falso) no enciende la luz |

- Con `PIR_CONFIRMAR_MS = 0` el PIR funciona como antes: una interrupción cuenta como
  presencia aunque el nivel ya haya bajado.
- Con confirmación, la interrupción solo se registra como `IRQ_PIR` (consola, historial
  y MQTT) cuando el pulso se confirma. Los pulsos no confirmados no van al historial ni
  a MQTT: solo se cuentan en el ESP32 y, con `DEBUG_SENSORES = True`, se imprimen como
  `[DEBUG] PIR: pulso no confirmado descartado (total N)`.
- Los valores se eligen solos según `ENTORNO`. Para ver los filtros en Wokwi se
  pueden cambiar a mano en `config.py` (por ejemplo, 10 s y 300 ms): el PIR de Wokwi
  mantiene la salida en alto varios segundos, así que la confirmación no le estorba.

### LDR (Habitación 2)

| Constante (`config.py`) | Placa real | Wokwi | Qué hace |
|---|---|---|---|
| `LDR_CONFIRMAR_MS` | 3000 | 1000 | La nueva clase (oscuro o claro) debe mantenerse ese tiempo antes del evento: una sombra breve o un parpadeo no cambian nada |
| `LDR_APORTE_LED` | 0 | 0 | Cuentas de ADC de luz que los propios LEDs de la Habitación 2 (azul y amarillo) agregan al LDR. Si es mayor que 0, se compensan mientras la luz está encendida para que no se apague a sí misma |
| `OSCURO_ES_VALOR_ALTO` | True | True | Orientación del módulo: `True` si la oscuridad da un valor alto |

**Pendiente de calibrar con el módulo real** (todavía no lo tenemos): `UMBRAL_LUZ` (2000),
`HISTERESIS_LUZ` (150), `OSCURO_ES_VALOR_ALTO` y `LDR_APORTE_LED`. Procedimiento sugerido:
1. Activar `DEBUG_SENSORES = True` y anotar `ldr_adc` con la habitación clara y oscura:
   si el valor sube al oscurecer, `OSCURO_ES_VALOR_ALTO = True`; si baja, `False`.
2. Elegir `UMBRAL_LUZ` entre ambos valores y una `HISTERESIS_LUZ` que cubra el ruido.
3. Con la habitación oscura, anotar `ldr_adc` con la luz de la Habitación 2 apagada y
   encendida: la diferencia es `LDR_APORTE_LED`. **Ahora son dos LEDs (azul y amarillo)
   los que pueden alumbrar al sensor**, así que se mide con los dos encendidos a la vez
   (por ejemplo, con la orden "encender" del dashboard), no con uno solo.
4. Mejor aún, separar físicamente el LDR de los dos LEDs (o taparlo) para que el aporte sea 0.

### Telemetría: valores filtrados
Los campos de `lecturas` en la telemetría no cambian de nombre ni de tipo, pero
publican el valor que se usó para decidir:
- `distancia_cm`: la **mediana filtrada**; `null` si no hay lectura válida.
- `pir`: el nivel del PIR después del calentamiento y la confirmación (0 mientras calienta).
- `ldr_adc`: sigue siendo el **promedio de 8 lecturas** del sensor, sin confirmación ni
  compensación del LED, porque hace falta para calibrar.

### Calibración: `DEBUG_SENSORES`
Con `DEBUG_SENSORES = True` (por defecto `False`) cada vuelta imprime por la consola
serial los valores **crudos**:
`[DEBUG] crudo: pir=0 distancia_cm=81.0 ldr_adc=1234`. Nunca se publican por MQTT.

## WiFi, MQTT y JSON (Etapa 3)

Estado inicial seguro: `HABILITAR_RED = False` y `MQTT_SERVIDOR = ""` en
`config.py`. Así se ejecuta únicamente el control local, igual que antes.
No se publica nada hasta elegir un destino, configurarlo y habilitar la red.

1. Copia todos los `.py` de esta carpeta al mismo nivel en Wokwi.
2. Comprueba primero PIR, HC-SR04, LDR y apagado temporizado con la red desactivada.
3. Para una prueba de comunicación, configura el broker elegido y su puerto en
   `config.py`; usa un `MQTT_PREFIJO` propio y un `MQTT_DISPOSITIVO` distinto por placa.
4. Wokwi usa `WIFI_SSID = "Wokwi-GUEST"` y contraseña vacía. Para la placa real,
   copia `secrets_example.py` como `secrets.py`, completa las credenciales allí
   y cambia `ENTORNO = "real"`. No subas ese archivo.
5. Hace falta `umqtt.simple`. Wokwi ofrece esta biblioteca; si la imagen no la
   incluye, instala el paquete oficial en la placa con `mip.install("umqtt.simple")`
   después de conectarla a WiFi. No se instala con `pip` del PC.
6. Abre un suscriptor MQTT antes de arrancar; reemplaza `BROKER_ELEGIDO`:

   ```bash
   mosquitto_sub -h BROKER_ELEGIDO -p 1883 -t "utp-sls/jorge-s194/casa-01/#" -v -q 1
   ```

7. Activa `HABILITAR_RED = True` y reinicia. Debes ver `[RED] Conectando WiFi`
   y después `[RED] MQTT conectado: .../eventos`. Activa cada sensor y comprueba
   los mensajes del suscriptor. Guarda consola y mensajes como evidencia.

La implementación actual es MQTT sin autenticación ni TLS. Para uso real con
un broker privado hay que incorporar esos parámetros y verificar certificados;
no introduzcas contraseñas reales del broker en esta versión. Un broker público
solo sería adecuado para una demostración autorizada con lecturas ficticias.

### Funcionamiento y límites

- `main.py` inicia una sola tarea con `_thread`. Solo esa tarea toca WiFi/sockets;
  el ciclo principal encola los eventos después del control local. No se modifican
  los umbrales, la histéresis, los pines ni los temporizadores.
- Tras un fallo, los reintentos esperan 2, 4, 8, 16 y 32 segundos, y luego 60 segundos como máximo. Al recuperar MQTT, la espera vuelve a 2 segundos para la siguiente caída. Cada intento de WiFi tiene un plazo de 15 segundos.
  La cola conserva hasta 50 eventos. Si se llena, descarta el más viejo y cuenta
  los descartes. No persiste entre reinicios ni promete conservar toda una caída larga.
- Se publica un evento por vuelta del hilo con QoS 1, sin retención. Solo se retira
  de la cola al confirmarse el envío. Una confirmación perdida puede producir
  duplicados: el backend deberá deduplicar por dispositivo, sesión y secuencia.
- `.../conexion` publica un `LATIDO` al conectar y tras 10 segundos sin envíos.
  Sirve para mantener la sesión MQTT; no es una instantánea de las luces ni un
  estado retenido. Todavía no se reciben comandos remotos.
- `umqtt.simple` reciente admite `connect(timeout=...)`; para las versiones antiguas
  se usa `connect()` en el hilo de red. DNS y ciertas esperas internas de esa
  biblioteca pueden tardar más que el timeout. Esto no detiene el hilo de sensores,
  pero puede retrasar la reconexión. Debe verificarse con la imagen real de Wokwi.
- MicroPython considera `_thread` experimental. Las pruebas de CPython verifican
  la separación y la cola; aún hace falta validar el hilo en Wokwi y en la placa.
- Si faltan los módulos de red o no puede crearse el hilo, se informa en consola
  y continúa el control local.

### Contrato JSON v1

Tópico de eventos: `<prefijo>/<dispositivo>/eventos`.

```json
{"version":1,"dispositivo":"casa-01","sesion":"a1b2c3d4","secuencia":1,"tiempo_ms":960,"zona":"HABITACION 1","sensor":"HC-SR04","evento":"PRESENCIA","valor":95,"luz":true}
```

Sensores: `SALA` → `PIR`, `HABITACION 1` → `HC-SR04`, `HABITACION 2` → `LDR`.
Eventos: `IRQ_PIR`, `PRESENCIA`, `SIN_PRESENCIA`, `OSCURIDAD`, `LUZ_SUFICIENTE`,
`LUZ_ENCENDIDA`, `LUZ_APAGADA`. `valor` es un número cuando existe una lectura
asociada, o `""` cuando no aplica. `luz` refleja el estado local de la zona al
encolar. `tiempo_ms` es el contador del ESP32, no una fecha UTC; el backend pondrá
fecha de recepción. Sesión y secuencia se reinician en cada arranque de la red.

Referencias: [WiFi de Wokwi](https://docs.wokwi.com/guides/esp32-wifi),
[umqtt.simple oficial](https://github.com/micropython/micropython-lib/tree/master/micropython/umqtt.simple),
[`_thread` de MicroPython](https://docs.micropython.org/en/latest/library/_thread.html).

## Subir a la placa física (ejemplo)
```bash
mpremote connect COM3 fs cp main.py :main.py
```
Cambia `COM3` por el puerto de tu placa.
