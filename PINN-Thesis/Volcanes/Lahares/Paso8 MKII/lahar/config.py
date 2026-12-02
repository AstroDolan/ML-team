"""Configuración de una corrida: TODOS los parámetros en un solo diccionario.

- BASE reproduce el paso 7 (corrida "causal_anillo_cauces") tal cual corrió.
- nueva_config(**cambios) parte de BASE (o de la config de una corrida anterior) y aplica los cambios.
  Una clave mal escrita es un error (antes un nombre mal escrito en una celda creaba una variable nueva
  y el parámetro de verdad seguía con su valor viejo).
- La config se guarda con cada corrida (corridas/<RUN_NAME>/config.json): con ella y pesos.npz la red se
  reconstruye exactamente.
- Regla de trabajo: UN cambio por corrida y semilla fija. nueva_config avisa si cambias más de una clave.
"""
import copy
import json
import os

BASE = dict(
    # ---------------- corrida ----------------
    RUN_NAME="causal_anillo_cauces",
    CAMBIO="paso 7 (base)",            # qué cambia respecto de la corrida anterior, en una frase
    SEMILLA=7,                          # tf.random, np.random
    DIR_CORRIDAS="corridas",            # cada corrida guarda todo en DIR_CORRIDAS/RUN_NAME/

    # ---------------- DEM y dominio (marco local: x Este, y Norte, origen en el cráter) ----------------
    DEM_PATH="../DEM/villarrica_dem_alos_utm19s.tif",
    CRATER_LON=None, CRATER_LAT=None,   # None: el cráter es el máximo del DEM suavizado
    DOM_X_MIN=-12_000.0, DOM_X_MAX=10_000.0,
    DOM_Y_MIN=-7_000.0, DOM_Y_MAX=15_000.0,
    ZB_SMOOTH_M=50.0,                   # [m] sigma del suavizado gaussiano del DEM que ve la PINN (z_b y su gradiente)
    ZB_GRID_M=25.0,                     # [m] grilla de z_b que interpola la PINN (~ZB_SMOOTH_M/2: error del gradiente ~3-8 %)
    GEOM_SMOOTH_M=None,                 # [m] sigma del DEM de la GEOMETRÍA: cráter, ejes de los cauces, rutas de máxima pendiente,
                                        #   S_ref, secciones y el indicador de valle. None = ZB_SMOOTH_M (pasos <= 22). Paso 23: 50 m
                                        #   con ZB_SMOOTH_M = 20 m, para que la PINN vea las paredes de los cauces (en el DEM crudo
                                        #   miden 25-90 m de ancho; con 50 m quedaban 1.5-3 veces más anchos) sin mover nada más
    VALLE_GRID_M=None,                  # [m] grilla del indicador de valle (se guarda a la mitad). None = ZB_GRID_M
    N_RUTAS=72,                         # rutas de máxima pendiente desde el anillo (S_ref y figuras)
    Tmax=9000.0,                        # [s]

    # ---------------- fuente: anillo solo en los rumbos que drenan a los cauces 2015 ----------------
    SRC_R_IN=400.0, SRC_R_OUT=2000.0, SRC_EDGE_M=100.0,
    SRC_VOLUME_RING=2.0e7,              # [m3] anillo COMPLETO de referencia: fija el espesor H_SRC
    SRC_KEEP="espesor",                 # "espesor": H del anillo completo | "volumen": SRC_VOLUME_RING en los sectores
    SRC_SECTOR_EDGE_DEG=5.0,
    C_SRC_BG=0.35, C_SRC_PEAK=0.25,
    # duración de la fuente (paso 15): el volumen de la fuente entra como pulso en t = 0 + cola en el tiempo, con la MISMA
    # forma (anillo de sectores). Cola: tasa constante hasta FUENTE_MESETA_S y después exp(-(t - MESETA)/FUENTE_TAU_S);
    # entra entera en [0, Tmax]. Calibrado con volúmenes finitos (mismas EDP): 0.5 / 3600 / 3000 da Q pico del Pedregoso
    # 3.7e3 m3/s (literatura 2941-7780) y el 90 % del volumen por las compuertas entre 4700 y 7500 s
    FUENTE_PULSO=1.0,                   # fracción del volumen en t = 0. 1.0 = todo instantáneo (pasos <= 14)
    FUENTE_MESETA_S=3600.0,             # [s] la cola entra a tasa constante hasta aquí
    FUENTE_TAU_S=3000.0,                # [s] y después decae con este tiempo característico
    # etapa 2 (paso 15): generación progresiva por los cauces, sin volumen inicial. Evidencia: Vera Rivadeneira (2018),
    # memoria de título UdeC: los lahares se formaron con el agua de fusión de las avalanchas mixtas (43 800 m3), una
    # descarga por avalancha; horas de las avalanchas en su Tabla 5.1 (webcam OVDAS); volúmenes por valle en sec. 5.4.2
    FUENTE_FORMA="anillo",              # "anillo": h0 en el anillo de sectores (+ cola si FUENTE_PULSO < 1), pasos <= 14
                                        # "cauces": h(t = 0) = 0; cada cauce de FUENTE_CAUCES recibe su volumen en su cabecera
                                        #   (primer punto del eje 2015 en el dominio) como mancha gaussiana, en pulsos
    FUENTE_CAUCES={"Correntoso": 0.9e5, "Pedregoso": 1.9e5},   # [m3] Vera (2018): Correntoso 0.9e5, Pedregoso-Turbio bajo
                                        #   1.9e5 (60 % sólidos). Turbio alto y Zanjón Seco: sin dato / fuera de los cauces
    FUENTE_CAUCE_SIGMA_M=150.0,         # [m] radio (sigma) de la mancha: ancho de los depósitos de avalancha, 140-560 m
    FUENTE_CABECERA_S={},               # [m] por cauce: la cabecera (y la ruta de la base) parte esta distancia aguas abajo del
                                        #   primer punto de su eje en el dominio. Paso 21: {"Turbio": 2200.0}: los primeros ~2-3 km
                                        #   del eje 2015 del Turbio son un tramo recto que cruza una loma (sube ~110 m, sin valle)
    FUENTE_PULSOS_T=[0.0, 30.0, 350.0, 910.0, 910.0, 2470.0, 3030.0, 3030.0],   # [s] desde 03:08:36 HL: avalanchas
                                        #   mixtas 5-12 de la Tabla 5.1 de Vera (2018)
    FUENTE_PULSOS_W=[0.4, 0.4, 0.2 / 6, 0.2 / 6, 0.2 / 6, 0.2 / 6, 0.2 / 6, 0.2 / 6],   # fracción del volumen por pulso.
                                        #   SUPUESTO (sin dato por avalancha): 80 % en las 2 grandes de 03:08-03:09; con
                                        #   volúmenes finitos da Q pico Pedregoso ~950 m3/s (Vera 2018: 717-3006); iguales: ~200
    FUENTE_RETARDO_S=100.0,             # [s] viaje de la avalancha (52-59 km/h, ~1.5 km) hasta la cabecera
    FUENTE_PULSO_SIG_S=40.0,            # [s] duración (sigma) de cada descarga
    # base de transporte (paso 18, lahar/transporte.py): la base del ansatz deja de ser la fuente acumulándose en la cabecera y
    # pasa a ser lo inyectado BAJANDO por los cauces (submanchas gaussianas con la velocidad de Voellmy de su propio espesor).
    # Es el cero exacto de las restricciones integrales (antes lo era la masa quieta) y la red la corrige. Solo con "cauces"
    BASE_TRANSPORTE=False,
    TR_RUTAS={"Correntoso": ["Correntoso"], "Pedregoso": ["Pedregoso", "Turbio"]},   # ejes por los que baja cada cabecera
    TR_SIG_CAUCE=50.0,                  # [m] sigma de cada submancha dentro del cauce. SUPUESTO: fija su espesor, y con eso su
                                        #   velocidad y alcance (manchas de 150 m: alcance ~5-7 km; alargadas 200-400 m a lo
                                        #   largo del cauce: el Correntoso se detiene en ~6.6 km en vez de ~13.7 km)
    TR_SIG_ANCHO=None,                  # [m] sigma de cada submancha A LO ANCHO del cauce (paso 23); a lo largo sigue TR_SIG_CAUCE.
                                        #   None = TR_SIG_CAUCE (gaussianas redondas, pasos 18-22). Paso 22 medido (Vera 2018): área de
                                        #   la sección y caudal del orden de los de terreno, pero 210-330 m de ancho mojado contra 19-67 m
                                        #   -> 1.0-1.9 m de espesor contra marcas de 2-7.4 m. Con 20 m el ancho efectivo (área/h máx =
                                        #   2.5 sigma) es 50 m. Necesita TR_TALWEG (si no, la mancha angosta queda en la ladera)
    TR_TALWEG=False,                    # True (paso 23): la ruta de la base se corre al fondo del cauce del DEM de la PINN: camino de
                                        #   menor cota a +-TR_TALWEG_M del eje con giro lateral penalizado (programación dinámica)
    TR_TALWEG_M=100.0,                  # [m] cuánto se puede correr la ruta a cada lado del eje 2015
    TR_TALWEG_PEN=0.02,                 # [m de cota / m^2] costo de correrse lateralmente entre nodos de la ruta (25 m): 10 m = 2 m de cota
    TR_L_CONV=500.0,                    # [m] recorrido en que pasa de sigma de la fuente (150 m) a TR_SIG_CAUCE (y TR_SIG_ANCHO)
    TR_K_SUB=16,                        # submanchas por hora de pulso (cubren +-TR_Z_MAX sigma del pulso gaussiano). Paso 22: 32
    TR_PRESION=False,                   # True (paso 22): el punto material de cada submancha incluye la presión a lo largo de la ruta,
                                        #   -g dh/ds (el término g grad h de la EDP de momento). Sin él cada pedazo va a la velocidad de
                                        #   su propio espesor: los grupos gruesos se adelantan, las colas se detienen y el lahar queda en
                                        #   pedazos con depósitos apilados (hasta ~11 m). Con él (y TR_K_SUB = 32) el cuerpo se estira
    TR_Z_MAX=2.75,
    TR_SECCION_M=100.0,                 # [m] fondo del cauce = mínimo de z en +-TR_SECCION_M de la sección (sin pozos)
    TR_SUAVE_M=500.0,                   # [m] suavizado del perfil del fondo antes de la pendiente
    TR_PROLONGA_M=3000.0,               # [m] la ruta sigue recta fuera del dominio (lo que llega al borde sale)
    TR_R_MASK_SIG=6.0,                  # la base se calcula solo a menos de TR_R_MASK_SIG sigma de alguna ruta (memoria)
    TR_C_MAT=0.60,                      # concentración del material inyectado (= C_SRC_BG + C_SRC_PEAK, la del centro de la
                                        #   fuente): uniforme, así C_t + u.grad C = 0 se cumple también con la base moviéndose
    TR_CIERRE_FIJO=False,               # True (paso 19, necesita BASE_TRANSPORTE): la red no puede bajar la fricción con C ni con p.
                                        #   C = TR_C_MAT fija (sin erosión ni depósito un material uniforme conserva su C) y
                                        #   lambda = p/(rho_m g h) en [rho_f/rho_m, lambda_eq,max(TR_C_MAT)] (máximo de p_eq del
                                        #   cierre, ~0.70). En el paso 18 la red bajó C de 0.6 a 0.03 y subió lambda a 1 en el flujo
                                        #   (mu_eff 0.074 -> 0.015): era gratis en las EDP de C y p y no tocaba las integrales
    SRC_BASIN_RADII=[800.0, 1200.0, 1600.0],
    SRC_BASIN_NAZ=360,
    SRC_BASIN_TRACE_M=25_000.0,
    SRC_BASIN_CAPTURE_M=300.0,
    SRC_BASIN_RUN_M=300.0,
    SRC_BASIN_MIN_DEG=3.0,

    # ---------------- cauces 2015 (lat, lon WGS84) ----------------
    RIVERS_LATLON={
        "Correntoso": [(-39.30290, -72.06799), (-39.33049, -72.05628), (-39.34024, -72.02702),
                       (-39.36393, -72.00696), (-39.38734, -71.98689), (-39.40545, -71.95484)],
        "Pedregoso": [(-39.30513, -71.88462), (-39.33105, -71.88267), (-39.34916, -71.89019),
                      (-39.37536, -71.89688), (-39.39709, -71.91416)],
        "Turbio": [(-39.27726, -71.90468), (-39.30262, -71.88880), (-39.31015, -71.87598),
                   (-39.32742, -71.85898), (-39.36198, -71.85898), (-39.38149, -71.87709),
                   (-39.43249, -71.87486)],
    },
    RIVER_DS=25.0, RIVER_SNAP_M=200.0, RIVER_SNAP_MIN_DEPTH=3.0, RIVER_HALF_WIDTH=150.0,

    # ---------------- física ----------------
    g=9.81, rho_m=1800.0, rho_f=1000.0,
    mu0=0.20, alpha_C=1.2, alpha_p=4.0, C0=0.45, p_ref=1e4,
    tau_p=120.0, chi_p=0.35, lambda_0=0.60,
    xi_voellmy=500.0, h_dry=0.05, H_WET=0.01,
    u_star=1.0, C_star=0.05, eps_u=1e-3,
    MU_ESTATICA=None,                   # paso 25: coeficiente de Coulomb en REPOSO (None = apagado, como hasta el paso 24). Con un número la
                                        #   fricción de Coulomb es la de un contacto con reposo: un depósito quieto aguanta cualquier
                                        #   empuje de hasta MU_ESTATICA g cos(theta) w (fisica.residuos_de). Antes la fricción valía 0 con
                                        #   u = 0: el único equilibrio de un depósito era reptar a ~0.03 m/s (sqrt(eps_u)).
                                        #   0.62 (1 - rho_f/rho_m) = 0.2756: 0.62 = fricción residual de depósitos volcánicos, entre ellos el
                                        #   lahar de Mount St. Helens (Samuelson et al. 2008; 0.75-8 MPa, acá ~20-60 kPa), y presión
                                        #   de poros hidrostática (supuesto). Solo cambia el reposo: ni mu_eff ni la base cambian
    FRIC_GAMMA=10.0,                    # [1/s] con MU_ESTATICA: peso de la velocidad en la proyección; numérico, no cambia la ley
    FRIC_UC=0.1,                        # [m/s] con MU_ESTATICA: el umbral pasa de MU_ESTATICA (|u| << FRIC_UC) a mu_eff (|u| >> FRIC_UC)
    Cmax=0.65,
    t_ramp=20.0,                        # [s] omega = 1 - exp(-t/t_ramp) en el ansatz
    h_scale=10.0, u_scale=10.0,         # escalas de salida de la red (p_scale = rho_m g h_scale)
    PDE_DRY_W=0.05,                     # peso de mom/C/p donde h ~ 0 (la masa pesa 1 en todo el dominio)

    # ---------------- red ----------------
    FF_SEED=1234,
    FF_SIGMAS_XY=[1.0, 5.0, 20.0], FF_M_XY=64,
    FF_SIGMAS_T=[1.0, 10.0], FF_M_T=16,
    LOG_TIME=False, T_LOG0=60.0,        # tiempo logarítmico como entrada (T_LOG0 también fija los instantes de caudal)
    VALLE_ENTRADA=False,                # True (paso 14): la red recibe además ln(área aportante) del DEM (dónde hay quebradas)
    VALLE_MFD_P=1.1,                    # exponente del reparto multidireccional del área aportante (Freeman 1991)
    VALLE_SMOOTH_M=50.0,                # [m] sigma del suavizado gaussiano de ln(área aportante)
    N_HIDDEN=192, N_LAYERS=5,
    LR0=1e-3, LR_DECAY_STEPS=2500, LR_DECAY_RATE=0.5,

    # ---------------- entrenamiento: currículo y pesos causales ----------------
    N_EPOCHS=6000,
    T_curr0=60.0,                       # [s] horizonte inicial
    CURRICULUM_HOLD_FRAC=0.3, T_HOLD=600.0, CURRICULUM_FRAC=0.4,   # T_curr0 -> T_HOLD -> Tmax
    CAUSAL_NT=32, CAUSAL_GAMMA=5.0,
    CAUSAL_EPS_LIST=[1e-5, 3e-5, 1e-4, 3e-4],
    CAUSAL_DELTA=0.9, CAUSAL_AVG=20, CAUSAL_LOG_EVERY=10,
    PRINT_EVERY=100, REPORT_EVERY=500,

    # Pesos de la pérdida. lambda = 0 apaga el término Y no se calcula (ahorra tiempo).
    LAMBDAS={"masa": 10.0, "mom_x": 5.0, "mom_y": 5.0, "C": 2.0, "p": 2.0,
             "BC": 1.0, "vol_total": 1.0e3, "cv_masa": 1.0e3, "cv_bloques": 1.0e3,
             "vel": 0.5, "vol_rio": 30.0, "alcance": 10.0,
             "cv_aleatorio": 0.0},          # paso 12: masa en volúmenes de control al azar (0 = apagado, no se calcula)
    # lambda adaptativos (paso 10): learning rate annealing, Wang, Teng y Perdikaris (2021), SIAM J. Sci. Comput. 43(5),
    # A3055, algoritmo 1. Detalle en entrenamiento.py. Los lambda de las EDP quedan fijos (son la referencia).
    LRA=False,                          # True: los lambda de LRA_GRUPOS se recalculan con estadísticas de los gradientes
    LRA_EVERY=50,                       # épocas entre recálculos (cada uno: 1 pasada + 1 gradiente por término)
    LRA_DESDE=0,                        # época desde la que se recalculan: 0 = desde el inicio (paper, paso 10);
                                        #   "n_full" = cuando T_cur llega a Tmax (paso 10b). Antes, lambda = LAMBDAS
    LRA_MEMORIA=0.9,                    # lambda <- MEMORIA lambda + (1 - MEMORIA) lambda^   (promedio móvil)
    LRA_CAP=100.0,                      # lambda en [lambda0 / CAP, lambda0 CAP], lambda0 = LAMBDAS (seguro nuestro)
    LRA_REF="media",                    # "max": max|grad L_EDP| como en el paper (aquí satura: todas piden ~1e5);
                                        #   "media": media|grad L_EDP| (gradiente medio de cada restricción = el de las EDP)
    LRA_GRUPOS=["BC", "vol_total", "cv_masa", "cv_bloques", "vol_rio", "alcance"],   # claves de LAMBDAS que se adaptan.
                                        #   Sin "vel": en Pedregoso y Turbio v_min > u_T de Voellmy (aviso al construir) y
                                        #   balanceado pediría x200-x8000: obligaría a violar el momento

    # ---------------- muestreo de los puntos de las EDP ----------------
    pde_batch=8192,
    SAMPLE_FRAC={"fuente": 0.25, "cauces": 0.25, "bordes": 0.10},
    SAMPLE_T_WIN={"fuente": 300.0, "bordes": 300.0, "cauces": 3000.0},
    SAMPLE_GRID_M=25.0, SAMPLE_SRC_H=0.05, SAMPLE_EDGE_G=0.10,
    t_early=120.0,                      # [s] el 25 % del estrato uniforme cae en [0, t_early]
    WET_FRAC=0.15, WET_H=0.10, WET_H_CAP=2.0, WET_POOL_N=16384, WET_CAND_N=200_000,
    WET_EVERY=50, WET_JIT_XY=50.0, WET_JIT_T=60.0,

    # ---------------- frontera abierta sin entrada de masa ----------------
    N_BC=4096,                          # puntos NUEVOS por paso (antes 80 000 fijos)

    # ---------------- conservación integral: dominio, discos y bloques ----------------
    VOL_DX=275.0, NTV=17, T_VOL_EARLY=600.0, NTV_EARLY=8,
    CV_RADII=[2600.0, 3500.0, 4500.0], CV_NPTS=120,
    CVB_DX=5500.0, CVB_DY=5500.0, CVB_DS=275.0, N_FLUX_T=96,
    CUAD_ALEATORIA=False,               # True (paso 9): en cada paso un punto al azar dentro de cada celda y de cada tramo
                                        #   de caudal. Con False la red aprende dónde se mide la masa (restricciones.Volumen)
    # ---------------- conservación en volúmenes de control al azar (paso 12, restricciones.ControlAleatorio) ----------------
    CVA_N=256,                          # volúmenes NUEVOS por paso
    CVA_L=[250.0, 1100.0],              # [m] lado: log-uniforme entre ambos. Desde 2.2 km mandan los bloques (cv_bloques)
    CVA_TAU=[60.0, 1200.0],             # [s] largo de la ventana [t1, t2]: log-uniforme (el máximo, a lo más T_cur)
    CVA_NS=6, CVA_NF=6, CVA_NT=8,       # subceldas por lado (volumen), tramos por cara y instantes del contorno.
                                        #   Bastan para el anillo (lento, de km). Con la fuente por cauces (manchas de 150 m,
                                        #   pulsos de 40 s, ~10 m/s) un pulso cruza la cara entre dos de los 8 instantes: a lo
                                        #   inyectado bajando (solución exacta) le cobraba 1.3 (0 a la fuente quieta) y el paso 16
                                        #   no se movió. Paso 17: CVA_N=64, CVA_NT=64, CVA_NS=24 -> 0.018 (pruebas: "fuente por
                                        #   cauces: control aleatorio, transporte"); 172 032 puntos por paso, ~9.7 GiB, 0.21 s/época
                                        #   Paso 20 usó CVA_NF=12, CVA_NT=32 (los mismos puntos) por una medición con 4 sorteos que
                                        #   daba 0.055; con 24 sorteos el ruido del transporte honesto es MAYOR (0.22 vs 0.14 con
                                        #   6 x 64): tiene cola larga (el 1 % de los cuadrados aporta el 80 %). Paso 21 vuelve a 6 x 64
    CVA_MOJADO=0.5,                     # fracción centrada en el estrato mojado (x, y, t donde hay lahar)
    CVA_ESCALA=1.0e4,                   # L = ESCALA media_k E_k^2. Medido (CVA por defecto): transporte honesto 8e-4, redes de los
                                        #   pasos 9 y 11 ~0.3, teletransporte analítico ~10. Con lambda = 1000 pesa como cv_bloques

    # ---------------- velocidad en los cauces (r_min, r_max, v_min, v_max) ----------------
    VEL_INTERVALS={
        "Correntoso": [(2000.0, 19000.0, 5.0, 20.0)],
        "Pedregoso": [(2000.0, 16000.0, 16.0, 20.0)],
        "Turbio": [(2000.0, 12000.0, 20.0, 25.0)],
    },
    H_VEL_GATE=0.10, H_VEL_EDGE=0.03, N_VEL=4096, VEL_POOL_PER_RIVER=50_000, VEL_SEED=31,

    # ---------------- volumen por cauce: secciones de control ----------------
    RIVER_VOLUMES={
        "Correntoso": dict(V=(0.9e5, 3.0e5), r_gate=5000.0, W=250.0),
        "Pedregoso": dict(V=(3.0e5, 4.0e5), r_gate=5250.0, W=250.0, Qpeak=(2941.0, 7780.0)),
        "Turbio": dict(V=(3.0e5, 4.0e5), r_gate=7500.0, W=250.0),
    },
    GATE_NS=25, GATE_NT=150, GATE_TAN_M=200.0, GATE_H_MIN=0.02,
    CAUCES_ALEATORIOS=False,            # True (paso 13): compuertas y sección de alcance al azar en +-CAUCE_JIT_M del eje en cada
                                        #   instante, y estaciones de la traza al azar en +-RUNOUT_TRAZA_DS/2 en cada paso
    CAUCE_JIT_M=150.0,                  # [m] tramo del eje (a cada lado) donde se sortea la sección

    # ---------------- alcance por cauce ----------------
    RUNOUT_V_MIN=3.0e4, RUNOUT_V_TOL=5.0e3, RUNOUT_W=250.0,
    RUNOUT_H_MIN=0.5, RUNOUT_H_TOL=0.05,
    RUNOUT_TRAZA_L0=3000.0, RUNOUT_TRAZA_DS=250.0, RUNOUT_TRAZA_HW=125.0,
    RUNOUT_TRAZA_N=3,                   # puntos a lo ancho de cada estación de la traza (en +-RUNOUT_TRAZA_HW; con CAUCES_ALEATORIOS,
                                        #   corridos juntos al azar media separación). Paso 23: 11 (cada 25 m): con 3 (cada 125 m) un
                                        #   flujo de ~50 m de ancho efectivo quedaba entre dos en ~40 % de los pasos y la pérdida de
                                        #   alcance empujaba a ensancharlo; también los perfiles y huecos_km de la evaluación
    RUNOUT_NOPASO_L=1000.0, RUNOUT_T_ON=3600.0, RUNOUT_NT=48, RUNOUT_EDGE_M=150.0,
    RUNOUT_MARKS=[
        dict(id="Ped_14k5", ruta=["Pedregoso"], lfd=14500.0, tipo="llego", ancla=("Pedregoso", 15500.0),
             ref="Johnson y Palma 2015: puente destruido a 14.5 km LFD"),
        dict(id="PedTur_16k", ruta=["Pedregoso", "Turbio"], lfd=16000.0, tipo="llego", ancla=("Pedregoso", 15500.0),
             ref="Johnson y Palma 2015: fuente acústica a 16 km LFD hasta las 05:30"),
        dict(id="PedTur_20k", ruta=["Pedregoso", "Turbio"], lfd=20000.0, tipo="llego", ancla=("Pedregoso", 15500.0),
             ref="Johnson y Palma 2015 (resumen); Flores y Amigo 2015: > 20 km", activo=False),
    ],
)

# Claves que identifican la corrida pero no cambian el modelo
_META = {"RUN_NAME", "CAMBIO", "DIR_CORRIDAS"}


class Config(dict):
    """dict con acceso por atributo (cfg.mu0) y de solo lectura."""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k) from None

    def __setattr__(self, k, v):
        raise AttributeError("La config es de solo lectura: usa nueva_config(base=cfg, ...)")

    def __setitem__(self, k, v):
        raise TypeError("La config es de solo lectura: usa nueva_config(base=cfg, ...)")

    @property
    def dir(self):
        return os.path.join(self["DIR_CORRIDAS"], self["RUN_NAME"])


def _normal(v):
    """Tuplas -> listas (así la config en memoria y la leída del JSON comparan igual)."""
    if isinstance(v, dict):
        return {k: _normal(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_normal(x) for x in v]
    return v


def nueva_config(base=None, avisar=True, **cambios):
    """Config = base (BASE, otra Config o la ruta de un config.json) + cambios.

    Para LAMBDAS se puede pasar un dict parcial: LAMBDAS={"alcance": 0.0} cambia solo ese peso."""
    if base is None:
        b = copy.deepcopy(BASE)
    elif isinstance(base, str):
        b = cargar_config(base)
        b = copy.deepcopy(dict(b))
    else:
        b = copy.deepcopy(dict(base))
    b = _normal(b)
    for k, v in cambios.items():
        if k not in BASE:
            raise KeyError(f"'{k}' no es un parámetro (¿está mal escrito?). Ver lahar/config.py")
        if k == "LAMBDAS":
            desconocidos = set(v) - set(BASE["LAMBDAS"])
            if desconocidos:
                raise KeyError(f"LAMBDAS sin estos términos: {sorted(desconocidos)}")
            v = {**b["LAMBDAS"], **v}
        b[k] = _normal(v)
    cfg = Config(b)
    if avisar:
        dif = diferencias(base if base is not None else BASE, cfg)
        if dif:
            print(f"Cambios respecto de la base ({len(dif)}):")
            for k, (a, c) in dif.items():
                print(f"  {k}: {a!r} -> {c!r}")
        else:
            print("Sin cambios respecto de la base.")
        if len(dif) > 1:
            print("  ! Más de un cambio en la misma corrida: si el resultado cambia no vas a saber cuál fue la causa.")
    return cfg


def diferencias(a, b):
    """{clave: (valor en a, valor en b)} de las claves del modelo que difieren (sin RUN_NAME / CAMBIO)."""
    a = _normal(dict(cargar_config(a) if isinstance(a, str) else a))
    b = _normal(dict(cargar_config(b) if isinstance(b, str) else b))
    out = {}
    for k in sorted(set(a) | set(b)):
        if k in _META:
            continue
        if k == "LAMBDAS" and k in a and k in b:
            for t in sorted(set(a[k]) | set(b[k])):
                if a[k].get(t) != b[k].get(t):
                    out[f"LAMBDAS[{t}]"] = (a[k].get(t), b[k].get(t))
            continue
        if a.get(k) != b.get(k):
            out[k] = (a.get(k), b.get(k))
    return out


def guardar_config(cfg, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(cfg), f, indent=2, ensure_ascii=False)


def cargar_config(path):
    """Lee un config.json (o la carpeta de una corrida). Claves nuevas que no estaban toman el valor de BASE."""
    if os.path.isdir(path):
        path = os.path.join(path, "config.json")
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    faltan = set(BASE) - set(d)
    if faltan:
        print(f"  ({path}: sin {sorted(faltan)}; se usan los valores de BASE)")
    d = {**copy.deepcopy(BASE), **d}
    d["LAMBDAS"] = {**BASE["LAMBDAS"], **d["LAMBDAS"]}      # términos nuevos (p. ej. cv_aleatorio) con su valor de BASE
    return Config(_normal(d))
