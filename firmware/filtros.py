# filtros.py: funciones PURAS para limpiar lecturas de sensores.
# NO importa machine ni toca hardware: se prueba en la PC igual que logica.py.
# Los sensores (sensor_*.py) lo usan para entregar un dato ya limpio.

import time


def mediana(valores):
    """Mediana de una lista NO vacía. (MicroPython no trae el módulo statistics.)"""
    ordenados = sorted(valores)
    n = len(ordenados)
    mitad = n // 2
    if n % 2:
        return ordenados[mitad]
    return (ordenados[mitad - 1] + ordenados[mitad]) / 2


class FiltroDistancia:
    """Ventana deslizante con las últimas lecturas CRUDAS del HC-SR04.

    - Descarta lo inválido: None (sin eco) o fuera de [minimo, maximo] cm.
    - Si quedan menos de min_validas lecturas buenas, devuelve None (sin dato fiable).
    - Si no, devuelve la MEDIANA de las buenas: un valor falso aislado no la mueve.
    Con ventana=1 y min_validas=1 se comporta como la lectura cruda (caso Wokwi).
    """

    def __init__(self, ventana, min_validas, minimo, maximo):
        self.ventana = ventana
        self.min_validas = min_validas
        self.minimo = minimo
        self.maximo = maximo
        self._lecturas = []

    def agregar(self, cm):
        """Guarda una lectura cruda (puede ser None) y devuelve la distancia filtrada o None."""
        self._lecturas.append(cm)
        if len(self._lecturas) > self.ventana:
            self._lecturas.pop(0)
        validas = [x for x in self._lecturas
                   if x is not None and self.minimo <= x <= self.maximo]
        if len(validas) < self.min_validas:
            return None
        return mediana(validas)


class Confirmacion:
    """Estado (True/False) que solo cambia tras N vueltas SEGUIDAS que piden lo mismo.

    Evita ráfagas: un candidato distinto aislado (eco falso o eco perdido) no
    alcanza a cambiar el estado, porque el conteo vuelve a 0 en cuanto el
    candidato coincide de nuevo con el estado actual.
    Con n=1 se comporta como la decisión cruda (cambia en la misma vuelta).
    """

    def __init__(self, n, inicial=False):
        self.n = n
        self.estado = inicial
        self._seguidas = 0

    def actualizar(self, candidato):
        """Recibe la decisión de esta vuelta y devuelve el estado confirmado."""
        if candidato == self.estado:
            self._seguidas = 0
        else:
            self._seguidas += 1
            if self._seguidas >= self.n:
                self.estado = candidato
                self._seguidas = 0
        return self.estado


class ConfirmacionNivel:
    """Señal digital que solo se acepta tras 'minimo_ms' seguidos en alto (PIR).

    Un disparo falso del PIR real es un pulso corto; una persona mantiene la salida
    en alto varios segundos. Si el nivel baja, el conteo vuelve a empezar.
    Con minimo_ms = 0 devuelve el nivel tal cual (comportamiento sin confirmación).
    """

    def __init__(self, minimo_ms):
        self.minimo_ms = minimo_ms
        self._desde = None   # ticks_ms en que el nivel pasó a alto

    def actualizar(self, nivel, ahora):
        """Recibe el nivel de esta vuelta y el tiempo actual; devuelve el nivel confirmado."""
        if not nivel:
            self._desde = None
            return False
        if self._desde is None:
            self._desde = ahora
        return time.ticks_diff(ahora, self._desde) >= self.minimo_ms


class ConfirmacionTiempo:
    """Estado (True/False) que solo cambia si el candidato distinto se mantiene
    'minimo_ms' seguidos (LDR: una sombra breve no alcanza a cambiar el estado).

    Si el candidato vuelve a coincidir con el estado antes de cumplirse el tiempo,
    la espera se reinicia. Con minimo_ms = 0 cambia en la misma vuelta.
    """

    def __init__(self, minimo_ms, inicial=False):
        self.minimo_ms = minimo_ms
        self.estado = inicial
        self._desde = None   # ticks_ms en que el candidato empezó a ser distinto

    def actualizar(self, candidato, ahora):
        """Recibe la clasificación de esta vuelta y el tiempo actual; devuelve el estado."""
        if candidato == self.estado:
            self._desde = None
            return self.estado
        if self._desde is None:
            self._desde = ahora
        if time.ticks_diff(ahora, self._desde) >= self.minimo_ms:
            self.estado = candidato
            self._desde = None
        return self.estado
