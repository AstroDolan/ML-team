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
| DEM, suavizado, grilla de z_b | `topografia.py` | `Topografia.__init__`; interpolación en TF: `zb_interp`; dos DEM (paso 23): el de la PINN `dem_s` (`ZB_SMOOTH_M`, `ZB_GRID_M`) y el de la geometría `dem_g` (`GEOM_SMOOTH_M`: cráter, ejes, `flow_paths`, `S_ref`, `zb_np`, `grad_np`, secciones, valle) |
| Cómo se ajustan los cauces al talweg | `topografia.py` | `valley_scan`, `_snap_thalweg` |
| Qué rumbos del anillo son fuente | `fuente.py` | `Fuente.__init__` (trazado de rutas y votación) |
| Forma de la fuente y condición inicial | `fuente.py` | `ring`, `sector_mask`, `forma`, `h0`, `C0`, `p0` |
| Duración de la fuente: pulso + cola (paso 15) | `fuente.py` | `G`, `Gp` (y `_np`), `h_total`, `h_fuente`, `tasa`; parámetros `FUENTE_*` en `config.py`; en la EDP: `fisica.residuos_de` (`tasa`); en las restricciones: `Volumen.balances` (`ref`), `ControlAleatorio.muestrear` (`m["fuente"]`); en el scorecard: `evaluacion.evaluar` (`G`, `Uf`, `SRC2`); figura: `graficos.fuente_temporal` |
| Fuente por cauces, etapa 2 (paso 16) | `fuente.py` | `_preparar_cauces` (cabeceras, pulsos; cabecera corrida por el eje con `FUENTE_CABECERA_S`, paso 21, también en `transporte.py` y en los huecos de `evaluacion.scorecard`), `h_total` (manchas gaussianas), `G`/`Gp` con perfil "pulsos", `puntos_np` (integrales exactas), `vecindad`; parámetros `FUENTE_FORMA`, `FUENTE_CAUCES`, `FUENTE_PULSOS_*` en `config.py`; base del ansatz: `red.campos` (`h_fuente`); subcuadratura densa: `Volumen.muestrear`/`balances` (`densa`, `wv`, `blk_d`) |
| Base de transporte: lo inyectado bajando por los cauces (paso 18) | `transporte.py` | `BaseTransporte`: rutas y fondo del cauce (`__init__`), velocidad de Voellmy con el espesor de la base y, con `TR_PRESION` (paso 22), la presión a lo largo de la ruta (`_integrar`), campos h_b, q_b, tasa_b (`campos`, `_campos`; elipses angostas a lo ancho con `TR_SIG_ANCHO`, paso 23: rama `ANISO` de `_campos`, `PTH`, `sigma_n_np`; ruta al talweg con `TR_TALWEG`: `_talweg`; por cauce y de a uno, con una máscara por ruta: `grupos`, paso 21), tabla guardada (`guardar`, `cargar_corrida` en `__init__.py`); parámetros `BASE_TRANSPORTE`, `TR_*` en `config.py`; en la red: `red.campos` (`F.base`); en la fuente: `G`, `Gp`, `tasa`, `C0`; en las restricciones: `Volumen.muestrear`/`balances` (`qbn`), `ControlAleatorio.muestrear`/`masa_creada` (`hb`, `qbn`); scorecard: `aparta_base` en `evaluacion.scorecard`; figura: `graficos.base_transporte`; cierre fijo (paso 19, `TR_CIERRE_FIJO`: C fija y lambda acotado): `Red.__init__` (`LAM_LO`, `LAM_HI`) y `red.campos` (`CIERRE_FIJO`) |
| Entradas de la red (Fourier, z_b, valle, tiempo log) | `red.py` | `Red.__init__` (matrices B), `tau`, `entrada`, `_valle_feature` |
| Indicador de valle (paso 14) | `topografia.py` | `_preparar_valle` (DEM completo -> ln área aportante), `rellenar_pozos` (Priority-Flood + ε), `area_aportante_mfd` (Freeman 1991), `valle_interp`; parámetros `VALLE_*` en `config.py`; figura: `graficos.mapa_valle` |
| Arquitectura (capas, activación) | `red.py` | `Red.__init__` (bloque `tf.keras.Input` ... `tf.keras.Model`) |
| Ansatz duro (h ≥ 0, ω, techo de p, C) | `red.py` | `campos` |
| Las 5 EDP | `fisica.py` | `residuos_de` |
| Fricción μ_eff y presión de equilibrio | `fisica.py` | `mu_eff`, `p_eq`; fricción de Coulomb con reposo (paso 25): `coulomb_con_reposo` (la llama `residuos_de` si `MU_ESTATICA` no es `None`); parámetros `MU_ESTATICA`, `FRIC_GAMMA`, `FRIC_UC` en `config.py` |
| Cómo se calculan las derivadas | `fisica.py` | `derivadas` |
| Peso seco/mojado y pesos causales | `entrenamiento.py` | `terminos` |
| Frontera sin entrada de masa | `restricciones.py` | `Frontera` |
| Conservación: dominio, discos, bloques | `restricciones.py` | `Volumen` (`tiempos`, `balances`, `perdida`), bloques: `particion` |
| Conservación en volúmenes al azar (paso 12) | `restricciones.py` | `ControlAleatorio` (`_cuadrados`, `muestrear`, `masa_creada`); parámetros `CVA_*` y `LAMBDAS["cv_aleatorio"]` en `config.py`; con la fuente por cauces, cuadratura fina (paso 17: `CVA_N`, `CVA_NT`, `CVA_NS`) y su prueba con lo inyectado bajando: `pruebas._transporte_cauces` |
| Dónde se mide la masa (puntos fijos o sorteados) | `restricciones.py` | `Volumen.muestrear` y `_preparar_aleatoria` (`CUAD_ALEATORIA`); chequeo después de entrenar: `evaluacion.trampa_cuadratura` |
| Velocidad en los cauces | `restricciones.py` | `Velocidad` |
| Volumen por cauce (secciones) | `restricciones.py` | `Secciones`, caudal: `_caudal_seccion`; posición al azar (`CAUCES_ALEATORIOS`, paso 13): `_tramo`, `_secciones_al_azar` |
| Alcance (traza + sección) | `restricciones.py` | `Alcance`; estaciones y sección al azar (paso 13): `_preparar_aleatoria`, `_estaciones_al_azar`; puntos a lo ancho de cada estación: `RUNOUT_TRAZA_N` (paso 23: 11; también en `evaluacion.rutas`) |
| Puntos de colocación de las EDP | `muestreo.py` | `lote` (estratos), `refrescar_mojado` |
| Currículo, cambio de eps, impresiones, guardado | `entrenamiento.py` | `horizonte`, `correr`, `reporte` |
| Memoria de la GPU (registro y asignador) | `entrenamiento.py` | `MemoriaGPU` (columnas `gpu_*` de `perdidas.csv`); el asignador se elige en la primera celda del notebook, antes de importar TF |
| Qué se construye y en qué orden | `__init__.py` | `Contexto.__init__` |
| Espesor, área, caudal y ancho por sección contra Vera 2018 (paso 23, solo diagnóstico) | `evaluacion.py` | `VERA_2018` (datos de las tablas 6.3-6.5), `secciones_espesor`; figura: `graficos.espesor_vera` |
| Evaluación con la base angosta (paso 23) | `evaluacion.py` | `evaluar`: grilla de 25 m (`dx`) cada `cada_grilla` instantes y caudales en todos (`t_caudal`); volúmenes por bloque con `bincount` (`bidx`) |
| Banderas de volumen por cauce (paso 22, solo diagnóstico) | `evaluacion.py` | `zonas_cauces` (zona de cada punto, junta A -> B), `banderas` (volumen, km donde termina, cuándo deja de moverse); en `evaluar` (`V_zona`, `Vmov_zona`, `h_fin`) y `scorecard` (`info['banderas']`); figura: `graficos.banderas_volumen` |
| Métricas del scorecard y sus umbrales | `evaluacion.py` | `UMBRALES`, `evaluar`, `scorecard`; controles de trampas (solo info): `trampa_cuadratura`, `traza_entre_estaciones`, `compuertas_corridas`, `teletransporte_V0` (partición "fina" de 1.1 km en `evaluar`) |
| Pruebas y sus tolerancias | `pruebas.py` | `TOL`, `correr` |
| Una figura | `graficos.py` | una función por figura (mismo nombre que en el notebook); cauces debajo del lahar: `topografia.draw_rivers(fondo=True)` (paso 21) |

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
