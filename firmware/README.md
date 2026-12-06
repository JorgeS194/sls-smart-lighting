# firmware/

Código MicroPython del ESP32. **Esta carpeta es plana a propósito**: Wokwi web mantiene los archivos en un solo nivel, así que lo que hay aquí se pega tal cual en Wokwi y se copia igual a la placa física. Los módulos se distinguen por prefijo (`sensor_`, `actuador_`), no por subcarpeta.

## Estado actual
- El firmware ya está dividido en módulos, con la lógica y los umbrales de la Etapa 2. `main.py` coordina sensores y controlador; `zonas.py` guarda el estado, `logica.py` decide, `controlador.py` aplica eventos y `historial.py` registra en RAM con escritura CSV comentada. Copia todos los `.py` al mismo nivel en Wokwi o la placa.

## Módulos actuales y previstos
| Archivo | Contenido |
|---|---|
| `main.py` | Solo el ciclo principal (orquesta) |
| `config.py` | `ENTORNO` (se detecta solo: "real" si existe `secrets.py`, "wokwi" si no), pines, umbrales, tiempos, tópicos MQTT |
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
| `actuador_ventilador.py` | Ventilador de la Sala: servo en Wokwi / motor DC de 5 V con 2N2222 en la placa real (GPIO25) |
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
por defecto. `actuador_ventilador.py` está implementado (ver "Ventilador (Sala)").

## Ventilador (Sala)

`actuador_ventilador.py` (diseño de Jorge Sarmiento) ofrece siempre las mismas cuatro
funciones: `encender()`, `apagar()`, `actualizar()` y `esta_encendido()`. Lo único que
cambia es el hardware, según `ENTORNO`:

| | Wokwi (`ENTORNO = "wokwi"`) | Placa real (`ENTORNO = "real"`) |
|---|---|---|
| Qué hay en GPIO25 | Servo (Wokwi no tiene motores DC) | Base del 2N2222 que maneja el motor DC de 5 V |
| Señal | PWM de 50 Hz | Digital: nivel activo según `MOTOR_ACTIVO_EN_ALTO` |
| Encendido | El servo barre entre dos ángulos (un paso por llamada a `actualizar()`, con `ticks_ms`, sin `sleep`) | El motor gira |
| Apagado | Servo en el ángulo de reposo | Pin en el nivel inactivo (también al arrancar) |

### Modo del ventilador: `MODO_VENTILADOR`

En `config.py`, `MODO_VENTILADOR` elige qué sensor decide el ventilador, sin tocar código:

| Valor | Sensor | Enciende | Apaga |
|---|---|---|---|
| `"ultrasonico"` (**por defecto**) | HC-SR04 de la Habitación 1 | Objeto a `<= DISTANCIA_VENTILADOR_US_CM` (10 cm) | Tras `APAGADO_VENTILADOR_US_S` (5 s) **seguidos** sin objeto tan cerca |
| `"pir"` | PIR de la Sala | 5 disparos en 60 s o 30 s de presencia continua | Tras `APAGADO_VENTILADOR_S` (30 s) sin presencia |

Para cambiarlo basta con editar la línea y volver a subir `config.py` a la placa:
```python
MODO_VENTILADOR = "pir"          # o "ultrasonico"
```
Al arrancar, la consola dice qué modo está activo, por ejemplo
`[VENTILADOR] Modo ultrasonico: objeto a <= 10 cm en la Habitacion 1`. Con un valor
desconocido avisa `MODO_VENTILADOR desconocido (...)` y el ventilador queda apagado
(las luces siguen funcionando).

### Modo "ultrasonico" (por defecto)

Criterio en `logica.decidir_ventilador_distancia()`, llamado en cada vuelta de `main.py`
justo después de medir la Habitación 1. Usa la **misma distancia filtrada** (mediana de
`US_VENTANA` lecturas) que el LED verde, pero con un umbral propio, mucho más cercano:

- El **LED verde** no cambia: se enciende con `< DISTANCIA_PRESENCIA` (100 cm).
- El **ventilador** se enciende solo si la distancia es `<= DISTANCIA_VENTILADOR_US_CM` (10 cm).
- Se **apaga** cuando la distancia pasa de ese umbral (o no hay eco) durante
  `APAGADO_VENTILADOR_US_S` (5 s) **seguidos**. Si el objeto vuelve a acercarse antes, la
  cuenta empieza de cero.
- Como el filtro descarta las lecturas de menos de `US_MIN_CM` (2 cm), un objeto pegado al
  sensor cuenta como "sin objeto cercano": el rango útil es de 2 a 10 cm.

Mensajes de consola (solo cuando cambia):
`[VENTILADOR] Encendido (objeto a 8.0 cm <= 10 cm)` y
`[VENTILADOR] Apagado (sin objeto cercano por 5 s)`.

| Constante (`config.py`) | Valor | Qué hace |
|---|---|---|
| `DISTANCIA_VENTILADOR_US_CM` | 10 | Distancia máxima (cm, inclusive) que enciende el ventilador |
| `APAGADO_VENTILADOR_US_S` | 5 | Segundos seguidos sin objeto tan cerca para apagarlo |

### Modo "pir"

**Criterio de activación** (`logica.decidir_ventilador()`, llamado en cada vuelta de `main.py`).
Se **enciende** si se cumple cualquiera de los dos:
- **a) Disparos:** `DISPAROS_VENTILADOR` (5) disparos **confirmados** del PIR dentro de
  `VENTANA_VENTILADOR_S` (60 s). Son los mismos disparos que se registran como `IRQ_PIR`:
  con `PIR_CONFIRMAR_MS` activo, los pulsos no confirmados no cuentan.
- **b) Presencia continua:** el PIR (ya filtrado) lleva `PRESENCIA_VENTILADOR_S` (30 s)
  seguidos en alto.

Se **apaga** tras `APAGADO_VENTILADOR_S` (30 s) sin presencia en la Sala. Cada presencia o
disparo nuevo reinicia esa cuenta, así que **mientras el PIR siga en alto no se apaga**.

La consola solo avisa cuando cambia, e indica qué criterio lo encendió:
`[VENTILADOR] Encendido (5 disparos del PIR en 60 s)`,
`[VENTILADOR] Encendido (presencia continua 30 s en la Sala)` y
`[VENTILADOR] Apagado (30 s sin presencia en la Sala)`.

> **Jumper del HC-SR501:** en modo **H** (*retrigger*) la salida se queda en alto mientras
> haya movimiento, así que da un solo flanco; en modo **L** baja tras su tiempo `Tx` y
> vuelve a subir, dando pulsos repetidos. Con los dos criterios el ventilador funciona en
> ambos modos: en H por presencia continua (b) y en L por disparos (a).

| Constante (`config.py`) | Valor | Qué hace |
|---|---|---|
| `PIN_VENTILADOR` | 25 | Pin del servo (Wokwi) o de la base del transistor (real) |
| `MOTOR_ACTIVO_EN_ALTO` | True | Real: `True` si el motor gira con el pin en 1 (NPN del lado de tierra) |
| `VENTILADOR_ANGULO_REPOSO` / `_A` / `_B` | 0 / 30 / 150 | Wokwi: ángulos de reposo y del barrido |
| `VENTILADOR_PASO_MS` | 400 | Wokwi: ms entre pasos del barrido |
| `MODO_VENTILADOR` | `"ultrasonico"` | Qué sensor decide: `"ultrasonico"` o `"pir"` (ver arriba) |
| `DISPAROS_VENTILADOR` | 5 | Modo `"pir"`: disparos confirmados que lo encienden |
| `VENTANA_VENTILADOR_S` | 60 | Modo `"pir"`: ventana en la que se cuentan esos disparos |
| `PRESENCIA_VENTILADOR_S` | 30 | Modo `"pir"`: segundos seguidos con el PIR en alto que también lo encienden |
| `APAGADO_VENTILADOR_S` | 30 | Modo `"pir"`: segundos sin presencia para apagarlo |
| `DISTANCIA_VENTILADOR_US_CM` | 10 | Modo `"ultrasonico"`: distancia (cm) que lo enciende |
| `APAGADO_VENTILADOR_US_S` | 5 | Modo `"ultrasonico"`: segundos seguidos sin objeto cercano para apagarlo |

> **Wokwi:** hay que agregar `actuador_ventilador.py` al proyecto (como `filtros.py`).
> El servo ya está en `wokwi/diagram.json` (PWM → GPIO25).

**Control desde el dashboard:** el ventilador se maneja igual que las luces (Encender,
Apagar y Automático). La orden llega con `zona = "VENTILADOR"`; en modo manual el
ventilador queda como lo ordena el dashboard y el criterio automático (`MODO_VENTILADOR`:
HC-SR04 o PIR) no lo cambia hasta volver a "Automático", que reinicia el conteo
(`logica.reiniciar_ventilador()`: el apagado cuenta 5 s en modo "ultrasonico" y 30 s en
modo "pir" desde esa orden). La
telemetría publica `"ventilador": {"encendido", "modo", "orden_id"}` aparte de las
luces; el dashboard lo muestra en su tarjeta y en el plano de la Sala. El contrato está
en `docs/CONTRATO_ETAPA3.md`.

### Cableado real (motor DC tipo 130, 3–6 V)

El GPIO **no alimenta** el motor: solo activa el 2N2222, que funciona como interruptor del
lado de tierra. Nunca conectar el motor directo al pin del ESP32.

```
 5V (VIN del ESP32, o fuente aparte con GND común)
  │
  ├───────────────┬──────────────────────┐
  │               │                      │
  │ (+)       raya│(cátodo)            (+)│
 ( M )  motor   ──┴──  1N4007          ═══╪═══  C 100–470 µF
  │ (−)        ──▲──  en inversa         (−)│  (cerca del motor)
  │               │(ánodo)                 │
  ├───────────────┘                        │
  │                                        │
  C  colector                              │
  │                                        │
  B  base ──[ 1 kΩ ]── GPIO25              │
  │                                        │
  E  emisor                                │
  │                                        │
 GND ──────────────────────────────────────┴──── GND del ESP32 (común)
```

- **Motor:** entre 5V y el colector del 2N2222.
- **Diodo 1N4007:** en paralelo con el motor, en inversa: la **raya (cátodo) hacia 5V** y el
  ánodo hacia el colector. Absorbe el pico de voltaje del motor al apagarse.
- **2N2222:** base al GPIO25 por la resistencia de 1 kΩ; emisor a GND. Verificar el orden
  de las patas en la hoja de datos del encapsulado que tengan (en el TO-92 de plástico
  suele ser E-B-C con la cara plana al frente).
- **Condensador de 100–470 µF:** entre 5V y GND, cerca del motor, respetando la polaridad
  (pata larga / `+` a 5V). Amortigua el pico de corriente del arranque.
- **GND común:** si el motor se alimenta con una fuente aparte, su GND va unido al GND del ESP32.

### Prueba física del ventilador
1. Con el ESP32 desconectado, armar el circuito y revisar el diodo y la polaridad del condensador.
2. Subir `secrets.py` a la placa: con él, `config.py` detecta `ENTORNO = "real"` solo
   (ver "Placa real").
3. **Modo `"ultrasonico"` (por defecto):** acercar la mano a menos de 10 cm del HC-SR04:
   aparece `[VENTILADOR] Encendido (objeto a X cm <= 10 cm)` y el motor gira. Entre 10 y
   100 cm solo se enciende el LED verde. Retirar la mano: a los 5 s aparece
   `[VENTILADOR] Apagado (sin objeto cercano por 5 s)` y el motor se detiene.
4. **Modo `"pir"`:** con `MODO_VENTILADOR = "pir"` (para probar más rápido se puede bajar
   `DISPAROS_VENTILADOR` y `APAGADO_VENTILADOR_S`, por ejemplo a 2 y 10), mover la mano frente
   al PIR (después de su calentamiento): al completar los disparos aparece
   `[VENTILADOR] Encendido`; tras `APAGADO_VENTILADOR_S` sin presencia, `[VENTILADOR] Apagado`.
5. **Si el ESP32 se reinicia al arrancar el motor** (caída de voltaje por el pico de corriente):
   poner o agrandar el condensador cerca del motor; si sigue, alimentar el motor desde una
   fuente aparte de 5 V **con GND común**.
6. **Si el motor gira débil:** el 2N2222 puede no saturar con 1 kΩ (corriente de base ~2,6 mA);
   probar con 470 Ω (~5,5 mA, todavía seguro para el GPIO).
7. **Para invertir el sentido del aire:** intercambiar los dos cables del motor (el diodo no se mueve).
8. **Si el motor queda encendido al revés** (gira cuando debería estar apagado): revisar el
   cableado; con un NPN del lado de tierra debe ser `MOTOR_ACTIVO_EN_ALTO = True`.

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

La red y las órdenes del dashboard están activas en los dos entornos
(`HABILITAR_RED = True`, `HABILITAR_ORDENES_MQTT = True`, `MQTT_SERVIDOR = "broker.emqx.io"`).
Si la red falla, el control local de las luces sigue funcionando.
Para la placa física, ver "Placa real" al final.

1. Copia todos los `.py` de esta carpeta al mismo nivel en Wokwi.
2. Comprueba primero PIR, HC-SR04, LDR y apagado temporizado con la red desactivada.
3. Para una prueba de comunicación, configura el broker elegido y su puerto en
   `config.py`; usa un `MQTT_PREFIJO` propio y un `MQTT_DISPOSITIVO` distinto por placa.
4. Wokwi usa `WIFI_SSID = "Wokwi-GUEST"` y contraseña vacía. Para la placa real,
   copia `secrets_example.py` como `secrets.py` y completa las credenciales allí;
   con ese archivo en la placa, `ENTORNO` pasa solo a `"real"`. No lo subas a GitHub.
5. Hace falta `umqtt.simple`. Wokwi ofrece esta biblioteca; si la imagen no la
   incluye, instala el paquete oficial en la placa con `mip.install("umqtt.simple")`
   después de conectarla a WiFi. No se instala con `pip` del PC.
6. Abre un suscriptor MQTT antes de arrancar; reemplaza `BROKER_ELEGIDO`:

   ```bash
   mosquitto_sub -h BROKER_ELEGIDO -p 1883 -t "utp-sls/jorge-s194/casa-01/#" -v -q 1
   ```

7. Reinicia. Debes ver `[RED] Conectando WiFi`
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

## Placa real

### Detección del entorno
`config.py` decide `ENTORNO` al arrancar, sin editarlo a mano:

| En la placa | `ENTORNO` | Dispositivo MQTT | Qué cambia |
|---|---|---|---|
| Hay `secrets.py` | `"real"` | `casa-01` | WiFi con las credenciales de `secrets.py`, motor DC del ventilador, filtros del PIR real (30 s de calentamiento) |
| No hay `secrets.py` | `"wokwi"` | `demo-sala-francesco` | WiFi `Wokwi-GUEST`, servo del ventilador, sin calentamiento del PIR |

Al arrancar, la consola lo confirma, por ejemplo:
`[CONFIG] Entorno: real (secrets.py encontrado), dispositivo casa-01`.
Si en la placa física aparece `wokwi`, falta `secrets.py` (o tiene otro nombre).

`secrets.py` se busca con `os.stat` y no con `import secrets`, porque el Python del PC
trae un módulo `secrets` propio y las pruebas detectarían siempre "real".

### Archivos que hay que subir
Todos en la raíz de la placa (sin carpetas), con Thonny o `mpremote`:
`main.py`, `config.py`, `red.py`, `mensajes.py`, `logica.py`, `filtros.py`, `zonas.py`,
`controlador.py`, `historial.py`, `actuador_leds.py`, `actuador_ventilador.py`,
`sensor_pir.py`, `sensor_ultrasonico.py`, `sensor_ldr.py` y **`secrets.py`**.

**`secrets.py` es obligatorio** en la placa física: tiene el nombre y la clave del WiFi
(2,4 GHz) y hace que se detecte el entorno real. Se crea copiando `secrets_example.py`;
git lo ignora y **nunca se sube a GitHub**. La placa también necesita `umqtt.simple`
(ver el paso 5 de "WiFi, MQTT y JSON").

```bash
mpremote connect COM3 fs cp main.py :main.py
```
Cambia `COM3` por el puerto de tu placa (no lo uses si Thonny tiene el puerto abierto).

**Para subir archivos con Thonny** mientras corre `main.py`: pulsa Ctrl+C y espera a que
la consola muestre `[RED] main.py se detuvo: red detenida` antes de subir. Ctrl+C solo
detiene el hilo principal; el hilo de red sigue hasta notar que `main.py` dejó de
muestrear (`RED_VIGILANCIA_MS`, 5 s, más lo que tarde un envío en curso) y mientras tanto
sus mensajes por la consola traban la subida. Al detenerse cierra la conexión y el broker
publica el estado `offline`.

### Probar con el dashboard
Desde la raíz del repo, en Windows:
```
.\probar-dashboard.cmd placa
```
Abre `http://127.0.0.1:8018/`: muestra la telemetría de `casa-01` y sus órdenes
(encender, apagar, volver a automático) llegan a la placa por
`utp/ds8/1gs133/sls-smart-lighting/casa-01/comandos`.

- **Solo una placa física con `casa-01` encendida a la vez.** Si hay dos, las dos
  reciben las mismas órdenes y el dashboard mezcla su telemetría.
- **Tras una orden del dashboard, la zona queda en modo manual**: sus sensores dejan de
  controlarla hasta pulsar **"Volver a automático"**.
- La red debe dejar salir el puerto 1883 (la WiFi de estudiantes de la UTP lo bloquea;
  un hotspot del celular sirve). En la placa real cada operación MQTT espera hasta
  `RED_TIMEOUT_S` = 10 s (3 s en Wokwi): la red móvil tiene picos de varios segundos y
  con 3 s la conexión se cortaba con `ETIMEDOUT`.

### Pruebas automáticas
Se ejecutan **desde la raíz del repo**, no desde `firmware/`: la detección busca
`secrets.py` en la carpeta actual, y si en `firmware/` hay un `secrets.py` local las
pruebas se ejecutarían como "real". Por ejemplo:
```
python tests/prueba_entorno.py
```

### Seguridad
`broker.emqx.io` es un broker **público y sin autenticación**: cualquiera que conozca
el tópico puede leer la telemetría y enviar órdenes. La placa solo acepta encender,
apagar o volver a automático en las tres zonas (mensajes de hasta 256 bytes), así que
**es aceptable solo para esta demostración con LEDs**. Para controlar algo real haría
falta un broker privado con usuario, clave y TLS.
