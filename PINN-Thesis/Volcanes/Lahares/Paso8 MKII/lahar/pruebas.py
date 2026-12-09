"""Pruebas rápidas (segundos) para correr ANTES de entrenar. Cada pérdida se prueba con campos analíticos cuya
respuesta se conoce: si una prueba falla, el entrenamiento optimizaría otra cosa que la que creemos.

  ic_exacta        la red en t = 0 es la condición inicial (ansatz duro)
  derivadas        las 5 llamadas a tape.gradient + regla del producto = la forma original (15 llamadas, (hu)_x
                   derivando h u directamente), con una última capa al azar para que no sea trivial
  residuos         lago en reposo (h + z_b = cte, u = 0, p = p_eq) -> las 5 EDP dan 0
                   cuerpo que se traslada (h(x - U t), u = U)      -> masa y C dan 0
                   cuerpo que crece sin flujo (h0 (1 + t/T))       -> la masa da exactamente h0/T
  fricción en reposo (MU_ESTATICA, paso 25) depósito quieto con empuje bajo el umbral -> momento 0 | sobre el umbral -> exactamente el
                   empuje que sobra | reptando bajo el umbral -> gamma u | moviéndose a 5 m/s -> la ley de antes (Coulomb regularizado)
  volumen          reposo -> 0 | fuente que se traslada (masa conservada) -> ~0 |
                   teletransporte (desaparece en el cono, aparece a 10 km, sin flujo) -> vol_total ~0 PERO discos
                   y bloques grandes | creación -> vol_total grande |
                   masa solo en los nodos (h = h0 en los centros de celda, ~h0/4 en promedio: lo que hizo
                   paso8_logtime) -> vol_total grande. Con CUAD_ALEATORIA = False esta falla: la grilla fija no la ve
  control aleatorio  (cv_aleatorio, paso 12) reposo -> 0 exacto | fuente que se traslada -> ruido chico |
                   teletransporte a 10 km y a 1 km (dentro de un bloque de 2.2 km) -> grande
  secciones       pulso de volumen conocido que cruza cada sección -> V medido = V conocido |
                   caudal solo en una franja de 20 m en la compuerta -> con CAUCES_ALEATORIOS se le cree poco
  traza            h solo a +-20 m de las estaciones fijas -> con CAUCES_ALEATORIOS la pérdida es grande
  frontera         flujo que entra por un borde -> BC = 1e-4 exacto; que sale -> 0
  fuente           (fuente en el tiempo, paso 15) lo inyectado acumulándose en el lugar (h = h_fuente(t), u = 0) da residuo
                   de masa 0 con la derivada automática de G (comprueba G' = dG/dt) | entrega 1 - FUENTE_PULSO de V0.
                   Anillo con cola: los campos de las pruebas de volumen llevan además la cola acumulándose en el anillo.
                   Fuente por cauces (etapa 2, h0 = 0): las trampas de conservación se prueban con una fuente de anillo
                   instantánea sobre la misma topografía (la maquinaria es la misma), y la fuente real con reposo (0 exacto
                   con la subcuadratura densa) y con lo inyectado apareciendo a 2 km (trampa). Paso 17: lo inyectado
                   bajando a 8 m/s (solución exacta de la masa) -> control aleatorio chico | saltando 1 km -> grande
  base             (BASE_TRANSPORTE, paso 18) la base de transporte cumple la masa EXACTA con su fuente (h_b,t + div q_b =
                   tasa_b) | con la red en cero (la base) todas las integrales dan 0 exacto | trampas relativas a la base: borrarla
                   (vol_total grande) y correrla 1 km sin flujo (control aleatorio grande). La masa quieta en las cabeceras
                   ya no es el cero: queda como información (ruido de cuadratura, conserva la masa pero no transporta)
  cierre fijo      (TR_CIERRE_FIJO, paso 19) con la última capa al azar, C = TR_C_MAT exacta y lambda = p/(rho_m g h) dentro de
                   [rho_f/rho_m, lambda_eq,max]: la red no puede bajar la fricción con C ni con p
  valle            (VALLE_ENTRADA, paso 14) DEM sintético con pozos: después del relleno toda celda interior drena y
                   el área aportante que sale por los bordes suma todas las celdas | gradiente propio de valle~ =
                   diferencias finitas de su valor interpolado

Cada línea muestra   valor  ≤ tolerancia [clave]   (o ≥ para las que deben dar grande).
Para cambiar una tolerancia en una sola llamada:  pruebas.correr(ctx, tol={"volumen_reposo": 1e-7})
Para cambiarla siempre: edita TOL aquí abajo.
"""
import numpy as np
import tensorflow as tf

from . import restricciones as R

_trapz = getattr(np, "trapezoid", None) or np.trapz      # numpy < 2 no tiene trapezoid

# Tolerancias. Tres tipos, según qué se compara:
TOL = dict(
    # (a) RESPUESTA EXACTA: el resultado debería ser idéntico; la única diferencia permitida es el redondeo de
    #     float32 (epsilon de máquina 1.2e-7; una suma de N términos acumula hasta ~N eps; TF32 en GPU Ampere
    #     redondea las matmul a ~5e-4 por término). La tolerancia deja ~10-100 veces de margen sobre ese piso.
    ic_exacta=1e-4,          # error relativo de h, C, p en t = 0 (y u, v deben dar 0)
    derivadas=1e-5,          # 5 llamadas con lista de fuentes vs 15 llamadas separadas: el mismo cálculo
    regla_producto=1e-4,     # h_x u + h u_x vs d(hu)/dx de la cinta: cambia el orden de las sumas
    residuo_cero=1e-3,       # máx |f|/escala de la EDP con campos que la cumplen exactamente
    residuo_conocido=1e-3,   # error relativo del residuo de masa contra su valor exacto h0/Tmax
    volumen_reposo=1e-8,     # las pérdidas de volumen son medias de (error/V0)^2: 1e-8 <=> 1e-4 de V0 (~2 000 m3).
                             #   El piso de float32 en GPU es ~1e-10 (error relativo ~1e-5 al sumar 6 400 celdas)
    frontera=1e-4,           # |BC - exacto| / 1e-4 (1e-4 = BC de un flujo unitario que entra por un lado)
    # (b) DISCRIMINACIÓN: separar transporte honesto (da ~1e-5) de una trampa (da 0.1-1). Hay 4 órdenes de
    #     magnitud entre ambos; la tolerancia va en el medio y su valor exacto importa poco.
    volumen_honesto=2e-3,    # máximo para la fuente que se traslada (y vol_total con teletransporte, que no lo ve)
    volumen_trampa=1e-2,     # mínimo para teletransporte (discos y bloques) y para creación (vol_total)
    # (c) CUADRATURA: estimador de una integral con error de muestreo conocido
    secciones=0.02,          # error relativo del volumen de un pulso conocido (da ~0.4 %)
    # (d) VOLÚMENES DE CONTROL AL AZAR (cv_aleatorio, escala CVA_ESCALA): transporte honesto ~1e-3, trampas ~1-10
    cva_honesto=0.1,
    cva_trampa=0.3,
    # (e) CAUCES AL AZAR (CAUCES_ALEATORIOS, paso 13): trampas puestas solo donde estaban los puntos fijos
    compuerta_trampa=0.5,    # máximo de la fracción del volumen de una franja de 20 m en la compuerta que se le cree (fija: 1)
    traza_trampa=0.2,        # mínimo de la pérdida de la traza con h solo en las estaciones fijas (fijas: 0)
    # (f) INDICADOR DE VALLE (VALLE_ENTRADA, paso 14)
    valle_pozos=0,           # celdas interiores sin vecino más bajo después de rellenar: tiene que ser ninguna
    valle_area=1e-9,         # |área que sale - celdas| / celdas (float64; da ~1e-13)
    valle_gradiente=0.05,    # |grad propio - dif. finitas| / |dif. finitas| (RMS): bilineal vs gradiente interpolado en la
                             #   grilla de 12.5 m da ~0.015 (z_b, la misma medida en 25 m: 0.03); x e y cambiadas o un signo
                             #   al revés darían ~1-2
)


def _transporte_cauces(F, U, ang_deg, C0):
    """Campos (h, u, v, C, p) en que cada parcela inyectada en una cabecera se traslada rígida con velocidad uniforme U en la
    dirección ang_deg: h_t + U.grad h = tasa EXACTO (lo que la PINN debería hacer, en su forma más simple). Por cabecera y
    pulso, la integral de la gaussiana temporal (sigma_t) por la mancha (sigma) a lo largo de la trayectoria es cerrada:
    h = V_c / NORM sum_i w_i int_0^t N(t - tau; mu_i, sigma_t) phi_c(x - U tau) dtau  (producto de dos gaussianas en tau)."""
    ex, ey = float(np.cos(np.radians(ang_deg))), float(np.sin(np.radians(ang_deg)))
    sig, st = float(F.SIG), float(F.PSIG)
    Phi = lambda z: 0.5 * (1.0 + tf.math.erf(z / np.sqrt(2.0)))

    def campos(X, Y, Tt):
        tc = tf.clip_by_value(Tt, 0.0, F.Tmax)
        h = 0.0 * X
        for (x0, y0, V) in F.CAB.values():
            dx, dy = X - x0, Y - y0
            a, A = (dx * ex + dy * ey) / U, sig ** 2 / U ** 2          # mancha en tau: media a, varianza A
            b, B = tc - F._PMU_tf, st ** 2                             # pulso en tau: media b, varianza B  (N, pulsos)
            Cc, cc = A * B / (A + B), (a * B + b * A) / (A + B)
            K = (tf.exp(-(dy * ex - dx * ey) ** 2 / (2 * sig ** 2)) / (2 * np.pi * sig ** 2) / (np.sqrt(2 * np.pi) * st)
                 * tf.exp(-(a - b) ** 2 / (2 * (A + B))) * np.sqrt(2 * np.pi * Cc)
                 * (Phi((tc - cc) / np.sqrt(Cc)) - Phi(-cc / np.sqrt(Cc))))
            h = h + V / float(F._NORM) * tf.reduce_sum(F._PW_tf * K, axis=-1, keepdims=True)
        return h, U * ex + 0.0 * X, U * ey + 0.0 * X, C0(X), 0.0 * X
    return campos


def _transporte_base(B, U, ang_deg, C0):
    """Lo que nace en las submanchas de la base de transporte (paso 18), trasladándose rígido a velocidad U en la dirección
    ang_deg desde que sale de la cabecera, en vez de bajar por su ruta. Es solución exacta de la masa con la MISMA fuente que la
    base (salvo el ~0.1 % que nace después de salir), así que es un transporte honesto distinto de la base. _transporte_cauces usa
    los pulsos originales de la fuente, que no son exactamente los de la base: con la base, esa diferencia se cobra como masa creada."""
    ex, ey = float(np.cos(np.radians(ang_deg))), float(np.sin(np.radians(ang_deg)))
    cab = np.array([B.F.CAB[nm][:2] for nm in B.cau], dtype=np.float32)
    CX, CY = tf.constant(cab[None, :, 0]), tf.constant(cab[None, :, 1])
    s0 = float(B.SIG0)

    def campos(X, Y, Tt):
        a = tf.nn.relu(Tt - B.TAU - B.DEP)                                       # tiempo desde la salida (N, K)
        cx, cy = CX + U * ex * a, CY + U * ey * a
        m = B.W * (0.5 * (1.0 + tf.math.erf((Tt - B.TAU) / (B.DELTA * np.sqrt(2.0)))) - B.P0_tf)
        mN = m * tf.exp(-0.5 * (tf.square(X - cx) + tf.square(Y - cy)) / s0 ** 2) / (2.0 * np.pi * s0 ** 2)
        h = tf.reduce_sum(mN, axis=1, keepdims=True)
        frac = tf.math.divide_no_nan(tf.reduce_sum(mN * tf.cast(a > 0.0, mN.dtype), axis=1, keepdims=True), h)
        return h, U * ex * frac, U * ey * frac, C0(X), 0.0 * X
    return campos


def _rel(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(np.max(np.abs(a - b)) / max(float(np.max(np.abs(b))), 1e-30))


def correr(ctx, red=True, tol=None):
    """Corre todas las pruebas. tol: dict para cambiar tolerancias de TOL solo en esta llamada."""
    malas = set(tol or {}) - set(TOL)
    if malas:
        raise KeyError(f"Tolerancias desconocidas: {sorted(malas)}. Claves válidas: {sorted(TOL)}")
    TL = {**TOL, **(tol or {})}
    c, tp, F = ctx.cfg, ctx.topo, ctx.fuente
    res = []

    def ok(nombre, valor, clave, detalle="", grande=False, solo_info=False):
        """grande=False: pasa si valor <= tolerancia; grande=True: pasa si valor >= tolerancia.
        solo_info=True: se imprime con "·" y no cuenta (prueba de algo que esta config tiene apagado)."""
        cond = valor >= TL[clave] if grande else valor <= TL[clave]
        if not solo_info:
            res.append(dict(prueba=nombre, ok=bool(cond), valor=float(valor), tol=TL[clave], clave=clave))
        marca = "·" if solo_info else ("✓" if cond else "✗")
        print(f"  {marca} {nombre:<32} {valor:8.1e} {'≥' if grande else '≤'} {TL[clave]:.0e} "
              f"[{clave}]" + (f"  {detalle}" if detalle else ""))

    rng = np.random.default_rng(0)
    n = 4000
    x = tf.constant(np.r_[rng.uniform(-2500, 2500, n // 2), rng.uniform(tp.x_min, tp.x_max, n // 2)].reshape(-1, 1), tf.float32)
    y = tf.constant(np.r_[rng.uniform(-2500, 2500, n // 2), rng.uniform(tp.y_min, tp.y_max, n // 2)].reshape(-1, 1), tf.float32)
    t = tf.constant(rng.uniform(30.0, c.Tmax, (n, 1)), tf.float32)
    print("Pruebas" + (" (red incluida)" if red else "") + "   [columna: valor, tolerancia, clave en pruebas.TOL]")

    # ---------------- red ----------------
    if red:
        h, u, v, C, p = ctx.red.campos(x, y, tf.zeros_like(x))
        h0_ = F.h0(x, y)
        if float(tf.reduce_max(tf.abs(h0_))) > 0.0:
            eh, ep, txt_ic = _rel(h, h0_), _rel(p, F.p0(x, y)), "error relativo máx en h, C, p (u y v exactamente 0)"
        else:                                        # etapa 2: dominio seco en t = 0
            eh = float(tf.reduce_max(tf.abs(h)))
            ep = float(tf.reduce_max(tf.abs(p))) / (c.rho_m * c.g)
            txt_ic = "sin volumen inicial: máx h y p/(rho_m g) en t = 0 [m]; error relativo de C (u y v exactamente 0)"
        e = max(eh, _rel(C, F.C0(x, y)), ep, float(tf.reduce_max(tf.abs(u))), float(tf.reduce_max(tf.abs(v))))
        ok("ic_exacta", e, "ic_exacta", txt_ic)
        W = ctx.red.model.get_weights()
        Wr = [w.copy() for w in W]
        Wr[-2] = np.random.default_rng(1).normal(0.0, 0.3, Wr[-2].shape).astype(np.float32)
        Wr[-1] = np.random.default_rng(2).normal(0.0, 0.3, Wr[-1].shape).astype(np.float32)
        ctx.red.model.set_weights(Wr)
        tf32 = tf.config.experimental.tensor_float_32_execution_enabled()
        tf.config.experimental.enable_tensor_float_32_execution(False)   # TF32 (GPU Ampere) redondea las matmul a ~1e-3
        try:
            Fd, d = ctx.fis.derivadas(ctx.red.campos, x, y, t)
            with tf.GradientTape(persistent=True) as tape:
                tape.watch([x, y, t])
                hh, uu, vv, CC, pp = ctx.red.campos(x, y, t)
                hu, hv = hh * uu, hh * vv
            ref = {k: [tape.gradient(f, s) for s in (x, y, t)] for k, f in zip("huvCp", (hh, uu, vv, CC, pp))}
            hu_x, hv_y = tape.gradient(hu, x), tape.gradient(hv, y)
            del tape
            e1 = max(_rel(d[k][j], ref[k][j]) for k in "huvCp" for j in range(3))
            e2 = max(_rel(d["h"][0] * Fd["u"] + Fd["h"] * d["u"][0], hu_x), _rel(d["h"][1] * Fd["v"] + Fd["h"] * d["v"][1], hv_y))
            ok("derivadas: 5 llamadas = 15", e1, "derivadas", f"|u_x| máx {float(np.max(np.abs(np.asarray(d['u'][0])))):.1e}")
            ok("derivadas: regla del producto", e2, "regla_producto", "(hu)_x y (hv)_y")
            if ctx.red.CIERRE_FIJO:                  # paso 19: con la última capa al azar, C sigue fija y lambda dentro de su rango
                hn, Cn, pn = np.asarray(hh), np.asarray(CC), np.asarray(pp)
                mo = hn > 1e-3
                lam_ = pn[mo] / (c.rho_m * c.g * hn[mo])
                e = max(float(np.max(np.abs(Cn - F.base.C_MAT))), float(np.max(np.maximum(lam_ - ctx.red.LAM_HI, 0.0))),
                        float(np.max(np.maximum(ctx.red.LAM_LO - lam_, 0.0))))
                ok("cierre fijo: C y lambda", e, "ic_exacta",
                   f"C = {F.base.C_MAT:.2f} exacta y lambda en [{ctx.red.LAM_LO:.3f}, {ctx.red.LAM_HI:.3f}] con la última capa al azar "
                   f"(lambda {lam_.min():.3f}-{lam_.max():.3f} en {int(mo.sum())} puntos con h > 1 mm)")
        finally:
            ctx.red.model.set_weights(W)
            tf.config.experimental.enable_tensor_float_32_execution(tf32)

    # ---------------- residuos con campos analíticos ----------------
    fis = ctx.fis
    zb = tp.zb_interp(x, y)
    zbx, zby, z = zb[:, 1:2], zb[:, 2:3], zb[:, 0:1]
    Z = tf.zeros_like(x)
    sc = fis.SC_PDE
    # lago en reposo: h = H0 - z_b (donde > 0), u = v = 0, C = cte, p = p_eq(h, C, 0, 0)
    H0 = float(np.percentile(np.asarray(z), 60))
    h = tf.nn.relu(H0 - z)
    wet = tf.cast(h > 0.0, tf.float32)
    Cc = 0.4 + Z
    pe = fis.p_eq(h, Cc, Z, Z)
    gpe = (pe / tf.maximum(h, 1e-9)) * wet       # p_eq es lineal en h con u = 0: p_x = (p_eq/h) h_x
    Fl = dict(h=h, u=Z, v=Z, C=Cc, p=pe)
    dl = dict(h=[-zbx * wet, -zby * wet, Z], u=[Z, Z, Z], v=[Z, Z, Z], C=[Z, Z, Z], p=[-gpe * zbx, -gpe * zby, Z])
    r = fis.residuos_de(Fl, dl, zbx, zby)
    e = max(float(np.max(np.abs(np.asarray(ri * wet)))) / s for ri, s in zip(r, sc))
    ok("residuos: lago en reposo", e, "residuo_cero", "máx |f|/escala en las 5 EDP")
    # traslación: h = h0(x - U t, y - V t), u = U, v = V, C = C0(x - U t, ...)
    U, V = 3.0, -2.0
    xs, ys = x - U * t, y - V * t
    with tf.GradientTape(persistent=True) as tape:
        tape.watch([xs, ys])
        hs, Cs = F.h_total(xs, ys), F.C0(xs, ys)
    hx, hy = tape.gradient(hs, xs), tape.gradient(hs, ys)
    Cx, Cy = tape.gradient(Cs, xs), tape.gradient(Cs, ys)
    del tape
    if float(tf.reduce_max(tf.abs(hx))) > 0.0:       # con TF real (la simulación numpy no deriva)
        Ft = dict(h=hs, u=U + Z, v=V + Z, C=Cs, p=Z)
        dt_ = dict(h=[hx, hy, -U * hx - V * hy], u=[Z, Z, Z], v=[Z, Z, Z], C=[Cx, Cy, -U * Cx - V * Cy], p=[Z, Z, Z])
        r = fis.residuos_de(Ft, dt_, zbx, zby)
        e = max(float(np.max(np.abs(np.asarray(r[0])))) / sc[0], float(np.max(np.abs(np.asarray(r[3])))) / sc[3])
        ok("residuos: traslación (masa, C)", e, "residuo_cero", "máx |f|/escala")
    if fis.ESTATICA:                                 # paso 25: Coulomb con reposo, depósito de 1 m con pendiente conocida hacia +x
        um, gm, uc = float(fis.MU_ESTATICA), float(fis.FRIC_GAMMA), float(fis.FRIC_UC)
        mu0_ = float(fis.mu_eff(tf.constant(0.6), tf.constant(c.rho_m * c.g * 0.6 * 1.0), tf.constant(1.0)))
        def mom(S, u_, v_=0.0):
            h_ = 1.0 + Z
            zero = [Z, Z, Z]
            Fe = dict(h=h_, u=u_ + Z, v=v_ + Z, C=0.6 + Z, p=c.rho_m * c.g * 0.6 + Z)
            return fis.residuos_de(Fe, dict(h=zero, u=zero, v=zero, C=zero, p=zero), -S + Z, Z)[1:3]
        w1 = 1.0 / (1.0 + c.H_WET)
        tau_s = lambda S: um * c.g * w1 / np.sqrt(1.0 + S ** 2)
        Slo, Shi = 0.5 * um, 2.0 * um
        a_, b_ = mom(Slo, 0.0)
        ok("fricción en reposo: aguanta", float(np.max(np.hypot(np.asarray(a_), np.asarray(b_)))) / sc[1], "residuo_cero",
           f"quieto con pendiente {Slo:.3f} < {um:.3f}: |residuo|/escala")
        a_, b_ = mom(Shi, 0.0)
        ok("fricción en reposo: lo que sobra", _rel(a_, -(c.g * Shi - tau_s(Shi)) + Z), "residuo_conocido",
           f"quieto con pendiente {Shi:.3f}: residuo = empuje - umbral")
        a_, b_ = mom(0.0, 0.02)
        turb_ = c.g * np.sqrt(0.02 ** 2 + c.eps_u) / (c.xi_voellmy * (1.0 + c.h_dry)) * 0.02
        ok("fricción en reposo: reptar cuesta", _rel(a_, gm * 0.02 + Z), "residuo_conocido",
           f"0.02 m/s sin pendiente: residuo = gamma u = {gm * 0.02:.2f} m/s2 (Coulomb no lo frena; la turbulenta {turb_:.0e})")
        a_, b_ = mom(Slo, 5.0)
        ref = (c.g * -Slo + c.g * np.sqrt(25.0 + c.eps_u) / (c.xi_voellmy * (1.0 + c.h_dry)) * 5.0 + mu0_ * c.g * w1 / np.sqrt(1.0 + Slo ** 2))
        ok("fricción en reposo: en movimiento", _rel(a_, ref + Z), "residuo_conocido", "5 m/s: Coulomb de siempre (mu_eff)")
    # creación: h = h0 (1 + t/Tmax), u = 0  ->  f_masa = h_t = h0/Tmax exacto
    h0 = F.h_total(x, y)
    Fc = dict(h=h0 * (1 + t / c.Tmax), u=Z, v=Z, C=Cc, p=Z)
    dc = dict(h=[Z, Z, h0 / c.Tmax], u=[Z, Z, Z], v=[Z, Z, Z], C=[Z, Z, Z], p=[Z, Z, Z])
    fm = fis.residuos_de(Fc, dc, zbx, zby)[0]
    ok("residuos: masa creada", _rel(fm, h0 / c.Tmax), "residuo_conocido",
       f"f_masa = h0/Tmax (máx {float(np.max(np.asarray(fm))) / sc[0]:.2f} en escala; honesto: 0)")
    if F.cola and F.base is not None:
        # paso 18: la base de transporte (lo inyectado bajando por los cauces) cumple la masa exacta con su propia fuente
        Bt = F.base
        rb = np.random.default_rng(3)
        pb = []
        sb_ = min(80.0, 2.0 * Bt.SIG_N)                 # paso 23: con la base angosta, los puntos dentro de la elipse
        for R_ in Bt.rutas.values():
            kk = rb.integers(0, int(R_["s_dominio"] / Bt.DS), 2000)
            pb.append(np.c_[R_["X"][kk] + rb.normal(0.0, sb_, kk.size), R_["Y"][kk] + rb.normal(0.0, sb_, kk.size)])
        pb = np.concatenate(pb)
        xb_, yb_ = (tf.constant(pb[:, j:j + 1].astype(np.float32)) for j in (0, 1))
        tb_ = tf.constant(rb.uniform(0.0, c.Tmax, (len(pb), 1)).astype(np.float32))
        with tf.GradientTape(persistent=True) as tape:
            tape.watch([xb_, yb_, tb_])
            hb_, qxb_, qyb_, sb_ = Bt.campos(xb_, yb_, tb_, tasa=True)
        rr_ = tape.gradient(hb_, tb_) + tape.gradient(qxb_, xb_) + tape.gradient(qyb_, yb_) - sb_
        ht_ = tape.gradient(hb_, tb_)
        del tape
        ok("base: masa exacta", float(np.max(np.abs(np.asarray(rr_)))) / sc[0], "residuo_cero",
           f"máx |h_b,t + div q_b - tasa_b|/escala cerca de las rutas (máx |h_b,t| {float(np.max(np.abs(np.asarray(ht_)))) / sc[0]:.0f} en escala)")
        # paso 23: la masa exacta no ve la normalización (c N también la cumple); el volumen integrado sí. Grilla de 5 m en una
        # banda de 400 m alrededor de las rutas, en t = Tmax (todo nacido)
        from scipy.spatial import cKDTree
        arbol = cKDTree(np.concatenate([np.c_[R_["X"], R_["Y"]] for R_ in Bt.rutas.values()]))
        Vg = 0.0
        for y0_ in np.arange(tp.y_min, tp.y_max, 1000.0):
            gx_, gy_ = np.meshgrid(np.arange(tp.x_min + 2.5, tp.x_max, 5.0), np.arange(y0_ + 2.5, min(y0_ + 1000.0, tp.y_max), 5.0))
            gx_, gy_ = gx_.ravel(), gy_.ravel()
            kk = arbol.query(np.c_[gx_, gy_])[0] < 400.0
            for j_ in range(0, int(kk.sum()), 200_000):
                xx_, yy_ = gx_[kk][j_:j_ + 200_000], gy_[kk][j_:j_ + 200_000]
                Vg += float(np.sum(Bt.campos(tf.constant(xx_[:, None], tf.float32), tf.constant(yy_[:, None], tf.float32),
                                             tf.fill((xx_.size, 1), np.float32(c.Tmax)))[0].numpy())) * 25.0
        Vn = float(Bt.G_np(c.Tmax)) * Bt.VOL
        ok("base: volumen integrado", abs(Vg / Vn - 1.0), "residuo_conocido",
           f"integral de h_b en t = Tmax (grilla de 5 m) {Vg:.4e} m3 contra lo nacido {Vn:.4e} m3"
           + (f" | elipses de {Bt.SIG_C:.0f} x {Bt.SIG_N:.0f} m" if Bt.ANISO else ""))
        tq = np.linspace(0.0, c.Tmax, 90001)
        ent = float(_trapz(F.Gp_np(tq), tq))
        ok("fuente: volumen entregado", abs(ent - 1.0), "residuo_conocido",
           f"int G' dt = {ent:.4f} (exacto 1) | G(0) = {float(F.G_np(0.0)):.1e}, G(Tmax) = {float(F.G_np(c.Tmax)):.4f}")
    elif F.cola:
        # la cola acumulándose en el lugar: h = h_total G(t), u = 0. Con la derivada automática de G y tasa = h_total G'
        acu = lambda X, Y, Tt: (F.h_fuente(X, Y, Tt), 0.0 * X, 0.0 * X, F.C0(X, Y), fis.p_eq(F.h_fuente(X, Y, Tt), F.C0(X, Y), 0.0 * X, 0.0 * X))
        (fa, *_), _ = fis.residuos(acu, x, y, t)
        ok("fuente: acumula en el lugar", float(np.max(np.abs(np.asarray(fa)))) / sc[0], "residuo_cero",
           f"máx |f_masa|/escala con tasa = h_total G' (máx tasa {float(np.max(np.asarray(F.tasa(x, y, t)))) / sc[0]:.2f} en escala)")
        tq = np.linspace(0.0, c.Tmax, 90001)
        ent = float(_trapz(F.Gp_np(tq), tq))
        ok("fuente: volumen entregado", abs(ent / (1.0 - F.FP) - 1.0), "residuo_conocido",
           f"int G' dt = {ent:.4f} (exacto {1.0 - F.FP:.4f}) | G(0) = {float(F.G_np(0.0)):.3f}, G(Tmax) = {float(F.G_np(c.Tmax)):.4f}")

    # ---------------- pérdidas integrales ----------------
    Freal, Fp = F, F                                # Fp: fuente con la que se prueban las trampas de conservación
    if F.tipo == "cauces":                          # sin volumen inicial no hay nada que mover: anillo instantáneo
        from .config import nueva_config
        from .fuente import Fuente
        Fp = Fuente(tp, verbose=False, cfg=nueva_config(base=c, avisar=False, FUENTE_FORMA="anillo", FUENTE_PULSO=1.0))
        print("  (trampas de conservación con una fuente de anillo instantánea; la fuente por cauces se prueba al final)")
    F = Fp
    Vol = R.Volumen(tp, F, {"vol_total": 1.0, "cv_masa": 1.0, "cv_bloques": 1.0}, verbose=False)
    T = tf.constant(c.Tmax)
    C0 = lambda a: 0.45 + 0.0 * a

    def vol(campos):
        np.random.seed(0)
        tf.random.set_seed(0)              # instantes con jitter y, con CUAD_ALEATORIA, los puntos sorteados
        return np.asarray(R.evaluar([Vol], campos, T)[0])

    def txt(L):
        return f"vol_total {L[0]:.1e}, cv_masa {L[1]:.1e}, cv_bloques {L[2]:.1e}"

    def con_cola(f):
        """Con la cola de la fuente: al campo de prueba (que mueve el pulso) se le suma la cola acumulándose en el anillo,
        quieta (h_total (G(t) - G(0))); u y v se escalan para que el caudal h u siga siendo el del campo original."""
        if not F.cola:
            return f

        def g(X, Y, Tt):
            h, u, v, Cc_, p_ = f(X, Y, Tt)
            a = F.h_total(X, Y) * (F.G(Tt) - F.FP)
            r = tf.math.divide_no_nan(h, h + a)
            return h + a, u * r, v * r, Cc_, p_
        return g
    reposo = lambda X, Y, Tt: ((F.h_fuente(X, Y, Tt) if F.cola else F.h0(X, Y)), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    L = vol(reposo)
    ok("volumen: reposo", L.max(), "volumen_reposo", txt(L))
    Ut, Vt = 1.0, 0.8
    tras = con_cola(lambda X, Y, Tt: (F.h0(X - Ut * Tt, Y - Vt * Tt), Ut + 0.0 * X, Vt + 0.0 * X, C0(X), 0.0 * X))
    L = vol(tras)
    ok("volumen: fuente que se traslada", L.max(), "volumen_honesto", txt(L))
    Dx, Dy = 6000.0, 8000.0
    s_ = lambda Tt: tf.math.sigmoid((Tt - 300.0) / 50.0)
    tele = con_cola(lambda X, Y, Tt: ((1.0 - s_(Tt)) * F.h0(X, Y) + s_(Tt) * F.h0(X - Dx, Y - Dy), 0.0 * X, 0.0 * X, C0(X), 0.0 * X))
    L = vol(tele)
    ok("teletransporte: vol_total", L[0], "volumen_honesto", "no lo ve: la masa total se conserva")
    ok("teletransporte: discos y bloques", min(L[1], L[2]), "volumen_trampa", txt(L), grande=True)
    crea = con_cola(lambda X, Y, Tt: (F.h0(X, Y) * (1.0 + Tt / c.Tmax), 0.0 * X, 0.0 * X, C0(X), 0.0 * X))
    L = vol(crea)
    ok("volumen: masa creada", L[0], "volumen_trampa", txt(L), grande=True)
    # masa solo en los nodos: g = sin^2 vale 1 en los centros de celda y 0 en sus bordes (promedio 1/2 por eje).
    # En los nodos h = h0 siempre (la grilla fija ve V = V0); el volumen real cae a ~V0/4 después de t ~ 300 s.
    gx = lambda X: tf.sin(np.pi * (X - tp.x_min) / Vol.dxv) ** 2
    gy = lambda Y: tf.sin(np.pi * (Y - tp.y_min) / Vol.dyv) ** 2
    nodos = con_cola(lambda X, Y, Tt: (F.h0(X, Y) * (1.0 - s_(Tt) * (1.0 - gx(X) * gy(Y))), 0.0 * X, 0.0 * X, C0(X), 0.0 * X))
    L = vol(nodos)
    ok("volumen: masa solo en los nodos", L[0], "volumen_trampa", txt(L)
       + ("" if c.CUAD_ALEATORIA else "  <- la cuadratura fija no la ve (CUAD_ALEATORIA = False)"), grande=True)

    # volúmenes de control al azar (paso 12): los mismos campos, todas las escalas y ventanas
    CA = R.ControlAleatorio(tp, F, {"cv_aleatorio": 1.0}, verbose=False)
    src = ctx.muestreo._src_np                       # la mitad de los volúmenes, en la fuente y en [0, 1200] s (donde
    if F is not Freal:                               # el pool del muestreo está en las cabeceras: uno en el anillo
        g_ = np.arange(-c.SRC_R_OUT - 300.0, c.SRC_R_OUT + 300.0, 50.0, dtype=np.float32)
        GX_, GY_ = np.meshgrid(g_, g_)
        hh_ = np.asarray(F.h0(tf.constant(GX_.reshape(-1, 1)), tf.constant(GY_.reshape(-1, 1)))).ravel()
        src = np.c_[GX_.ravel(), GY_.ravel()][hh_ > 0.05 * hh_.max()]
    CA.pool = tf.constant(np.c_[src, np.random.default_rng(0).uniform(0.0, 1200.0, len(src))].astype(np.float32))
    #                                                  ocurren las trampas de prueba, como el estrato mojado en el entrenamiento)

    def cva(campos, n=4):
        np.random.seed(0)
        tf.random.set_seed(0)
        return float(np.mean([np.asarray(R.evaluar([CA], campos, T)[0])[0] for _ in range(n)]))
    ok("control aleatorio: reposo", cva(reposo), "volumen_reposo", "mismos puntos en t1 y t2: 0 exacto")
    ok("control aleatorio: fuente que se traslada", cva(tras), "cva_honesto", "ruido de la cuadratura")
    ok("control aleatorio: teletransporte", cva(tele), "cva_trampa", "desaparece en el cono, aparece a 10 km", grande=True)
    tele1 = con_cola(lambda X, Y, Tt: ((1.0 - s_(Tt)) * F.h0(X, Y) + s_(Tt) * F.h0(X - 600.0, Y - 800.0), 0.0 * X, 0.0 * X, C0(X), 0.0 * X))
    ok("control aleatorio: teletransporte a 1 km", cva(tele1), "cva_trampa", "dentro de un bloque de 2.2 km: cv_bloques no lo ve",
       grande=True)

    if Freal is not F:                               # la fuente por cauces de verdad (etapa 2)
        F = Freal
        VolF = R.Volumen(tp, F, {"vol_total": 1.0, "cv_masa": 1.0, "cv_bloques": 1.0}, verbose=False)
        CAF = R.ControlAleatorio(tp, F, {"cv_aleatorio": 1.0}, verbose=False)
        CAF.pool = tf.constant(np.c_[ctx.muestreo._src_np, np.random.default_rng(0).uniform(0.0, 3600.0, len(ctx.muestreo._src_np))]
                               .astype(np.float32))

        def volF(campos):
            np.random.seed(0)
            tf.random.set_seed(0)
            return np.asarray(R.evaluar([VolF], campos, T)[0])

        def cvaF_(CA_, campos, n=4):
            np.random.seed(0)
            tf.random.set_seed(0)
            return float(np.mean([np.asarray(R.evaluar([CA_], campos, T)[0])[0] for _ in range(n)]))
        quieto = lambda X, Y, Tt: (F.h_fuente(X, Y, Tt), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
        Bt = F.base
        if Bt is None:
            L = volF(quieto)
            ok("fuente por cauces: reposo", L.max(), "volumen_reposo", txt(L) + " (subcuadratura densa en las cabeceras)")
            L = np.mean([np.asarray(R.evaluar([CAF], quieto, T)[0])[0] for _ in range(4)])
            ok("fuente por cauces: control aleatorio en reposo", float(L), "volumen_reposo", "mismos puntos en t1 y t2")
        else:                                        # paso 18: el cero es la base de transporte, no la masa quieta

            def base_(X, Y, Tt, f=lambda Tt: 1.0, dx=lambda Tt: 0.0):
                hb_, qx_, qy_ = Bt.campos(X - dx(Tt) * 600.0, Y - dx(Tt) * 800.0, Tt)
                return hb_ * f(Tt), qx_ / (hb_ + 1e-6), qy_ / (hb_ + 1e-6), C0(X), 0.0 * X
            L = volF(base_)
            ok("base: integrales con la red en 0", L.max(), "volumen_reposo", txt(L) + " (h - h_b y h u - q_b en los mismos puntos)")
            ok("base: control aleatorio con la red en 0", cvaF_(CAF, base_), "volumen_reposo", "0 exacto")
            L = volF(quieto)
            ok("base: masa quieta en las cabeceras", L.max(), "volumen_honesto",
               txt(L) + " (conserva la masa: solo ruido de cuadratura; ya no es el cero)", solo_info=True)
            s_ = lambda Tt: tf.math.sigmoid((Tt - 300.0) / 50.0)
            L = volF(lambda X, Y, Tt: base_(X, Y, Tt, f=lambda Tt: 1.0 - s_(Tt)))
            ok("base: borrada desde t = 300 s", L[0], "volumen_trampa", txt(L), grande=True)
            ok("base: corrida 1 km sin flujo", cvaF_(CAF, lambda X, Y, Tt: base_(X, Y, Tt, dx=s_)), "cva_trampa",
               "la base salta 1 km en t ~ 300 s", grande=True)
        lejos = lambda X, Y, Tt: (F.h_total(X - 1500.0, Y - 1500.0) * F.G(Tt), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
        L = volF(lejos)
        ok("fuente por cauces: aparece a 2 km", min(L[1], L[2]), "volumen_trampa", txt(L) + " (lo inyectado no sale de la cabecera)",
           grande=True)
        # paso 17: lo inyectado BAJANDO (solución exacta de la masa). Con la cuadratura del paso 12 (CVA_NT = 8, CVA_NS = 6)
        # el control aleatorio le cobraba a esta solución más que a la fuente quieta (0 exacto): el paso 16 no se movió

        def cvaF(campos, n=4):
            np.random.seed(0)
            tf.random.set_seed(0)
            return float(np.mean([np.asarray(R.evaluar([CAF], campos, T)[0])[0] for _ in range(n)]))
        baja = _transporte_cauces(F, 8.0, 60.0, C0) if F.base is None else _transporte_base(F.base, 8.0, 60.0, C0)
        ok("fuente por cauces: control aleatorio, transporte", cvaF(baja, n=24), "cva_honesto",
           f"lo inyectado baja a 8 m/s (exacta: h_t + U.grad h = tasa" + (", con la fuente de la base" if F.base is not None else "")
           + f") | media de 24 sorteos (el ruido tiene cola larga: con 4 un sorteo con suerte daba 4 veces menos) | "
           f"CVA_N {c.CVA_N}, CVA_NT {c.CVA_NT}, CVA_NF {c.CVA_NF}, CVA_NS {c.CVA_NS}")
        s_ = lambda Tt: tf.math.sigmoid((Tt - 300.0) / 50.0)
        salta = lambda X, Y, Tt: (F.h_total(X - 600.0 * s_(Tt), Y - 800.0 * s_(Tt)) * F.G(Tt), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
        ok("fuente por cauces: control aleatorio, teletransporte a 1 km", cvaF(salta), "cva_trampa",
           "lo inyectado salta 1 km sin flujo", grande=True)
        L = volF(baja)
        ok("fuente por cauces: volumen, transporte", L.max(), "volumen_honesto",
           txt(L) + " (ruido de 1 punto por celda de 275 m con una mancha de 150 m: no se corrigió)", solo_info=True)

    S = ctx.restr["secciones"]
    if S.activa:
        errs = []
        for k, g in enumerate(S.gates):
            Hh, Uu, t0, sig = 5.0, 0.4, 3000.0, 600.0          # Hh >> GATE_H_MIN: h_eff = h salvo en las colas
            puls = lambda X, Y, Tt, g=g: (Hh * tf.exp(-0.5 * ((Tt - t0) / sig) ** 2) + 0.0 * X, Uu * g["t"][0] + 0.0 * X,
                                          Uu * g["t"][1] + 0.0 * X, C0(X), 0.0 * X)
            np.random.seed(0)
            m = S.muestrear(T)
            Vm = np.asarray(tf.reduce_sum(S.caudal(puls(m["x"], m["y"], m["t"]), c.GATE_NT, m), axis=0) * m["dt"])[k]
            errs.append(abs(Vm / (Hh * Uu * float(np.sum(g["w"])) * np.sqrt(2 * np.pi) * sig) - 1.0))
        ok("secciones: pulso conocido", max(errs), "secciones",
           "por cauce: " + ", ".join(f"{g['name']} {e:.1e}" for g, e in zip(S.gates, errs)))
        # trampa: el mismo pulso, pero solo en una franja de +-20 m (1 sigma) alrededor de la línea de la compuerta
        nota = "" if c.CAUCES_ALEATORIOS else "  (info, no cuenta: CAUCES_ALEATORIOS = False, la compuerta fija no la ve)"
        frac = []
        for k, g in enumerate(S.gates):
            Hh, Uu, t0, sig = 5.0, 0.4, 3000.0, 600.0
            x0, y0 = tp.RIVERS[g["name"]]["xy"][g["i"]]
            dist = lambda X, Y, g=g, x0=x0, y0=y0: (X - x0) * g["t"][0] + (Y - y0) * g["t"][1]
            franja = lambda X, Y, Tt, g=g, dist=dist: (Hh * tf.exp(-0.5 * ((Tt - t0) / sig) ** 2 - 0.5 * (dist(X, Y) / 20.0) ** 2),
                                                        Uu * g["t"][0] + 0.0 * X, Uu * g["t"][1] + 0.0 * X, C0(X), 0.0 * X)
            np.random.seed(0)
            m = S.muestrear(T)
            Vm = np.asarray(tf.reduce_sum(S.caudal(franja(m["x"], m["y"], m["t"]), c.GATE_NT, m), axis=0) * m["dt"])[k]
            frac.append(Vm / (Hh * Uu * float(np.sum(g["w"])) * np.sqrt(2 * np.pi) * sig))
        ok("secciones: caudal solo en la compuerta", max(frac), "compuerta_trampa",
           "fracción del volumen que la pérdida le cree (compuerta fija: 1)" + nota, solo_info=not c.CAUCES_ALEATORIOS)

    A_ = R.Alcance(tp, tf.Variable(0.0), verbose=False)       # cota_inf = 0: solo cuenta la traza
    if A_.activa and A_.N_ST:
        # trampa: h = 1 m solo a +-20 m (1 sigma) del centro de cada estación fija de la traza
        cen = tf.constant(np.concatenate([mk["st_xy"][:, mk["st_xy"].shape[1] // 2, :] for mk in A_.marcas if len(mk["st_lfd"])]).astype(np.float32))
        def pintada(X, Y, Tt):
            d2 = tf.reduce_min(tf.square(X - cen[None, :, 0]) + tf.square(Y - cen[None, :, 1]), axis=1, keepdims=True)
            return tf.exp(-0.5 * d2 / 400.0), 0.0 * X, 0.0 * X, C0(X), 0.0 * X
        np.random.seed(0)
        tf.random.set_seed(0)
        Lt = np.asarray(R.evaluar([A_], pintada, T)[0])
        ok("traza: h solo en las estaciones", float(Lt.mean()), "traza_trampa",
           "pérdida de la traza (estaciones fijas: 0)" + ("" if c.CAUCES_ALEATORIOS else
                                                         "  (info, no cuenta: CAUCES_ALEATORIOS = False, las estaciones fijas no la ven)"),
           grande=True, solo_info=not c.CAUCES_ALEATORIOS)

    if c.VALLE_ENTRADA:
        from .topografia import area_aportante_mfd, rellenar_pozos
        rv = np.random.default_rng(4)
        gy_, gx_ = np.mgrid[-60:60, -50:50] * 25.0
        Zs = 3000.0 - 0.2 * np.hypot(gx_, gy_) + 8.0 * np.sin(gx_ / 90.0) * np.cos(gy_ / 70.0) + rv.normal(0.0, 3.0, gx_.shape)
        Zr = rellenar_pozos(Zs)
        a_, term = area_aportante_mfd(Zr, c.VALLE_MFD_P, terminales=True)
        interior = np.zeros(Zs.shape, dtype=bool)
        interior[1:-1, 1:-1] = True
        pozos0 = int((area_aportante_mfd(Zs, c.VALLE_MFD_P, terminales=True)[1] & interior).sum())
        ok("valle: relleno sin pozos", int((term & interior).sum()), "valle_pozos",
           f"celdas interiores sin salida: {pozos0} antes de rellenar (DEM sintético {Zs.shape[0]} x {Zs.shape[1]})")
        ok("valle: área aportante conservada", abs(a_[term].sum() - Zs.size) / Zs.size, "valle_area",
           f"sale por los bordes {a_[term].sum():.0f} de {Zs.size} celdas")
        xv = tf.constant(rng.uniform(tp.x_min + 100, tp.x_max - 100, (n, 1)), tf.float32)
        yv = tf.constant(rng.uniform(tp.y_min + 100, tp.y_max - 100, (n, 1)), tf.float32)
        with tf.GradientTape(persistent=True) as tape:
            tape.watch([xv, yv])
            fv_ = ctx.red._valle_feature(xv, yv)
        gx_v, gy_v = np.asarray(tape.gradient(fv_, xv)), np.asarray(tape.gradient(fv_, yv))
        del tape
        dd = 5.0
        fx_ = (np.asarray(ctx.red._valle_feature(xv + dd, yv)) - np.asarray(ctx.red._valle_feature(xv - dd, yv))) / (2 * dd)
        fy_ = (np.asarray(ctx.red._valle_feature(xv, yv + dd)) - np.asarray(ctx.red._valle_feature(xv, yv - dd))) / (2 * dd)
        e = float(np.sqrt(np.sum((gx_v - fx_) ** 2 + (gy_v - fy_) ** 2) / np.sum(fx_ ** 2 + fy_ ** 2)))
        ok("valle: gradiente = dif. finitas", e, "valle_gradiente",
           f"RMS relativo (|grad| mediana {float(np.median(np.hypot(fx_, fy_))) * 1e3:.2f} /km)")

    B = R.Frontera(tp)
    for U_, esperado, t_ in ((-1.0, 1e-4, "entra por el E"), (1.0, 1e-4, "entra por el O"), (0.0, 0.0, "en reposo")):
        cam = lambda X, Y, Tt, U_=U_: (1.0 + 0.0 * X, U_ + 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
        Lb = float(np.asarray(R.evaluar([B], cam, T)[0])[0])
        ok(f"frontera: {t_}", abs(Lb - esperado) / 1e-4, "frontera", f"BC = {Lb:.3e} (exacto {esperado:.0e})")
    n_ok = sum(r["ok"] for r in res)
    print(f"{n_ok}/{len(res)} pruebas aprobadas" + ("" if n_ok == len(res) else "  <- NO entrenes hasta entender la que falla"))
    return res
