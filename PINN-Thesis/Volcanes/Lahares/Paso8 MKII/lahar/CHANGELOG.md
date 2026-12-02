# Historial de cambios

# Cambios del script $30/11/26$ — Paso 25: fricción estática (`RUN_NAME = "paso25_friccion_estatica"`)

**Un cambio respecto del paso 24: `MU_ESTATICA` pasa de `None` a 0,2756.** Parte de `corridas/paso24_peso_masa`. Con `None` el código de los pasos anteriores no cambia.

- ### **Por qué:** con la ley regularizada `μ g u/|u|`, un depósito quieto no tiene fricción y el residuo de momento ahí es todo el empuje: la ecuación le pide reptar a ~0,03 m/s (`sqrt(eps_u)`). Eso mueve masa sin cambiar h (parte del teletransporte que quedó en el paso 24) y el 78 % de los depósitos empuja más que su fricción máxima.
- ### **La ley** (`fisica.coulomb_con_reposo`): Coulomb con reposo, en forma de proyección (Duvaut-Lions): `r = R + Proj_B(τ)(−R + γ u)`, con R todo el momento menos Coulomb y `τ = g cosθ w [μ_eff + (μs − μ_eff) exp(−|u|²/u_c²)]`.
  - quieto y empuje ≤ τ: residuo 0 exacto; quieto y empuje > τ: solo lo que sobra;
  - reptar bajo el umbral: residuo `γ u` (γ = 10 1/s), así que reptar cuesta; moviéndose: la ley de siempre (μ_eff no cambia).
- ### **El valor:** μs = 0,62 (1 − ρf/ρm) = 0,276. 0,62 es la fricción residual medida en depósitos volcánicos, entre ellos el lahar del Mount St. Helens (Samuelson et al. 2008, JVGR, 173, 265–279), a 0,75–8 MPa. La presión de poros hidrostática es un supuesto. Acá hay 20–60 kPa, así que el coeficiente se extrapola.
- ### **Qué no es Terzaghi:** en la base, Terzaghi con μ0 dejaría los depósitos igual (0,959 m/s²) y el Correntoso llegaría a 6,0 km en vez de 15,8. Por eso la fricción en movimiento y la base no se tocan.
- ### **Lo que se midió antes de entrenar** (residuo de momento de la base, m/s², rms): depósitos 0,959 → 0,016; en movimiento 1,893 → 1,883.
- ### **Riesgo:** un flujo detenido tiene residuo de momento bajo (pérdida 2712 con u = 0, contra 6410 con la base). La masa (λ = 1000) cuesta ~1,6 × 10⁶ si se detiene. Si la red frena el flujo, se ve en `cinematica`, en las velocidades de los cauces y en `aparta de la base`.
- ### **Prueba corta** (200 pasos desde los pesos del paso 24, en CPU, solo con las EDP y T = 9000 s, sin guardar; la ley del 24 es el control):

  | | paso 0 | 24 (control), paso 200 | 25, paso 200 |
  |---|---|---|---|
  | velocidad en depósitos [m/s] | 0,040 | 0,022 | **0,007** |
  | momento en depósitos, residuo rms [m/s²] | 0,82 (ley 24), 0,43 (ley 25) | 0,83 | **0,095** |
  | velocidad en movimiento, u/u_b | 0,956 | 0,941 | 0,942 |
  | residuo de momento en movimiento [m/s²] | 1,60 | 1,54 | 1,53 |
  | puntos detenidos (u < 0,3 u_b) | 0,2 % | 0,7 % | 0,7 % |

  El flujo no se frena y no hay gradientes no finitos. El paso dura lo mismo (0,46 contra 0,47 s en CPU). Esta prueba no tiene las restricciones integrales, así que no predice el resultado del entrenamiento completo.
- ### **Compatibilidad:** con `MU_ESTATICA = None` los residuos de los pasos 22, 23 y 24 son idénticos bit a bit a los del código anterior. Base igual a la del paso 24 (diferencia 0 m) y pruebas 40/40 (4 nuevas).
- ### **Archivos:** `fisica.py`, `config.py`, `pruebas.py`, `MAPA.md` y el cuaderno nuevo.
- ### **Qué mirar:** la velocidad en los depósitos (paso 24: 0,04 m/s), el teletransporte de 1,1 km (0,58 V0) y `masa_plano`, `mom_x_plano`, `mom_y_plano` contra el 24. La pérdida total no es comparable: cambió la ley.

---

# Cambios del script $30/11/26$ — Paso 24: peso de la masa 1000 (`RUN_NAME = "paso24_peso_masa"`)

**Un cambio respecto del paso 23: `LAMBDAS["masa"]` pasa de 10 a 1000.** Parte de `corridas/paso23_cauce_angosto`. No cambia ningún archivo de `lahar/`.

- ### **Por qué:** el paso 23 teletransporta masa entre bloques de 1,1 km (pares de ±0,42 y ±0,37 V0 a t = 9000 s; la base ≤ 0,001).
  - En los depósitos la red deja h igual a la base pero le agrega una velocidad de 0,06–0,17 m/s. Eso pasa 17–38 m³/s por una cara sin que el espesor cambie.
  - La integral del residuo de masa en cada bloque es igual al error del bloque. Con λ = 10 ese sesgo aporta 0,4–2,8 a una pérdida de ~1080.
- ### **Qué se espera** (barrido de u = u_b + α (u_red − u_b) en los 4 bloques, con la red del paso 23):

  | λ_masa | parte del sesgo de masa que queda en el óptimo (4 bloques) |
  |---|---|
  | 10 | 60 %, 15 %, 95 %, 45 % |
  | 100 | 45 %, 15 %, 50 %, 30 % |
  | **1000** | **25 %, 5 %, 25 %, 15 %** |
  | 10000 | 5 %, 0 %, 5 %, 5 % |

  El teletransporte debería bajar, no desaparecer: la ganancia de momento es lineal en α y el costo de masa es cuadrático. Es un barrido en una sola dirección, no una predicción de la corrida.
- ### **Lo que este peso también mueve:**
  - **Pesos causales** (`entrenamiento.py` arma L(t_i) con λ_masa, y eps = 1e-5 no cambia). Con la red del paso 23 el peso de la última ventana baja de 0,67 a 0,09.
  - **Las primeras ventanas mandan.** El residuo de masa más grande está en t ≈ 150–600 s (17–30 SC²), no en los depósitos (~1). El peso aprieta más ahí.
  - **Riesgo: quedar pegado a la base.** La EDP con λ = 1000 vale 3139 con la red del paso 23 y 3527 con la base sola: casi no hay ventaja en apartarse.
- ### **Prueba corta** (200 pasos con esta config, sin guardar; T ≤ 120 s, dice poco de los depósitos):
  - Épocas 180–200: `masa` 0,14 (paso 23: 2,1) y `mom_x + mom_y` 151 (paso 23: 124). En las épocas 90–110 el momento es casi igual: 167 y 162.
  - El peso causal mínimo queda en 0,78 (paso 23: 0,83), no en los valores bajos de arriba, porque la red no llega a tener el residuo de masa del paso 23.
  - Pruebas 36/36, la base es la misma del paso 23 (diferencia 0 m) y 0,55 s por paso, 10,7 GiB de pico.
- ### **Qué mirar:** `teletransp. 1.1km` (paso 23: 1,68 V0) y el peor bloque de 1,1 km (0,41 V0), que no están en la pérdida; y `aparta de la base` (0,035) con `mom_x_plano` y `mom_y_plano`, que dicen si la mejora fue solo volver a la base. La pérdida total no se puede comparar con la del paso 23: cambió el peso.
- ### **Costo:** el mismo del paso 23 (~0,58 s por época, ~1 h), porque no hay operaciones nuevas.
- ### **Archivos:** solo el cuaderno `Lahar-5PDE-DEM-paso24-peso-masa.ipynb`; ningún `.py` de `lahar/` cambia.

# Cambios del script $29/11/26$ — Paso 23: flujo angosto en el cauce (`RUN_NAME = "paso23_cauce_angosto"`)

**Un cambio respecto del paso 22: el lahar va dentro del ancho real del cauce.** Parte de `corridas/paso22_base_continua`. Son tres piezas que solo funcionan juntas, más un ajuste de muestreo:
- **Submanchas elípticas:** 50 m a lo largo, como antes, y 20 m a lo ancho del cauce. Clave nueva: `TR_SIG_ANCHO = 20`.
- **La ruta de la base por el fondo del cauce.** Clave nueva: `TR_TALWEG = True`, con `TR_TALWEG_M` y `TR_TALWEG_PEN`.
- **La PINN ve un DEM con paredes:** `ZB_SMOOTH_M = 20` y `ZB_GRID_M = 10` (antes 50 y 25).
  - La geometría sigue en el DEM de 50 m (clave nueva `GEOM_SMOOTH_M = 50`): cráter, ejes de los cauces, rutas de máxima pendiente, S_ref y secciones.
  - El indicador de valle se calcula en su propia grilla de 25 m (clave nueva `VALLE_GRID_M = 25`).
  - Todo eso queda igual que en el paso 22.
  - Con las claves nuevas en `None` o `False` (por defecto) los pasos ≤ 22 se reconstruyen igual. Comprobado: el scorecard del paso 22 sale igual hasta 1e-7.
- **Muestreo de la traza de alcance** (clave nueva `RUNOUT_TRAZA_N = 11`; por defecto 3, igual que antes): la pérdida de alcance y los perfiles de la evaluación miran 11 puntos a lo ancho de cada estación, cada 25 m, y no 3 cada 125 m.
  - **Por qué:** con `CAUCES_ALEATORIOS` los 3 puntos se corren juntos al azar. Un flujo de ~50 m de ancho efectivo quedaba entre dos en ~40 % de los pasos, y la pérdida empujaba a ensancharlo o a poner masa donde no va.
  - **En la evaluación:** desaparecen los huecos de 0,1 km entre puntos.

- ### **Por qué el espesor era tan bajo** (paso 22 entrenado, secciones cada 500 m, contra Vera Rivadeneira 2018, tablas 6.3–6.5):

  | | Vera 2018 | Paso 22 |
  |---|---|---|
  | Altura del flujo (marcas máximas) | 2 a 7,4 m (C4: 1,4 y 7,4 m en la curva; P2: 4–7 m; S15: 6,5 m) | máx. 1,0 a 1,9 m |
  | Profundidad media de la sección (área / ancho) | C4 4,5 m; S48 4,5 m; S9 3,0 m | ~0,9 m |
  | Área de la sección (3–5 km) | C4 298 m², C8 198, P2 236, P26 189 | 145–256 m² |
  | Caudal máximo (3–5 km) | C4 5057 m³/s, P2 3007, P26 2317 | 1100–2800 m³/s |
  | **Ancho mojado** | **19–67 m** | **210–330 m** |
  | Velocidad (3–5 km) | 13–17 m/s | 7–11 m/s |
  | Depósito final | 0,7–2,0 m | 0–1,1 m, a tramos |

  - **No faltaba volumen**: el área y el caudal ya eran del orden de los medidos.
  - **El problema era el ancho**: cada submancha era un círculo de σ = 50 m (~230 m mojados) y la red queda a 10–20 % de la base.
  - **El DEM de 50 m tampoco tenía paredes**: los cauces que en el DEM crudo miden 25–90 m quedaban 1,5 a 3 veces más anchos.
  - **La velocidad baja venía del espesor y no de ξ**: en Voellmy U ≈ √(ξ h S). En C4 (5,7°, ξ = 500) con h = 1,5 m da 8,7 m/s (el modelo da 8,2); con h = 4,5 m, 15 m/s (Vera: 16,95).
  - Johnson y Palma (2015) es infrasonido: da velocidad (~38 m/s) y duración (~2,5 h), no espesor.
- ### **Exactitud con elipses** (`transporte._campos`, rama `ANISO`):
  - La elipse está orientada con la tangente suavizada de la ruta. El ángulo θ se interpola entre nodos igual que la posición y gira a θ' = Δθ/DS · D'.
  - Con Σ = R(θ) diag(σ², σₙ²) R(θ)ᵀ y el campo afín u = c' + θ' J(x − c) + (σ'/σ) a t̂ + (σₙ'/σₙ) b n̂ (a, b: coordenadas a lo largo y a lo ancho), vale Σ' = AΣ + ΣAᵀ. Por eso h_t + div(h u) = 0 sigue exacto.
  - La cinemática de la base usa el espesor sobre el eje, m / (2π σ σₙ): con σₙ = 20 m es 2,5 veces el del paso 22.
- ### **Talweg** (`transporte._talweg`):
  - **Cómo se busca:** en cada nodo de la ruta (cada 25 m) se mira la sección a ±100 m en el DEM de la PINN. En cada punto se calcula la profundidad del cauce local: min(máximo a la izquierda, máximo a la derecha en 50 m) − z, que vale 0 en una ladera. El camino es el más encajado, con un costo por correrse lateralmente y una atracción débil al eje 2015, por programación dinámica. La cabecera no se mueve.
  - **Primer intento, descartado:** restar la tendencia lineal de la sección. Dejaba el 12–15 % de la ruta en el borde de ±100 m y la mitad de los nodos en laderas.
  - **Límite del DEM:** el ALOS de 12,5 m viene de datos de ~30 m. Incluso suavizado a 20 m, a ±100 m del eje muestra un cauce de ≥ 2 m de hondo solo en el 40–52 % de la ruta; sobre el mismo eje 2015, en el 22–30 %.
  - **Resultado:** la ruta queda encajada en el 34 % (Correntoso), 37 % (Pedregoso) y 49 % (Turbio). Se corre 0–5 m en la mediana (p90 15–40 m) y nunca hasta el borde. Donde el DEM no muestra cauce, la elipse angosta es un supuesto: representa el cauce que el DEM no resuelve (19–67 m medidos).
- ### **Base sola** (paso 22 → 23):

  | Cauce | frente | centro de masa final |
  |---|---|---|
  | Correntoso | 13,4 → 15,8 km | 10,0 → 12,9 km |
  | Pedregoso → Turbio | 12,4 → 14,7 km | 9,7 → 13,4 km |
  | Turbio | 16,2 → 19,3 km | 14,7 → 17,3 km |

  U mediana 3,2–4,2 m/s (antes 2,5).
- ### **Base sola contra Vera** (`graficos.espesor_vera(ctx, solo_base=True)`, 3–6 km del cráter):
  - **Espesor máximo:** 2,4 a 3,4 m (paso 22: 1,2–1,7).
  - **Velocidad en el caudal máximo:** 12–15 m/s (antes 7–11; Vera 12,7–17).
  - **Caudal:** hasta ~2900 m³/s en el Correntoso (C4: 5057).
  - **Ancho mojado (h > 0,1 m):** ~100 m. El ancho efectivo (área / espesor) da ~50 m; la cola gaussiana hace que h > 0,1 m llegue más lejos que los bordes de un canal.
  - **Lo que la base no hace:** no deja depósito a lo largo del camino. Cada submancha lleva su masa hasta donde se detiene. Vera mide 1,4–2,0 m a 4–5 km y la base deja ~0 ahí, con montones de 3–5 m en el frente. Queda para un paso posterior.
- ### **Evaluación** (`evaluar`):
  - **Grilla:** con 100 m la masa de una mancha de σ 20 m salía con errores de ~90 %. Con la base angosta, la grilla es de 25 m (`dx`) y se evalúa cada 30 s (`cada_grilla = 6`).
  - **Caudales:** bordes, discos, caras de los bloques y perfiles siguen cada 5 s y se integran en esos instantes (`ev["t_caudal"]`). Todo lo que devuelve está en los instantes de la grilla (`ev["t"]`).
  - **Volúmenes por bloque:** se calculan con `bincount` y no con una matriz densa, que a 25 m serían 2,5 GB.
  - **Animación:** la grilla es de 25 m.
  - **Costo de `evaluar`:** ~7 min (423 s) y 2,1 GiB de GPU.
  - **Con la red sin entrenar (casi la base):** balance global 7e-5, discos 0,0035, bloques 0,0028.
  - **`huecos_km` marca 2,4 km en el Turbio, y es real:** la base del Turbio se detiene en LFD 19,3 km y el Pedregoso le entra en 21,8 km. Entre los dos queda un tramo seco. En el paso 22 no aparecía porque el Pedregoso no llegaba a la junta.
- ### **Diagnóstico nuevo, solo información** (`evaluacion.secciones_espesor`, `graficos.espesor_vera`):
  - Secciones cada 500 m de cada ruta, a ±300 m cada 5 m y cada 15 s.
  - Para la red y para la base: espesor máximo, área, caudal, ancho mojado, velocidad en el caudal máximo y depósito final, contra la distancia al cráter.
  - Se comparan con `VERA_2018`.
- ### **Pruebas**: 36/36.
  - **Nueva:** "base: volumen integrado". ∫h_b en una grilla de 5 m da 6,9998e5 contra 7e5 nacidos. La masa exacta no ve la normalización, el volumen sí.
  - "base: masa exacta" sortea los puntos dentro de la elipse: 2,7e-5.
  - El control aleatorio con transporte honesto da 0,057 (paso 22: 0,033; tolerancia 0,1).
  - "traza: h solo en las estaciones" usa la estación del centro (la de en medio de las N).
  - La config del paso 22 también pasa 36/36 y su base sale igual.
- ### **Costo**: 0,61 s por paso a T = 9000 s (paso 22: 0,47) y 10,4 GiB de pico (paso 22: 10,2). Aproximadamente 1 hora para 6000 épocas.

# Cambios del script $29/11/26$ — Paso 22: base continua (`RUN_NAME = "paso22_base_continua"`)

**Un cambio respecto del paso 21: la base de transporte deja de quedar en pedazos.** Se activan juntas dos claves: `TR_PRESION = True` (la presión a lo largo de la ruta en la cinemática de la base) y `TR_K_SUB = 32` (antes 16). Una sola no alcanza. Parte de `corridas/paso21_fuente_turbio`. Además hay un diagnóstico nuevo, las banderas de volumen por cauce, que no entra en el entrenamiento.

- ### **Por qué el lahar no era continuo** (base sola, sin red):
  - **La causa:** en el punto material de la base faltaba el término de presión g ∂h/∂s de la EDP de momento. Cada submancha iba a la velocidad de su propio espesor: los grupos gruesos se adelantaban, las colas delgadas se detenían y la masa se apilaba en los quiebres de pendiente.
  - **Con −g ∂h/∂s** (h, la de la base a lo largo de su ruta), el frente de cada cuerpo se empuja y la cola se frena, y el cuerpo se estira.
  - **Hace falta junto con 32 submanchas:** con 16, quedan tan separadas que la presión casi no actúa.

  | | tramo mojado a 900 s | a 1800 s | depósito final (pedazos) | depósito máx |
  |---|---|---|---|---|
  | paso 21 (16 submanchas) | 31–34 % | 19–21 % | 13–21 % (8–14) | 5–11 m |
  | 64 submanchas, sin presión | 54–65 % | 25–37 % | 16–20 % (5–9) | 6–11 m |
  | 16 + presión | 34–40 % | 28–29 % | 33–40 % (6–10) | 1,5–2,2 m |
  | **paso 22 (32 + presión)** | **76–93 %** | **54–72 %** | **46–58 % (8–12)** | **0,8–1,7 m** |

  - **El costo:** flujo más delgado (~1 m) y alcance más corto.
    - Centro de masa final: Correntoso 10,0 km (antes 14,0), Pedregoso 9,7 km (13,2) y Turbio 14,7 km (19,0).
    - Frentes: 13,4, 12,4 y 16,2 km.
    - El espesor y la velocidad se tratan en el paso siguiente (ξ, ancho del cauce).
  - **Los huecos entre los 6 pulsos de Vera siguen:** llegan con minutos de diferencia.
- ### **Memoria**: con 32 submanchas por pulso cada cauce tiene 192. Se evalúan en bloques de a lo más 96 (`transporte.BLOQUE`), uno tras otro, como en el arreglo del paso 21. Con 16 submanchas queda un bloque por cauce, igual que antes.
- ### **Banderas de volumen por cauce** (`evaluacion.zonas_cauces`, `evaluacion.banderas`, `graficos.banderas_volumen`; solo información):
  - **Zonas:** cada punto se asigna al cauce 2015 más cercano (a menos de 400 m de su eje). Bajo la junta del Pedregoso con el Turbio la zona es "Pedregoso + Turbio", porque ahí no se sabe de qué cabecera vino la masa.
  - **Por zona:**
    - volumen en el tiempo;
    - km (LFD) donde termina lo que tiene h > 0,1 m al final: la bandera;
    - instante en que deja de moverse (< 1 % de su lahar con |u| > 0,5 m/s).
  - **Por grupo de cauces que se juntan:** volumen final contra lo inyectado.
  - **Qué miden:** como cada cabecera inyecta exactamente su volumen, comparar con la estimación mide si cada cauce conserva su masa, no si la estimación es correcta. Dónde termina y cómo se reparte el depósito sí es información nueva.
  - **Aplicadas al paso 21 entrenado:**
    - el Correntoso termina con 2,17e5 de 3e5 m³ (**72 %**) y deja de moverse a ~5600 s;
    - el grupo Pedregoso + Turbio, con 4,34e5 de 4e5 (**108 %**): la red borra masa en un cauce y la crea en el otro;
    - en el Pedregoso y el Turbio, más del 1 % del lahar sigue moviéndose a los 9000 s: los depósitos se arrastran, porque la fricción regularizada no frena nada a velocidad cero.
  - **Para entrenar con banderas** hace falta una referencia independiente: datos o un tope de causalidad. Si no, es circular con la base. Queda pendiente.
- ### **Base de esta config**: Correntoso frente LFD 13,4 km, centro de masa final 10,0 km; Pedregoso → Turbio 12,4 y 9,7 km; Turbio 16,2 y 14,7 km. U mediana 2,5–2,6 m/s, p90 4,8–5,6 m/s. Nada sale del dominio.
- ### **Pruebas**: 35/35. Con la base continua, el ruido de cuadratura de la masa quieta respecto de la base baja de 0,36 a 0,086 (prueba informativa), porque la base es más suave. El paso 21 sigue igual (35/35).
- ### **Costo**: 0,47 s por paso a T = 9000 s (paso 21: 0,34) y el mismo pico de GPU, 10,2 GiB. Unos 47 minutos para 6000 épocas.

# Cambios del script $29/11/26$ — Paso 21: fuente en el Turbio (`RUN_NAME = "paso21_fuente_turbio"`)

**Cambio principal respecto del paso 20: el Turbio alto también recibe fuente.** Además se corrige un error del paso 20 en la cuadratura del control aleatorio (ver Pruebas). Al Turbio se le pone su propia mancha y su ruta de base. El total sigue siendo V0 = 7e5 m³: los 4e5 m³ que Vera et al. (2017) dan para el Pedregoso, junto con el Turbio, se reparten en Pedregoso 2e5 y Turbio 2e5 (el reparto es un supuesto). Parte de `corridas/paso20_volumen_vera2017`.

Claves que cambian:
- `FUENTE_CAUCES`: Correntoso 3e5, Pedregoso 2e5, Turbio 2e5.
- `RIVER_VOLUMES`: el tope de volumen de la compuerta del Pedregoso pasa a 2e5. Se agrega una compuerta en el Turbio, a r = 7,5 km (4,3 km aguas abajo de su cabecera), con tope 2e5.
- `FUENTE_CABECERA_S = {"Turbio": 2200.0}` (clave nueva):
  - **Por qué:** los primeros ~2–3 km del eje 2015 del Turbio son un tramo recto que cruza una loma. La cota del eje sube de 1 777 a 1 874 m y `verificar_cauces` no encuentra valle hasta los 2,9 km. Con la cabecera en el primer punto del eje, la base se detenía a 0,4 km.
  - **Qué hace:** la cabecera y la ruta de la base parten 2,2 km más abajo por el eje, donde el fondo empieza a bajar (cota 1 729 m, r = 5,6 km).
  - Con `{}` (por defecto) los pasos ≤ 20 se reconstruyen igual.

- ### **Diagnóstico del paso 20 ("poca masa")**:
  - **La masa sí está.** Se conserva: 7,0e5 m³ al final. A los 670 s incluso sobra: 8,1e5, la red crea un ~39 % de masa mientras baja (balance 1,32).
  - **No se veía:**
    - las líneas de los cauces se dibujaban encima del lahar con un borde negro de 4 pt (~400 m en un mapa de 22 km), y tapaban la franja del flujo (100–200 m);
    - la animación evaluaba h cada 137 m y la vista 3D cada 100 m, así que una mancha de 50 m caía entre dos nodos;
    - la escala de h del mapa de inundación llegaba a 17 m por los depósitos apilados;
    - las instantáneas mostraban t = 0, 1800, …, 9000 s, y después de ~1800 s el lahar ya está detenido.
  - **También es la forma de la base.** En cada instante la masa está en manchas chicas y separadas a lo largo del cauce (submanchas de 50 m que se detienen donde baja la pendiente), no en un flujo continuo. Queda pendiente.
- ### **Figuras corregidas** (`graficos.py`, `topografia.draw_rivers(fondo=True)`):
  - **Cauces:** línea fina, punteada y debajo de los datos en los mapas con el lahar.
  - **Mapa de inundación:** escala de h hasta el percentil 99 de lo inundado (`extend="max"`); el título dice el máximo.
  - **Animación:** grilla de 50 m.
  - **Vista 3D:** h de cada celda de 100 m como el máximo de 3 × 3 submuestras.
  - **Instantáneas:** con la fuente por cauces, en 300, 600, 1200, 2400, 4800 s y Tmax.
- ### **Base del Turbio** (con la base sola): frente LFD 17,9 km, a ~1,5 km de la junta con el Pedregoso. U p50 3,2 / p90 6,4 m/s.
- ### **Lo que hay que saber**:
  - **El reparto 2e5 / 2e5 es un supuesto:** no hay volumen publicado del Turbio alto.
  - **Cotas de velocidad del Turbio:** ahora que hay masa en el Turbio se activan sus cotas (20–25 m/s), inalcanzables con ξ = 500, igual que las del Pedregoso. Pesan poco (λ = 0,5).
  - **Rutas que se cruzan:** la ruta del Pedregoso → Turbio y la del Turbio comparten el tramo bajo. La velocidad de la base de cada cauce no ve el espesor del otro.
  - **Huecos del scorecard:** se miden desde la cabecera de cada cauce, no desde RUNOUT_TRAZA_L0, si la cabecera está más abajo.
- ### **Pruebas**: 35/35. Nuevo: "secciones: pulso conocido" también para la compuerta del Turbio (7,6e-3).
  - **Corrección de un error mío del paso 20.** Ahí te recomendé repartir el contorno de `cv_aleatorio` en 12 puntos por cara y 32 instantes, por una medición con 4 sorteos (ruido 0,055). Con 24 sorteos, ese reparto **sube** el ruido del transporte honesto:

    | | 6 × 64 | 12 × 32 |
    |---|---|---|
    | volumen del paso 20 | 0,142 | 0,219 |
    | paso 21 | **0,043** | 0,167 |
    | referencia: paso 19 | 0,058 | — |

    El ruido tiene cola larga: el 1 % de los cuadrados aporta el 80–94 %, así que 4 sorteos no alcanzan.
  - **Qué se hace:**
    - este paso vuelve a `CVA_NF` = 6, `CVA_NT` = 64;
    - la prueba "fuente por cauces: control aleatorio, transporte" promedia 24 sorteos. Da 0,033 en el paso 21 y 0,071 en los pasos 18 y 19;
    - con 24 sorteos, la config del paso 20 daría ~0,22 y fallaría.
- ### **Costo y el error de memoria (BFC allocator)**:
  - **El error.** En la GPU de este equipo TF solo dispone de 12,9 GiB (el resto lo reserva Windows/WSL). Con el tercer cauce, la base de transporte armaba ~14 matrices de ~420 000 puntos × 288 submanchas (464 MB cada una, 6,35 GiB) a la vez, y el entrenamiento se cortaba en el primer paso (`ResourceExhaustedError` en un `GatherV2` de la base).
  - **Arreglo** (`transporte.py`, sin cambiar el modelo):
    - la base se evalúa **por cauce**: cada punto solo con las submanchas del cauce cuya ruta tiene cerca (96 en vez de 288), con una máscara por ruta;
    - los cauces se calculan uno después del otro (`control_dependencies`), así que nunca están todas las matrices a la vez;
    - los valores son los mismos: la diferencia máxima con la forma anterior es 4e-34 y la base sigue cumpliendo la masa exacta (2e-5 de la escala).
  - **Medido con el arreglo, a T = 9000 s:** 0,34 s por paso y **10,2 GiB de pico** (antes más de 12,9). Cierra los otros kernels igual: el margen es de unos 2,7 GiB.

# Cambios del script $28/11/26$ — Paso 20: volumen de Vera et al. (2017) (`RUN_NAME = "paso20_volumen_vera2017"`)

**Dos cambios respecto del paso 19, ambos aprobados: el volumen de cada cauce y el reparto de puntos del contorno de `cv_aleatorio`.** Volumen: pasa de los volúmenes de depósito de Vera Rivadeneira (2018) (Correntoso 0,9e5, Pedregoso 1,9e5 m³) a los de Vera et al. (2017): Correntoso **3e5**, Pedregoso **4e5** m³, V0 = **7e5** m³. Vera et al. los llaman mínimos y los estiman con el hielo y la nieve erosionados (DEM de dron) y 60 % de sólidos. Se tocan dos claves de la misma magnitud, por eso `nueva_config` avisa que hay más de un cambio:
- `FUENTE_CAUCES`: el volumen que entra por cada cabecera.
- `RIVER_VOLUMES`: el tope de volumen de cada compuerta, que era igual al volumen del cauce. Si se dejaba en 0,9e5 / 1,9e5, esa restricción frenaba a la red.

El caudal máximo de Vera (2018) se mantiene solo como referencia en los gráficos.

**Reparto del contorno de `cv_aleatorio`:** `CVA_NF` pasa de 6 a 12 puntos por cara y `CVA_NT` de 64 a 32 instantes. Son los mismos puntos por paso, así que la memoria y el tiempo no cambian. Sin este ajuste, un transporte honesto daba un ruido de 0,22 con el volumen nuevo; con él, 0,055 (ver Pruebas).

Parte de `corridas/paso19_cierre_fijo`, con la base de transporte y el cierre fijo. El único código nuevo está en las pruebas.

- ### **Resultado del paso 19**:
  - **C = 0,60 en todo el lahar**, y λ pegado al tope permitido (0,68–0,70): la red sigue buscando la menor fricción, pero dentro del rango del cierre.
  - **Scorecard 4/8, igual que el paso 18.** Balance 0,144, discos 0,126, bloques 0,083, masa aislada 0,087; masa final 1,01 V0; frente 14,6 km.
  - **La red queda a 2,3 % de la base** (`aparta_base`). El espesor y la velocidad no cambiaron: los fija la base.
- ### **Qué cambia en la base** (calculado con la base sola, antes de entrenar):

  | | paso 19 (2,8e5 m³) | **paso 20 (7e5 m³)** |
  |---|---|---|
  | espesor con h > 10 cm, p90 (máx) a 300–1200 s | 0,7–1,0 m (1,4–2,6 m) | 1,4–1,5 m (4–6 m) |
  | velocidad a 300 s, p50 / p90 | 6,6 / 9,5 m/s | 9,7 / 12,4 m/s |
  | área mojada | ~0,5 km² | ~0,9 km² |
  | Q máx compuerta Correntoso (Vera 2018: 661–5 057) | 828 m³/s | 4 804 m³/s |
  | Q máx compuerta Pedregoso (Vera 2018: 717–3 006) | 2 263 m³/s | **5 394 m³/s** (sobre el rango) |
  | h máx en las compuertas | 1,1–1,7 m | 3,0–3,4 m |
  | frente / centro final, Correntoso | 15,3 / 11,7 km | 15,4 / 14,2 km |
  | frente / centro final, Pedregoso | 14,3 / 13,5 km | 14,7 / 13,9 km |
  | depósito final, máximo | 4,3 m | **17,9 m** |

- ### **Lo que hay que mirar**:
  - **Depósito apilado.** Con más volumen, la base apila la masa donde se detiene: todas las submanchas de un pulso frenan en el mismo quiebre de pendiente, y el depósito llega a ~18 m en una mancha de 50 m. Es un defecto de la base, no de la red. **Pendiente:** que el depósito se reparta a lo largo del cauce al detenerse.
  - **El pico del Pedregoso** queda sobre el rango de Vera (2018), que es la misma memoria de los volúmenes que se dejaron.
  - **Normalización:** las restricciones integrales se normalizan por V0, que pasa de 2,8e5 a 7e5. El mismo error en m³ pesa 6 veces menos.
  - **Velocidades:** siguen bajo 12–16 m/s salvo al principio. El siguiente candidato es ξ.
- ### **Pruebas**: 35/35. **Corregido en el paso 21:** el 0,055 de abajo salió de 4 sorteos. Con 24, el reparto 12 × 32 da 0,22, peor que 6 × 64 (0,14). El paso 21 vuelve a 6 × 64.
  - **"fuente por cauces: control aleatorio, transporte" (transporte honesto a 8 m/s):** da 0,055 ≤ 0,1. Solo con el volumen nuevo daba 0,22 y fallaba:
    - **No era la fuente.** Desde ahora esa prueba usa, con la base, un transporte con la misma fuente que la base (`pruebas._transporte_base`), y daba lo mismo.
    - **Era la cuadratura del contorno.** Con 6 puntos por cara (uno cada 42–183 m), una mancha de 50 m que cruza la cara queda mal medida. Con el volumen nuevo la base es más profunda y rápida, y ese ruido sube.
    - **Otras opciones probadas:**

      | puntos por cara × instantes | ruido | ¿cabe en la GPU? |
      |---|---|---|
      | 6 × 64 (paso 19) | 0,22 | sí |
      | **12 × 32 (este paso)** | **0,055** | sí, mismos puntos |
      | 12 × 64 | 0,038 | no (~920 000 puntos por paso) |
      | 24 × 64 | 0,065 | no |
      | 24 × 16 | 0,39 | sí, pero empeora (pocos instantes) |
      | 6 × 64 con 48 × 48 puntos de volumen | 0,22 | sí (no ayuda) |

  - **Por qué importa:** las trampas se siguen detectando igual (teletransporte de 1 km: 42). El ruido afecta a los desvíos honestos de la red respecto de la base: cada uno pagaba ~0,2 × λ, y eso la empujaba a quedarse pegada a la base.
  - **Pasos 18 y 19:** siguen aprobando todo (0,094 en esa prueba).
- ### **Costo**: el mismo del paso 19. Medido a T = 9000 s: 0,32 s por paso y 11,2 GiB de pico. Ni el volumen ni el nuevo reparto cambian la cantidad de puntos.

# Cambios del script $28/11/26$ — Paso 19: cierre fijo (`RUN_NAME = "paso19_cierre_fijo"`)

**Un solo cambio respecto del paso 18: `TR_CIERRE_FIJO = True`.** La red ya no puede bajar la fricción cambiando la concentración ni la presión de poros. Parte de `corridas/paso18_base_transporte`, con la misma base de transporte. Los pasos ≤ 18 se reconstruyen igual: pruebas 34/34 (paso 18, desde su corrida) y 32/32 (paso 17).

- ### **Diagnóstico del paso 18** (primera corrida con movimiento real):
  - **Lo que funcionó:** la masa baja por los dos cauces y se conserva (masa final 1,004 V0, frente 14,6 km). La red queda muy cerca de la base (`aparta_base` final 0,016). Scorecard 4/8.
  - **La concentración baja era una trampa de la fricción.** En lo mojado, mientras el lahar baja (600–1200 s), la red llevó C de 0,6 a 0,03–0,05 y λ = p/(ρ_m g h) hasta 1,0 (fluidización total). Con eso μ_eff bajó de 0,074 a 0,015.
    - *Por qué era barato:* un C uniforme más bajo no paga nada en la EDP de C, que solo ve gradientes, y la relajación de p es barata. En cambio, frenar o adelgazar el flujo paga en las restricciones de volumen, que miden la diferencia con la base.
    - *Por qué no es físico:* sin erosión ni depósito (etapa 3), un material uniforme conserva su C, y el cierre (p_eq) no pasa de λ ≈ 0,70.
  - **La pérdida no subió en el paso 18.** En las últimas 500 épocas es 1,5e3, igual que en los pasos 16 y 17; el salto desde ~4e2 (paso 14) ocurrió en el paso 16, con la fuente por cauces. Del total, ~1,1e3 es momento:
    - *a lo largo del flujo,* el empuje g S y la fricción quedan parejos (1,4–1,8 frente a 1,4–2,0 m/s²);
    - *lo que domina es la gravedad al través del cauce:* 2–3 m/s² RMS, ~50 veces la escala. Las manchas gaussianas se apoyan en las laderas y su superficie no queda horizontal de lado a lado (g∇h ≈ 0,1 m/s²);
    - *los depósitos quietos en pendiente* tampoco se equilibran: 1,2 m/s² de empuje frente a 0,2–0,5 de fricción, porque la fricción regularizada es cero con u = 0.
  - **Velocidades bajas:** p50 3–6 m/s y p90 6–9 m/s en la fase de flujo (Vera 2018: 12–16 m/s). Con ξ = 500 y espesores de 0,3–1,5 m, Voellmy no permite más.
    - Con solo la base y los volúmenes de Vera et al. (2017) (Correntoso 3e5, Pedregoso 4e5 m³) más ξ = 1000: a los 600 s, p50 10 m/s y p90 15,6 m/s, con espesor p90 1,5 m.
    - Esos volúmenes no se usan todavía: hay que decidir qué fuente seguir.
  - **Duración:** la base deja de moverse cerca de los 7000 s (último pulso a 3130 s, más el viaje y las re-movilizaciones).
- ### **El cambio** (`red.campos`):
  - **C = `TR_C_MAT` = 0,6 fija.** La salida C_raw de la red no se usa, así que el residuo de C es 0.
  - **λ acotado:** p = ρ_m g h [λ_lo + (λ_hi − λ_lo) sigmoid(logit s1 + ω p_raw)], con
    - λ_lo = ρ_f/ρ_m = 0,556 (presión hidrostática);
    - λ_hi = λ_lo + χ_p (1 − λ_lo) C/(C + C*) = 0,699, el máximo de p_eq/(ρ_m g h) del cierre con |u| → ∞;
    - s1 elegido para que λ = λ0 = 0,6 en t = 0.
  - **Efecto en la fricción:** con h = 1 m, μ_eff queda entre 0,040 (λ = 0,70) y 0,051 (λ = 0,60). En el paso 18 la red había llegado a 0,015.
  - **Supuesto:** acotar λ por el p_eq máximo es una decisión de modelo. Un flujo que se estira rápido (h baja a lo largo de una parcela) podría subir λ un poco por encima del equilibrio de forma transitoria.
  - Solo vale con `BASE_TRANSPORTE` (si no, da error al construir).
- ### **Pruebas**: 35/35. Nueva: "cierre fijo: C y lambda": con la última capa al azar, C = 0,60 exacta y λ dentro de [0,556; 0,699].
- ### **Costo**: el mismo del paso 18 (0,32 s/época, ~10,6 GiB). La salida C_raw sigue existiendo pero no se usa.
- ### **Qué esperar**:
  - C = 0,6 en todo el lahar y λ entre 0,56 y 0,70.
  - Con más fricción que la que se dio la red en el paso 18, el momento a lo largo del flujo deja de cerrar solo. La red tiene que frenar o deformar el flujo respecto de la base, o aceptar más residual. Con C y λ de la base, el residuo de momento por punto mojado subía solo un ~6 % (4,0e3 frente a 3,8e3), porque lo que domina es la gravedad al través del cauce.
  - Mira `aparta_base`, las velocidades (`velocidad_cauces`) y si la masa final sigue en ~1 V0.
  - El espesor y la velocidad no deberían cambiar mucho: dependen del volumen, de ξ y del ancho del cauce (próximos pasos).

# Cambios del script $27/11/26$ — Paso 18: base de transporte (`RUN_NAME = "paso18_base_transporte"`)

**Un solo cambio respecto del paso 17: `BASE_TRANSPORTE = True`.** La base del ansatz deja de ser la fuente acumulándose en la cabecera y pasa a ser lo inyectado **bajando por los cauces** (`lahar/transporte.py`). Parte de `corridas/paso17_cv_fino`. Los parámetros `TR_*` toman sus valores de `BASE`. Los pasos ≤ 17 se reconstruyen igual: pruebas 25/25 (paso 14), 27/27 (15), 31/32 (16, con la falla esperada de su cuadratura) y 32/32 (17).

- ### **Por qué el paso 17 tampoco se movió** (frente 3,9 km, masa final 0,73 V0):
  - **La formulación no prefiere la masa quieta.** El residuo de las EDP sobre la solución de volúmenes finitos (VF, mismas 5 EDP) es 480–1 100 × λ; sobre la masa quieta analítica, 6 000–14 000.
  - **Pero la red no se queda en la solución que transporta.** Prueba en el scratchpad (`diag16/pre_fv2.py`), partiendo limpia de la VF:
    - **ajuste a la VF:** volumen ≈ 1,0 × lo inyectado; masa a > 8 km 0,34 / 0,73 (VF: 0,33 / 0,79);
    - **datos → 0 con la pérdida PINN completa:** se vuelve película: h máx 2–3,5 cm, 92–100 % del volumen con h < 1 cm;
    - **PINN sola:** borró toda la masa.
  - **Pérdida real × λ** (misma función del entrenamiento, 6 lotes):

    | estado | T_cur = 1300 s | T_cur = 9000 s |
    |---|---|---|
    | masa quieta (red del paso 16) | 2 800 | 1 440 |
    | ajustada a la VF | 18 700 | 5 440 |
    | película | 59 400 | 6 820 |
    | borrada | 60 000 | 7 750 |

  - **La asimetría.** La masa quieta era la base del ansatz y también la referencia de todas las restricciones integrales (volumen total, discos, bloques, control aleatorio), así que daba **cero exacto** en todas. Cualquier transporte representado por la red tiene errores locales de conservación, y las integrales los amplifican: λ = 1000, normalizadas por V0 = 2,8e5 m³, con colas largas.
- ### **El cambio: el transporte es el cero**:
  - **Rutas:** los ejes 2015 de `TR_RUTAS` (Correntoso; Pedregoso → Turbio), desde la cabecera hasta el borde, más `TR_PROLONGA_M` = 3 km en línea recta para que lo que llega al borde pueda salir.
  - **Submanchas:** cada hora de pulso se parte en `TR_K_SUB` = 16 submanchas (192 en total). Cada una nace en la cabecera (σ = 150 m, la forma de la fuente) y sale 22 s después.
  - **Velocidad autoconsistente:** cada submancha baja con un punto material de Voellmy (Perla et al. 1980) con la **misma fricción de la EDP** (μ_eff con C = 0,6 y λ0, ξ = 500, h_dry) y el **espesor que la base tiene en su centro**: dU/dt = g (S − μ_eff(h) cos θ) − g U² / (ξ (h + h_dry)).
    - S es la pendiente del fondo del cauce: mínimo de z en ±`TR_SECCION_M` = 100 m de la sección, sin pozos, suavizado en `TR_SUAVE_M` = 500 m. Con el eje solo, el Pedregoso se detenía en un resalto de 20 m a 7 km.
  - **Se angosta al entrar al cauce:** σ pasa de 150 m a `TR_SIG_CAUCE` = 50 m en `TR_L_CONV` = 500 m de recorrido.
  - **Exacta:** una gaussiana que se traslada y cambia de σ con u = c' + (σ'/σ)(x − c) cumple la masa sin error. La base cumple h_b,t + div q_b = tasa_b con residuo 1e-5 de la escala, y tasa_b es la fuente de la EDP: lo que nace donde está cada submancha, 99,9 % en la cabecera.
  - **Red:** h = softplus(softplus⁻¹(h_b) + ω raw h_scale), u = q_b/h_b + ω raw u_scale, y C = `TR_C_MAT` = 0,6 uniforme. Si C siguiera siendo C0(x, y) de la fuente, la EDP de C castigaría el transporte.
  - **Restricciones** (`Volumen`, `ControlAleatorio`): comparan la red con la base en los **mismos puntos**: Σ (h − h_b) dA + ∫ contorno (h u − q_b)·n. Valen lo mismo que antes, porque la diferencia es la de la base, que es cero. Pero ahora la base da **0 exacto** y la masa quieta queda con ruido de cuadratura.
  - **Reproducible:** la tabla D_k(t) se guarda con la corrida (`base_transporte.npz`) y `cargar_corrida` la reutiliza (ver la sensibilidad más abajo).
- ### **Prueba antes de implementarlo** (scratchpad `diag18/`, 3000 épocas con el calendario comprimido de las pruebas anteriores):

  | | A: velocidad fija (Voellmy con h = 3 m, ~14 m/s), σ = 150 m | **B: autoconsistente, σ 150 → 50 m (este paso)** | masa quieta (tipo paso 17) |
  |---|---|---|---|
  | volumen de la red / inyectado (t ≥ 1800 s) | 0,34–0,40 | **0,95–1,00** | — |
  | frente | 14,9 km | 13,8 km | 3,9–4,1 km |
  | masa a > 8 km al final | 1,00 | 0,85 | 0 |
  | ∫\|h − h_b\| / ∫h_b | ~0,6 | **0,05–0,08** | — |
  | pérdida total, época 3000 | 5,7e3 | **2,1e3** | 2,7e3 |

  En A las manchas tenían 0,1–0,4 m y viajaban a 7–14 m/s, demasiado rápido para su espesor con ξ = 500, y la red borró 2/3 de la masa. En B la red conserva la masa y queda con menos pérdida que la masa quieta.
- ### **Lo que hay que saber antes de leer el resultado**:
  - **La red corrige poco la base** (5–8 % en la prueba B). El recorrido y el alcance salen sobre todo del modelo cinemático. Por eso hay una métrica nueva en el scorecard: `aparta_base` = ∫|h − h_b| / ∫h_b.
  - **Velocidades de la base 3–7 m/s** (Vera 2018: 12–16 m/s). Es el mismo límite de ξ = 500 que ya mostraban las cotas de velocidad.
  - **`TR_SIG_CAUCE` = 50 m es un supuesto que fija el alcance.** Con manchas alargadas a lo largo del cauce (σ 200–400 m), la base queda más delgada, más lenta y más corta: el Correntoso se detiene en ~6,6 km en vez de ~13,7 km. Con σ = 150 m, en 5–7 km.
  - **Sensibilidad a umbrales.** Una submancha que se detiene, o que un grupo más profundo vuelve a poner en marcha, hace que perturbaciones de 1e-5 en los pesos (o el redondeo a float32) muevan el Correntoso: centro de masa final 10,0–11,9 km, frente 13,7–15,3 km. El Pedregoso es más estable: 12,8–13,6 y 14,3–14,7 km. El cálculo es determinista en una misma máquina, y la tabla se guarda con la corrida. La base de esta config: Correntoso frente 15,3 km, centro 11,7 km; Pedregoso → Turbio frente 14,3 km, centro 13,5 km; U mediana 3,2–3,6 m/s (p90 5,9–6,3); nada sale del dominio. La prueba B del scratchpad usó las mismas ecuaciones en float32 (Correntoso frente 13,7, centro 10,0).
  - **Depósito en cuentas.** La masa queda en manchas separadas a lo largo del cauce, mayormente donde la pendiente baja; alargar las manchas no lo arregla (ver arriba).
  - **El volumen (1 punto al azar por celda de 275 m) no resuelve manchas de 50 m.** La base se cancela exacta, pero cualquier diferencia de la red con la base a esa escala se mide con ruido. La masa quieta da `cv_bloques` 0,85 (prueba informativa). Ese ruido también empuja a la red a quedarse cerca de la base. El control aleatorio (24 × 24 puntos en cuadrados de 250–1100 m) sí lo resuelve. **Pendiente:** subcuadratura densa a lo largo de las rutas, como la de las cabeceras.
  - **"transporte a 8 m/s" pasa justo** (0,091 ≤ 0,1; paso 17: 0,018). Ese campo sigue los pulsos originales, y la base hace nacer las submanchas un poco distinto.
- ### **Evaluación** (`evaluacion.py`), solo con la base:
  - **Instantes cada 5 s:** con los de antes (cada 50 s después de 1800 s), la base exacta daba discos 0,44 y bloques 0,15.
  - **Discos:** un punto cada 20 m en los círculos; con 120, una submancha de 50 m pasaba entre dos.
  - **Huecos:** no cuenta las rutas sin cabecera con fuente (el Turbio solo).
  - **Resultado con la base exacta (red = base): 7/8.** Falla masa_aislada por poco (0,057): son las cuentas que se quedan atrás.
  - **`trampa_cuadratura` no sirve aquí:** la grilla fija de 275 m da ~1,3 con la base exacta.
  - **Tiempo:** `evaluar` tarda ~90 s.
- ### **Pruebas**: 34/34. Nuevas, solo con la base:
  - **"base: masa exacta":** 1,3e-5 ≤ 1e-3.
  - **"base: integrales con la red en 0":** 1,4e-10. **"base: control aleatorio con la red en 0":** 2,5e-9.
  - **"base: borrada desde t = 300 s":** 0,87 ≥ 0,01. **"base: corrida 1 km sin flujo":** 3,4 ≥ 0,3.
  - **"fuente: volumen entregado":** ahora con la G de la base: G(0) = 0, ∫G' = 1.
  - **Informativa:** "masa quieta en las cabeceras".
  - **Reemplazadas:** "acumula en el lugar" y los dos "reposo" de la fuente por cauces, que suponían que el cero era la masa quieta.
- ### **Costo**: 0,32 s/época (paso 17: 0,21), pico de GPU ~10,6 GiB (paso 17: 9,7) y `construir` +~15 s (el punto material). La base solo se calcula a menos de 6σ = 900 m de las rutas. Sin esa máscara, una sola matriz de 628 000 × 192 llenaba la GPU.
- ### **Qué esperar**: la masa debería bajar por los dos cauces y conservarse (masa final ~1 V0, balance_global bajo), con frente ~14–15 km. Mira cuánto se aparta la red de la base (`aparta_base`): si queda en ~0,05, el resultado es la base cinemática con una corrección pequeña de la PINN. Los siguientes candidatos son la subcuadratura densa en las rutas y ξ.

# Cambios del script $26/11/26$ — Paso 17: control aleatorio fino (`RUN_NAME = "paso17_cv_fino"`)

**Un solo cambio respecto del paso 16: la cuadratura de `cv_aleatorio`.** `CVA_N` 256 → 64, `CVA_NT` 8 → 64 y `CVA_NS` 6 → 24. Son tres claves de la misma cuadratura, por eso `nueva_config` avisa que hay más de un cambio. Parte de `corridas/paso16_fuente_cauces`.

Los pasos ≤ 16 se reconstruyen igual: guardan sus `CVA_*` en `config.json`, y la prueba nueva solo corre con la fuente por cauces.

- ### **Diagnóstico del paso 16: el lahar no se movió**:
  - **La masa queda en las cabeceras.** El frente (h > 4 cm) está a 4,0–4,1 km del cráter desde la época 500 hasta la 6000; la cabecera del Pedregoso está a 3,4 km. No hay masa a más de 1 km de las cabeceras y las compuertas ven 0 m³.
  - **La velocidad no ve el lahar.** En las cabeceras u ≈ 3 m/s pendiente abajo: es la velocidad terminal de suelo seco, √(ξ h_dry S), con h_dry = 0,05 m. Con 1–2 m de lahar, el momento pide 8–14 m/s. Por eso `mom_x` + `mom_y` quedan en 220–470 toda la corrida (en el paso 14 bajan a ~45).
  - **Los cauces quedan sin gradiente.** Aguas abajo, el argumento del softplus de h queda en −12…−17 (h ≈ 1e-6 m). En el paso 14 la red lo había subido a −1…−3.
- ### **El error: el control aleatorio castigaba el transporte**:
  - **Con la fuente quieta, E = 0 exacto.** ΔV y la masa inyectada se miden en los mismos puntos y se cancelan.
  - **Con lo inyectado bajando, E ≠ 0 aunque se cumpla la masa.** Lo medí con una solución exacta de la masa: cada parcela se traslada a velocidad U, así que h_t + U·∇h = tasa con residuo 1e-9 (`pruebas._transporte_cauces`). Una mancha de 150 m que se mueve a ~10 m/s cruza la cara del cuadrado entre dos de los 8 instantes del contorno, y queda mal muestreada en subceldas de hasta 183 m. Con el anillo (lento, de km) esto no se notaba: el transporte honesto daba 8e-4.
  - **Costo de cada estado** (`cv_aleatorio` × λ, T_cur = 3050 s, media de 6 sorteos):

    | cuadratura | fuente quieta | transporte exacto, 5–10 m/s | crear 30 % de masa | teletransporte 1 km |
    |---|---|---|---|---|
    | paso 12 (256 cuadrados, 8 instantes, 6×6 puntos) | 0 | **8 540–9 080** | 7 620 | 107 000 |
    | 64 instantes | 0 | 430–530 | | |
    | 64 instantes, 24×24 puntos | 0 | 50–62 | | |
    | **paso 17** (64 cuadrados, 64 instantes, 24×24 puntos) | 0 | **50–56** | 9 450 | 130 000 |

    Con la cuadratura del paso 12, el lahar que baja bien costaba más que crear un 30 % de masa, y quedarse quieta solo costaba ~1 000–2 000 en momento. Ni más puntos de volumen solos, ni calcular exacta la masa inyectada en cada cuadrado, bajaban el costo: lo que manda es el número de instantes del contorno.
- ### **Lo que este cambio no arregla** (scratchpad, 3000 épocas con el mismo calendario que la corrida de 6000; como referencia, en el paso 14 el frente ya estaba en 16,9 km en la época 2500):

  | prueba, un cambio sobre el paso 16 | frente | masa a > 8 km | qué hizo la red |
  |---|---|---|---|
  | `cv_aleatorio` fino (este paso) | 4,0 km | 0 % | quieta en las cabeceras |
  | λ integrales 1000 → 0,76 (misma rigidez por m³ que el paso 14) | — | — | borró lo inyectado (queda el 2–8 %) |
  | película de 1 mm en la base del ansatz (cauces con gradiente) | 3,9 km | 0 %* | creó masa como película (1,3 × lo inyectado); no transportó |
  | σ = 400 m con el mismo espesor (± `cv_aleatorio` fino) | 5,1–5,2 km | 0 % | avanzó ~1,5 km y se detuvo |
  | arrancar con los pesos del paso 14 (+ `cv_aleatorio` fino) | 3,7 km | 0 % | borró los 1,2e7 m³ que traía y cerró los cauces antes de la época 500 |
  | arrancar ajustada a la solución de volúmenes finitos (+ `cv_aleatorio` fino) | 2,8 km | 0 % | borró el 70–77 % de la masa y volvió a las cabeceras en < 1000 épocas |

  \* Con la película, el 17–22 % de la masa sí queda a más de 8 km, pero como capa de menos de 4 cm: es masa creada, no un lahar que bajó.

  - **Dos salidas fáciles, ninguna transporta:** quedarse quieta (lo cobra solo el momento) o borrar lo inyectado (lo cobra solo la EDP de masa, que es barata: SC_masa = h_scale/Tmax = 1,1e-3 m/s).
  - **El momento no premia el transporte.** En la red ajustada a la solución de volúmenes finitos, el residuo de momento × λ es 1 200–1 700, más que con la fuente quieta (500–1 000). El ajuste no era limpio: le quedó una película de ~0,6 mm que duplica el volumen, y la velocidad en lo seco no estaba ajustada. Pero en ese entorno la pérdida empuja a borrar masa, no a transportarla.
  - **Pendiente:** calcular el residuo de la PINN directamente sobre la solución de volúmenes finitos, con diferencias finitas y sin red, para saber si la formulación misma castiga a la solución correcta. Candidatos: la velocidad "fantasma" que el momento exige en lo seco, y el término de Voellmy con h_dry.
- ### **Pruebas**: 32/32. Dos nuevas, solo con la fuente por cauces:
  - **"fuente por cauces: control aleatorio, transporte":** lo inyectado baja a 8 m/s. Da 0,018 ≤ 0,1. Con la config del paso 16 da 1,3: **falla**, y es la prueba que faltaba en el paso 16.
  - **"fuente por cauces: control aleatorio, teletransporte a 1 km":** da 30 ≥ 0,3.
  - **Informativa:** "fuente por cauces: volumen, transporte" da 0,048, sobre `volumen_honesto` (2e-3). Es el ruido de un punto por celda de 275 m con una mancha de 150 m en dominio, discos y bloques. × λ son ~50, contra ~1 000 de momento. No se corrigió.
- ### **Costo**: 172 032 puntos de control aleatorio por paso (antes 67 584), 0,21 s/época (paso 16: 0,18) y pico de GPU de 9,7 GiB (paso 16: 8,9).
- ### **Qué esperar**: por la tabla de arriba, con este cambio solo el lahar no debería moverse. Corrige un sesgo que de todos modos impediría el transporte, pero no basta.

# Cambios del script $26/11/26$ — Paso 16: etapa 2, generación progresiva por los cauces (`RUN_NAME = "paso16_fuente_cauces"`)

**Cambio respecto del paso 14: la fuente.** No hay volumen inicial (h = 0 en t = 0). El volumen entra por las cabeceras del Correntoso y del Pedregoso como una serie de descargas, una por cada avalancha mixta observada.

Parte de `corridas/paso14_valle`, no del paso 15: el pulso + cola del paso 15 todavía soltaba la mitad del volumen en t = 0, y la profesora recomienda no suponer liberación instantánea.

En la config son dos claves que vienen de la misma fuente de datos (Vera, 2018), por eso `nueva_config` avisa que hay más de un cambio:
- `FUENTE_FORMA = "cauces"`.
- `RIVER_VOLUMES` con los volúmenes de la misma memoria. Con los valores anteriores (3–4e5 m³ en el Pedregoso y en el Turbio) las compuertas serían imposibles de cumplir.

Con `FUENTE_FORMA = "anillo"` todo queda igual: los pasos 14 y 15 se reconstruyen idénticos (8/8 métricas y la info del scorecard; 25/25 y 27/27 pruebas).

- ### **Etapas (propuesta de la profesora)**:
  - **Etapa 1:** volumen inicial fijo, sin erosión ni deposición, para validar la PINN. Son los pasos ≤ 14.
  - **Etapa 2:** generación progresiva del lahar con una fuente que depende del tiempo. Es este paso.
  - **Etapa 3:** erosión, deposición y acoplamiento con la concentración y el momento.

  Con fuentes, la PINN ya no tiene que conservar un volumen constante sino el balance integral:
  $$\frac{dV}{dt} = \int_\Omega S_w\,dA - \oint_{\partial\Omega} h\,\mathbf{u}\cdot\mathbf{n}\,ds$$
  Eso ya estaba implementado desde el paso 15: dominio, discos, bloques, volúmenes al azar y scorecard comparan contra lo inyectado hasta t.
- ### **Evidencia**: Vera Rivadeneira, F. (2018), *Origen, transporte y emplazamiento de lahares y avalanchas mixtas generadas en la erupción del 03 de marzo de 2015 en el Volcán Villarrica*, memoria de título, Universidad de Concepción (profesor patrocinante: J. L. Palma).
  - **Cronología (p. 36, con datos del OVDAS):**
    - Las explosiones se intensifican a las 02:37 HL.
    - La fuente de lava empieza a las 03:09 y el paroxismo dura hasta las ~03:25.
    - La actividad decae hasta las 06:50.
  - **Origen de los lahares (pp. 79–80):** "la principal, y tal vez única, fuente de agua" fue la erosión y fusión de hielo y nieve por las avalanchas mixtas del flanco NNE–NNW: 43 800 m³ de agua. Era verano: solo el Turbio y el Pedregoso bajo tenían caudal permanente.
  - **Una descarga por avalancha (pp. 141–142):** "el descenso de pulsos laháricos con la generación de descargas de agua cada vez que una avalancha mixta se formaba (con diferencias de segundos a minutos)". En el Zanjón Seco y el Correntoso se reconocen 2–3 pulsos.
  - **Horas de las avalanchas (Tabla 5.1, p. 51, webcam del OVDAS):**
    - Dos grandes: 03:08:36 y 03:09:06.
    - Pequeñas: 03:14:26, 03:23:46 (dos), 03:49:46 y 03:59:06 (dos).
  - **Volúmenes de lahar (p. 80, con 60 % de sólidos):** Zanjón Seco 2.4e5 m³, Correntoso 0.9e5 m³ y Pedregoso–Turbio bajo 1.9e5 m³. Nuestro V0 era 1.02e7 m³, unas 20 veces más.
  - **Caudales máximos (p. 161):** Zanjón Seco 152–949 m³/s, Correntoso 661–5057 m³/s y Pedregoso–Turbio 717–3006 m³/s.
  - **Velocidades (p. 161):** Correntoso 14–16 m/s y Pedregoso 12 m/s.
- ### **La fuente** (`fuente.py`, `FUENTE_FORMA = "cauces"`):
  $$S_w(x, y, t) = \sum_c V_c\,\phi_c(x, y)\,s(t), \qquad s(t) = \frac{1}{Z}\sum_i w_i\,\mathcal{N}(t;\ t_i + \text{retardo},\ \sigma_t)$$
  - **Dónde ($\phi_c$):** una gaussiana de σ = 150 m (`FUENTE_CAUCE_SIGMA_M`) en la cabecera de cada cauce, que es el primer punto de su eje 2015 en el dominio. Ahí terminan los depósitos de avalancha y empiezan los de lahar (Vera, Fig. 6.49B). σ es del orden del ancho de esos depósitos (140–560 m, Tabla 5.4).
    - Correntoso: (−1331, 1737) m, a r = 2.2 km.
    - Pedregoso: (1977, 2759) m, a r = 3.4 km.
  - **Cuánto (`FUENTE_CAUCES`):** Correntoso 0.9e5 m³ y Pedregoso 1.9e5 m³, en total 2.8e5 m³.
  - **Cuándo (`FUENTE_PULSOS_T`):** las 8 horas de la Tabla 5.1, en s desde las 03:08:36. Cada descarga dura σ_t = 40 s y empieza 100 s después de su avalancha, lo que tarda una avalancha de 52–59 km/h en recorrer ~1.5 km hasta la cabecera.
  - **Pesos (`FUENTE_PULSOS_W`) — es un SUPUESTO:** la tesis no da el volumen de cada avalancha. Puse 80 % en las dos grandes y 20 % repartido entre las seis pequeñas. Con pesos iguales, el pico del Pedregoso en volúmenes finitos (VF) cae a ~200 m³/s, bajo los 717–3006 de la tesis. Con este reparto da ~800–950.
  - **Resultado:** el 50 % del volumen entra a los 129 s y el 90 % a los 2474 s. La fuente tiene un máximo de 2088 m³/s.
  - **C y p:** el material entra con C = C_SRC_BG + C_SRC_PEAK en el centro (0.6, como el centro del anillo) y la presión de poros relaja a p_eq.
  - **Zanjón Seco y Turbio alto:** no están. El Zanjón Seco no es uno de nuestros cauces, y la tesis no estima el Turbio alto.
- ### **Calibración con VF** (mismas 5 EDP y DEM, celdas de 50 m, esta fuente):

  | | VF | Vera (2018) / literatura |
  |---|---|---|
  | Q máx en la compuerta del Pedregoso | 801 m³/s | 717–3006 m³/s |
  | Alcance del Pedregoso | 14.4 km | puente destruido a 14.5 km |
  | Ruta Pedregoso → Turbio | 22 km | > 20 km (Johnson y Palma 2015) |
  | Volumen por la compuerta: Pedregoso / Correntoso | 9.7e4 / 4.0e4 m³ | ≤ 1.9e5 / ≤ 0.9e5 |
  | Masa en movimiento (> 0.5 m/s) a los 5000 s | 32 % | lahar de ~2.5 h |
  | Masa a más de 8 km a los 2000 / 5000 / 9000 s | 0.20 / 0.81 / 0.99 de lo inyectado | |

  Con solo el volumen de la tesis inyectado en las cabeceras, el lahar llega donde llegó y sigue avanzando las 2.5 h. En las compuertas a 5 km, cada pulso pasa en minutos; la duración aparece aguas abajo.
- ### **Cambio necesario en el ansatz** (`red.py`): la base de h pasa a ser lo inyectado hasta t, `h = softplus(softplus⁻¹(h_fuente(x, y, t)) + ω raw h_scale)` con `h_fuente = h_total G(t)`, en vez de h0 = 0.
  - **El problema:** con h0 = 0, la base es softplus(−16), con gradiente ~1e-7. La red no puede "encender" la fuente: en 300 épocas no generó nada de volumen (V = 0 en todo t). Es la solución trivial que menciona la profesora.
  - **Con la base nueva:** en t = 0 sigue valiendo 0 (dominio seco). En la época 0 la red es la fuente acumulándose en el lugar, que cumple la masa con su término fuente, igual que antes la condición inicial dura cumplía la masa en reposo. Desde ahí la red tiene que aprender a moverla.
  - **Medido en 300 épocas:** V/V0 sigue a lo inyectado (0.43 frente a 0.63 a los 150 s; 0.93 frente a 1.0 a los 9000 s), y las pérdidas de conservación quedan del mismo orden que con el anillo.
  - **Anillo (pasos ≤ 15):** sigue con h0.
- ### **Cuadratura** (`restricciones.py`): una mancha de σ = 150 m es más chica que las celdas de 275 m de `Volumen`, y un punto al azar por celda la mediría con un error del orden de su volumen.
  - **Vecindad de cada cabecera (radio 4σ = 600 m):** los puntos de las celdas no cuentan ahí. La integral se hace con 72 puntos nuevos por cabecera e instante, estratificados en área (6 anillos × 12 sectores).
  - **Referencias:** V(0), discos y bloques son integrales exactas de la fuente (`Fuente.puntos_np`).
  - **Volúmenes de control al azar:** restan la masa inyectada en cada cuadrado durante su ventana, con los mismos puntos.
  - **Costo:** 3600 puntos más por paso.
- ### **Otros cambios**:
  - **`muestreo.py`:** los estratos "fuente" y "bordes" se definen con `h_total` (con h0 = 0 quedarían vacíos).
  - **`evaluacion.py`:** el balance y los discos se miden como 1 + (V + salida − V0 G)/V0, sin dividir por G (que vale 0 en t = 0). La cinemática se mide solo cuando ya entró el 5 % de V0.
  - **`graficos.py`:** las figuras marcan las cabeceras en vez del anillo, y `fuente_temporal` muestra las descargas.
  - **Notebook:** la tabla de literatura agrega lo de Vera (2018).
- ### **Pruebas**: 30/30.
  - **Trampas de conservación:** se prueban con una fuente de anillo instantánea sobre la misma topografía, porque sin volumen inicial no hay nada que mover y la maquinaria es la misma.
  - **La fuente real:**
    - Reposo: 0 exacto con la subcuadratura densa.
    - Control aleatorio en reposo: 1.5e-13.
    - Lo inyectado apareciendo a 2 km: los discos y bloques dan 0.2–0.58 (trampa detectada).
    - Residuo de masa de la acumulación: 3e-9.
    - Volumen entregado: ∫G' dt = 1.
  - **`ic_exacta`:** mide h y p absolutos en t = 0 (dominio seco).
- ### **Costo**: el mismo, medido en GPU (300 épocas): 0.183 s/época, contra 0.180 del paso 14, y pico de 8.9 GiB. `construir` tarda lo mismo (~20 s).
- ### **Qué mirar**:
  - **Generación de masa:** en `temporal`, la masa en el dominio debe seguir a lo inyectado.
  - **Duración:** en los hidrogramas, una serie de pulsos. En `masa.png` y en la animación, si la masa sigue bajando después de los 5000 s.
  - **Alcance:** las marcas a 14.5 y 16 km.
  - **Scorecard:** `secciones` (solo cota superior) y `huecos_km` aprueban también si no pasa nada. Hay que mirar el alcance en la info de rutas y los hidrogramas.
- ### **Riesgos conocidos**:
  - **Marcas de alcance:** se definieron para el volumen grande. En la VF con esta fuente, la traza (h máx ≥ 0.5 m) se cumple solo en el 43 % de las estaciones (con 0.1 m, en el 88 %). Además, por la sección de la marca de 16 km (14.9 km en el modelo) casi no pasa volumen, y la marca pide 3e4 m³. Si la red no puede cumplirlas, puede crear masa para hacerlo: hay que mirar el teletransporte y `cv_aleatorio`. Si pasa, el siguiente paso es ajustar las marcas a la etapa 2.
  - **Pesos de los pulsos:** son un supuesto. El infrasonido de Johnson y Palma (2015) podría acotarlos.
- ### **Siguiente**:
  - Ajustar las marcas de alcance a la etapa 2 si hace falta.
  - Agregar el Zanjón Seco (2.4e5 m³, el mayor) como cuarto cauce.
  - Etapa 3: erosión y deposición (E y D en la ecuación de masa).

---

# Cambios del script $25/11/26$ — Paso 15: fuente con duración, pulso + cola (`RUN_NAME = "paso15_fuente_cola"`)

**Un solo cambio respecto del paso 14: `FUENTE_PULSO = 0.5`.** La mitad del volumen de la fuente está en el anillo en t = 0, como hasta ahora (el pulso). La otra mitad entra en el mismo anillo durante el evento (la cola). El volumen total no cambia (1.02e7 m³). Parte de `corridas/paso14_valle`.

Con `FUENTE_PULSO = 1` todo queda igual: el paso 14 se reconstruye idéntico (8/8 métricas y la info del scorecard, 25/25 pruebas).

- ### **Diagnóstico del paso 14**:
  - **El alcance mejoró:**
    - Pedregoso: de 5.8 a 13.8 km.
    - Turbio: de 5.8 a 17.5 km.
    - Compuerta del Turbio: de 0 a 3.3e5 m³.
    - Masa a más de 8 km a los 2000 s: de 0.12 a 0.20 V0.
  - **El reloj del evento casi no cambió:**
    - El 71 % de todo el cambio de h ocurre antes de los 600 s (paso 13: 77 %).
    - A los 2000 s solo se mueve el 32 % de la masa (> 0.5 m/s).
  - **La masa aislada subió:** de 0.08 a 0.19 V0.
- ### **Qué está mal en la teoría**: la fuente es instantánea, y con eso **ningún** solver puede dar un lahar de 2.5 h en los cauces.
  - Lo comprobé con volúmenes finitos (VF): las mismas 5 EDP, el mismo DEM, la misma fuente y celdas de 100 m. El 90 % del volumen que cruza la compuerta del Pedregoso pasa antes de los 602 s, y el del Correntoso antes de los 712 s. A los 5000 s el caudal en ambas compuertas es 0.
  - El lahar real duró ~2.5 h (Johnson y Palma 2015: la fuente acústica a 16 km LFD siguió hasta las 05:30). El agua de fusión se produce mientras cae el material caliente sobre la nieve, no toda en el primer instante.
- ### **La corrección**: un término fuente en la EDP de masa, con la misma forma espacial que la condición inicial (el anillo de sectores):
  $$h_t + \nabla\cdot(h\mathbf{u}) = h_{total}(x, y)\,G'(t), \qquad h(x, y, 0) = P\,h_{total}(x, y)$$
  $$G(t) = P + (1 - P)\,\frac{I(t)}{I(T_{max})}, \qquad I(t) = \int_0^t \text{perfil}, \qquad \text{perfil} = \begin{cases} 1 & t \le t_m \\ e^{-(t - t_m)/\tau} & t > t_m \end{cases}$$
  - **Parámetros:** P = `FUENTE_PULSO` = 0.5, $t_m$ = `FUENTE_MESETA_S` = 3600 s y τ = `FUENTE_TAU_S` = 3000 s.
  - **Qué significa:** G(t) es la fracción de V0 entregada hasta t, con G(0) = P y G(Tmax) = 1. La cola entra a 832 m³/s durante la primera hora y después decae.
  - **Consecuencia:** como pulso y cola tienen la misma forma, toda referencia de volumen que antes era V(0) pasa a ser **V(0) G(t)**: dominio, discos, bloques, volúmenes al azar y scorecard.
- ### **Calibración con VF** (100 m, V0 = 1.0e7 m³). Para cada fuente: el Q pico del Pedregoso, el instante en que el 90 % del volumen cruzó cada compuerta (t90) y el Q a los 5000 s:

  | fuente | Q pico Pedregoso [m³/s] | t90 Pedregoso / Turbio [s] | Q a 5000 s Pedregoso / Turbio [m³/s] |
  |---|---|---|---|
  | instantánea (pasos ≤ 14) | 9240 | 602 / 3122 | 0 / 71 |
  | 50 % pulso, meseta 1800 s, τ 2400 s | 3750 | 3630 / 7110 | 29 / 280 |
  | 30 % pulso, meseta 1800 s, τ 2400 s | 1970 | 4380 / 7500 | 71 / 390 |
  | 20 % pulso, meseta 1800 s, τ 2400 s | 1210 | 4680 / 7620 | 83 / 409 |
  | 30 % pulso, meseta 3600 s, τ 3000 s | 1930 | 5660 / 7880 | 113 / 349 |
  | 40 % pulso, meseta 3600 s, τ 3000 s | 2800 | 5240 / 7720 | 93 / 296 |
  | **50 % pulso, meseta 3600 s, τ 3000 s (paso 15)** | **3730** | **4730 / 7480** | **76 / 244** |
  | 50 % pulso, meseta 1800 s, τ 2400 s, V0 × 0.3 | 754 | 2690 / 7900 | 4 / 89 |

  - **El pulso fija el pico:** solo con un pulso de 50 % el pico del Pedregoso queda en el rango de la literatura, 2941–7780 m³/s (área × 38 m/s).
  - **La meseta fija la duración:** con 1 h, el 90 % del volumen pasa después de los 4700 s.
  - **El pico necesita volumen:** con V0 × 0.3 cae a 754 m³/s.
  - **Masa a más de 8 km:** con esta fuente sube de forma sostenida hasta 0.77 V0 a los 9000 s. Con la instantánea llega a su máximo a los ~4600 s y después baja, porque la masa sale del dominio.
- ### **Implementación**:
  - **`fuente.py`:**
    - `G`, `Gp` (en TF y en numpy).
    - `h_total`: todo lo que entrega la fuente.
    - `h_fuente(x, y, t) = h_total G(t)`: lo inyectado hasta t.
    - `tasa = h_total G'`.
    - `h0` es ahora el pulso.
  - **`fisica.py`:** `f_masa = h_t + div(h u) - tasa`.
  - **`restricciones.py`:**
    - `Volumen`: referencias multiplicadas por G(t). Con la cuadratura al azar integra h − h_fuente(t) en los mismos puntos, así que una fuente que acumula en el lugar da 0 exacto.
    - `ControlAleatorio`: resta la masa que entra en cada cuadrado durante su ventana.
  - **`evaluacion.py`:**
    - `balance_global`, discos y bloques contra V0 G(t).
    - `cinematica` compara dR_c/dt con U_r + U_f. U_f = Σ(r − R_c)·tasa/Σh es lo que mueve al centroide la masa que entra en el anillo.
    - El rastreo de `masa_aislada` cuenta el anillo como rastreado mientras la cola inyecta.
  - **`graficos.py`:**
    - Nueva `fuente_temporal(ctx)`, que muestra el caudal de la cola y el volumen entregado.
    - `temporal` muestra lo inyectado.
    - `mapa_fuente` muestra h_total.
  - **C y p:** la cola entra solo en la masa. El material nuevo toma el C y el p del lugar donde entra: el anillo, que aguas arriba no tiene otro material, así que su C es el de la fuente. p relaja a p_eq en τ_p = 120 s, mucho menos que la cola.
- ### **Pruebas**: 27/27, dos de ellas nuevas (solo con cola):
  - **"fuente: la cola acumula en el lugar":** h = h_total G(t), u = 0 da residuo de masa 1e-8. Comprueba que la tasa es la derivada de G.
  - **"fuente: volumen de la cola":** ∫G' dt = 1 − P.

  Con la cola, los campos de las pruebas de volumen llevan además la cola acumulándose quieta en el anillo. El reposo sigue dando 0 exacto, pero las trampas solo mueven el pulso (la mitad de la masa) y dan menos: el teletransporte a 1 km da 0.38 ≥ 0.3 (sin cola, 1.5).
- ### **Costo**: el mismo, medido en GPU (300 épocas):
  - **Por época:** 0.182 s, contra 0.180 del paso 14.
  - **Pico de GPU:** 8.9 GiB.
- ### **Qué esperar**:
  - **Duración:** entra masa en el anillo durante todo el evento (832 m³/s la primera hora). Si la red la deja quieta, se acumula y viola la masa o el momento, así que el lahar no puede "terminar" a los 2000 s.
  - **Referencias VF (esta fuente):**
    - Pedregoso: Q de ~100 m³/s hasta los ~4500 s.
    - Turbio: ~240 m³/s a los 5000 s.
    - Masa a más de 8 km: 0.77 V0 a los 9000 s.
  - **Scorecard:** `balance_global` y los discos ahora se miden contra lo inyectado hasta t.
- ### **Qué no arregla**:
  - **Volumen por compuerta:** `RIVER_VOLUMES` pide 3–4e5 m³ en el Pedregoso, pero con este V0 la VF pasa ~1.2e6 m³. Además, los volúmenes de la literatura son mínimos. Es el siguiente candidato: decidir V0.
  - **Presión de poros:** λ sigue pegado en el piso hidrostático.

---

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

