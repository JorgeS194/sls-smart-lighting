# Backend SLS

Python 3.8+. Ejecutar los comandos desde la raíz del repositorio.

## Desarrollo del dashboard sin broker

```powershell
python -m backend.main --sin-mqtt
```

API: http://127.0.0.1:8000. Este modo usa solo la biblioteca estándar.
Cargar una lectura de prueba desde otra terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/lecturas -Method Post -ContentType 'application/json' -Body '{"zona":"SALA","sensor":"PIR","valor":1,"evento":"PRESENCIA","luz":true}'
```

## Contrato para el dashboard

| Método | Ruta | Respuesta |
|---|---|---|
| GET | /api/salud | estado, mqtt_conectado y mqtt_configurado |
| GET | /api/estado | zonas, lecturas y ultima_actualizacion |
| GET | /api/historial?limite=100&zona=SALA | objeto historial con filas más recientes primero |
| POST | /api/lecturas | 201 con el estado actualizado |
| POST | /api/comandos | 202 con estado enviado_al_broker y comando con id |

Zonas: SALA, HABITACION_1, HABITACION_2. El filtro zona del historial es
opcional. limite acepta 1–1000; predeterminado 100.
Cada entrada de zonas tiene sensor, valor, clasificacion, luz y
ultima_actualizacion. Las lecturas, clasificaciones, luces y fechas empiezan
en null hasta recibir información. Las fechas se expresan en ISO 8601.
Cada fila del historial tiene fecha_hora, zona, sensor, valor, evento,
clasificacion y luz (booleano o null).

```javascript
const API = 'http://127.0.0.1:8000';
const estado = await fetch(`${API}/api/estado`).then(r => r.json());
console.log(estado.zonas.SALA.luz);
const respuesta = await fetch(`${API}/api/comandos`, {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({zona: 'SALA', accion: 'apagar'})
});
const resultado = await respuesta.json();
if (!respuesta.ok) throw new Error(resultado.error);
```

Acciones: encender, apagar, auto. El dashboard puede consultar el estado
cada segundo. Un 202 indica envío al broker; no confirma ejecución física.
La luz solo cambia con telemetría que incluya luz o evento de encendido/apagado.
Sin conexión MQTT, los comandos devuelven 503.
Errores JSON: {"error":"descripción"}. Códigos: 400 datos inválidos,
404 ruta inexistente, 413 cuerpo vacío o mayor de 16 KiB, 500 almacenamiento.

CORS permite http://localhost:5173. Para otro origen:

```powershell
python -m backend.main --sin-mqtt --origen http://localhost:3000
```

## MQTT y contrato con firmware

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1
python -m pip install -r backend/requirements.txt
python -m backend.main --broker localhost --prefijo utp-sls-g1
```

El equipo debe elegir broker y usar el mismo prefijo en el ESP32.
Para las instantáneas v2 del firmware, configurar
`--prefijo utp/ds8/1gs133/sls-smart-lighting` si se usa el grupo de ejemplo.
El receptor escucha `<prefijo>/+/telemetria` y conserva el tópico legado
`<prefijo>/telemetria`. Valida todo el mensaje v2 antes de guardar sus filas
en CSV. Si falta el eco, actualiza la luz de Habitación 1 y conserva la
última distancia. La API representa una sola casa. Usar un prefijo por
instalación durante la demostración.
No se desplegó infraestructura en la nube.

- ESP32 publica en utp-sls-g1/telemetria.
- Sin dispositivo configurado, el backend publica en `<prefijo>/comandos`.
- Con `--dispositivo-comandos ID`, publica en `<prefijo>/ID/comandos`.
- Backend recibe y publica con QoS 1. Comandos sin retain.
- Reconexión con esperas entre 1 y 30 segundos.

Para enviar órdenes desde la API al ESP32 de la demo de Wokwi, inicia
el backend con su identificador de dispositivo:

```powershell
python -m backend.main --broker broker.emqx.io --prefijo utp/ds8/1gs133/sls-smart-lighting --dispositivo-comandos demo-sala-francesco
```

Telemetría mínima:

```json
{"zona":"SALA","sensor":"PIR","valor":1,"evento":"PRESENCIA"}
```

Sensores: SALA/PIR (0 o 1), HABITACION_1/HC-SR04 (2–400 cm),
HABITACION_2/LDR (enteros 0–4095). evento es opcional (LECTURA).
luz es opcional y debe ser booleano; se recomienda enviarlo en cada lectura.
Eventos aceptados: PRESENCIA, SIN_PRESENCIA, MUY_CERCA, OSCURIDAD, OSCURO,
CLARO, LUZ_SUFICIENTE, LUZ_ENCENDIDA, LUZ_APAGADA, ENCENDER_LUZ,
APAGAR_LUZ, LECTURA, IRQ_PIR.

Clasificación: distancia con umbrales de 30 y 100 cm; LDR con histéresis
2000 ± 150 y oscuridad con valores altos. El control de actuadores y los
temporizadores siguen en el firmware.

Opciones: --puerto 8000, --datos backend/datos, --puerto-mqtt 1883,
--tls (usar --puerto-mqtt 8883 si corresponde).
Variables de entorno: SLS_MQTT_HOST, SLS_MQTT_PREFIJO, SLS_MQTT_USUARIO,
SLS_MQTT_PASSWORD. No guardar credenciales en código.
La API es local y no tiene autenticación; para publicarla hay que configurar
acceso y HTTPS en la infraestructura.

## Persistencia y pruebas

CSV por lectura y JSON mediante reemplazo temporal. Al reiniciar, el CSV
reconstruye el estado aunque el JSON haya quedado pendiente. Ejecutar una
sola instancia por directorio de datos. Mensajes duplicados se registran
nuevamente; no hay deduplicación MQTT.

```powershell
python -m unittest backend.test_backend -v
```

La prueba con broker y ESP32 requiere configurar el broker y el prefijo
en ambos extremos.

## Dashboard local

Con el receptor en marcha, abre `http://127.0.0.1:8000/` o el puerto indicado
con `--puerto`. El modo conectado muestra las lecturas, las luces y el historial
del receptor. El modo demostración usa datos de ejemplo. Para probar con Wokwi,
usa el mismo broker y prefijo en ambos extremos e inicia la simulación.

En Windows, instala las dependencias desde la raíz con
`python -m pip install -r backend/requirements.txt`. En esa misma terminal,
ejecuta uno de estos lanzadores:

| Lanzador | Uso |
|---|---|
| `.\probar-dashboard.cmd` | Abre el dashboard en `http://127.0.0.1:8018/` para la simulación de Wokwi: las órdenes van a `demo-sala-francesco`. |
| `.\probar-dashboard.cmd placa` | Igual, pero para la placa real: las órdenes van a `casa-01` (el `MQTT_DISPOSITIVO` del firmware con `ENTORNO = "real"`). |
| `.\probar-mqtt.cmd` | Inicia el receptor con el broker público de EMQX para datos simulados y la API local en `http://127.0.0.1:8017/`. Al recibir lecturas, las guarda en `backend/datos/historial.csv`. |

Al arrancar, `probar-dashboard.cmd` muestra el modo, el dispositivo de comandos y la URL
del dashboard. Con cualquier otro argumento muestra cómo se usa y termina sin arrancar nada.
Los dos modos usan el mismo broker (`broker.emqx.io`) y prefijo, y el mismo puerto local
(8018), así que no se pueden abrir a la vez: detén uno antes de iniciar el otro.

Deja la terminal abierta durante la prueba. Pulsa Ctrl+C para detener el receptor.

## Monitor de comunicación MQTT

El receptor escucha `<prefijo>/+/estado` además de la telemetría. Registra
`ONLINE` al recibir una instantánea válida, `SIN_DATOS` si el dispositivo
sigue anunciado como conectado y supera el tiempo de silencio, y `OFFLINE`
al recibir el estado offline del broker. La pérdida de conexión del propio
receptor suspende la comprobación del silencio hasta que vuelva a conectarse.

Usa `--silencio-s` para ajustar el tiempo de silencio. El valor por defecto
es 6 segundos. Para cada dispositivo se aplica como mínimo el triple de su
intervalo de publicación anunciado. Los CSV se guardan en el directorio
indicado por `--datos`:

- `eventos_comunicacion.csv` registra fecha ISO 8601 con milisegundos en UTC
  (`+00:00`), tipo, gravedad y detalle con dispositivo y sesión. Cada proceso
  registra la primera observación de estado y luego solo sus cambios.
- `historial.csv` registra las lecturas con hora de Panamá (`-05:00`).
