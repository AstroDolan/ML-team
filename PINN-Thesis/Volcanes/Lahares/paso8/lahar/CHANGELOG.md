# Historial de cambios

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

