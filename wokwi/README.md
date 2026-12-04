# wokwi/

Proyecto de simulación: <https://wokwi.com/projects/482304119223438337>

## Regla de oro
**El repositorio manda; Wokwi es una copia.** Cuando cambia `firmware/` en `main`, el "guardián de Wokwi" actualiza el proyecto de Wokwi y anota abajo el commit con el que quedó sincronizado.

- Guardián de wokwi: _(Jorge Sarmiento)_
- Última sincronización: _("feat(wokwi): agrega servomotor como ventilador en el diagram.json del wokwi" / 2/12/2026)_

## Pendientes
- [ LISTO ] Copiar aquí el `diagram.json` del proyecto de Wokwi (pestaña `diagram.json`) para versionar el circuito.
- [ LISTO ] Ordenar el diagrama: etiquetar o quitar los componentes sin conectar (relé y motor paso a paso). La rúbrica pide componentes bien conectados y etiquetados.
- [ LISTO ] Definir con el equipo el actuador del ventilador (servo en Wokwi).
- [ LISTO ] Programar el ventilador en el firmware (`actuador_ventilador.py`): el servo de GPIO25 barre mientras el ventilador está encendido. Al sincronizar Wokwi hay que agregar `actuador_ventilador.py` (y `filtros.py`) al proyecto.
