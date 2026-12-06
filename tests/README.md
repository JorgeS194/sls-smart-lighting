# tests/

## prueba_main.py
Banco de pruebas que ejecuta `firmware/main.py` en Python normal usando un ESP32 simulado (reloj, pines, ADC y sensor ultrasónico falsos). Comprueba que la lógica de las zonas funciona, que la interrupción del PIR se atiende y que el bloque de CSV, al descomentarlo, genera `historial.csv`.

```bash
python tests/prueba_main.py
```

No sustituye la prueba en Wokwi: sirve para detectar regresiones rápido después de tocar el firmware.

## test_firmware_filtros.py
Pruebas de `firmware/filtros.py` sin hardware: mediana, filtro de distancia,
confirmación de N vueltas, la cadena completa de la Habitación 1 (eco falso,
eco perdido, < 2 cm, > 400 cm, escenarios ruidosos) y `DEBUG_SENSORES`.

```bash
python -m unittest tests.test_firmware_filtros -v
```

## test_firmware_pasos_wokwi.py
Reproduce con el `main.py` real los pasos manuales de Wokwi del HC-SR04
(300 cm, 50 cm, 300 cm e ida y vuelta rápida) y revisa la consola, los eventos
y el LED verde. Usa `ejecutar(..., distancia_cm=..., ciclos=...)` de `prueba_main.py`.
La prueba visual en Wokwi se sigue haciendo a mano.

```bash
python -m unittest tests.test_firmware_pasos_wokwi -v
```

## test_firmware_pir.py
Calentamiento y confirmación del PIR con el `main.py` real: valores por entorno,
`filtros.ConfirmacionNivel`, comportamiento de Wokwi igual al anterior, disparos
ignorados durante el calentamiento, pulso corto sin presencia (ni historial ni MQTT,
solo `DEBUG_SENSORES`) y `pir` publicado.

```bash
python -m unittest tests.test_firmware_pir -v
```

## test_firmware_ldr.py
Confirmación temporal del LDR, compensación del aporte del LED y orientación con el
`main.py` real: valores por entorno, `filtros.ConfirmacionTiempo`, pasos de Wokwi
(oscuro, claro, sombra breve y parpadeo), orientación invertida, LED que se apaga a
sí mismo sin compensar y `ldr_adc` publicado sin filtrar.

```bash
python -m unittest tests.test_firmware_ldr -v
```

## test_firmware_ldr_dos_leds.py
La Habitación 2 enciende Q5 (azul) y Q4 (amarillo) juntos con el `main.py` real: al
oscurecer, al aclarar y con las órdenes del dashboard (encender, apagar y automático);
Q0-Q3 siguen apagados.

```bash
python -m unittest tests.test_firmware_ldr_dos_leds -v
```

## prueba_ventilador.py
Ventilador de la Sala, a partir de la prueba de Jorge Sarmiento: mismo contrato en Wokwi
(servo con PWM de 50 Hz y barrido) y en la placa real (salida digital con
`MOTOR_ACTIVO_EN_ALTO` True y False), barrido sin bloquear, criterio de
`logica.decidir_ventilador()` (5 disparos en 60 s, 30 s de presencia continua, apagado a
los 30 s sin presencia) e integración con el `main.py` real. Cada prueba restaura `time`,
`sys.modules` y `sys.path`.

```bash
python tests/prueba_ventilador.py
```

## test_firmware_ventilador_ordenes.py
Órdenes del dashboard al ventilador (zona `VENTILADOR`) con el `main.py` real: una orden
al ventilador no cambia ninguna luz (mismos LEDs, historial y consola), una orden a una
luz no cambia el ventilador, en manual ni el PIR ni el HC-SR04 lo cambian (en los dos
valores de `MODO_VENTILADOR`), volver a automático reinicia el criterio, telemetría con `"ventilador"` aparte y recepción de órdenes en
`red.py`. Las pruebas del backend están en `backend/test_ventilador.py`.

```bash
python -m unittest tests.test_firmware_ventilador_ordenes -v
python -m unittest backend.test_ventilador -v
```

## Convención
- Un archivo por área: `test_firmware_*.py`, `test_backend_*.py`.
- Cada prueba indica el requerimiento que verifica (RF-xx / RNF-xx) para alimentar la tabla de verificación del informe final.
