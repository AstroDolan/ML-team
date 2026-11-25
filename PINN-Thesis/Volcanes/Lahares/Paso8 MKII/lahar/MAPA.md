# Mapa del código: dónde está cada cosa

## Cómo encontrar algo
1. **Por lo que imprime.** Cada línea de salida tiene una etiqueta única. Búscala en el paquete:
   `lahar.buscar("volumen: reposo")` imprime `archivo:línea` (funciona en Windows, Linux y Colab).
   En VS Code: Ctrl+Shift+F sobre la carpeta `lahar/`.
2. **Por nombre de función.** `lahar.buscar("def perdida")`, o en el notebook `lahar.restricciones.Volumen.perdida??`
   (muestra el código y la ruta del archivo). En VS Code: Ctrl+clic (o F12) sobre el nombre salta a su definición.
3. **Por valores.** Todo lo construido vive en `ctx` y se puede mirar desde el notebook:
   `ctx.restr["volumen"].V0`, `ctx.fuente.SECTORES`, `ctx.fis.mu0`, `ctx.cfg.LAMBDAS`.
4. **Por errores.** Si algo se cae, el traceback termina en `lahar/<archivo>.py, line N`.
5. **Después de editar un `.py`:** el notebook tiene `%autoreload 2`; vuelve a correr `ctx = construir(cfg)`
   para que los objetos se armen con el código nuevo.

## Qué quiero cambiar → dónde
| Quiero cambiar... | Archivo | Dónde |
|---|---|---|
| Cualquier número o parámetro | `config.py` | `BASE` (agrupado por secciones, con comentarios). En el notebook: `nueva_config(PARAM=...)` |
| Los pesos λ | `config.py` | `BASE["LAMBDAS"]`. Qué λ usa cada término: `entrenamiento.py` → `lambda_de` / `grupo_de` |
| λ adaptativos (LRA) | `entrenamiento.py` | `_estadisticas` (gradientes, uno tras otro), `actualizar_lambdas` (algoritmo 1), desde qué época: `LRA_DESDE` en `correr`; parámetros `LRA_*` en `config.py`; gráfico: `graficos.curvas_perdida` → `lambdas_lra.png` |
| DEM, suavizado, grilla de z_b | `topografia.py` | `Topografia.__init__`; interpolación en TF: `zb_interp` |
| Cómo se ajustan los cauces al talweg | `topografia.py` | `valley_scan`, `_snap_thalweg` |
| Qué rumbos del anillo son fuente | `fuente.py` | `Fuente.__init__` (trazado de rutas y votación) |
| Forma de la fuente y condición inicial | `fuente.py` | `ring`, `sector_mask`, `forma`, `h0`, `C0`, `p0` |
| Entradas de la red (Fourier, z_b, valle, tiempo log) | `red.py` | `Red.__init__` (matrices B), `tau`, `entrada`, `_valle_feature` |
| Indicador de valle (paso 14) | `topografia.py` | `_preparar_valle` (DEM completo -> ln área aportante), `rellenar_pozos` (Priority-Flood + ε), `area_aportante_mfd` (Freeman 1991), `valle_interp`; parámetros `VALLE_*` en `config.py`; figura: `graficos.mapa_valle` |
| Arquitectura (capas, activación) | `red.py` | `Red.__init__` (bloque `tf.keras.Input` ... `tf.keras.Model`) |
| Ansatz duro (h ≥ 0, ω, techo de p, C) | `red.py` | `campos` |
| Las 5 EDP | `fisica.py` | `residuos_de` |
| Fricción μ_eff y presión de equilibrio | `fisica.py` | `mu_eff`, `p_eq` |
| Cómo se calculan las derivadas | `fisica.py` | `derivadas` |
| Peso seco/mojado y pesos causales | `entrenamiento.py` | `terminos` |
| Frontera sin entrada de masa | `restricciones.py` | `Frontera` |
| Conservación: dominio, discos, bloques | `restricciones.py` | `Volumen` (`tiempos`, `balances`, `perdida`), bloques: `particion` |
| Conservación en volúmenes al azar (paso 12) | `restricciones.py` | `ControlAleatorio` (`_cuadrados`, `muestrear`, `masa_creada`); parámetros `CVA_*` y `LAMBDAS["cv_aleatorio"]` en `config.py` |
| Dónde se mide la masa (puntos fijos o sorteados) | `restricciones.py` | `Volumen.muestrear` y `_preparar_aleatoria` (`CUAD_ALEATORIA`); chequeo después de entrenar: `evaluacion.trampa_cuadratura` |
| Velocidad en los cauces | `restricciones.py` | `Velocidad` |
| Volumen por cauce (secciones) | `restricciones.py` | `Secciones`, caudal: `_caudal_seccion`; posición al azar (`CAUCES_ALEATORIOS`, paso 13): `_tramo`, `_secciones_al_azar` |
| Alcance (traza + sección) | `restricciones.py` | `Alcance`; estaciones y sección al azar (paso 13): `_preparar_aleatoria`, `_estaciones_al_azar` |
| Puntos de colocación de las EDP | `muestreo.py` | `lote` (estratos), `refrescar_mojado` |
| Currículo, cambio de eps, impresiones, guardado | `entrenamiento.py` | `horizonte`, `correr`, `reporte` |
| Memoria de la GPU (registro y asignador) | `entrenamiento.py` | `MemoriaGPU` (columnas `gpu_*` de `perdidas.csv`); el asignador se elige en la primera celda del notebook, antes de importar TF |
| Qué se construye y en qué orden | `__init__.py` | `Contexto.__init__` |
| Métricas del scorecard y sus umbrales | `evaluacion.py` | `UMBRALES`, `evaluar`, `scorecard`; controles de trampas (solo info): `trampa_cuadratura`, `traza_entre_estaciones`, `compuertas_corridas`, `teletransporte_V0` (partición "fina" de 1.1 km en `evaluar`) |
| Pruebas y sus tolerancias | `pruebas.py` | `TOL`, `correr` |
| Una figura | `graficos.py` | una función por figura (mismo nombre que en el notebook) |

## Cada restricción tiene la misma forma (`restricciones.py`)
```
class Algo:
    nombres = [...]               # columnas del CSV
    def muestrear(self, T):       # DÓNDE y CUÁNDO se evalúa: dict con x, y, t (N, 1)
    def perdida(self, F, m, T):   # QUÉ se penaliza: recibe F = (h, u, v, C, p) en esos puntos
```
`evaluar(lista, campos, T)` junta los puntos de todas, llama a la red una vez y le pasa a cada una sus campos.
Como `perdida` recibe campos y no la red, `pruebas.py` le pasa campos analíticos.

## Un paso de entrenamiento, en orden
```
Entrenamiento._paso                         entrenamiento.py
 └─ terminos
     ├─ muestreo.lote()                      muestreo.py      puntos de las EDP
     ├─ fis.residuos(red.campos, x, y, t)    fisica.py        derivadas -> residuos_de
     │    └─ red.campos                      red.py           entrada -> MLP -> ansatz
     ├─ pesos causales por ventana           entrenamiento.py
     └─ restricciones.evaluar(...)           restricciones.py Frontera, Volumen, Velocidad, Secciones, Alcance
 └─ suma de λ_k L_k y paso de Adam
```

## Ejemplo: de un ✗ al código
`✗ volumen: reposo  2.2e-10 ≤ 1e-10 [volumen_reposo]`
1. `[volumen_reposo]` es la clave de la tolerancia: `pruebas.py` → `TOL["volumen_reposo"]`.
2. `lahar.buscar("volumen: reposo")` → `pruebas.py`, en `correr`: el valor sale de `vol(reposo)`.
3. `vol` llama a `restricciones.evaluar([Vol], ...)` → `Volumen.perdida` → `Volumen.balances`, que suma `h` en la
   grilla (`tf.matmul(H, self.CV_MASK)`) y lo compara con `self.CV_V0`, calculado una vez en `Volumen.__init__`.
