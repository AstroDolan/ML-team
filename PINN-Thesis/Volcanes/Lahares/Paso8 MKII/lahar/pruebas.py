"""Pruebas rápidas (segundos) para correr ANTES de entrenar. Cada pérdida se prueba con campos analíticos cuya
respuesta se conoce: si una prueba falla, el entrenamiento optimizaría otra cosa que la que creemos.

  ic_exacta        la red en t = 0 es la condición inicial (ansatz duro)
  derivadas        las 5 llamadas a tape.gradient + regla del producto = la forma original (15 llamadas, (hu)_x
                   derivando h u directamente), con una última capa al azar para que no sea trivial
  residuos         lago en reposo (h + z_b = cte, u = 0, p = p_eq) -> las 5 EDP dan 0
                   cuerpo que se traslada (h(x - U t), u = U)      -> masa y C dan 0
                   cuerpo que crece sin flujo (h0 (1 + t/T))       -> la masa da exactamente h0/T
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
        e = max(_rel(h, F.h0(x, y)), _rel(C, F.C0(x, y)), _rel(p, F.p0(x, y)),
                float(tf.reduce_max(tf.abs(u))), float(tf.reduce_max(tf.abs(v))))
        ok("ic_exacta", e, "ic_exacta", "error relativo máx en h, C, p (u y v exactamente 0)")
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
        hs, Cs = F.h0(xs, ys), F.C0(xs, ys)
    hx, hy = tape.gradient(hs, xs), tape.gradient(hs, ys)
    Cx, Cy = tape.gradient(Cs, xs), tape.gradient(Cs, ys)
    del tape
    if float(tf.reduce_max(tf.abs(hx))) > 0.0:       # con TF real (la simulación numpy no deriva)
        Ft = dict(h=hs, u=U + Z, v=V + Z, C=Cs, p=Z)
        dt_ = dict(h=[hx, hy, -U * hx - V * hy], u=[Z, Z, Z], v=[Z, Z, Z], C=[Cx, Cy, -U * Cx - V * Cy], p=[Z, Z, Z])
        r = fis.residuos_de(Ft, dt_, zbx, zby)
        e = max(float(np.max(np.abs(np.asarray(r[0])))) / sc[0], float(np.max(np.abs(np.asarray(r[3])))) / sc[3])
        ok("residuos: traslación (masa, C)", e, "residuo_cero", "máx |f|/escala")
    # creación: h = h0 (1 + t/Tmax), u = 0  ->  f_masa = h_t = h0/Tmax exacto
    h0 = F.h0(x, y)
    Fc = dict(h=h0 * (1 + t / c.Tmax), u=Z, v=Z, C=Cc, p=Z)
    dc = dict(h=[Z, Z, h0 / c.Tmax], u=[Z, Z, Z], v=[Z, Z, Z], C=[Z, Z, Z], p=[Z, Z, Z])
    fm = fis.residuos_de(Fc, dc, zbx, zby)[0]
    ok("residuos: masa creada", _rel(fm, h0 / c.Tmax), "residuo_conocido",
       f"f_masa = h0/Tmax (máx {float(np.max(np.asarray(fm))) / sc[0]:.2f} en escala; honesto: 0)")

    # ---------------- pérdidas integrales ----------------
    Vol = R.Volumen(tp, F, {"vol_total": 1.0, "cv_masa": 1.0, "cv_bloques": 1.0}, verbose=False)
    T = tf.constant(c.Tmax)
    C0 = lambda a: 0.45 + 0.0 * a

    def vol(campos):
        np.random.seed(0)
        tf.random.set_seed(0)              # instantes con jitter y, con CUAD_ALEATORIA, los puntos sorteados
        return np.asarray(R.evaluar([Vol], campos, T)[0])

    def txt(L):
        return f"vol_total {L[0]:.1e}, cv_masa {L[1]:.1e}, cv_bloques {L[2]:.1e}"
    reposo = lambda X, Y, Tt: (F.h0(X, Y), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    L = vol(reposo)
    ok("volumen: reposo", L.max(), "volumen_reposo", txt(L))
    Ut, Vt = 1.0, 0.8
    tras = lambda X, Y, Tt: (F.h0(X - Ut * Tt, Y - Vt * Tt), Ut + 0.0 * X, Vt + 0.0 * X, C0(X), 0.0 * X)
    L = vol(tras)
    ok("volumen: fuente que se traslada", L.max(), "volumen_honesto", txt(L))
    Dx, Dy = 6000.0, 8000.0
    s_ = lambda Tt: tf.math.sigmoid((Tt - 300.0) / 50.0)
    tele = lambda X, Y, Tt: ((1.0 - s_(Tt)) * F.h0(X, Y) + s_(Tt) * F.h0(X - Dx, Y - Dy), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    L = vol(tele)
    ok("teletransporte: vol_total", L[0], "volumen_honesto", "no lo ve: la masa total se conserva")
    ok("teletransporte: discos y bloques", min(L[1], L[2]), "volumen_trampa", txt(L), grande=True)
    crea = lambda X, Y, Tt: (F.h0(X, Y) * (1.0 + Tt / c.Tmax), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    L = vol(crea)
    ok("volumen: masa creada", L[0], "volumen_trampa", txt(L), grande=True)
    # masa solo en los nodos: g = sin^2 vale 1 en los centros de celda y 0 en sus bordes (promedio 1/2 por eje).
    # En los nodos h = h0 siempre (la grilla fija ve V = V0); el volumen real cae a ~V0/4 después de t ~ 300 s.
    gx = lambda X: tf.sin(np.pi * (X - tp.x_min) / Vol.dxv) ** 2
    gy = lambda Y: tf.sin(np.pi * (Y - tp.y_min) / Vol.dyv) ** 2
    nodos = lambda X, Y, Tt: (F.h0(X, Y) * (1.0 - s_(Tt) * (1.0 - gx(X) * gy(Y))), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    L = vol(nodos)
    ok("volumen: masa solo en los nodos", L[0], "volumen_trampa", txt(L)
       + ("" if c.CUAD_ALEATORIA else "  <- la cuadratura fija no la ve (CUAD_ALEATORIA = False)"), grande=True)

    # volúmenes de control al azar (paso 12): los mismos campos, todas las escalas y ventanas
    CA = R.ControlAleatorio(tp, F, {"cv_aleatorio": 1.0}, verbose=False)
    src = ctx.muestreo._src_np                       # la mitad de los volúmenes, en la fuente y en [0, 1200] s (donde
    CA.pool = tf.constant(np.c_[src, np.random.default_rng(0).uniform(0.0, 1200.0, len(src))].astype(np.float32))
    #                                                  ocurren las trampas de prueba, como el estrato mojado en el entrenamiento)

    def cva(campos, n=4):
        np.random.seed(0)
        tf.random.set_seed(0)
        return float(np.mean([np.asarray(R.evaluar([CA], campos, T)[0])[0] for _ in range(n)]))
    ok("control aleatorio: reposo", cva(reposo), "volumen_reposo", "mismos puntos en t1 y t2: 0 exacto")
    ok("control aleatorio: fuente que se traslada", cva(tras), "cva_honesto", "ruido de la cuadratura")
    ok("control aleatorio: teletransporte", cva(tele), "cva_trampa", "desaparece en el cono, aparece a 10 km", grande=True)
    tele1 = lambda X, Y, Tt: ((1.0 - s_(Tt)) * F.h0(X, Y) + s_(Tt) * F.h0(X - 600.0, Y - 800.0), 0.0 * X, 0.0 * X, C0(X), 0.0 * X)
    ok("control aleatorio: teletransporte a 1 km", cva(tele1), "cva_trampa", "dentro de un bloque de 2.2 km: cv_bloques no lo ve",
       grande=True)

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
        cen = tf.constant(np.concatenate([mk["st_xy"][:, 1, :] for mk in A_.marcas if len(mk["st_lfd"])]).astype(np.float32))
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
