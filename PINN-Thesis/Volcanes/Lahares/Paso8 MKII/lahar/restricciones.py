"""Restricciones de la pérdida fuera de las EDP. Todas tienen la misma interfaz:

    nombres            términos que aportan (columnas del CSV, en orden)
    muestrear(T)       dict con x, y, t (N, 1) de este paso y lo que la pérdida necesite después
    perdida(F, m, T)   (vector de pérdidas sin ponderar, dict de extras) con F = (h, u, v, C, p) en esos puntos

evaluar(...) junta los puntos de todas las restricciones activas, evalúa la red UNA vez y reparte. La pérdida
recibe campos, no la red: las pruebas (pruebas.py) le pasan campos analíticos (un cuerpo que se traslada, uno
que se teletransporta, uno que crea masa) y verifican que cada pérdida castiga lo que debe.
"""
import numpy as np
import tensorflow as tf


def _c32(a):
    return tf.constant(np.asarray(a, dtype=np.float32).reshape(-1, 1))


def _rep(ts, n, nt):
    return tf.reshape(tf.repeat(ts, n), (nt * n, 1))


def evaluar(lista, campos, T):
    """Pérdidas concatenadas (orden de lista) y extras, con una sola evaluación de campos."""
    if not lista:
        return tf.zeros((0,)), {}
    ms = [r.muestrear(T) for r in lista]
    sizes = [int(m["x"].shape[0]) for m in ms]
    F = campos(*(tf.concat([m[k] for m in ms], axis=0) for k in "xyt"))
    parts = [tf.split(f, sizes, axis=0) for f in F]
    out, ex = [], {}
    for i, (r, m) in enumerate(zip(lista, ms)):
        L, e = r.perdida(tuple(p[i] for p in parts), m, T)
        out.append(L)
        ex.update(e)
    return tf.concat(out, axis=0), ex


# ============================================================================ frontera
class Frontera:
    """Fronteras abiertas sin ENTRADA de masa: q_in = h max(0, -u.n) = 0 (n exterior).
    El lahar es supercrítico: por una salida no se impone nada; por una entrada, el estado exterior (seco).
    Puntos NUEVOS en cada paso (N_BC/4 por lado, t en [0, Tmax]); antes eran 80 000 fijos: misma integral."""

    def __init__(self, topo):
        c = self.cfg = topo.cfg
        self.topo, self.n = topo, c.N_BC // 4
        self.nombres = ["BC"]
        n = self.n
        self.NX = _c32(np.r_[np.zeros(2 * n), -np.ones(n), np.ones(n)])
        self.NY = _c32(np.r_[np.ones(n), -np.ones(n), np.zeros(2 * n)])
        self.q_scale = c.h_scale * c.u_scale

    def muestrear(self, T):
        tp, n = self.topo, self.n
        xs = tf.random.uniform((2 * n, 1), tp.x_min, tp.x_max)          # lados N y S
        ys = tf.random.uniform((2 * n, 1), tp.y_min, tp.y_max)          # lados O y E
        x = tf.concat([xs, tf.fill((n, 1), tp.x_min), tf.fill((n, 1), tp.x_max)], axis=0)
        y = tf.concat([tf.fill((n, 1), tp.y_max), tf.fill((n, 1), tp.y_min), ys], axis=0)
        return dict(x=x, y=y, t=tf.random.uniform((4 * n, 1), 0.0, self.cfg.Tmax))

    def perdida(self, F, m, T):
        h, u, v = F[:3]
        q = h * tf.nn.relu(-(u * self.NX + v * self.NY)) / self.q_scale
        return tf.reshape(tf.reduce_sum(tf.reduce_mean(tf.reshape(tf.square(q), (4, self.n)), axis=1)), (1,)), {}


# ============================================================================ conservación integral
class Volumen:
    """Forma integral de la ecuación de masa en tres escalas: dominio, discos y bloques.

        V_R(t) + int_0^t Q_R dt = V_R(0)        V_R = int_R h dA,   Q_R = oint_dR h (u.n) ds

    - vol_total : R = dominio, salida por los 4 bordes.
    - cv_masa   : discos de radio CV_RADII alrededor del cráter (máscara suave de una celda).
    - cv_bloques: partición del dominio en bloques CVB_DX x CVB_DY; caras internas compartidas (matriz de
                  incidencia +1/-1). La pérdida SUMA los bloques: mover f V0 de un bloque a otro cuesta ~2 f^2.
    Volúmenes en NTV instantes con jitter en [0, T] + NTV_EARLY geométricos en el arranque; caudales en una
    grilla más fina (+ N_FLUX_T instantes logarítmicos) e integrados con el trapecio.
    Cada término con lambda = 0 no se calcula.

    Cuadratura (CUAD_ALEATORIA):
    - False (hasta el paso 8): centros FIJOS de celdas de VOL_DX y puntos de caudal fijos. La red puede aprender
      dónde se mide: en paso8_logtime h en los nodos era 1.5 veces el promedio de su celda y la grilla fija veía
      V ~ V0 cuando en una grilla de 25 m quedaba 0.65 V0.
    - True (paso 9): en cada paso, cada instante y cada celda, un punto al azar dentro de la celda; cada punto de
      caudal se mueve al azar dentro de su tramo (bordes y caras) o de su arco (discos). Estimador sin sesgo que
      la red no puede aprender. Se integra h - h0 en los MISMOS puntos (V(t) - V(0)), así el error de muestreo
      de la condición inicial no entra: reposo da 0 exacto. Discos con indicador r < R (sin máscara suave).

    Con la cola de la fuente (FUENTE_PULSO < 1, paso 15) entra masa en el anillo durante [0, Tmax]: la referencia de cada
    región pasa de V_R(0) a V_R(0) G(t) (V_R(0) = int_R h_total dA, G = fracción inyectada hasta t) y, con la cuadratura
    al azar, se integra h - h_fuente(t) en los mismos puntos: una fuente que acumula en el lugar sin moverse da 0 exacto.

    Fuente por cauces (etapa 2): la mancha de cada cabecera (sigma ~150 m) es más chica que una celda de VOL_DX, y un punto
    al azar por celda la mediría con un error del orden de su volumen. Por eso, en la vecindad de cada cabecera (radio
    4 sigma) los puntos de las celdas no cuentan y la integral se hace con una subcuadratura densa (ND_R x ND_A puntos
    estratificados en área, nuevos en cada paso); las referencias V(0), discos y bloques son integrales exactas de h_total.

    Base de transporte (paso 18): se integra h - h_b en los puntos de volumen y h u.n - q_b.n en los de caudal (h_b, q_b: la base,
    lo inyectado bajando por los cauces) y las referencias pasan a 0. La base cumple h_b,t + div q_b = tasa exacto, así que la
    restricción vale lo mismo que antes, pero la base da 0 EXACTO (sin ruido de cuadratura) en vez de la masa quieta."""

    def __init__(self, topo, fuente, lambdas, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.fuente = topo, fuente
        self.base = getattr(fuente, "base", None)
        self.aleatoria = bool(c.CUAD_ALEATORIA)
        self.nombres = ["vol_total", "cv_masa", "cv_bloques"]
        self.on = {k: lambdas[k] > 0 for k in self.nombres}
        x0, x1, y0, y1, Lx, Ly = topo.x_min, topo.x_max, topo.y_min, topo.y_max, topo.Lx, topo.Ly
        self.nxv, self.nyv = nxv, nyv = max(50, int(round(Lx / c.VOL_DX))), max(20, int(round(Ly / c.VOL_DX)))
        self.nt = c.NTV + c.NTV_EARLY
        self.nf = self.nt + c.N_FLUX_T
        self.dxv, self.dyv = dxv, dyv = Lx / nxv, Ly / nyv
        self.dA = dxv * dyv
        xv = x0 + (np.arange(nxv) + 0.5) * dxv
        yv = y0 + (np.arange(nyv) + 0.5) * dyv
        XVg, YVg = np.meshgrid(xv, yv)
        self.XV, self.YV = _c32(XVg), _c32(YVg)
        self.npv = nxv * nyv
        h0 = np.asarray(fuente.h_total(self.XV, self.YV)).ravel()      # todo lo que entrega la fuente (= h0 sin cola)
        self.V0 = float(h0.sum() * self.dA)
        self.densa = fuente.tipo == "cauces"
        self.npv_tot = self.npv
        if self.densa:
            if not self.aleatoria:
                raise ValueError("FUENTE_FORMA = 'cauces' necesita CUAD_ALEATORIA = True")
            self.ND_R, self.ND_A = 6, 12                             # anillos de igual área x sectores, por cabecera
            cab = np.array([(x_, y_) for x_, y_, _ in fuente.CAB.values()])
            self.HX, self.HY = (tf.constant(cab[None, :, k, None, None].astype(np.float32)) for k in range(2))
            self.NH = len(cab)
            self.npd = self.NH * self.ND_R * self.ND_A
            self.npv_tot = self.npv + self.npd
            self.dA_d = float(np.pi * fuente.R_VEC ** 2 / (self.ND_R * self.ND_A))
            fx_, fy_, fw_ = fuente.puntos_np()                         # integrales exactas de h_total
            self.V0 = float((fw_ * topo.dentro(fx_, fy_)).sum())
        # frontera: S, N, O, E con normal exterior y largo
        bx = np.r_[xv, xv, np.full(nyv, x0), np.full(nyv, x1)]
        by = np.r_[np.full(nxv, y0), np.full(nxv, y1), yv, yv]
        bnx = np.r_[np.zeros(2 * nxv), -np.ones(nyv), np.ones(nyv)]
        bny = np.r_[-np.ones(nxv), np.ones(nxv), np.zeros(2 * nyv)]
        bds = np.r_[np.full(2 * nxv, dxv), np.full(2 * nyv, dyv)]
        self.npb = bx.size
        self.borde = dict(x=bx, y=by, nx=bnx, ny=bny, ds=bds)
        px, py, pnx, pny, pds = [bx], [by], [bnx], [bny], [bds]
        # discos
        self.K = len(c.CV_RADII)
        self.npc = 0
        if self.on["cv_masa"]:
            r_lo, r_hi = c.SRC_R_OUT + 5.0 * c.SRC_EDGE_M, min(-x0, x1, -y0, y1)
            assert all(r_lo <= R < r_hi for R in c.CV_RADII), f"CV_RADII debe estar entre {r_lo:.0f} y {r_hi:.0f} m"
            th = self._th = np.linspace(0.0, 2.0 * np.pi, c.CV_NPTS, endpoint=False)
            cx = np.concatenate([R * np.sin(th) for R in c.CV_RADII])
            cy = np.concatenate([R * np.cos(th) for R in c.CV_RADII])
            px.append(cx); py.append(cy); pnx.append(cx / np.hypot(cx, cy)); pny.append(cy / np.hypot(cx, cy))
            pds.append(np.repeat(2.0 * np.pi * np.asarray(c.CV_RADII) / c.CV_NPTS, c.CV_NPTS))
            self.npc = cx.size
            rv = np.hypot(XVg, YVg).reshape(-1, 1)
            mask = np.clip((np.asarray(c.CV_RADII)[None, :] - rv) / np.sqrt(self.dA) + 0.5, 0.0, 1.0)
            self.CV_MASK = tf.constant(mask.astype(np.float32))
            self.CV_V0 = tf.constant((h0 @ mask * self.dA).astype(np.float32))
            if self.densa:
                self.CV_V0 = tf.constant(np.array([(fw_ * (np.hypot(fx_, fy_) < R)).sum() for R in c.CV_RADII], np.float32))
        # bloques
        self.npi = 0
        if self.on["cv_bloques"]:
            P = particion(topo, c.CVB_DX, c.CVB_DY, c.CVB_DS, self.borde)
            self.part = P
            self.NB = P["nb"]
            px.append(P["x"]); py.append(P["y"]); pnx.append(P["nx"]); pny.append(P["ny"]); pds.append(P["ds"])
            self.npi = P["x"].size
            M = P["mask"](XVg.ravel(), YVg.ravel())
            self.CVB_MASK = tf.constant(M.astype(np.float32))
            self.CVB_V0 = tf.constant((h0 @ M * self.dA).astype(np.float32))
            if self.densa:
                self.CVB_V0 = tf.constant(np.bincount(P["blk"](fx_, fy_), weights=fw_, minlength=self.NB).astype(np.float32))
            self.CVB_DT = tf.constant(P["D"].T.astype(np.float32))          # (internos + borde, NB)
        self.nq = self.npb + self.npc + self.npi
        self.QX, self.QY = _c32(np.concatenate(px)), _c32(np.concatenate(py))
        self.QW = _c32(np.concatenate(pnx)), _c32(np.concatenate(pny)), _c32(np.concatenate(pds))
        if self.aleatoria:
            self._preparar_aleatoria(*(np.concatenate(a) for a in (px, py, pnx, pny, pds)))
        if verbose:
            if self.densa:
                print(f"Conservación con la fuente por cauces: {self.npd} puntos densos por instante a < {fuente.R_VEC:.0f} m de "
                      f"las cabeceras ({self.ND_R} x {self.ND_A} por cabecera); V0, discos y bloques con integrales exactas")
            print(f"Conservación: {nxv} x {nyv} celdas de {dxv:.0f} m | V0 = {self.V0:.3e} m3 "
                  f"(fuente {fuente.VOLUMEN:.3e}, {100 * (self.V0 / fuente.VOLUMEN - 1):+.2f} %) | "
                  f"{self.nt} instantes de volumen, {self.nf} de caudal | "
                  f"{self.nt * self.npv + self.nf * self.nq:,} puntos por paso".replace(",", " ")
                  + (" | cuadratura ALEATORIA (un punto al azar por celda y tramo en cada paso)" if self.aleatoria
                     else " | cuadratura fija"))
            if self.on["cv_masa"]:
                print("  discos: " + " | ".join(f"R = {R:.0f} m: {v / self.V0:.4f} V0" for R, v in zip(c.CV_RADII, np.asarray(self.CV_V0))))
            if self.on["cv_bloques"]:
                print(f"  bloques: {P['nbx']} x {P['nby']} de {c.CVB_DX / 1e3:.1f} x {c.CVB_DY / 1e3:.1f} km | "
                      f"{self.npi} puntos en caras internas | suma V_b(0) = {np.asarray(self.CVB_V0).sum() / self.V0:.4f} V0")

    def _preparar_aleatoria(self, px, py, pnx, pny, pds):
        """Tramo de cada punto de caudal (bordes y caras: tangente x largo; discos: arco) y verificación de que
        ninguna celda ni tramo cruce el borde de un bloque: si cruzara, un punto sorteado podría caer en otro
        bloque y la máscara y la matriz de incidencia de cv_bloques dejarían de valer."""
        c = self.cfg
        sx, sy = -pny * pds, pnx * pds
        if self.npc:
            a, b = self.npb, self.npb + self.npc
            sx[a:b], sy[a:b] = 0.0, 0.0
            self.C_TH = tf.constant(np.tile(self._th, self.K)[None, :].astype(np.float32))           # (1, npc)
            self.C_R = tf.constant(np.repeat(np.asarray(c.CV_RADII, float), c.CV_NPTS)[None, :].astype(np.float32))
            self.C_DTH = float(2.0 * np.pi / c.CV_NPTS)
            self.CV_R = tf.constant(np.asarray(c.CV_RADII, np.float32))
        self.Q_SX = tf.constant(sx[None, :].astype(np.float32))                                  # (1, nq)
        self.Q_SY = tf.constant(sy[None, :].astype(np.float32))
        if not self.on["cv_bloques"]:
            return
        blk = self.part["blk"]
        xc, yc = np.asarray(self.XV).ravel(), np.asarray(self.YV).ravel()
        b0 = blk(xc, yc)
        malas = sum(int((blk(xc + ex * self.dxv, yc + ey * self.dyv) != b0).sum())
                    for ex in (-0.499, 0.499) for ey in (-0.499, 0.499))
        rec = np.r_[np.arange(self.npb), np.arange(self.npb + self.npc, self.nq)]           # bordes y caras
        for d in (-1.0, 1.0):                                                                # a cada lado del tramo
            xa, ya = px[rec] + d * pnx[rec], py[rec] + d * pny[rec]
            malas += sum(int((blk(xa + s * sx[rec], ya + s * sy[rec]) != blk(xa, ya)).sum()) for s in (-0.499, 0.499))
        if malas:
            raise ValueError(f"CUAD_ALEATORIA: {malas} celdas o tramos de caudal cruzan el borde de un bloque. Usa VOL_DX "
                             f"y CVB_DS que dividan a CVB_DX y CVB_DY (ahora celda {self.dxv:.0f} x {self.dyv:.0f} m, "
                             f"CVB_DS {c.CVB_DS:.0f} m, bloques {c.CVB_DX:.0f} x {c.CVB_DY:.0f} m)")

    def tiempos(self, T):
        """(instantes de volumen (nt,), grilla fina de caudales (nf,), posición de cada instante de volumen en ella)."""
        c = self.cfg
        base = tf.linspace(0.0, T, c.NTV)
        jit = tf.random.uniform((c.NTV,), -0.5, 0.5) * (T / (c.NTV - 1))
        t_u = tf.clip_by_value(base + tf.concat([[0.0], jit[1:]], axis=0), 0.0, T)          # t = 0 sin jitter
        lg = tf.linspace(float(np.log(0.01)), 0.0, c.NTV_EARLY) + tf.random.uniform((c.NTV_EARLY,), -0.1, 0.1)
        t_e = tf.clip_by_value(tf.minimum(T, c.T_VOL_EARLY) * tf.exp(lg), 0.0, T)
        ts = tf.sort(tf.concat([t_u, t_e], axis=0))
        tau = (tf.range(c.N_FLUX_T, dtype=tf.float32) + tf.random.uniform((c.N_FLUX_T,), 0.05, 0.95)) / c.N_FLUX_T
        t_f = c.T_LOG0 * tf.math.expm1(tau * tf.math.log1p(T / c.T_LOG0))
        tfa = tf.sort(tf.concat([ts, t_f], axis=0))
        return ts, tfa, tf.searchsorted(tfa, ts, side="left")

    def muestrear(self, T):
        ts, tfa, ic = self.tiempos(T)
        nt, nf = self.nt, self.nf
        t = tf.concat([_rep(ts, self.npv_tot, nt), _rep(tfa, self.nq, nf)], axis=0)
        if not self.aleatoria:
            x = tf.concat([tf.tile(self.XV, [nt, 1]), tf.tile(self.QX, [nf, 1])], axis=0)
            y = tf.concat([tf.tile(self.YV, [nt, 1]), tf.tile(self.QY, [nf, 1])], axis=0)
            return dict(x=x, y=y, t=t, ts=ts, tfa=tfa, ic=ic)
        # volumen: un punto al azar dentro de cada celda, distinto en cada instante
        xv = tf.tile(self.XV, [nt, 1]) + tf.random.uniform((nt * self.npv, 1), -0.5, 0.5) * self.dxv
        yv = tf.tile(self.YV, [nt, 1]) + tf.random.uniform((nt * self.npv, 1), -0.5, 0.5) * self.dyv
        # caudal: cada punto en un lugar al azar de su tramo, distinto en cada instante. (nf, nq)
        s = tf.random.uniform((nf, self.nq), -0.5, 0.5)
        xq = tf.transpose(self.QX) + s * self.Q_SX
        yq = tf.transpose(self.QY) + s * self.Q_SY
        nxq = tf.tile(tf.transpose(self.QW[0]), [nf, 1])
        nyq = tf.tile(tf.transpose(self.QW[1]), [nf, 1])
        if self.npc:                                    # discos: el ángulo se mueve dentro de su arco
            a, b = self.npb, self.npb + self.npc
            th = self.C_TH + s[:, a:b] * self.C_DTH
            sn, cs = tf.sin(th), tf.cos(th)
            xq = tf.concat([xq[:, :a], self.C_R * sn, xq[:, b:]], axis=1)
            yq = tf.concat([yq[:, :a], self.C_R * cs, yq[:, b:]], axis=1)
            nxq = tf.concat([nxq[:, :a], sn, nxq[:, b:]], axis=1)
            nyq = tf.concat([nyq[:, :a], cs, nyq[:, b:]], axis=1)
        col = lambda a_: tf.reshape(a_, (-1, 1))
        F = self.fuente
        extra = {}
        if self.densa:
            # vecindad de cada cabecera: puntos estratificados en área (anillos de igual área x sectores), nuevos en cada
            # paso; los puntos de las celdas que caen ahí no cuentan (peso 0)
            sh = (nt, self.NH, self.ND_R, self.ND_A)
            ir = tf.range(self.ND_R, dtype=tf.float32)[None, None, :, None]
            ja = tf.range(self.ND_A, dtype=tf.float32)[None, None, None, :]
            rr = F.R_VEC * tf.sqrt((ir + tf.random.uniform(sh)) / self.ND_R)
            th = 2.0 * np.pi * (ja + tf.random.uniform(sh)) / self.ND_A
            xd = tf.reshape(self.HX + rr * tf.cos(th), (nt, self.npd))
            yd = tf.reshape(self.HY + rr * tf.sin(th), (nt, self.npd))
            wc = self.dA * (1.0 - tf.reshape(F.vecindad(xv, yv), (nt, self.npv)))
            extra["wv"] = tf.concat([wc, tf.fill((nt, self.npd), self.dA_d)], axis=1)          # (nt, npv + npd)
            xv = col(tf.concat([tf.reshape(xv, (nt, self.npv)), xd], axis=1))
            yv = col(tf.concat([tf.reshape(yv, (nt, self.npv)), yd], axis=1))
            if self.on["cv_bloques"]:
                P = self.part
                bx = tf.clip_by_value(tf.floor((xd - self.topo.x_min) / self.cfg.CVB_DX), 0.0, P["nbx"] - 1.0)
                by = tf.clip_by_value(tf.floor((yd - self.topo.y_min) / self.cfg.CVB_DY), 0.0, P["nby"] - 1.0)
                extra["blk_d"] = tf.one_hot(tf.cast(by * P["nbx"] + bx, tf.int32), self.NB)       # (nt, npd, NB)
        if self.base is not None:                       # paso 18: la base (h_b) y su caudal normal (q_b.n) en los mismos puntos
            h_ref = self.base.campos(xv, yv, t[:nt * self.npv_tot])[0]
            _, qbx, qby = self.base.campos(col(xq), col(yq), t[nt * self.npv_tot:])
            extra["qbn"] = qbx * col(nxq) + qby * col(nyq)
        else:
            h_ref = F.h_fuente(xv, yv, t[:nt * self.npv_tot]) if F.cola else F.h0(xv, yv)   # lo inyectado hasta t en cada punto
        m = dict(x=tf.concat([xv, col(xq)], axis=0), y=tf.concat([yv, col(yq)], axis=0), t=t, ts=ts, tfa=tfa, ic=ic,
                 h0=h_ref, nx=col(nxq), ny=col(nyq), **extra)
        if self.on["cv_masa"]:
            m["r"] = tf.sqrt(xv ** 2 + yv ** 2)
        return m

    def balances(self, h, u, v, tfa, ic, nt, m=None):
        """Volúmenes y volumen salido acumulado en los instantes de control. h, u, v: grilla (nt*npv) + caudal (nf*nq).
        m: lo que devolvió muestrear() con CUAD_ALEATORIA (h0 y radio en los puntos de volumen, normales en los de
        caudal). Con m los volúmenes son V(0) + sum (h - h0) dA en los mismos puntos.
        Con la cola de la fuente, h0 es h_fuente(t) y la referencia de cada región es V(0) G(t) (en out["ref"])."""
        densa = self.densa and m is not None
        npv = self.npv_tot if densa else self.npv
        nv = nt * npv
        nf = int(tfa.shape[0])
        H = tf.reshape(tf.nn.relu(h[:nv]), (nt, npv))
        nx_, ny_, ds_ = self.QW
        if m is None:
            nx_, ny_ = tf.tile(nx_, [nf, 1]), tf.tile(ny_, [nf, 1])
        else:
            nx_, ny_ = m["nx"], m["ny"]
            H = H - tf.reshape(m["h0"], (nt, npv))
        if densa:
            HW = H * m["wv"]                                                     # volumen de cada punto (celdas y denso)
        qn = tf.nn.relu(h[nv:]) * (u[nv:] * nx_ + v[nv:] * ny_)
        if m is not None and "qbn" in m:
            qn = qn - m["qbn"]                                                   # paso 18: caudal relativo a la base
        q = qn * tf.tile(ds_, [nf, 1])
        Q = tf.reshape(q, (nf, self.nq))
        dtf = tfa[1:] - tfa[:-1]

        def cum(qq):
            w = tf.reshape(dtf, [-1] + [1] * (len(qq.shape) - 1))
            return tf.gather(tf.concat([tf.zeros_like(qq[:1]), tf.cumsum(0.5 * (qq[1:] + qq[:-1]) * w, axis=0)], 0), ic)
        V = tf.reduce_sum(HW, axis=1) if densa else tf.reduce_sum(H, axis=1) * self.dA
        if self.fuente.cola or (m is not None and "qbn" in m):
            if m is not None and "qbn" in m:
                G = tf.zeros((nt,))                 # paso 18: todo es relativo a la base (que cumple el balance exacto)
            else:
                G = self.fuente.G(tf.gather(tfa, ic))                                   # (nt,) fracción inyectada
            ref = dict(V=self.V0 * G, Vk=self.CV_V0[None, :] * G[:, None] if self.on["cv_masa"] else None,
                       Vb=self.CVB_V0[None, :] * G[:, None] if self.on["cv_bloques"] else None)
        else:
            ref = dict(V=self.V0, Vk=self.CV_V0[None, :] if self.on["cv_masa"] else None,
                       Vb=self.CVB_V0[None, :] if self.on["cv_bloques"] else None)
        out = dict(V=V if m is None else V + ref["V"], sal=cum(tf.reduce_sum(Q[:, :self.npb], axis=1)), ref=ref)
        if self.on["cv_masa"]:
            Qk = tf.reduce_sum(tf.reshape(Q[:, self.npb:self.npb + self.npc], (nf, self.K, self.cfg.CV_NPTS)), axis=2)
            if m is None:
                Vk = tf.matmul(H, self.CV_MASK) * self.dA
            elif densa:
                dentro = tf.cast(tf.reshape(m["r"], (nt, npv, 1)) < self.CV_R, tf.float32)
                Vk = tf.einsum("tp,tpk->tk", HW, dentro) + ref["Vk"]
            else:
                dentro = tf.cast(tf.reshape(m["r"], (nt, self.npv, 1)) < self.CV_R, tf.float32)
                Vk = tf.einsum("tp,tpk->tk", H, dentro) * self.dA + ref["Vk"]
            out["Vk"], out["salk"] = Vk, cum(Qk)
        if self.on["cv_bloques"]:
            Qb = tf.matmul(tf.concat([Q[:, self.npb + self.npc:], Q[:, :self.npb]], axis=1), self.CVB_DT)
            if densa:
                Vb = tf.matmul(HW[:, :self.npv], self.CVB_MASK) + tf.einsum("tp,tpb->tb", HW[:, self.npv:], m["blk_d"])
            else:
                Vb = tf.matmul(H, self.CVB_MASK) * self.dA
            out["Vb"], out["salb"] = (Vb if m is None else Vb + ref["Vb"]), cum(Qb)
        return out

    def perdida(self, F, m, T):
        b = self.balances(F[0], F[1], F[2], m["tfa"], m["ic"], self.nt, m if self.aleatoria else None)
        z = tf.constant(0.0)
        r = b["ref"]
        L_tot = tf.reduce_mean(tf.square((b["V"] + b["sal"] - r["V"]) / self.V0)) if self.on["vol_total"] else z
        L_cv = (tf.reduce_mean(tf.square((b["Vk"] + b["salk"] - r["Vk"]) / self.V0))
                if self.on["cv_masa"] else z)
        L_cvb = (tf.reduce_mean(tf.reduce_sum(tf.square((b["Vb"] + b["salb"] - r["Vb"]) / self.V0), axis=1))
                 if self.on["cv_bloques"] else z)
        return tf.stack([L_tot, L_cv, L_cvb]), {}


def particion(topo, DX, DY, DS, borde):
    """Bloques DX x DY que teselan el dominio: puntos de las caras internas (normal +x o +y) y matriz de incidencia
    D (bloques x [caras internas, puntos del borde]): +1 si el caudal positivo SALE del bloque, -1 si entra."""
    nbx, nby = int(round(topo.Lx / DX)), int(round(topo.Ly / DY))
    if abs(nbx * DX - topo.Lx) > 1.0 or abs(nby * DY - topo.Ly) > 1.0:
        raise ValueError(f"Los bloques de {DX:.0f} x {DY:.0f} m no teselan el dominio de {topo.Lx:.0f} x {topo.Ly:.0f} m")
    nb = nbx * nby

    def blk(x, y):
        ix = np.clip(np.floor((np.asarray(x) - topo.x_min) / DX).astype(int), 0, nbx - 1)
        iy = np.clip(np.floor((np.asarray(y) - topo.y_min) / DY).astype(int), 0, nby - 1)
        return iy * nbx + ix
    px, py, pnx, pny, lo, hi = [], [], [], [], [], []
    ns_y, ns_x = int(round(topo.Ly / DS)), int(round(topo.Lx / DS))
    for k in range(1, nbx):
        xf = topo.x_min + k * DX
        ys = topo.y_min + (np.arange(ns_y) + 0.5) * (topo.Ly / ns_y)
        px.append(np.full(ns_y, xf)); py.append(ys); pnx.append(np.ones(ns_y)); pny.append(np.zeros(ns_y))
        lo.append(blk(np.full(ns_y, xf - 1.0), ys)); hi.append(blk(np.full(ns_y, xf + 1.0), ys))
    for k in range(1, nby):
        yf = topo.y_min + k * DY
        xs = topo.x_min + (np.arange(ns_x) + 0.5) * (topo.Lx / ns_x)
        px.append(xs); py.append(np.full(ns_x, yf)); pnx.append(np.zeros(ns_x)); pny.append(np.ones(ns_x))
        lo.append(blk(xs, np.full(ns_x, yf - 1.0))); hi.append(blk(xs, np.full(ns_x, yf + 1.0)))
    cat = lambda a: np.concatenate(a) if a else np.zeros(0)
    px, py, pnx, pny, lo, hi = (cat(a) for a in (px, py, pnx, pny, lo, hi))
    npi = px.size
    ds = np.where(pnx > 0, topo.Ly / max(ns_y, 1), topo.Lx / max(ns_x, 1))
    D = np.zeros((nb, npi + borde["x"].size))
    D[lo.astype(int), np.arange(npi)] += 1.0
    D[hi.astype(int), np.arange(npi)] -= 1.0
    xin = np.clip(borde["x"], topo.x_min + 1.0, topo.x_max - 1.0)
    yin = np.clip(borde["y"], topo.y_min + 1.0, topo.y_max - 1.0)
    D[blk(xin, yin), npi + np.arange(borde["x"].size)] += 1.0                         # borde: siempre sale
    return dict(nbx=nbx, nby=nby, nb=nb, x=px, y=py, nx=pnx, ny=pny, ds=ds, D=D, blk=blk,
                mask=lambda x, y: np.eye(nb)[blk(x, y)],
                cx=topo.x_min + (np.arange(nb) % nbx + 0.5) * DX, cy=topo.y_min + (np.arange(nb) // nbx + 0.5) * DY)


# ============================================================================ conservación en volúmenes al azar
class ControlAleatorio:
    """Ecuación de masa en forma integral en CVA_N volúmenes de control NUEVOS en cada paso (paso 12):
        E_k = [ V_k(t2) - V_k(t1) + int_t1^t2 contorno h (u . n) ds dt ] / V0,      L = CVA_ESCALA media_k E_k^2
    cada uno un cuadrado de lado L_k (log-uniforme en CVA_L) y una ventana [t1, t2] de largo tau_k (log-uniforme en
    CVA_TAU, a lo más T_cur). Si la red cumpliera h_t + div(h u) = 0 en todas partes, E_k = 0 para TODO volumen (teorema
    de la divergencia); E_k es la masa creada adentro durante la ventana.

    Por qué: el residuo cuadrático medio de la EDP de masa no ve un sesgo chico que se acumula en el tiempo, y los
    controles fijos (dominio, discos, bloques) solo ven las escalas y los lugares que miden: cada paso movió la
    trampa a donde no se medía (cuadratura fija -> dentro de 5.5 km -> dentro de 2.2 km). Con posición, tamaño y
    ventana al azar no hay escala ni lugar sin medir. Es una estimación Monte Carlo de una norma débil del residuo
    de masa: castiga la integral del residuo sobre regiones, que es la masa creada, y no su valor punto a punto.

    Cuadratura (sin sesgo): el volumen con un punto al azar en cada una de CVA_NS x CVA_NS subceldas, los MISMOS
    puntos en t1 y t2 (en reposo E = 0 exacto); el contorno con un punto al azar en cada uno de CVA_NF tramos por
    cara, en CVA_NT instantes estratificados de [t1, t2]. Una fracción CVA_MOJADO de los volúmenes se centra en
    puntos (x, y, t) del estrato mojado (donde hay lahar); el resto, uniforme en el dominio y en [0, T_cur].
    Rangos por defecto (lado 250-1100 m, ventana 60-1200 s): con volúmenes de 2.2 km y ventanas de hasta 9000 s, 36
    puntos de volumen y 8 instantes de contorno no alcanzan y un transporte honesto daba |E| de hasta 0.2 V0. Con
    estos rangos el transporte honesto da L ~1e3 veces menos que las redes de los pasos 9 y 11. Desde 2.2 km mandan
    los bloques fijos de cv_bloques.
    Con la cola de la fuente (paso 15) la masa que entra en la ventana no es creada: se resta
    int_Omega h_total dA [G(t2) - G(t1)], con los mismos puntos del volumen.
    Base de transporte (paso 18): E_k con h - h_b y h u - q_b en los mismos puntos (sin el término de la fuente, que ya está en la
    base): la base da E_k = 0 exacto."""

    def __init__(self, topo, fuente, lambdas, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.fuente = topo, fuente
        self.base = getattr(fuente, "base", None)
        self.nombres = ["cv_aleatorio"]
        self.on = lambdas.get("cv_aleatorio", 0.0) > 0
        self.pool = None                                   # Contexto le pasa muestreo.WET_POOL
        self.K, self.ns, self.nf, self.ntf = int(c.CVA_N), int(c.CVA_NS), int(c.CVA_NF), int(c.CVA_NT)
        self.lmin, self.lmax = (float(v) for v in c.CVA_L)
        if not (0 < self.lmin <= self.lmax < min(topo.Lx, topo.Ly)):
            raise ValueError(f"CVA_L = {c.CVA_L}: tiene que ser 0 < mín <= máx < lado del dominio")
        self.V0 = float(fuente.VOLUMEN)
        k_m = int(round(c.CVA_MOJADO * self.K))
        self.k_m = k_m
        # tramos del contorno: s en (-0.5, 0.5) a lo largo de cada cara; normales exteriores S, E, N, O
        self.npv = self.K * self.ns ** 2
        self.npf = self.K * self.ntf * 4 * self.nf
        if verbose:
            print(f"Control aleatorio: {self.K} volúmenes por paso, lado {self.lmin:.0f}-{self.lmax:.0f} m, ventana "
                  f"{c.CVA_TAU[0]:.0f}-{c.CVA_TAU[1]:.0f} s, {100 * c.CVA_MOJADO:.0f} % centrados en el lahar | "
                  f"{2 * self.npv + self.npf:,} puntos por paso".replace(",", " ") + ("" if self.on else " (apagado: lambda = 0)"))

    def _cuadrados(self, T):
        """Centro (K,), lado (K,), t1 y tau (K,) de este paso."""
        c, tp, K = self.cfg, self.topo, self.K
        L = self.lmin * tf.exp(tf.random.uniform((K,)) * float(np.log(self.lmax / self.lmin)))
        tau_min = tf.minimum(float(c.CVA_TAU[0]), T)
        tau_max = tf.minimum(float(c.CVA_TAU[1]), T)
        tau = tau_min * tf.exp(tf.random.uniform((K,)) * tf.math.log(tf.maximum(tau_max / tau_min, 1.0)))
        # posiciones: k_m del estrato mojado (si hay pool), el resto uniforme; luego se ajustan para caber
        cx = tf.random.uniform((K,), tp.x_min, tp.x_max)
        cy = tf.random.uniform((K,), tp.y_min, tp.y_max)
        t1 = tf.random.uniform((K,)) * (T - tau)
        if self.pool is not None and self.k_m > 0:
            P = tf.gather(self.pool, tf.random.uniform((self.k_m,), 0, int(self.pool.shape[0]), dtype=tf.int32))
            cx = tf.concat([P[:, 0], cx[self.k_m:]], 0)
            cy = tf.concat([P[:, 1], cy[self.k_m:]], 0)
            tm = tf.clip_by_value(P[:, 2] - tau[:self.k_m] * tf.random.uniform((self.k_m,)), 0.0, T)
            t1 = tf.concat([tm, t1[self.k_m:]], 0)
        cx = tf.clip_by_value(cx, tp.x_min + 0.5 * L, tp.x_max - 0.5 * L)
        cy = tf.clip_by_value(cy, tp.y_min + 0.5 * L, tp.y_max - 0.5 * L)
        t1 = tf.clip_by_value(t1, 0.0, tf.maximum(T - tau, 0.0))
        return cx, cy, L, t1, tau

    def muestrear(self, T):
        K, ns, nf, nt = self.K, self.ns, self.nf, self.ntf
        cx, cy, L, t1, tau = self._cuadrados(T)
        col = lambda a: tf.reshape(a, (-1, 1))
        # volumen: (K, ns, ns), mismos puntos en t1 y t2
        i = tf.range(ns, dtype=tf.float32)
        gx = (i[None, :, None] + tf.random.uniform((K, ns, ns))) / ns - 0.5
        gy = (i[None, None, :] + tf.random.uniform((K, ns, ns))) / ns - 0.5
        xv = cx[:, None, None] + gx * L[:, None, None]
        yv = cy[:, None, None] + gy * L[:, None, None]
        t1v = tf.broadcast_to(t1[:, None, None], (K, ns, ns))
        t2v = tf.broadcast_to((t1 + tau)[:, None, None], (K, ns, ns))
        # contorno: (K, nt, 4, nf). Caras S, E, N, O; s en cada tramo
        j = tf.range(nf, dtype=tf.float32)
        s = (j[None, None, None, :] + tf.random.uniform((K, nt, 4, nf))) / nf - 0.5
        h_ = 0.5 * L[:, None, None, None]
        Lb = L[:, None, None, None]
        cara = lambda a, b, cc, d: tf.stack([a, b, cc, d], axis=2)             # (K, nt, 4, nf)
        sx, sy = s[:, :, 0, :] * Lb[:, :, 0, :], s[:, :, 1, :] * Lb[:, :, 0, :]
        sz, sw = s[:, :, 2, :] * Lb[:, :, 0, :], s[:, :, 3, :] * Lb[:, :, 0, :]
        hb = h_[:, :, 0, :] + 0.0 * sx
        xf = cx[:, None, None, None] + cara(sx, hb, -sz, -hb)
        yf = cy[:, None, None, None] + cara(-hb, sy, hb, -sw)
        k_ = tf.range(nt, dtype=tf.float32)
        tf_ = t1[:, None] + tau[:, None] * (k_[None, :] + tf.random.uniform((K, nt))) / nt      # (K, nt)
        tf4 = tf.broadcast_to(tf_[:, :, None, None], (K, nt, 4, nf))
        m = dict(x=tf.concat([col(xv), col(xv), col(xf)], 0), y=tf.concat([col(yv), col(yv), col(yf)], 0),
                 t=tf.concat([col(t1v), col(t2v), col(tf4)], 0), L=L, tau=tau)
        if self.base is not None:                                              # paso 18: la base en los mismos puntos
            nv = K * ns * ns
            m["hb"] = self.base.campos(m["x"][:2 * nv], m["y"][:2 * nv], m["t"][:2 * nv])[0]
            _, qbx, qby = self.base.campos(m["x"][2 * nv:], m["y"][2 * nv:], m["t"][2 * nv:])
            nx = tf.constant([0.0, 1.0, 0.0, -1.0])[None, None, :, None]
            ny = tf.constant([-1.0, 0.0, 1.0, 0.0])[None, None, :, None]
            m["qbn"] = tf.reshape(qbx, (K, nt, 4, nf)) * nx + tf.reshape(qby, (K, nt, 4, nf)) * ny
        elif self.fuente.cola:                                                 # masa inyectada en la ventana (K,)
            ht = tf.reshape(self.fuente.h_total(col(xv), col(yv)), (K, ns * ns))
            m["fuente"] = tf.reduce_sum(ht, axis=1) * tf.square(L / ns) * (self.fuente.G(t1 + tau) - self.fuente.G(t1))
        return m

    def masa_creada(self, F, m):
        """E_k (K,): masa creada en cada volumen durante su ventana, en V0."""
        K, ns, nf, nt = self.K, self.ns, self.nf, self.ntf
        h, u, v = F[0], F[1], F[2]
        nv = self.npv
        dA = tf.square(m["L"] / ns)                                            # (K,)
        hv = tf.nn.relu(h[:2 * nv])
        if "hb" in m:
            hv = hv - m["hb"]                                                  # paso 18: relativo a la base
        h1 = tf.reshape(hv[:nv], (K, ns * ns))
        h2 = tf.reshape(hv[nv:], (K, ns * ns))
        dV = tf.reduce_sum(h2 - h1, axis=1) * dA
        if "fuente" in m:
            dV = dV - m["fuente"]
        hb = tf.reshape(tf.nn.relu(h[2 * nv:]), (K, nt, 4, nf))
        ub = tf.reshape(u[2 * nv:], (K, nt, 4, nf))
        vb = tf.reshape(v[2 * nv:], (K, nt, 4, nf))
        nx = tf.constant([0.0, 1.0, 0.0, -1.0])[None, None, :, None]            # S, E, N, O exteriores
        ny = tf.constant([-1.0, 0.0, 1.0, 0.0])[None, None, :, None]
        q = hb * (ub * nx + vb * ny)                                           # (K, nt, 4, nf)
        if "qbn" in m:
            q = q - m["qbn"]
        ds = m["L"] / nf
        out = tf.reduce_sum(q, axis=[1, 2, 3]) * ds * m["tau"] / nt
        return (dV + out) / self.V0

    def perdida(self, F, m, T):
        E = self.masa_creada(F, m)
        return tf.reshape(float(self.cfg.CVA_ESCALA) * tf.reduce_mean(tf.square(E)), (1,)), {}


# ============================================================================ velocidad en los cauces
class Velocidad:
    """Restricción de INTERVALO por cauce (cero dentro de [v_min, v_max]):
        L_k = sum_i w_i [relu(v_min - u_s) + relu(|u| - v_max)]^2 / u_scale^2 / (sum_i w_i + 1)
        w_i = stop_gradient(clip((h - H_VEL_GATE)/H_VEL_EDGE, 0, 1)),  u_s = u . t (aguas abajo)
    Puntos del corredor (±RIVER_HALF_WIDTH) en los tramos de VEL_INTERVALS, fuera del anillo; t en [0, T]."""

    def __init__(self, topo, verbose=True):
        c = self.cfg = topo.cfg
        rng = np.random.default_rng(c.VEL_SEED)
        r_min = c.SRC_R_OUT + 2.0 * c.SRC_EDGE_M
        rows, rid, self.rios = [], [], []
        for name, R in topo.RIVERS.items():
            segs = c.VEL_INTERVALS.get(name)
            if not segs:
                continue
            n = c.VEL_POOL_PER_RIVER
            i = rng.integers(0, len(R["xy"]), n)
            xy = R["xy"][i] + rng.uniform(-c.RIVER_HALF_WIDTH, c.RIVER_HALF_WIDTH, n)[:, None] * R["n"][i]
            rr = np.hypot(xy[:, 0], xy[:, 1])
            ok = topo.dentro(xy[:, 0], xy[:, 1]) & (rr >= r_min)
            vmin, vmax = np.full(n, np.nan), np.full(n, np.nan)
            for r0, r1, v0, v1 in segs:
                assert 0.0 <= v0 < v1, f"{name}: intervalo inválido ({v0}, {v1})"
                s = ok & (rr >= r0) & (rr < r1)
                vmin[s], vmax[s] = v0, v1
            keep = np.isfinite(vmin)
            if not keep.any():
                continue
            rid.append(np.full(int(keep.sum()), len(self.rios)))
            self.rios.append(name)
            rows.append(np.c_[xy[keep], R["t"][i[keep]], vmin[keep], vmax[keep]])
            if verbose:
                for r0, r1, v0, v1 in segs:          # velocidad terminal de Voellmy (cota superior, sin Coulomb)
                    cc = R["inside"] & (R["r"] >= max(r0, r_min)) & (R["r"] < r1)
                    if cc.any():
                        S = float(np.nanmedian(np.hypot(*topo.grad_np(R["xy"][cc, 0], R["xy"][cc, 1]))))
                        uT = [np.sqrt(c.xi_voellmy * hh * S) for hh in (1.0, 2.0, 5.0)]
                        print(f"  vel {name:>10}: r {r0 / 1e3:.1f}-{r1 / 1e3:.1f} km -> [{v0:.0f}, {v1:.0f}] m/s | pendiente "
                              f"{S:.3f} | u_T Voellmy h=1/2/5 m: " + "/".join(f"{u:.0f}" for u in uT) + " m/s"
                              + ("   <- u_T < v_min incluso con h = 5 m" if uT[2] < v0 else ""))
        self.nombres = [f"vel_{n}" for n in self.rios]
        self.activa = bool(rows)
        if self.activa:
            self.POOL_NP = np.concatenate(rows).astype(np.float32)          # x, y, tx, ty, v_min, v_max
            self.RID_NP = np.concatenate(rid)
            self.POOL, self.RID = tf.constant(self.POOL_NP), tf.constant(self.RID_NP, tf.int32)
            rv = np.random.default_rng(c.VEL_SEED + 1)
            iv = rv.choice(len(self.POOL_NP), size=min(c.N_VEL, len(self.POOL_NP)), replace=False)
            self.VAL, self.VAL_RID = self.POOL_NP[iv], self.RID_NP[iv]
            self.VAL_T = rv.uniform(0.0, c.Tmax, len(iv)).astype(np.float32)

    def _terminos(self, h, u, v, P):
        c = self.cfg
        w = tf.stop_gradient(tf.clip_by_value((h - c.H_VEL_GATE) / c.H_VEL_EDGE, 0.0, 1.0))
        speed = tf.sqrt(u ** 2 + v ** 2 + c.eps_u)
        u_s = u * P[:, 2:3] + v * P[:, 3:4]
        viol = (tf.nn.relu(P[:, 4:5] - u_s) + tf.nn.relu(speed - P[:, 5:6])) / c.u_scale
        return w, tf.square(viol), u_s, speed

    def muestrear(self, T):
        n = self.cfg.N_VEL
        idx = tf.random.uniform((n,), 0, len(self.POOL_NP), dtype=tf.int32)
        P = tf.gather(self.POOL, idx)
        return dict(x=P[:, 0:1], y=P[:, 1:2], t=tf.random.uniform((n, 1)) * T, P=P, rid=tf.gather(self.RID, idx))

    def perdida(self, F, m, T):
        w, viol2, _, _ = self._terminos(F[0], F[1], F[2], m["P"])
        K = len(self.rios)
        num = tf.math.unsorted_segment_sum(w[:, 0] * viol2[:, 0], m["rid"], K)
        den = tf.math.unsorted_segment_sum(w[:, 0], m["rid"], K)
        return num / (den + 1.0), {"vel_mojado": tf.reduce_mean(w)}

    def validacion(self, red):
        """Por cauce, sobre el set fijo: fracción mojada, u_s mediana y fracción dentro del intervalo."""
        if not self.activa:
            return {}
        h, u, v, _, _ = red.evaluar_np(self.VAL[:, 0], self.VAL[:, 1], self.VAL_T)
        us = u * self.VAL[:, 2] + v * self.VAL[:, 3]
        sp = np.sqrt(u ** 2 + v ** 2 + self.cfg.eps_u)
        wet = h > self.cfg.H_VEL_GATE
        out = {}
        for k, name in enumerate(self.rios):
            sel = self.VAL_RID == k
            sw = sel & wet
            ok = (us >= self.VAL[:, 4]) & (sp <= self.VAL[:, 5])
            out[name] = dict(mojado=float(sw.sum() / max(sel.sum(), 1)),
                             us_mediana=float(np.median(us[sw])) if sw.any() else np.nan,
                             en_rango=float(ok[sw].mean()) if sw.any() else np.nan)
        return out


# ============================================================================ secciones de control
def _caudal_seccion(h, u, v, TX, TY, W, nt, M, ns, h_min):
    """Caudal [m3/s] que cruza M secciones de ns puntos hacia aguas abajo, en nt instantes. Devuelve (nt, M).
    Solo cuenta h > h_min (h_eff = 0 bajo h_min, = h sobre 2 h_min): una película rápida no es lahar.
    TX, TY, W: (M ns, 1) si la sección es la misma en cada instante, (nt M ns, 1) si cambia (CAUCES_ALEATORIOS)."""
    rep = lambda a: a if int(a.shape[0]) == nt * M * ns else tf.tile(a, [nt, 1])
    h_eff = tf.nn.relu(h) * tf.clip_by_value(h / h_min - 1.0, 0.0, 1.0)
    q = h_eff * (u * rep(TX) + v * rep(TY)) * rep(W)
    return tf.reduce_sum(tf.reshape(q, (nt, M, ns)), axis=2)


def _tramo(topo, xy, tt, i0, W, jit):
    """Secciones candidatas a +-jit m de la sección i0 a lo largo del eje (una por punto del eje, cada RIVER_DS):
    centros, tangentes y normales (n, 2). Las que se salen del dominio se reemplazan por la central."""
    nJ = max(0, int(round(jit / topo.cfg.RIVER_DS)))
    tv0, nv0 = topo.normal_at(xy, tt, i0)
    C, T, N = [], [], []
    for i in np.clip(np.arange(i0 - nJ, i0 + nJ + 1), 0, len(xy) - 1):
        tv, nv = topo.normal_at(xy, tt, int(i))
        ok = _estricto(topo, xy[i] + np.array([-W, W])[:, None] * nv, 0.0)
        C.append(xy[i] if ok else xy[i0]); T.append(tv if ok else tv0); N.append(nv if ok else nv0)
    return np.array(C), np.array(T), np.array(N)


def _secciones_al_azar(CC, CT, CN, WID, nt, ns):
    """Una sección al azar de cada tramo en cada uno de nt instantes, con ns puntos estratificados a lo ancho (uno al
    azar en cada tramo de 2W/ns). CC, CT, CN: (M, n, 2); WID: (M,) semiancho. Devuelve x, y, tx, ty, w (nt M ns, 1)."""
    M, n = int(CC.shape[0]), int(CC.shape[1])
    k = tf.random.uniform((nt, M), 0, n, dtype=tf.int32)
    idx = tf.stack([tf.broadcast_to(tf.range(M)[None, :], (nt, M)), k], axis=-1)
    cxy, ct, cn = (tf.gather_nd(A, idx) for A in (CC, CT, CN))                          # (nt, M, 2)
    j = tf.range(ns, dtype=tf.float32)
    off = (-1.0 + 2.0 * (j[None, None, :] + tf.random.uniform((nt, M, ns))) / ns) * WID[None, :, None]
    col = lambda a: tf.reshape(a, (-1, 1))
    x = cxy[:, :, None, 0] + off * cn[:, :, None, 0]
    y = cxy[:, :, None, 1] + off * cn[:, :, None, 1]
    tx = tf.broadcast_to(ct[:, :, None, 0], (nt, M, ns))
    ty = tf.broadcast_to(ct[:, :, None, 1], (nt, M, ns))
    w = tf.broadcast_to((2.0 * WID / ns)[None, :, None], (nt, M, ns))
    return col(x), col(y), col(tx), col(ty), col(w)


class Secciones:
    """Volumen por cauce: V_k = int_0^T int_seccion h (u . t_k) ds dt, penalizado solo FUERA de [V_min, V_max]:
        L_k = [relu(V_min - V_k)^2 cota_inf + relu(V_k - V_max)^2] / V_ref^2
    Tiempo estratificado (un instante al azar en cada uno de GATE_NT intervalos de [0, T]). La cota inferior se
    exige solo con cota_inf = 1 (desde que el horizonte llega a Tmax); la superior siempre.
    CAUCES_ALEATORIOS (paso 13): en cada instante la sección es una al azar entre +-CAUCE_JIT_M del eje alrededor de la
    compuerta, con un punto al azar en cada tramo a lo ancho. El volumen que cruza una sección cambia poco a lo largo de
    un tramo corto (solo lo que se deposita entre ambas), así que se mide el promedio del tramo, que la red no puede
    cumplir con un caudal puesto solo en los 25 puntos fijos. hidrograma() y el scorecard siguen usando la central."""

    def __init__(self, topo, cota_inf, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.cota_inf = topo, cota_inf
        self.gates = []
        for name, gc in c.RIVER_VOLUMES.items():
            if name not in topo.RIVERS:
                raise ValueError(f"RIVER_VOLUMES['{name}']: ese cauce no está en RIVERS_LATLON")
            R = topo.RIVERS[name]
            vmin, vmax = gc["V"]
            if vmin is None and vmax is None:
                raise ValueError(f"{name}: V = (None, None) no restringe nada")
            if vmin is not None and vmax is not None and vmin > vmax:
                raise ValueError(f"{name}: V_min > V_max")
            if gc.get("latlon") is not None:
                gx, gy = topo.utm_to_local(*topo._ll_to_utm(gc["latlon"][1], gc["latlon"][0]))
                i = int(np.argmin(np.hypot(R["xy"][:, 0] - gx, R["xy"][:, 1] - gy)))
            else:
                cand = np.flatnonzero(R["r"] >= gc["r_gate"])
                if cand.size == 0:
                    raise ValueError(f"{name}: el cauce no llega a r = {gc['r_gate']:.0f} m")
                i = int(cand[0])
            tv, nv = topo.normal_at(R["xy"], R["t"], i)
            W = float(gc.get("W", 250.0))
            offs = np.linspace(-W, W, c.GATE_NS)
            pts = R["xy"][i] + offs[:, None] * nv
            if not _estricto(topo, pts, 0.0):
                raise ValueError(f"La sección del {name} se sale del dominio")
            wq = np.full(c.GATE_NS, 2.0 * W / (c.GATE_NS - 1))
            wq[[0, -1]] *= 0.5
            zg = topo.zb_np(pts[:, 0], pts[:, 1])
            j0 = int(np.nanargmin(zg))
            self.gates.append(dict(name=name, i=i, xy=pts, offs=offs, t=tv, n=nv, w=wq, z=zg, vmin=vmin, vmax=vmax,
                                   vref=float(np.mean([v for v in (vmin, vmax) if v is not None])), Qpeak=gc.get("Qpeak"),
                                   r=float(R["r"][i]), s=float(R["s"][i]), off_bottom=float(offs[j0]),
                                   depth=float(min(np.nanmax(zg[:j0 + 1]), np.nanmax(zg[j0:])) - zg[j0])))
        self.nombres = [f"vol_{g['name']}" for g in self.gates]
        self.activa = bool(self.gates)
        if not self.activa:
            return
        G = self.G = len(self.gates)
        self.GX = _c32(np.concatenate([g["xy"][:, 0] for g in self.gates]))
        self.GY = _c32(np.concatenate([g["xy"][:, 1] for g in self.gates]))
        self.GTX = _c32(np.repeat([g["t"][0] for g in self.gates], c.GATE_NS))
        self.GTY = _c32(np.repeat([g["t"][1] for g in self.gates], c.GATE_NS))
        self.GW = _c32(np.concatenate([g["w"] for g in self.gates]))
        v_ = lambda k: tf.constant([0.0 if g[k] is None else g[k] for g in self.gates], tf.float32)
        has = lambda k: tf.constant([0.0 if g[k] is None else 1.0 for g in self.gates], tf.float32)
        self.VMIN, self.VMAX, self.HAS_MIN, self.HAS_MAX = v_("vmin"), v_("vmax"), has("vmin"), has("vmax")
        self.VREF = tf.constant([g["vref"] for g in self.gates], tf.float32)
        self.aleatoria = bool(c.CAUCES_ALEATORIOS)
        if self.aleatoria:
            cand = [_tramo(topo, topo.RIVERS[g["name"]]["xy"], topo.RIVERS[g["name"]]["t"], g["i"],
                           float(np.max(np.abs(g["offs"]))), c.CAUCE_JIT_M) for g in self.gates]
            self.CC, self.CT, self.CN = (tf.constant(np.stack([k[j] for k in cand]).astype(np.float32)) for j in range(3))
            self.WID = tf.constant([float(np.max(np.abs(g["offs"]))) for g in self.gates], tf.float32)
        if verbose:
            print(f"Secciones de control: {G} x {c.GATE_NS} puntos x {c.GATE_NT} instantes por paso"
                  + (f" | sección al azar en +-{c.CAUCE_JIT_M:.0f} m del eje en cada instante" if self.aleatoria else ""))
            for g in self.gates:
                print(f"  {g['name']:>11}: r = {g['r'] / 1e3:.2f} km, valle de {g['depth']:.1f} m, V en "
                      f"[{_fmt_V(g['vmin'])}, {_fmt_V(g['vmax'])}] m3"
                      + ("   <- casi no cruza un valle" if g["depth"] < 3.0 else ""))

    def muestrear(self, T):
        nt, npg = self.cfg.GATE_NT, self.G * self.cfg.GATE_NS
        dt = T / nt
        ts = (tf.range(nt, dtype=tf.float32) + tf.random.uniform((nt,))) * dt
        if self.aleatoria:
            x, y, tx, ty, w = _secciones_al_azar(self.CC, self.CT, self.CN, self.WID, nt, self.cfg.GATE_NS)
            return dict(x=x, y=y, t=_rep(ts, npg, nt), dt=dt, tx=tx, ty=ty, w=w)
        return dict(x=tf.tile(self.GX, [nt, 1]), y=tf.tile(self.GY, [nt, 1]), t=_rep(ts, npg, nt), dt=dt)

    def caudal(self, F, nt, m=None):
        """(nt, G). Con m de muestrear() usa sus secciones (al azar si CAUCES_ALEATORIOS); sin m, las compuertas fijas."""
        c = self.cfg
        TX, TY, W = (m["tx"], m["ty"], m["w"]) if (m is not None and "tx" in m) else (self.GTX, self.GTY, self.GW)
        return _caudal_seccion(F[0], F[1], F[2], TX, TY, W, nt, self.G, c.GATE_NS, c.GATE_H_MIN)

    def perdida(self, F, m, T):
        V = tf.reduce_sum(self.caudal(F, self.cfg.GATE_NT, m), axis=0) * m["dt"]
        low = self.HAS_MIN * self.cota_inf * tf.nn.relu(self.VMIN - V) / self.VREF
        high = self.HAS_MAX * tf.nn.relu(V - self.VMAX) / self.VREF
        return tf.square(low) + tf.square(high), {}

    def hidrograma(self, red, T, nt=721):
        """ts, Q (nt, G) [m3/s] y volumen acumulado (nt, G) [m3] en una grilla fija de [0, T]."""
        ts = np.linspace(0.0, T, nt).astype(np.float32)
        npg = self.G * self.cfg.GATE_NS
        gx, gy = np.tile(np.asarray(self.GX), (nt, 1)), np.tile(np.asarray(self.GY), (nt, 1))
        F = red.evaluar_np(gx, gy, np.repeat(ts, npg).reshape(-1, 1))
        Q = np.asarray(self.caudal(tuple(tf.constant(f) for f in F), nt))
        return ts, Q, _acum(ts, Q)


def _acum(ts, Q):
    return np.concatenate([np.zeros((1, Q.shape[1])), np.cumsum(0.5 * (Q[1:] + Q[:-1]) * np.diff(ts)[:, None], axis=0)])


def _fmt_V(v):
    return "-" if v is None else f"{v:.2e}"


# ============================================================================ alcance
class Alcance:
    """Hasta DÓNDE llegó el lahar en cada ruta de cauces (LFD = distancia longitudinal de flujo desde el cráter).
      1) TRAZA: estaciones cada RUNOUT_TRAZA_DS (3 puntos: -HW, 0, +HW); h máx en [0, T] en cada una.
         "llego": h máx >= RUNOUT_H_MIN en todas las estaciones de RUNOUT_TRAZA_L0 a la marca (si T >= RUNOUT_T_ON)
         "no_paso": h máx <= RUNOUT_H_TOL en RUNOUT_NOPASO_L después de la marca
      2) SECCIÓN en la marca: volumen que la cruza >= V_min ("llego", con cota_inf) o <= V_tol ("no_paso").
    "ancla" reescala las LFD de la literatura con un punto conocido de ambos trazados.
    CAUCES_ALEATORIOS (paso 13): la sección de la marca se sortea como en Secciones (+-CAUCE_JIT_M) y cada estación de la
    traza se mueve en cada paso a un punto al azar del eje dentro de +-RUNOUT_TRAZA_DS/2 de su posición (y +-HW/2 a lo
    ancho). La condición "h máx >= H en todo el tramo" es continua: estaciones fijas cada 250 m la muestrean siempre en
    los mismos puntos y la red podía cumplirla solo ahí (paso 10b: 88-90 % en las estaciones, 24-26 % a mitad de
    camino). Al azar es un muestreo sin sesgo del tramo entero. traza() y el scorecard siguen usando las fijas."""

    def __init__(self, topo, cota_inf, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.cota_inf = topo, cota_inf
        self.marcas = []
        for mk in c.RUNOUT_MARKS:
            if not mk.get("activo", True):
                continue
            if mk["tipo"] not in ("llego", "no_paso"):
                raise ValueError(f"alcance {mk['id']}: tipo debe ser 'llego' o 'no_paso'")
            if any(nm not in topo.RIVERS for nm in mk["ruta"]):
                raise ValueError(f"alcance {mk['id']}: la ruta {mk['ruta']} tiene cauces fuera de RIVERS_LATLON")
            xy, tt, lfd, ends = topo.river_chain(mk["ruta"], verbose=verbose)
            target, scale = float(mk["lfd"]), 1.0
            if mk.get("ancla"):
                a_nm, a_lfd = mk["ancla"]
                scale = float(lfd[ends[list(mk["ruta"]).index(a_nm)]]) / float(a_lfd)
                target *= scale
            llego = mk["tipo"] == "llego"
            past_end = target > lfd[-1]
            if past_end and not llego:
                continue
            a_, b_ = ((c.RUNOUT_TRAZA_L0, min(target, lfd[-1])) if llego
                      else (target, min(target + c.RUNOUT_NOPASO_L, lfd[-1])))
            st_pts, st_lfd = [], []
            for Ls in np.arange(a_, b_ + 1e-6, c.RUNOUT_TRAZA_DS):
                i_s = int(np.clip(np.searchsorted(lfd, Ls), 0, len(xy) - 1))
                p3 = xy[i_s] + np.linspace(-c.RUNOUT_TRAZA_HW, c.RUNOUT_TRAZA_HW, c.RUNOUT_TRAZA_N)[:, None] * topo.normal_at(xy, tt, i_s)[1]
                if _estricto(topo, p3, c.RUNOUT_EDGE_M):
                    st_pts.append(p3)
                    st_lfd.append(float(lfd[i_s]))
            i = len(xy) - 1 if past_end else int(np.flatnonzero(lfd >= target)[0])
            tv, nv = topo.normal_at(xy, tt, i)
            pts = xy[i] + np.linspace(-c.RUNOUT_W, c.RUNOUT_W, c.GATE_NS)[:, None] * nv
            has_q = (not past_end) and _estricto(topo, pts, 0.0)
            if not st_pts and not has_q:
                continue
            wq = np.full(c.GATE_NS, 2.0 * c.RUNOUT_W / (c.GATE_NS - 1))
            wq[[0, -1]] *= 0.5
            self.marcas.append(dict(
                id=mk["id"], ruta=list(mk["ruta"]), tipo=mk["tipo"], ref=mk["ref"], lfd_src=float(mk["lfd"]),
                lfd_mod=target, scale=scale, i=i, has_q=has_q, xy=pts, t=tv, w=wq if has_q else 0.0 * wq,
                cadena=(xy, tt, lfd),
                V=float(mk.get("V_min", c.RUNOUT_V_MIN) if llego else mk.get("V_tol", c.RUNOUT_V_TOL)),
                H=float(mk.get("H_min", c.RUNOUT_H_MIN) if llego else mk.get("H_tol", c.RUNOUT_H_TOL)),
                st_xy=np.array(st_pts).reshape(-1, c.RUNOUT_TRAZA_N, 2), st_lfd=np.array(st_lfd)))
        self.nombres = [f"alc_{m['id']}" for m in self.marcas]
        self.activa = bool(self.marcas)
        if not self.activa:
            return
        M = self.M = len(self.marcas)
        ms = self.marcas
        self.RX = _c32(np.concatenate([m["xy"][:, 0] for m in ms]))
        self.RY = _c32(np.concatenate([m["xy"][:, 1] for m in ms]))
        self.RTX = _c32(np.repeat([m["t"][0] for m in ms], c.GATE_NS))
        self.RTY = _c32(np.repeat([m["t"][1] for m in ms], c.GATE_NS))
        self.RWQ = _c32(np.concatenate([m["w"] for m in ms]))
        f = lambda key: tf.constant([key(m) for m in ms], tf.float32)
        self.IS_REACH, self.HAS_Q, self.VREF = (f(lambda m: float(m["tipo"] == "llego")), f(lambda m: float(m["has_q"])),
                                                f(lambda m: m["V"]))
        nst = [len(m["st_lfd"]) for m in ms]
        self.N_ST = int(sum(nst))
        if self.N_ST:
            st = np.concatenate([m["st_xy"] for m in ms if len(m["st_lfd"])])
            self.SX, self.SY = _c32(st[:, :, 0].ravel()), _c32(st[:, :, 1].ravel())
        self.ST_SEG = tf.constant(np.repeat(np.arange(M), nst), tf.int32)
        self.ST_IS_REACH = tf.constant(np.repeat([float(m["tipo"] == "llego") for m in ms], nst), tf.float32)
        self.ST_HREF = tf.constant(np.repeat([m["H"] for m in ms], nst), tf.float32)
        self.ST_COUNT = tf.constant(np.maximum(nst, 1), tf.float32)
        self.aleatoria = bool(c.CAUCES_ALEATORIOS)
        if self.aleatoria:
            self._preparar_aleatoria()
        if verbose:
            print(f"Alcance: {M} marca(s), {self.N_ST} estaciones de traza"
                  + (f" | sección al azar en +-{c.CAUCE_JIT_M:.0f} m y estaciones al azar en +-{c.RUNOUT_TRAZA_DS / 2:.0f} m "
                     "del eje en cada paso" if self.aleatoria else ""))
            for m in ms:
                tr = f"{m['st_lfd'][0] / 1e3:.1f}-{m['st_lfd'][-1] / 1e3:.1f} km" if len(m["st_lfd"]) else "sin traza"
                print(f"  {m['id']:>11} ({'->'.join(m['ruta'])}, {m['tipo']}): LFD {m['lfd_src'] / 1e3:.1f} km "
                      f"-> {m['lfd_mod'] / 1e3:.1f} km en el modelo | traza {tr} | sección {'sí' if m['has_q'] else 'no'}")

    def _preparar_aleatoria(self):
        """Candidatos de la sección de cada marca (+-CAUCE_JIT_M) y de cada estación de la traza (puntos del eje a
        +-DS/2 de la estación, con sus 3 puntos dentro del dominio)."""
        c, tp, ms = self.cfg, self.topo, self.marcas
        HW, DS = c.RUNOUT_TRAZA_HW, c.RUNOUT_TRAZA_DS
        nJ = 2 * max(0, int(round(c.CAUCE_JIT_M / c.RIVER_DS))) + 1
        CC, CT, CN, WID = [], [], [], []
        for m in ms:
            xy, tt, lfd = m["cadena"]
            if m["has_q"]:
                a_ = _tramo(tp, xy, tt, m["i"], c.RUNOUT_W, c.CAUCE_JIT_M)
            else:                                   # sin sección: peso 0 (como antes)
                a_ = tuple(np.repeat(v[None, :], nJ, axis=0) for v in (xy[m["i"]], *tp.normal_at(xy, tt, m["i"])))
            CC.append(a_[0]); CT.append(a_[1]); CN.append(a_[2]); WID.append(c.RUNOUT_W if m["has_q"] else 0.0)
        self.ACC, self.ACT, self.ACN = (tf.constant(np.stack(A).astype(np.float32)) for A in (CC, CT, CN))
        self.AWID = tf.constant(WID, tf.float32)
        if not self.N_ST:
            return
        XY, NN, cand, start, count, k0 = [], [], [], [], [], 0
        for m in ms:
            if not len(m["st_lfd"]):
                continue
            xy, tt, lfd = m["cadena"]
            nrm = np.array([tp.normal_at(xy, tt, i)[1] for i in range(len(xy))])
            ok = np.array([_estricto(tp, xy[i] + np.array([-HW, 0.0, HW])[:, None] * nrm[i], c.RUNOUT_EDGE_M)
                           for i in range(len(xy))])
            for Ls in m["st_lfd"]:
                idx = np.flatnonzero(ok & (np.abs(lfd - Ls) <= 0.5 * DS))
                if idx.size == 0:
                    idx = np.array([int(np.clip(np.searchsorted(lfd, Ls), 0, len(xy) - 1))])
                start.append(len(cand)); count.append(idx.size); cand.extend((idx + k0).tolist())
            XY.append(xy); NN.append(nrm); k0 += len(xy)
        self.XYALL = tf.constant(np.concatenate(XY).astype(np.float32))
        self.NALL = tf.constant(np.concatenate(NN).astype(np.float32))
        self.CAND = tf.constant(np.array(cand, np.int32))
        self.START, self.COUNT = tf.constant(np.array(start, np.int32)), tf.constant(np.array(count, np.int32))

    def _estaciones_al_azar(self):
        """(N_ST*N, 1) x, y de las estaciones de este paso: un punto del eje al azar por estación, N = RUNOUT_TRAZA_N puntos a lo
        ancho, corridos juntos al azar en +-media separación (con N = 3, +-HW/2 como antes)."""
        c, tp, HW, N = self.cfg, self.topo, self.cfg.RUNOUT_TRAZA_HW, self.cfg.RUNOUT_TRAZA_N
        u = tf.random.uniform((self.N_ST,))
        k = tf.minimum(tf.cast(u * tf.cast(self.COUNT, tf.float32), tf.int32), self.COUNT - 1)
        pick = tf.gather(self.CAND, self.START + k)
        cxy, cn = tf.gather(self.XYALL, pick), tf.gather(self.NALL, pick)              # (N_ST, 2)
        offs = (tf.constant(np.linspace(-HW, HW, N)[None, :].astype(np.float32))
                + tf.random.uniform((self.N_ST, 1), -0.5, 0.5) * (2.0 * HW / (N - 1)))
        px = tf.clip_by_value(cxy[:, 0:1] + offs * cn[:, 0:1], tp.x_min + 1.0, tp.x_max - 1.0)
        py = tf.clip_by_value(cxy[:, 1:2] + offs * cn[:, 1:2], tp.y_min + 1.0, tp.y_max - 1.0)
        return tf.reshape(px, (-1, 1)), tf.reshape(py, (-1, 1))

    def muestrear(self, T):
        c = self.cfg
        nq, nr, npm = c.GATE_NT, c.RUNOUT_NT, self.M * c.GATE_NS
        ts = (tf.range(nq, dtype=tf.float32) + tf.random.uniform((nq,))) * (T / nq)
        tt = (tf.range(nr, dtype=tf.float32) + tf.random.uniform((nr,))) * (T / nr)
        extra = {}
        if self.aleatoria:
            qx, qy, extra["tx"], extra["ty"], extra["w"] = _secciones_al_azar(self.ACC, self.ACT, self.ACN, self.AWID, nq,
                                                                              c.GATE_NS)
            x, y = [qx], [qy]
        else:
            x, y = [tf.tile(self.RX, [nq, 1])], [tf.tile(self.RY, [nq, 1])]
        t = [_rep(ts, npm, nq)]
        if self.N_ST:
            sx, sy = self._estaciones_al_azar() if self.aleatoria else (self.SX, self.SY)
            x.append(tf.tile(sx, [nr, 1])); y.append(tf.tile(sy, [nr, 1])); t.append(_rep(tt, c.RUNOUT_TRAZA_N * self.N_ST, nr))
        return dict(x=tf.concat(x, 0), y=tf.concat(y, 0), t=tf.concat(t, 0), dt=T / nq, **extra)

    def caudal(self, F, nt, m=None):
        c = self.cfg
        TX, TY, W = (m["tx"], m["ty"], m["w"]) if (m is not None and "tx" in m) else (self.RTX, self.RTY, self.RWQ)
        return _caudal_seccion(F[0], F[1], F[2], TX, TY, W, nt, self.M, c.GATE_NS, c.GATE_H_MIN)

    def perdida(self, F, m, T):
        c = self.cfg
        nq = c.GATE_NT * self.M * c.GATE_NS
        V = tf.reduce_sum(self.caudal(tuple(f[:nq] for f in F), c.GATE_NT, m), axis=0) * m["dt"]
        reach = self.IS_REACH * self.cota_inf * tf.nn.relu(self.VREF - V) / self.VREF
        beyond = (1.0 - self.IS_REACH) * tf.nn.relu(V - self.VREF) / self.VREF
        L = self.HAS_Q * (tf.square(reach) + tf.square(beyond))
        if self.N_ST:
            hm = tf.reduce_max(tf.reshape(F[0][nq:], (c.RUNOUT_NT, self.N_ST, c.RUNOUT_TRAZA_N)), axis=[0, 2])
            on = tf.cast(T >= c.RUNOUT_T_ON, tf.float32)
            d = (self.ST_IS_REACH * on * tf.nn.relu(self.ST_HREF - hm)
                 + (1.0 - self.ST_IS_REACH) * tf.nn.relu(hm - self.ST_HREF)) / self.ST_HREF
            L = L + tf.math.unsorted_segment_sum(tf.square(d), self.ST_SEG, self.M) / self.ST_COUNT
        return L, {}

    def hidrograma(self, red, T, nt=361):
        ts = np.linspace(0.0, T, nt).astype(np.float32)
        npm = self.M * self.cfg.GATE_NS
        F = red.evaluar_np(np.tile(np.asarray(self.RX), (nt, 1)), np.tile(np.asarray(self.RY), (nt, 1)),
                           np.repeat(ts, npm).reshape(-1, 1))
        Q = np.asarray(self.caudal(tuple(tf.constant(f) for f in F), nt))
        return ts, Q, _acum(ts, Q)

    def traza(self, red, T, nt=61):
        """Por marca: fracción de estaciones que cumplen la traza en [0, T] y LFD hasta donde se cumple sin cortes."""
        if not self.N_ST:
            return [dict(frac=np.nan, lfd_ok=np.nan, hmax=np.zeros(0)) for _ in self.marcas]
        sx, sy = np.asarray(self.SX).ravel(), np.asarray(self.SY).ravel()
        hm = np.zeros(sx.size)
        for tv in np.linspace(0.0, T, nt):
            hm = np.maximum(hm, red.evaluar_np(sx, sy, tv)[0])
        hm = hm.reshape(-1, self.cfg.RUNOUT_TRAZA_N).max(axis=1)
        out, k0 = [], 0
        for m in self.marcas:
            n = len(m["st_lfd"])
            h = hm[k0:k0 + n]
            k0 += n
            ok = h >= m["H"] if m["tipo"] == "llego" else h <= m["H"]
            cut = np.flatnonzero(~ok)
            lfd_ok = (m["st_lfd"][cut[0] - 1] if cut.size and cut[0] > 0 else (np.nan if cut.size else m["st_lfd"][-1])) if n else np.nan
            out.append(dict(frac=float(ok.mean()) if n else np.nan, lfd_ok=float(lfd_ok), hmax=h))
        return out


def _estricto(topo, pts, m):
    """Dentro del dominio con desigualdad estricta (como el _inside original)."""
    return bool(((pts[:, 0] > topo.x_min + m) & (pts[:, 0] < topo.x_max - m)
                 & (pts[:, 1] > topo.y_min + m) & (pts[:, 1] < topo.y_max - m)).all())
