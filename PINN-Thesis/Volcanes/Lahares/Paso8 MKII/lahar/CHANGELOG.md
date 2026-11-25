# Historial de cambios

# Cambios del script $24/11/26$ — Paso 14: entrada de valle (`RUN_NAME = "paso14_valle"`)

**Un solo cambio respecto del paso 13: `VALLE_ENTRADA = True`.** La red recibe una entrada más, `valle~`, que marca las quebradas a partir del DEM. Parte de `corridas/paso13_cauces_aleatorios`, así que primero hay que entrenar el paso 13. Con `VALLE_ENTRADA = False` todo queda igual que antes: el paso 13 se reconstruye idéntico (8/8 métricas del scorecard).

- ### **Diagnóstico de los pasos 12 y 13**: el lahar real duró ~2.5 h (Johnson y Palma 2015: un pulso inicial de 2 a 12 km a ~38 m/s y después actividad casi estacionaria a 10–12 km), pero en la PINN casi todo termina antes de los 2000 s:
  - El 85 % del cambio total de h ocurre antes de los 2000 s.
  - A los 2000 s solo el 30 % de la masa se mueve a más de 0.5 m/s, y hay 0.14 V0 a más de 8 km del cráter (0.21 V0 a los 9000 s).
  - El caudal del Pedregoso se queda en ~30–40 m³/s, contra 2941–7780 m³/s en la literatura.
  - Lo mojado es una película: h mediano ~0.19 m.
- ### **Referencia de volúmenes finitos (VF)**: para saber si eso viene de las ecuaciones o de la red, resolví **las mismas 5 EDP**, con el mismo DEM y la misma fuente instantánea, con volúmenes finitos (MUSCL + Rusanov, celdas de 50 m; 100 m y 200 m dan lo mismo).
  - **Los primeros ~4 min son iguales:** el cono se vacía igual en VF y en la PINN (0.95 y 0.97 V0 fuera de 2.3 km a los 240 s).
  - **Después, en VF el flujo se encauza en quebradas de 100–200 m de ancho, con 1–5 m de espesor, y sigue bajando las 2.5 h:**
    - A más de 8 km hay 0.71 V0 a los 2000 s y 0.86 V0 a los 4000 s.
    - A los 2000 s se mueve el 73 % de la masa.
    - El 40 % sale del dominio por el N/NE entre los ~4000 y los 9000 s.
    - El pico del Pedregoso es 1.07e4 m³/s a los 205 s.
  - **Conclusión:** que la PINN termine temprano no es una propiedad de nuestras ecuaciones. Es una falla de la red: no encauza, así que la masa se reparte en una película y la fricción de Coulomb la detiene.
- ### **Qué está mal en la teoría**: la red no puede *representar* un cauce.
  - Sus entradas espaciales son x, y, z_b y Fourier features con longitudes de onda de ~220 m o más.
  - Un cauce de 100–200 m de ancho que serpentea 10 km necesita combinar muchísimas frecuencias altas, justo lo que el sesgo espectral deja para el final. Por eso la red arma manchas suaves de 1–2 km.
  - z_b no ayuda: un valle no es una función de la cota, es una forma del terreno (curvatura, convergencia del drenaje).
  - Una película delgada se frena sola: con h ~0.2 m, Coulomb detiene el flujo en las pendientes de menos de 6–7° que hay al pie del cono (4–8 km).
- ### **La corrección**: darle a la red el lugar de las quebradas como una entrada más. Con `valle~`, "h alto en el cauce" pasa a ser una función creciente de una sola entrada, en vez de una suma de cientos de senos. Elegí el indicador midiendo qué tan bien separa las celdas de VF con h máx > 1 m (cauce) de las celdas mojadas finas (h máx < 0.3 m) y de las secas a menos de 500 m de un cauce. La medida es el AUC: 0.5 es azar, 1 es perfecto.

  | indicador | cauce vs mojado fino | cauce vs seco cercano |
  |---|---|---|
  | TPI 150 m (z_b − promedio local) | 0.69 | 0.77 |
  | ln área aportante D8 | 0.72 | 0.86 |
  | **ln área aportante MFD, suavizada 50 m** | **0.76** | **0.95** |

  El área aportante con reparto multidireccional es la mejor. Sumarle el TPI no agrega nada: en una regresión logística (cauce contra todo lo demás), TPI + MFD da AUC 0.852 y la MFD sola 0.850. En los ejes de los cauces 2015 (a más de 2.5 km), `valle~` está en el percentil 87 del dominio (mediana).
- ### **Implementación** (`topografia.py`: `rellenar_pozos`, `area_aportante_mfd`, `_preparar_valle`, `valle_interp`; `red.py`: `_valle_feature`):
  1. **Grilla:** el DEM suavizado (el mismo de z_b), en una grilla de 25 m que cubre **todo el DEM**, no solo el dominio, porque los ríos que entran desde afuera traen su cuenca. Con un margen de 3 km, ln A cambiaba en más de 0.5 en el 2 % de las celdas.
  2. **Relleno de depresiones:** Priority-Flood + ε (Barnes, Lehman y Mulla 2014, *Computers & Geosciences* 62, 117). La grilla tiene ~2 % de pozos, y sin rellenar el área aportante se corta en cada uno.
  3. **Área aportante:** reparto multidireccional (Freeman 1991, *Computers & Geosciences* 17, 413), con p = 1.1 (`VALLE_MFD_P`). Cada celda reparte lo que recibe entre sus vecinos más bajos, con peso ∝ pendiente^p. Es un sistema lineal triangular, que se resuelve en ~1 s.
  4. **Suavizado:** ln(A [m²]) con σ = 50 m (`VALLE_SMOOTH_M`). Se guarda en una grilla de 12.5 m junto con su gradiente.
  5. **En la red:** `valle~` = (ln A − media)/desv. Es la entrada 453 y va después de z_b~. Tiene su propio gradiente (`tf.custom_gradient`), igual que z_b~: sin eso, h_x en las EDP quedaría incompleta.
  6. **Por qué 12.5 m:** en la grilla de 25 m, el gradiente interpolado y la pendiente del valor interpolado difieren un 8 % (en z_b, 3 %). En 12.5 m difieren un 1.5 %.
- ### **Pruebas**: 25/25, 3 de ellas nuevas (solo corren con `VALLE_ENTRADA = True`):
  - **Relleno:** en un DEM sintético con 247 pozos, después del relleno toda celda interior drena (0 pozos).
  - **Conservación del área:** el área aportante que sale por los bordes suma todas las celdas (error 1.5e-16).
  - **Gradiente propio de `valle~`:** coincide con las diferencias finitas de su valor, con un 1.5 % de diferencia RMS (tolerancia 5 %).
- ### **Figura nueva**: `graficos.mapa_valle(ctx)` (`valle.png`) muestra lo que recibe la red, con los cauces 2015. En la esquina NO (x < −9 km, y > 12 km) hay franjas paralelas: es una planicie rellenada, donde el ε del relleno define las direcciones. El lahar no llega ahí.
- ### **Costo**: medido en GPU (300 épocas):
  - **Por época:** 0.181 s, contra 0.176 s del paso 13 (+3 %).
  - **Pico de GPU:** 8.9 GiB, igual que el paso 13.
  - **`construir`:** tarda ~8 s más, por el relleno y el área aportante en todo el DEM.
- ### **Qué esperar**:
  - **Mapa de h máx:** h concentrado en las quebradas, en vez de manchas.
  - **Masa a más de 8 km a los 2000 s:** el paso 13 tiene 0.14 V0 y VF 0.71.
  - **Zona mojada:** más espesor que los 0.19 m de mediana.
  - **Pedregoso:** un pico bastante mayor que 40 m³/s.
  - **Qué vigilar:** con `valle~` es fácil "pintar" h en **todas** las quebradas, también en las que no tienen fuente. Crear masa así lo castiga `cv_aleatorio`, pero hay que mirar el teletransporte en 1.1 km (paso 13: 1.39 V0) y la masa aislada (paso 13: 0.11).
- ### **Qué no arregla**:
  - **Volumen de la fuente:** con V0 = 1.0e7 m³, la VF pasa 4–10 veces el volumen de la literatura por las compuertas.
  - **Forma de la fuente:** una fuente gradual sola deja el pico del Pedregoso en 300–600 m³/s, así que haría falta pulso + cola.
  - **Presión de poros:** λ queda pegado en el piso hidrostático 0.556.

  Son los siguientes candidatos, uno por corrida.

---

# Cambios del script $24/11/26$ — Paso 13: compuertas y traza al azar (`RUN_NAME = "paso13_cauces_aleatorios"`)

**Un solo cambio respecto del paso 12: `CAUCES_ALEATORIOS = True`.** Parte de `corridas/paso12_control_aleatorio`, así que primero hay que entrenar el paso 12.

- ### **Diagnóstico**: las compuertas (25 puntos fijos por sección) y la traza (estaciones fijas cada 250 m, con 3 puntos cada una) se miden siempre en los mismos lugares, y la red cumplió justo ahí:
  - **Paso 10b:** la traza se cumple en el 88–90 % de las estaciones, pero solo en el 24–26 % de los puntos a mitad de camino.
  - **Paso 11, Pedregoso:** pasan 3.5e5 m³ por la compuerta y 7.4–9.4e5 m³ por la misma sección 150–300 m aguas abajo.
  - **Paso 11, Correntoso:** pasan 1.5e5 m³ por la compuerta y 5.7e3 m³ 300 m aguas arriba.
- ### **Qué está mal en la teoría** (es lo mismo que el paso 9 corrigió en el volumen): una restricción que se evalúa siempre en los mismos puntos solo restringe la red en esos puntos. Con Fourier features (σ hasta 20), la red resuelve escalas menores que la distancia entre puntos, así que puede cumplir en ellos sin cumplir entre ellos. Pero lo que queremos imponer son cantidades continuas:
  - **Compuertas:** queremos el volumen que baja por ese tramo del cauce. Por conservación, el volumen que cruza dos secciones separadas por $d$ difiere solo en lo que se deposita entre ellas, así que cualquier sección a ±150 m de la compuerta debe dar casi lo mismo. Sortear la sección en cada instante da una estimación sin sesgo del promedio del tramo, y ese promedio no se puede cumplir poniendo caudal en una sola línea
  - **Traza:** "h máx ≥ 0.5 m en todo el cauce entre 3 km y la marca" es una condición sobre cada punto del eje, y las estaciones fijas la miden siempre en los mismos 90 puntos. Si cada estación se mueve en cada paso a un punto al azar de su tramo de 250 m, el entrenamiento termina cubriendo el cauce entero: es un muestreo Monte Carlo de la condición continua
- ### **Implementación** (`restricciones.py`, funciones `_tramo` y `_secciones_al_azar`, y `Alcance._estaciones_al_azar`):
  - **Secciones:** en cada uno de los 150 instantes, cada compuerta es una sección al azar entre las del eje a ±`CAUCE_JIT_M` = 150 m (una cada 25 m, cada una con su tangente y su normal), con un punto al azar en cada uno de 25 tramos a lo ancho.
  - **Sección de cada marca de alcance:** se sortea igual.
  - **Estaciones de la traza:** cada una se mueve a un punto del eje a ±125 m de su posición y ±62 m a lo ancho, con una posición por paso: la traza pide el máximo en el tiempo en un mismo lugar, así que las 48 muestras de tiempo usan esa posición.
  - **Sin cambios:** el número de puntos y el costo son los mismos. `hidrograma()`, `traza()` y el scorecard siguen usando las posiciones fijas, así que las corridas siguen siendo comparables
- ### **Junto con el paso 12**: "pintar" h en el cauce sin traerlo desde aguas arriba crea masa, y eso lo castiga `cv_aleatorio`. Con los dos pasos, la única forma de cumplir la traza y las compuertas es que el lahar baje de verdad
- ### **Pruebas**: 22/22. Hay dos pruebas nuevas, y la del pulso conocido ahora usa las secciones al azar (6e-3 ≤ 0.02):
  - **Caudal solo en una franja de 20 m de la compuerta:** la pérdida le cree el 16 %, contra el 100 % de la compuerta fija.
  - **h solo a ±20 m de las estaciones:** la traza da pérdida 0.84, contra 0 con estaciones fijas.

  Con `CAUCES_ALEATORIOS = False` esas dos dan ✗ a propósito, igual que la prueba de los nodos del paso 9
- ### **Medido en las redes ya entrenadas** (pérdida con los puntos fijos → con los puntos al azar):
  - **Paso 10b:** alcance 1.4e-4 → 0.16, unas 1000 veces más.
  - **Paso 11:** `vol_Pedregoso` 0 → 2.1e-2, `vol_Turbio` 0 → 1.4e-2 y alcance 0.13 → 0.20 y 0.20 → 0.30.
  - **Paso 9:** no cambia, porque no hacía trampa ahí.
- ### **Costo**: el mismo que el paso 12. Medido en GPU (300 épocas): pico ~8 GiB y ~0.19–0.21 s/época
- ### **Qué esperar**: las secciones y el alcance van a costar más. Si el lahar no llega, se va a ver como una pérdida de alcance alta, pero ahora honesta. En el scorecard, "traza entre estaciones" debería acercarse a "estaciones" y las "compuertas corridas" a la compuerta
- ### **Siguiente**: con traza y compuertas que ya no se pueden engañar, volver a probar LRA (`LRA_DESDE = "n_full"`). En el paso 10b amplificó la trampa; ahora solo puede empujar un flujo real. La otra opción es decidir primero el volumen de la fuente

---

# Cambios del script $24/11/26$ — Paso 12: masa en volúmenes de control al azar (`RUN_NAME = "paso12_control_aleatorio"`)

**Un solo cambio respecto del paso 11: `LAMBDAS["cv_aleatorio"] = 1000`.** Es un término nuevo (`restricciones.ControlAleatorio`). Con λ = 0 no se calcula y todo queda igual que en el paso 11.

- ### **Diagnóstico del paso 11**: los bloques de 2.2 km funcionaron a su escala. La masa movida sin cruzar caras bajó de 2.09 a 0.38 V0, la salida por el S de 0.44 a 0.035 V0 y las secciones quedaron 3/3. Pero la trampa bajó de escala: en bloques de 1.1 km la masa movida subió de 2.86 a 4.07 V0. Las compuertas tampoco cuadran: en el Pedregoso pasan 3.5e5 m³ por la compuerta y 7.4–9.4e5 m³ por la misma sección 150–300 m aguas abajo
- ### **Qué está mal en la teoría**: la EDP de masa no se cumple punto a punto. En 20 000 puntos con h > 0.3 m (pasos 9 y 11), $|f_{masa}| / (|h_t| + |\nabla\cdot(h\mathbf{u})|)$ tiene mediana 0.96–0.99: el residuo es tan grande como los términos de la ecuación. La velocidad converge y diverge ($|\nabla\cdot(h\mathbf{u})|$ ~ 8e-4 m/s) sin que h cambie ($|h_t|$ ~ 7e-5 m/s). En cambio, el momento se cumple razonablemente: el residuo es ~20 % de la fuerza motriz y la velocidad apunta pendiente abajo (6°). Hay dos causas:
  1. **La pérdida punto a punto no ve el error que importa.** La pérdida es el promedio de $f^2$ en puntos sueltos, pero un error de masa se **acumula** en el tiempo: un sesgo de 1e-4 m/s durante 9000 s crea 0.9 m de espesor, y en $f^2$ pesa $(10^{-4}/1.1\cdot10^{-3})^2$ ≈ 0.008. En el momento el error no se acumula, porque la fricción devuelve la velocidad al equilibrio en segundos
  2. **Los controles fijos solo corrigen donde miden.** Las restricciones integrales (dominio, 3 discos, bloques fijos) corrigen la masa en esas regiones y nada más. Cada vez que agregamos una, la red movió la trampa a una escala o un lugar sin medir: cuadratura fija → dentro de 5.5 km → dentro de 2.2 km
- ### **La corrección**: la forma integral de la ecuación de masa vale para **todo** volumen de control $\Omega$ y **todo** intervalo $[t_1, t_2]$:
  $$\int_\Omega h(t_2) - \int_\Omega h(t_1) + \int_{t_1}^{t_2}\oint_{\partial\Omega} h\,\mathbf{u}\cdot\mathbf{n}\,ds\,dt = 0$$
  En vez de elegir los volúmenes, se sortean 256 cuadrados por paso, todos nuevos: lado log-uniforme entre 250 y 1100 m, ventana entre 60 y 1200 s, y la mitad centrados donde hay lahar (en el estrato mojado). Para cada uno, $E_k$ = masa creada en $\Omega_k$ durante su ventana, en V0, y la pérdida es $L = 10^4 \cdot \overline{E_k^2}$. Es una estimación Monte Carlo sin sesgo de una norma débil (tipo $H^{-1}$) del residuo: castiga la integral de $f$ sobre regiones, que es la masa creada, en todas las escalas a la vez, en vez de $f$ punto a punto. Como los volúmenes no se repiten, no queda ningún lugar ni escala que la red pueda aprender a evitar
- ### **Relación con la literatura**: es la idea de las PINN que imponen la conservación en forma débil o por subdominios: cPINN (Jagtap, Kharazmi y Karniadakis 2020, *CMAME* 365, 113028) y hp-VPINN (Kharazmi, Zhang y Karniadakis 2021, *CMAME* 374, 113547). Aquí los subdominios (funciones de prueba indicadoras) se sortean en cada paso en vez de estar fijos
- ### **Cuadratura**:
  - **Volumen:** 6 × 6 subceldas con un punto al azar en cada una, los mismos puntos en $t_1$ y $t_2$, así que en reposo da 0 exacto.
  - **Contorno:** 6 tramos por cara, con un punto al azar cada uno, en 8 instantes estratificados de la ventana.
  - **Por qué esos rangos:** con lados de hasta 2.2 km y ventanas de hasta 9000 s, un transporte honesto daba $|E|$ de hasta 0.2 V0, porque eran pocos puntos para tanto volumen. Con 250–1100 m y 60–1200 s, el transporte honesto da $L$ ≈ 8e-4 (0.8 después de λ), las redes entrenadas de los pasos 9 y 11 ~0.3 y un teletransporte analítico 1.5–3.6
  - **Escalas mayores:** desde 2.2 km mandan los bloques fijos de `cv_bloques`
- ### **Pruebas**: 20/20, 4 de ellas nuevas:
  - reposo: 0 exacto;
  - fuente que se traslada: 7e-3 ≤ 0.1;
  - teletransporte a 10 km: 3.6 ≥ 0.3;
  - teletransporte a 1 km: 1.5 ≥ 0.3. Este cae dentro de un bloque de 2.2 km y `cv_bloques` no lo ve.
- ### **Costo**: 67 584 puntos más por paso (484 104 en total, +16 %). Medido en GPU (300 épocas): pico 8.3–8.8 GiB y ~0.18–0.20 s/época, ~19 min en total. **Cierra los otros kernels antes de entrenar**
- ### **Qué esperar**: el teletransporte en bloques de 1.1 km (información del scorecard) debería bajar de 4.07 V0, y `cv_aleatorio` aparece en el CSV. Crear masa cerca de una compuerta o de una estación de la traza ahora se castiga, así que la compuerta y la misma sección corrida deberían acercarse, y lo mismo las estaciones y los puntos a mitad de camino. El lahar puede quedar más lento: ya no puede "mover" masa sin transportarla
- ### **Corrección al paso 11**: allí escribí que el sesgo del bloque del cráter era ~3 % del residuo típico. Medido, es ~4e-4 m/s contra un $|f_{masa}|$ típico de 8e-4–1.3e-3 m/s en las zonas mojadas, o sea 30–45 %. La conclusión no cambia: el problema es que el residuo de masa entero es demasiado grande

---

# Cambios del script $23/11/26$ — Paso 11: bloques de conservación de 2.2 km (`RUN_NAME = "paso11_bloques2k"`)

**Un solo cambio respecto del paso 9: el tamaño de los bloques de `cv_bloques`, `CVB_DX = CVB_DY = 2200` (antes 5500).** Son dos claves de la config, pero es un solo cambio; el aviso "2 cambios" de `nueva_config` se puede ignorar. Parte del paso 9, no del 10b; el porqué está abajo.

- ### **Diagnóstico de los pasos 9 y 10b**: la red crea masa en unos lugares y la destruye en otros, a 2–5 km de distancia. Lo medí integrando la ecuación de masa ($h_t + \nabla\cdot(h\mathbf{u})$) en bloques de 2.2 km:
  - el bloque del cráter crea +0.81 V0 (paso 9) y +1.55 V0 (paso 10b);
  - los bloques 2–3 km al este destruyen entre −0.5 y −0.8 V0;
  - el bloque del borde S crea +0.46 V0 (paso 9) y +0.24 V0 (paso 10b).

  Eso último es la "salida por el S" (0.44 y 0.33 V0), y esa masa no viaja hasta el borde: el flujo hacia el S es ~0 a y = −4, −5 y −6 km y vale 0.44 V0 justo en el borde (y = −7 km). Los números coinciden con el error de `bloques_auditoria` (0.79 y 1.53), así que no es un error de la cuadratura de las caras. La masa movida así (½ Σ|error| en bloques de 2.2 km) crece con cada paso: 1.67 V0 en el paso 8, 2.09 en el 9 y 2.94 en el 10b
- ### **Por qué el entrenamiento no lo ve**: todo ocurre dentro de un mismo bloque de 5.5 km y dentro de los discos. El cráter está en la esquina de 4 bloques, y el lóbulo SE y el borde S caen en el mismo bloque. El residuo puntual de la EDP de masa tampoco lo detecta: los +1.55 V0 del bloque del cráter corresponden a un sesgo medio de $h_t + \nabla\cdot(h\mathbf{u})$ ≈ 4e-4 m/s (corregido en el paso 12: es 30–45 % del residuo típico en las zonas mojadas, no ~3 %; el residuo de masa entero es demasiado grande)
- ### **El cambio**: bloques de 2.2 km (10 × 10, los mismos de la auditoría). Con la red ya entrenada del paso 9, `cv_bloques` pasa de 1.6e-3 (5.5 km) a 0.51 (2.2 km); con la del 10b, de 1.5e-3 a 1.0. Un transporte honesto (la prueba "fuente que se traslada") da 6.5e-4. Pasan las 16 pruebas
- ### **Costo**: 416 520 puntos por paso, antes 300 360 (+39 %). Se espera ~0.19 s/época y un pico de ~8.5 GiB de GPU: **cierra los otros kernels antes de entrenar**
- ### **Auditoría**: ahora la pérdida usa los mismos bloques que la auditoría, así que `bloques_auditoria` deja de ser un control independiente. El scorecard agrega bloques de 1.1 km (`teletransporte_1km_V0`, `bloques_1km_peor`) y el segundo panel de `masa_bloques.png` pasa a mostrar esos
- ### **Por qué no el 10b (LRA)**: el alcance del 10b es falso. La traza cumple h ≥ 0.5 m en el 88–90 % de las estaciones de la pérdida, pero solo en el 24–26 % de los puntos a mitad de camino (125 m más allá). A lo largo del Pedregoso, el volumen que pasa sube y baja: es 0 a 10–11 km y 1.6e5 m³ a 12–13 km. Además, el lahar llega a 15 km en t = 1400 s, antes que a 7 km (3225 s), con |u| ~1 m/s. La masa aparece en el lugar. LRA subió el alcance al tope (×100) y la red aprendió las estaciones fijas: es la misma trampa que el paso 8 hacía con la cuadratura. LRA puede volver cuando la traza y las secciones también se muestreen al azar
- ### **Qué esperar**: menos masa movida (½ Σ|error| en bloques de 2.2 km debería bajar de ~2 V0 a ≲ 0.1 V0), mucha menos salida por el S y `bloques_auditoria` cerca de 0.02. El lahar puede quedar más corto o más lento, porque la red ya no puede "mover" la masa sin transportarla
- ### **Scorecard, información nueva** (no cambia las métricas; los scorecards de los pasos 8, 9 y 10b se regeneraron con las mismas métricas y esta información): masa movida sin cruzar caras (2.2 y 1.1 km), traza en las estaciones vs a mitad de camino, y volumen en cada compuerta vs la misma sección corrida ±150 y ±300 m. `comparar` muestra las filas de información

---

# Cambios del script $23/11/26$ — Paso 10b: λ adaptativos desde que T llega a Tmax (`RUN_NAME = "paso10b_lra_tarde"`)

**Un solo cambio respecto del paso 10: `LRA_DESDE = "n_full"`.** Es el mismo LRA del paso 10, pero se enciende recién en la época `n_full` = 4200, cuando `T_cur` llega a 9000 s. Antes de eso los λ son los del paso 9. Respecto del paso 9 sigue siendo un solo cambio: `LRA = True`, ahora desde `n_full`.

- ### **Por qué** (`paso10_lra`, LRA desde la época 1): con la red recién inicializada las restricciones casi se cumplen solas y su gradiente es diminuto, así que $\hat\lambda$ ≈ 9e4 para `vol_total` ya en la época 50. La conservación llegó al tope (×100) hacia la época 800 y el alcance saltó de 10 a 1000. El lahar no salió de la fuente: masa final 0.91 V0. Además se cortó en la época 2950 por memoria, un problema que ya está corregido (ver la entrada de memoria de la GPU)
- ### **Qué esperar** (medido con la red del paso 9, a T = 9000 s y con la cota inferior encendida, en 8 lotes):

  | término | λ0 | $\hat\lambda$ mediana (mín–máx) | factor |
  |---|---|---|---|
  | `vol_total` | 1000 | 6 100 (2 400–13 900) | ×6 |
  | `cv_masa` | 1000 | 1 700 (1 300–2 800) | ×1.7 |
  | `cv_bloques` | 1000 | 1 500 (900–2 600) | ×1.5 |
  | `alc_*` | 10 | 430–480 (290–590) | ×45 |
  | `BC` | 1 | 1e12, queda en el tope | ×100 (su pérdida es 1e-11: no cambia nada) |
  | `vol_rio` | 30 | sin gradiente | no se mueve (el lahar no llega a las secciones del Pedregoso y el Turbio) |

  Entre la época 4200 y la 6000 hay 36 recálculos, así que la media móvil olvida el λ inicial ($0.9^{36}$ ≈ 0.02)
- ### **Riesgo: el alcance**. Con esos λ el alcance sería ~90 % de la pérdida ponderada y las EDP ~5 % (en el paso 9: 48 %). LRA iguala gradientes, no pérdidas: la pérdida del alcance es grande y su gradiente chico, porque la red no llega a la traza (el frente se detiene a 3.5 km de 13.5 km). Si después de la época 4200 suben mucho los residuos de `masa`, `mom_x` o `mom_y` (`perdidas_por_termino.png`), o el lahar llega sin respetar la física, la causa es el λ del alcance. Lo siguiente a probar sería `LRA_CAP = 10`
- ### **Costo**: cada recálculo tarda 0.7 s y son 36: menos de 1 minuto en total. Pico de memoria 6.6 GiB (un paso normal: 6.1 GiB)
- ### **Antes de correrlo**: `corridas/paso10_lra` tiene que existir, porque es la base de la config. Para la comparación conviene haber vuelto a correr el paso 9 completo con el asignador nuevo
- ### **Registro**: `lambdas_lra.png` marca con una línea punteada la época en que empieza el LRA; el inicio se guarda como `lra_desde` en `derivados.json`

---

# Cambios del 23/11/26 — memoria de la GPU (no cambia el modelo)

`paso9_cuadratura` se cortó en la época 5358 y `paso10_lra` en la 2950, ambos por falta de memoria de la GPU (el primer intento del paso 8 también, cerca de la 5000). Eran dos problemas distintos:

- ### **Asignador** (primera celda de los notebooks 9 y 10): `TF_GPU_ALLOCATOR = "cuda_malloc_async"` → `TF_FORCE_GPU_ALLOW_GROWTH = "true"` (el asignador BFC de TF, que crece según haga falta). Con `cuda_malloc_async` la memoria reservada crecía sola: al cortarse el paso 9 había 13.6 GB reservados y solo 4.7 GiB en uso (pico de toda la corrida: 6.0 GiB). Medido en esta GPU con la config del paso 9, 1500–2000 épocas cada uno: con `cuda_malloc_async` la tarjeta pasa de 7.3 a 8.0 GB (desde la época 1) y de 6.2 a 8.0 GB (desde la 3500), unos 0.5–1 GB cada 1000 épocas; con BFC queda plana en 8.9 GB (9.6 GB desde la 3500). El pico de TF es 6.1 GiB con los dos y BFC es un poco más rápido (0.136 vs 0.144 s/época). El notebook del paso 8 no se tocó
- ### **LRA** (`entrenamiento.py`, `_estadisticas`): los gradientes de las EDP y de cada restricción se calculan uno tras otro (`control_dependencies`). Antes estaban sueltos en una `tf.function` y TF los corría en paralelo: el paso 10 se cayó ahí con 16.4 GiB. Ahora el pico es 6.6 GiB (un paso normal: 6.1 GiB) y cada recálculo tarda 0.7 s. Mismos números: con el mismo lote, la diferencia con la versión anterior es 0
- ### **Registro de memoria** (`entrenamiento.py`, `MemoriaGPU`): `perdidas.csv` agrega `gpu_uso_MiB` y `gpu_pico_MiB` (lo que usa TF, por época) y `gpu_tarjeta_MiB` (nvidia-smi, cada `PRINT_EVERY` épocas). La línea de cada 100 épocas termina en `GPU x GiB pico, tarjeta y GiB`. Si `tarjeta` sube y `pico` no, la memoria se está fragmentando
- ### **Un solo kernel entrenando a la vez**: un kernel que terminó sigue reteniendo lo que reservó (el del paso 10 tenía 12 GB). Reiniciar el kernel antes de cada corrida

---

# Cambios del script $23/11/26$ — Paso 10: λ adaptativos (`RUN_NAME = "paso10_lra"`)

**Un solo cambio respecto del paso 9: `LRA = True`.** Parte de `corridas/paso9_cuadratura`: primero hay que correr el paso 9.

- ### **Referencia**: S. Wang, Y. Teng y P. Perdikaris, *Understanding and mitigating gradient flow pathologies in physics-informed neural networks*, SIAM J. Sci. Comput. 43(5), A3055–A3081 (2021), arXiv:2001.04536, algoritmo 1 (*learning rate annealing*). Elegido sobre NTK (Wang, Yu y Perdikaris 2022, arXiv:2007.14527: necesita gradientes punto por punto en ~300 000 puntos y su teoría es para residuos puntuales, no integrales) y sobre ReLoBRaLo (Bischof y Kraus 2022: mira cuánto bajó cada pérdida, y aquí las pérdidas saltan por el currículo, el recocido de ε y la cota inferior que se activa, y son ruidosas desde el paso 9)
- ### **Qué hace** (`lahar/entrenamiento.py`, `actualizar_lambdas`): cada `LRA_EVERY` = 50 épocas, en un lote nuevo, $\hat\lambda_i = \overline{|\nabla_\theta \mathcal{L}_{EDP}|} \,/\, \overline{|\nabla_\theta \mathcal{L}_i|}$ y $\lambda_i \leftarrow 0.9\,\lambda_i + 0.1\,\hat\lambda_i$. $\mathcal{L}_{EDP}$ es la suma λ-ponderada de las 5 EDP con los pesos causales (lo que se optimiza). Los λ de las EDP no cambian: son la referencia, como el residuo en el paper
- ### **Diferencia con el paper: la media en vez del máximo** (`LRA_REF = "media"`). El paper usa $\max_\theta|\nabla_\theta \mathcal{L}_{EDP}|$. Con la red del paso 8 ese máximo es 550–750 veces la media, y con él todas las restricciones piden λ ~1e5 (100–1000 veces los actuales); en una prueba de 4 épocas las EDP quedaron en ~1 % de la pérdida total. El paper tenía 1–2 restricciones; aquí son 12. `LRA_REF = "max"` vuelve a la versión del paper
- ### **Qué λ se adaptan** (`LRA_GRUPOS`): BC, `vol_total`, `cv_masa`, `cv_bloques`, `vol_rio` y `alcance`. **La velocidad no**: en el Pedregoso y el Turbio el intervalo pedido supera la velocidad terminal de Voellmy (el aviso al construir), y balanceada pediría λ ×200 a ×8000: obligaría a la red a violar la ecuación de momento
- ### **Seguros nuestros** (no están en el paper): se parte de `LAMBDAS`; un término en 0 o sin gradiente (cauce seco en la sección, cota inferior apagada antes de `n_full`) no se actualiza; λ queda en [λ0/100, 100 λ0] (`LRA_CAP`)
- ### **Qué esperar** (calculado con la red del paso 8 a T = 9000 s): la conservación baja hacia ~200–400 (hoy 1000: ya estaba balanceada, algo más fuerte que las EDP), el alcance sube de 10 a ~500–700, BC llega al tope (100; su pérdida es ~1e-11 y no cambia nada) y `vol_rio` se mueve solo cuando el lahar llegue a las secciones. **Los λ no arreglan la masa**: eso es el paso 9. Este paso balancea la fuerza de cada restricción frente a la física
- ### **Registro**: el CSV agrega `lam_<término>` por época; `curvas_perdida` pondera con el λ de cada época y dibuja `lambdas_lra.png` (λ/λ0). Cada 500 épocas se imprimen los λ
- ### **Costo**: cada recálculo es 1 pasada + 1 gradiente por término adaptado (~2–3 pasos de entrenamiento); cada 50 épocas, ~+5 %
- ### **Corrección después de correrlo** (`paso10_lra`, cortado en la época 2950 por memoria): lo de "qué esperar" y "costo" estaba mal. Con la red sin entrenar las restricciones casi se cumplen solas y su gradiente es diminuto: $\hat\lambda$ ≈ 9e4 para `vol_total` en la primera actualización (época 50). La conservación quedó en ×30–×100 (el tope) desde la época ~800 y el alcance saltó de 10 a 1000 al activarse; el lahar no salió de la fuente (masa final 0.91 V0). Las estimaciones de arriba se hicieron con la red del paso 8 ya entrenada y no valen para el entrenamiento desde cero. Costo medido: 0.196 s/época vs 0.141 (+39 %). El scorecard de esa corrida (3/8) no es una mejora: llegó solo a T = 4450 s y los ✓ son porque no se movió nada

---

# Cambios del script $23/11/26$ — Paso 9: cuadratura aleatoria en la conservación (`RUN_NAME = "paso9_cuadratura"`)

**Un solo cambio respecto del paso 8: `CUAD_ALEATORIA = True`.**

- ### **Diagnóstico de `paso8_logtime`**: durante el entrenamiento `vol_total` ≈ 2.5e-4 (~1.6 % de V0) y `cv_bloques` ≈ 5e-4, pero el scorecard da 33 % de error global y 61 % en un bloque. Con los pesos guardados, V(t) en la grilla fija de 275 m de la pérdida vale 0.93–1.04 V0 entre 150 y 1200 s, y en una grilla de 25 m, 0.63–0.84 V0. A t = 450 s, h en los centros de celda es 1.5 veces el promedio de su celda: **la red aprendió dónde se mide la masa** y destruyó ~35 % de V0 entre los puntos de medición. Con Fourier features de σ hasta 20 la red resuelve escalas menores que 275 m, así que puede hacerlo
- ### **Cuadratura aleatoria** (`lahar/restricciones.py`, `Volumen.muestrear`): en cada paso y en cada instante, cada celda de volumen se evalúa en un punto al azar dentro de la celda, y cada punto de caudal en un lugar al azar de su tramo (bordes y caras de los bloques) o de su arco (discos). Es un estimador sin sesgo de la integral que la red no puede aprender porque los puntos nunca se repiten. Mismo número de puntos (~300 000 por paso) y mismo tiempo por paso
- ### **Se integra $h - h_0$ en los mismos puntos**: $V(t) = V(0) + \sum (h - h_0)\,dA$. El error de muestreo de la condición inicial no entra (el reposo da 0 exacto) y en el arranque, donde se perdía la masa, el ruido es casi nulo. Los discos usan el indicador $r < R$ en vez de la máscara suave
- ### **El precio es ruido**: con un punto por celda, un transporte honesto (la fuente que se traslada) da `vol_total` ~4e-4 (≈2 % de V0 por instante, sin sesgo). Las curvas de `vol_total`, `cv_masa` y `cv_bloques` van a ser más ruidosas y no bajan de ~1e-4: comparadas con el paso 8 parecen peores, pero ahora miden lo que pasa de verdad. Lo que decide es el scorecard
- ### **Prueba nueva** (`pruebas.py`): "masa solo en los nodos" (h = h0 en los centros de celda y ~h0/4 en promedio, lo que hizo el paso 8). Con la cuadratura fija da 0 (✗, no la ve); con la aleatoria 0.39 (✓)
- ### **Scorecard** (`info.trampa_cuadratura`, solo información): máx |V en los centros fijos − V en la grilla de evaluación| / V0. Paso 8: 0.33 a t = 600 s. Debería quedar cerca de 0
- ### **Con la red ya entrenada del paso 8** la pérdida nueva ve la trampa: `vol_total` 5.7e-2 (fija: 3.5e-4) y `cv_bloques` 4.1e-2 (fija: 3.9e-4)
- ### **Sin cambios**: física, red, λ, pesos causales, muestreo de las EDP, frontera, secciones y alcance. `CUAD_ALEATORIA = False` reproduce el paso 8
- ### **Siguiente (paso 10)**: λ adaptativos sobre esta base

---

# Cambios del 23/11/26 — pruebas con tolerancias visibles

- `pruebas.py`: las tolerancias están en el diccionario `TOL` (con el porqué de cada una) y cada línea muestra `valor ≤ tolerancia [clave]`. `pruebas.correr(ctx, tol={...})` cambia una sola vez
- `volumen_reposo` pasa de 1e-10 a 1e-8: 1e-10 estaba en el piso de redondeo de float32 en GPU (error relativo ~1e-5 al sumar 6 400 celdas) y daba un ✗ falso
- "masa creada" compara el residuo contra su valor exacto h0/Tmax (antes: "> 0.1", que dependía de H_SRC); frontera con error relativo
- `lahar.buscar("texto")` y `MAPA.md` para encontrar dónde está cada cosa
- JSON (config, derivados, scorecard) se leen y escriben en UTF-8 (en Windows un acento en `CAMBIO` podía fallar)

---

# Cambios del script $22/11/26$ — Paso 8: tiempo logarítmico y código en módulos (`RUN_NAME = "paso8_logtime"`)

**Un solo cambio físico respecto del paso 7: `LOG_TIME = True`.** Todo lo demás calcula lo mismo que el paso 7: lo verifiqué número a número ejecutando las celdas originales y el código nuevo sobre el mismo DEM (campos de la red, residuos, conservación, velocidad, secciones, alcance y lote de EDP: diferencias ≤ 6e-7 relativas).

- ### **Tiempo logarítmico** (`LOG_TIME`, `T_LOG0 = 60 s`): la red recibe $\tau = \ln(1 + t/T_0)/\ln(1 + T_{max}/T_0)$ en vez de $t/T_{max}$, y las Fourier temporales se aplican sobre $\tau$. Los primeros 600 s pasan de ocupar el 7 % del rango de la entrada temporal a ~48 %. Es el sesgo espectral en el tiempo: en el paso 7 el 24 % de $V_0$ se destruyó en el arranque, justo donde la red tenía menos resolución temporal. Las EDP, el ansatz ($\omega$ usa el $t$ físico) y las escalas no cambian
- ### **El código vive en `lahar/`**; el notebook solo configura, corre y grafica (25 celdas de código y 8 changelogs → 12 celdas de código cortas). Los changelogs de los pasos 5a–7 están en `lahar/CHANGELOG.md`
- ### **Una sola configuración** (`lahar/config.py`, `BASE` = paso 7). `nueva_config(...)` rechaza un nombre mal escrito, muestra qué cambió respecto de la base y avisa si cambias más de una cosa. Se guarda con la corrida en `corridas/<RUN_NAME>/config.json`
- ### **Parámetros físicos como `tf.Variable`** (`ctx.fis.mu0`, ...): una `tf.function` congela los globales de Python al trazarse; ahora no quedan globales y cada `construir(cfg)` arma funciones nuevas
- ### **Pruebas antes de entrenar** (`pruebas.correr(ctx)`, segundos): IC exacta, derivadas iguales a la forma original, y cada pérdida con campos analíticos de respuesta conocida (reposo → 0, traslación → ~0, teletransporte y creación → grandes)
- ### **Scorecard** (`evaluacion.scorecard`): 8 métricas aprobado/reprobado, iguales para todas las corridas, guardadas en `scorecard.json`; `evaluacion.comparar(...)` las pone lado a lado
- ### **Más eficiente**: 5 llamadas a `tape.gradient` en vez de 14 + 2 de segundo orden ($C_{xx}, C_{yy}$ multiplicaban $\kappa_C = 0$); sin la segunda pasada de la red sobre el lote de EDP; frontera con 4 096 puntos nuevos por paso en vez de 80 000 fijos (misma integral); todas las restricciones en una sola llamada a la red; un término con λ = 0 no se calcula. La columna `seg` del CSV mide el tiempo
- ### **Eliminado**: topografías analíticas y pared, fuente gaussiana y modo "cuencas", liberación en el tiempo ($S_h$, arrastre, $G(t)$), $p$ sin techo litostático, $\kappa_C$ y $\tau_C$, puntos de IC sin uso, `loss_pde_stage2/3`, `h_neg`, `lambda_vol`, `eps_h`, `ell_wall`, la "esquina SO" del 12d y los flags que siempre estaban encendidos
- ### **Para saber**: la secuencia aleatoria cambió (no será bit a bit igual al paso 7); los pesos de la red ahora se guardan (`pesos.npz`, cada 500 épocas y al final) y una corrida no se sobrescribe

---

# Cambios del Script $21/11/26$ — Paso 7: vuelta al Fourier causal con lo que funcionó (`RUN_NAME = "causal_anillo_cauces"`)

**Qué es esta versión:** el Fourier causal del paso 5b con solo lo que pediste encima. Está armada sobre el notebook del paso 6 porque ese ya tiene integrados (y corridos por ti) el 5b, el 5c y el 5d, pero todo lo demás de los pasos 6, 6b y 6c está **apagado o no está**.

- ### **Lo que se mantiene del 5b causal**: Fourier features, pesos causales (Wang et al. 2024), discos de control, instantes de control densos en el arranque, estrato mojado, currículo, 6000 épocas, volúmenes y velocidades por cauce.
- ### **Red 5 × 192** (celda 6, `N_HIDDEN`), con el techo litostático de $p$ y el recocido de ε que solo avanza si $\min w_i > 0.9$ (paso 5c). En tu corrida 5b con 92 neuronas el frente causal quedó en 95 s: sin ese arreglo los pesos causales congelan el entrenamiento.
- ### **$z_b$ como cuarta entrada** (celda 6, `ZB_INPUT`): la red recibe $\tilde z_b = (z_b - \bar z_b)/\sigma_{z_b}$ junto a $(x, y, t)$ y sus Fourier features (452 entradas). Su derivada se define con `tf.custom_gradient` usando la pendiente del DEM suavizado, porque la interpolación bilineal corta el gradiente: sin eso $\partial h/\partial x$ quedaría incompleta en las EDP.
- ### **Bloques de control en todo el dominio** (celda 9, `cv_bloques`, paso 5d): 4 × 4 bloques de 5.5 km, con los caudales integrados en una grilla de tiempo fina (`N_FLUX_T = 96`). La celda 12d dibuja el mapa de error por bloque (rojo = masa creada, azul = destruida). Para bloques de 2.75 km: `CVB_DX = CVB_DY = 2750` (~+25 % de costo).
- ### **Fuente: anillo solo hacia los cauces** (celdas 1 y 4, `SRC_MODE = "anillo_cauces"`): el anillo de 2e7 m³ con su espesor de **~1.66 m**, pero solo en los rumbos cuyas rutas de máxima pendiente terminan en el Correntoso, el Pedregoso o el Turbio. Donde no bajó lahar no hay masa. `SRC_KEEP = "volumen"` pone los 2e7 m³ completos en esos sectores (más grueso).
- ### **Alcance por cauce** (celda 9c, paso 6): traza y secciones de Johnson y Palma (2015) en la ruta Pedregoso → Turbio, con λ = 10 (antes 30) para que no le gane a la conservación.
- ### **Dominio extendido** (celda 1): el tuyo del 6b (x de −12 a 10 km, y de −7 a 15 km). Cuadratura de volumen a 275 m (antes 200 m) y 120 puntos por circunferencia (antes 240).
- ### **Apagado o fuera**: liberación en el tiempo (`SRC_RELEASE = False`), tiempo logarítmico (`LOG_TIME = False`), fuente por cuencas delgada, `p_ref` de vuelta a 1e4, y nada de los pasos 6b y 6c (escalas por espesor, cuadratura desplazada, regularizaciones de película).
- ### **Costo**: `loss_volume`, que es lo más caro del entrenamiento, evalúa la red en ~300 000 puntos por paso (6c: ~710 000; 5b: ~250 000). No bajes `N_FLUX_T`: con 48, un transporte que conserva la masa ya da `cv_bloques` ~1e-2 y la restricción castiga el transporte real.


---

# Cambios del Script $17/11/26$ — Paso 6: fuente por cuencas, liberación en el tiempo y alcance (`RUN_NAME = "fuente_cuencas"`)
- ### **Motivo**: con el anillo uniforme de 2e7 m³ liberado en $t = 0$ el lahar bajaba como una lámina por **todas** las laderas (en `fourier_bloques` salió 28 % por el S, 24 % por el N y 18 % por el O) y solo el Correntoso recibía su volumen. Eso es lo que la física debe hacer con esa fuente. Las metas por cauce suman 0.7–1.1e6 m³: el ~95 % restante no tenía ningún dato que dijera adónde ir
- ### **Fuente por cuencas de cabecera** (celdas 1 y 4, `SRC_MODE = "cuencas"`): desde semillas en el anillo se trazan rutas de máxima pendiente sobre el DEM suavizado; cada rumbo se asigna al **primer** cauce 2015 al que entra y en el que se queda 300 m. La masa va solo en esos sectores, con $V_k$ = 1.2 × punto medio de `RIVER_VOLUMES[k]` y espesor $H_k = V_k/\text{área}_k$. `SRC_VOLUME` pasa a ser la suma. La celda 4 dibuja qué rumbos drenan a cada cauce. `SRC_MODE = "anillo"` vuelve a la fuente anterior
- ### **Liberación en el tiempo** (celdas 1, 4, 6, 7 y 9, `SRC_RELEASE`, `T_REL = 300 s`): término fuente $s = h_{fuente}\,dG/dt$ con $G(t) = 1 - (1 + t/T_{REL})e^{-t/T_{REL}}$ (arranque suave, tasa máxima a los 5 min, 90 % a los ~20 min). El ansatz parte de lecho seco: $h_{base} = h_{fuente}\,G(t)$. El momento y C incluyen el efecto de la masa que entra en reposo. `vol_total`, discos y bloques comparan contra lo liberado, $V_0\,G(t)$
- ### **p_ref = 1e3 Pa** (antes 1e4, celda 1): con 1e4 un flujo de menos de ~0.6 m perdía la lubricación por presión de poros ($\mu_{eff} \to \mu_0 \approx 0.2$). Los lahares de 2015 por cauce tienen decenas de cm
- ### **Alcance por cauce** (celda 9c nueva, términos `alc_<marca>`, λ = 30): cada marca de la literatura vive en una ruta de cauces a una distancia longitudinal de flujo (LFD) del cráter y tiene dos partes. **Traza**: estaciones cada 250 m desde 3 km de LFD hasta la marca, donde $h_{máx}$ en el evento debe ser ≥ 0.5 m (si llegó a 14.5 km, pasó por cada punto del cauce antes); se exige con $T_{cur} \ge$ 1 h. **Sección** en la marca: volumen acumulado ≥ 3e4 m³ ("llegó") o ≤ 5e3 m³ ("no pasó"). Marcas de Johnson y Palma (2015) en la ruta Pedregoso → Turbio: 14.5 km (puente destruido) y 16 km (fuente acústica hasta las 05:30), con su LFD anclada a la confluencia (15.5 km). Si la marca cae fuera del dominio se usa la traza hasta el borde y la sección se activa sola al extender el DEM. "> 20 km" queda inactiva porque cae más allá del final del Turbio en `RIVERS_LATLON`
- ### **Diagnósticos**: celda 12c con la tabla de cada marca (traza y sección) y el perfil longitudinal de h máx por ruta (alcance de la PINN contra las marcas). Celdas 11, 12 y 12d comparan los balances contra lo liberado
- ### Sin cambios: red, Fourier features, tiempo logarítmico, pesos causales, techo litostático, discos y bloques, λ de las EDP

---


---

# Cambios del Script $17/11/26$ — Paso 5d: bloques de control y tiempo logarítmico (`RUN_NAME = "fourier_bloques"`)
- ### **Diagnóstico de `fourier_causal2`**: el techo litostático funcionó (λ ≤ 1, ya no sale película), pero el **87 % de V0 salió por la esquina NO** (borde N 59 %, O 28 %, con h ≈ 1 m). En el mapa de h máx esa mancha está **separada** del cuerpo del lahar y aparece antes de $t$ = 375 s a 14 km del cráter (> 35 m/s). La celda 12 marca $|dR_c/dt - U_r| = 9.4$ m/s. El balance del dominio llega a 1.08 a $t$ = 200 s y los discos caen a 0.86 a $t$ = 400 s. La primera ventana causal tiene el residuo más alto (380 vs 100 de mediana) durante todo el entrenamiento
- ### **Bloques de control** (celda 9, término nuevo `cv_bloques`, λ = 1e3): el dominio se parte en 10 × 5 bloques de 2 × 3 km y en cada uno se exige $V_b(t) + \int_0^t Q_b\,dt = V_b(0)$, con $Q_b$ el caudal neto por sus 4 caras. Las caras internas son compartidas (lo que sale de un bloque entra al vecino); las del borde usan los mismos puntos que `vol_total`. La masa ya no puede desaparecer en un lugar y reaparecer en otro, **en ninguna parte del dominio**. Los discos se mantienen
- ### **Tiempo logarítmico** (celda 6, `LOG_TIME`, `T_LOG0 = 60 s`): la red recibe $\tau = \ln(1 + t/T_0)/\ln(1 + T_{max}/T_0)$ en vez de $t/T_{max}$. Los primeros 600 s pasan de ocupar el 7 % a ~48 % del rango de entrada: es Fourier features aplicado al **sesgo espectral en el tiempo**. Las EDP, el ansatz y las escalas no cambian
- ### **Caudales integrados en una grilla de tiempo fina** (celda 9, `N_FLUX_T = 96`): los volúmenes siguen en los 25 instantes de control, pero los caudales que salen por bordes, círculos y caras se integran en el tiempo con 96 instantes extra espaciados logarítmicamente (~3–30 s en el arranque, ~400 s al final). Con solo los 25 instantes (~560 s entre ellos) el trapecio no resolvía el paso de un lahar por una cara: con un cuerpo que se traslada **sin violar la masa**, `cv_masa` daba 7e-4 y `cv_bloques` 8e-3, o sea las restricciones castigaban el transporte real. Ahora ese error es ~1e-5–2e-4 (contra ~0.2 de un teletransporte). Afecta también a `vol_total` y `cv_masa` desde el paso 5a. `CV_NPTS` baja de 720 a 240 para compensar el costo
- ### **Diagnóstico** (celda 12d): balance de cada bloque, los 5 peores (dónde y cuándo se creó o destruyó masa) y un mapa del peor error por bloque
- ### Sin cambios: red 5 × 192, techo litostático, pesos causales con $\delta = 0.9$, λ de las EDP, currículo, 6000 épocas
- ### Costo: `loss_volume` evalúa la red en ~450 000 puntos por paso (antes ~250 000). Si la época se vuelve muy lenta o falta memoria: `N_FLUX_T = 64`, `CVB_DS = 400` o `USE_CV = False` (los bloques ya cubren lo que hacían los discos)

---


---

# Cambios del Script $17/11/26$ — Paso 5c: capacidad, recocido de ε y techo litostático (`RUN_NAME = "fourier_causal2"`)
- ### **Diagnóstico de la corrida `fourier_causal` (92 neuronas, 6000 épocas)**: los residuos **por punto** del momento subieron de ~8.5 (192 neuronas) a ~21; ε subió a 3e-4 por tiempo con $\min w_i = 0.39$, el frente causal quedó en **95 s durante las últimas 2000 épocas**, el 92 % de la masa salió del dominio y a $t \approx 8000$ s el 90 % de la zona mojada tenía $\lambda > 1$
- ### **Red de vuelta a 5 × 192** (celda 6, `N_HIDDEN`): el sesgo espectral se corrige con la codificación de entrada (Fourier features), no con el ancho. Con 451 entradas, una primera capa de 92 neuronas proyecta las Fourier features a un subespacio de dimensión 92 (cuello de botella)
- ### **Techo litostático de la presión de poros** (celda 6, `P_LITHO_CAP`): $p = g\,h\,[\rho_f + (\rho_m-\rho_f)\,s]$ con $s = \sigma(\cdot) \in (0,1)$, o sea $\rho_f/\rho_m < \lambda < 1$. Antes el exceso de presión era $p_{scale}\,\text{softplus}(\cdot)$ con $p_{scale} \approx 1.8\times10^5$ Pa, que no escala con $h$: en una película de 2 cm la red podía poner $p \gg \rho_m g h$ y apagar la fricción. La IC sigue exacta ($s_0 = 0.1$ para $\lambda_0 = 0.6$)
- ### **ε solo sube si la red lo sostiene** (celda 10): `CAUSAL_EPS_LIST = [1e-5, 3e-5, 1e-4, 3e-4]`, `CAUSAL_DELTA = 0.9`, `CAUSAL_FORCE_ADVANCE = False`. Se pasa al siguiente ε solo cuando $\min_i w_i > 0.9$ (promedio de 20 épocas). Con 0.99 el criterio era inalcanzable con nuestros residuos y ε subía por tiempo
- ### **Reporte** (celda 10b): la figura por término muestra el promedio **por punto** (`<EDP>_plano`) y, en línea discontinua, el ponderado por $w_i$. La tabla final agrega la columna por punto. Los escalones de las curvas anteriores en las épocas 2000 y 4000 eran los cambios de ε, no mejoras de la física
- ### **Diagnóstico de salida** (celda 12d): por cada borde, cuánto volumen salió, qué % como película ($h \le 0.10$ m) y el $h$ y $u_n$ medios ponderados por caudal
- ### Sin cambios: λ, discos de control, estrato mojado, muestreo, currículo (`USE_CURRICULUM = True`), 6000 épocas

---


---

# Cambios del Script $15/11/26$ — Paso 5b: pesos causales (`RUN_NAME = "fourier_causal"`)
- ### **Referencia**: S. Wang, S. Sankaran y P. Perdikaris, *Respecting causality is all you need for training physics-informed neural networks*, CMAME (2024)
- ### **Motivo**: en `fourier_cv` los discos de control caían a 0.85–0.87 en $t$ = 150–450 s. El arranque seguía mal resuelto mientras la red ajustaba tiempos tardíos. La pérdida de las EDP es un promedio sobre todo $[0, T]$ y no sabe que la solución en $t$ depende de lo que pasó antes
- ### **Pesos causales** (celda 10): $[0, T_{cur}]$ se parte en 32 ventanas y la pérdida de las EDP pasa a ser $\frac{1}{N_t}\sum_i w_i\,\mathcal{L}(t_i)$, con $w_i = \exp\!\big(-\varepsilon \sum_{k<i}\mathcal{L}(t_k)\big)$ sin gradiente. $\mathcal{L}(t_i)$ es la suma λ-ponderada de los residuos de masa, mom_x, mom_y, C y p en la ventana $i$. Una ventana solo pesa cuando todas las anteriores ya tienen residuo bajo
- ### **$\varepsilon$ con recocido** (algoritmo 1 del paper): `CAUSAL_EPS_LIST = [1e-5, 1e-4, 3e-4]`. Pasa al siguiente cuando $\min_i w_i > 0.99$ (promedio de 20 épocas) o tras `N_EPOCHS/3` épocas. Los valores son ~1e4 veces más chicos que los del paper porque nuestros residuos λ-ponderados son ~1e2 por ventana, no ~1e-2
- ### **Ventanas no uniformes** (`CAUSAL_GAMMA = 5`): la primera dura ~10 s y la última ~1300 s, para que el arranque (~300–600 s) quede repartido en ~15 ventanas. `CAUSAL_GAMMA = 0` da ventanas iguales, como en el paper
- ### **Sin currículo** (`USE_CURRICULUM = False`): $T_{cur} = T_{max}$ desde la época 1; los pesos $w_i$ hacen de currículo automático. V_min en los cauces sigue activándose en la época del 70 %
- ### **Registro**: el CSV agrega `eps_causal`, `w_min`, `t_causal` (fin de la última ventana con $w \ge 0.5$) y `<EDP>_plano` (promedio por punto, comparable con corridas anteriores). Se guarda `causal_<RUN_NAME>.npz` y la **celda 10c nueva** grafica $w_i$ por época, $\mathcal{L}(t_i)$ y el frente causal
- ### Sin cambios: física, red, λ, discos de control, estrato mojado y muestreo

---


---

# Cambios del Script $13/11/26$ — Paso 5a: conservación local de masa y estrato mojado (`RUN_NAME = "fourier_cv"`)
- ### **Motivo**: en las corridas `fourier` y `zb_entrada` la masa **se teletransportaba**: el volumen en el dominio caía a 0.55–0.77 $V_0$ en los primeros 40–150 s sin salir por ningún borde y reaparecía lejos. Las secciones del Correntoso y del Turbio recibían lahar a los ~38 s (> 80 m/s), y la celda 12 marcaba que *el centroide no se mueve con la velocidad del flujo*. `vol_total` es un solo balance para todo el dominio y no ve masa que cambia de lugar sin transportarse; `f_mass` es un promedio y una violación localizada pesa poco.
- ### **Discos de control** (celda 9, término nuevo `cv_masa`, λ = 1e3): la forma integral de la ecuación de masa en discos de radio $R_k$ = 2.6, 3.5 y 4.5 km centrados en el cráter: $V_k(t) + \int_0^t Q_k\,dt = V_k(0)$, con $Q_k$ el caudal que cruza la circunferencia $k$. Para alejarse del cráter la masa tiene que **cruzar** cada circunferencia. El volumen de cada disco usa una máscara suave para no cometer error de "escalera" con las celdas de 200 m
- ### **Instantes densos en el arranque** (celda 9): `vol_total` y `cv_masa` se controlan en los 17 instantes de antes **más** 8 con espaciado geométrico entre ~6 s y 600 s. Antes, entre $t = 0$ y el segundo instante (~560 s) no había ningún control
- ### **Estrato "mojado"** (celda 10): 15 % de cada lote sale de un pool de puntos $(x, y, t)$ donde la red actual predice $h > 0.10$ m, con probabilidad ∝ $\min(h, 2\,\text{m})$, rehecho cada 50 épocas. Los estratos fijos (fuente, cauces, bordes) no cubrían el cuerpo del lahar cuando este se iba a otro lado. Se descuenta del uniforme (40 % → 25 %)
- ### **`h_neg` fuera**: con el ansatz softplus $h \ge 0$ siempre y el término valía 0 idénticamente
- ### **Diagnósticos** (celda 12d): balance mínimo y máximo del dominio en **todos** los instantes (la tabla cada 900 s escondía la caída del arranque) y balance de cada disco, con un tercer panel en el gráfico
- ### Sin cambios: física, red (Fourier features), λ de las EDP y de los cauces (los de la corrida `fourier` de 4000 épocas), currículo y optimizador. Así la comparación con `fourier` aísla el efecto de estos cambios
- ### Costo: `loss_volume` evalúa la red en ~240 000 puntos por paso (antes ~130 000). Si falta memoria de GPU, baja `CV_NPTS` a 360 o `NTV_EARLY` a 5

