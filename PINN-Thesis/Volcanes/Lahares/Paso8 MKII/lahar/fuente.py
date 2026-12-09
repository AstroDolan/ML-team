"""Fuente del lahar y condición inicial: anillo de fusión SOLO en los rumbos que drenan a los cauces 2015.

    h0(x, y) = H_SRC * A(r) * S(rumbo)
    A(r) = sigmoid((r - R_in)/w) sigmoid((R_out - r)/w)      anillo con bordes suaves
    S    = unión suave de los sectores del anillo que drenan a algún cauce 2015

Asignación de rumbos: desde semillas en SRC_BASIN_RADII se trazan rutas de máxima pendiente; la ruta
pertenece al PRIMER cauce al que entra y en el que se queda (< SRC_BASIN_CAPTURE_M durante SRC_BASIN_RUN_M).
Entre radios se vota por mayoría. Con SRC_KEEP = "espesor" el espesor es el del anillo completo de
SRC_VOLUME_RING (~1.66 m) y el volumen resultante es menor.
u = v = 0, C0 = C_SRC_BG + C_SRC_PEAK S A, p0 = lambda_0 rho_m g h0. Todo es analítico y diferenciable.

Duración (paso 15, FUENTE_PULSO < 1): el volumen VOLUMEN entra como pulso + cola con la misma forma espacial:
    h_total(x, y) = H_SRC A S                           todo lo que entrega la fuente en [0, Tmax]
    h0 = FUENTE_PULSO h_total                           condición inicial (el pulso)
    tasa(x, y, t) = h_total G'(t)                       término fuente de la EDP de masa [m/s]
    h_fuente(x, y, t) = h_total G(t)                    lo inyectado hasta t (= h si nada se moviera)
    G(t) = P + (1 - P) I(t)/I(Tmax),  I(t) = int_0^t perfil,  perfil = 1 hasta FUENTE_MESETA_S, luego exp(-(t - MESETA)/TAU)
G(0) = P, G(Tmax) = 1. Toda referencia de volumen que antes era V(0) pasa a ser V(0) G(t) (restricciones y scorecard).
Con FUENTE_PULSO = 1: G = 1, tasa = 0 y todo es igual que hasta el paso 14.

Etapa 2 (FUENTE_FORMA = "cauces", paso 15): generación progresiva por los cauces, SIN volumen inicial (P = 0, h0 = 0):
    h_total(x, y) = sum_c V_c N2(x - x_c, y - y_c; sigma)  mancha gaussiana en la cabecera de cada cauce c (primer punto de
                                                         su eje 2015 en el dominio), con integral V_c
    perfil(t) = sum_i w_i N(t; t_i + retardo, s)         una descarga por avalancha mixta (horas t_i: Vera 2018, Tabla 5.1)
La misma maquinaria: tasa = h_total G', h_fuente = h_total G, y toda referencia de volumen es V(0) G(t) con V(0) = 0
al inicio. Las integrales exactas de h_total (dominio, discos, bloques) salen de puntos_np().

Paso 18 (BASE_TRANSPORTE): Contexto le pone a la fuente la base de transporte (lahar/transporte.py) en self.base, y G, Gp, tasa
y C0 pasan a ser los de la base: lo que nace en sus submanchas (en la cabecera, con la forma de h_total) y C uniforme TR_C_MAT.
"""
import numpy as np
import tensorflow as tf
from scipy.special import ndtr


class Fuente:
    def __init__(self, topo, verbose=True, cfg=None):
        c = self.cfg = cfg if cfg is not None else topo.cfg          # cfg: otra config sobre la misma topografía (pruebas)
        self.topo = topo
        self.base = None            # paso 18: Contexto le pone la BaseTransporte (G, tasa y C0 pasan a ser los de la base)
        names = list(topo.RIVERS)
        naz = c.SRC_BASIN_NAZ
        self.daz = 360.0 / naz
        self.az = (np.arange(naz) + 0.5) * self.daz
        run_n = max(1, int(round(c.SRC_BASIN_RUN_M / topo.dem_res)))
        lab_r = np.full((len(c.SRC_BASIN_RADII), naz), -1, dtype=int)
        for ir, rr in enumerate(c.SRC_BASIN_RADII):
            P = topo.flow_paths(*topo.local_to_utm(rr * np.sin(np.radians(self.az)), rr * np.cos(np.radians(self.az))),
                                c.SRC_BASIN_TRACE_M, topo.dem_res)
            bx, by = topo.utm_to_local(P[..., 0], P[..., 1])
            qb = np.c_[bx.ravel(), by.ravel()]
            fin = np.isfinite(qb).all(axis=1)
            first = np.full((len(names), naz), np.inf)
            for kr, nm in enumerate(names):
                d = np.full(qb.shape[0], np.inf)
                d[fin] = topo.RIVERS[nm]["tree"].query(qb[fin])[0]
                near = (d < c.SRC_BASIN_CAPTURE_M).reshape(bx.shape)
                run = np.zeros(naz, dtype=int)
                for st in range(near.shape[0]):            # primer tramo seguido de run_n pasos cerca del eje
                    run = np.where(near[st], run + 1, 0)
                    hit = (run >= run_n) & ~np.isfinite(first[kr])
                    first[kr, hit] = st - run_n + 1
            lab_r[ir] = np.where(np.isfinite(first.min(axis=0)), np.argmin(first, axis=0), -1)
        self.LABEL = np.full(naz, -1, dtype=int)            # cauce al que drena cada rumbo (-1: ninguno)
        for j in range(naz):
            v = lab_r[:, j][lab_r[:, j] >= 0]
            if v.size:
                self.LABEL[j] = int(np.bincount(v).argmax())
        self.BASINS = {}
        for kr, nm in enumerate(names):
            secs = [(((st + 0.5 * ln) * self.daz) % 360.0, 0.5 * ln * self.daz)
                    for st, ln in _circular_runs(self.LABEL == kr) if ln * self.daz >= c.SRC_BASIN_MIN_DEG]
            if secs:
                self.BASINS[nm] = dict(sectors=secs)
            elif verbose:
                print(f"  ! Ninguna parte del anillo drena al {nm}: ese cauce queda sin fuente")
        if not self.BASINS:
            raise ValueError("Ningún rumbo del anillo drena a un cauce 2015: revisa RIVERS_LATLON y SRC_BASIN_*")
        self.SECTORES = [s for B in self.BASINS.values() for s in B["sectors"]]

        d_borde = min(-topo.x_min, topo.x_max, -topo.y_min, topo.y_max)
        if c.SRC_R_OUT + 5.0 * c.SRC_EDGE_M > d_borde:
            raise ValueError(f"El anillo (R_out = {c.SRC_R_OUT:.0f} m) no cabe: el borde más cercano está a {d_borde:.0f} m")
        # Áreas por integral numérica a 10 m
        R = c.SRC_R_OUT + 8.0 * c.SRC_EDGE_M
        s = np.arange(-R, R + 5.0, 10.0, dtype=np.float32)
        SX, SY = np.meshgrid(s, s)
        SXt, SYt = tf.constant(SX.reshape(-1, 1)), tf.constant(SY.reshape(-1, 1))
        A_s, r_s = self.ring(SXt, SYt)
        area_ring = float(tf.reduce_sum(A_s)) * 100.0
        area_src = float(tf.reduce_sum(A_s * self.sector_mask(SXt, SYt, r_s, self.SECTORES))) * 100.0
        self.H_SRC = float(c.SRC_VOLUME_RING / (area_ring if c.SRC_KEEP == "espesor" else area_src))
        self.VOLUMEN = self.H_SRC * area_src
        # ---- duración (paso 15) ----
        self.tipo = c.FUENTE_FORMA
        if self.tipo not in ("anillo", "cauces"):
            raise ValueError(f"FUENTE_FORMA = {self.tipo!r}: tiene que ser 'anillo' o 'cauces'")
        self.Tmax, self.perfil = float(c.Tmax), "meseta"
        self.FP = float(c.FUENTE_PULSO)
        if not 0.0 <= self.FP <= 1.0:
            raise ValueError(f"FUENTE_PULSO = {self.FP}: tiene que estar en [0, 1]")
        self.cola = self.FP < 1.0
        self.T_PL, self.TAU = float(c.FUENTE_MESETA_S), float(c.FUENTE_TAU_S)
        if self.cola and not (self.T_PL >= 0.0 and self.TAU > 0.0):
            raise ValueError("FUENTE_MESETA_S >= 0 y FUENTE_TAU_S > 0")
        for nm, B in self.BASINS.items():
            B["area"] = float(tf.reduce_sum(A_s * self.sector_mask(SXt, SYt, r_s, B["sectors"]))) * 100.0
            B["H"], B["V"] = self.H_SRC, self.H_SRC * B["area"]
        if self.tipo == "cauces":
            self._preparar_cauces()
        self._NORM = float(self._acum_np(self.Tmax))
        if verbose and self.tipo == "cauces":
            tq = np.linspace(0.0, self.Tmax, 18001)
            Gq = self.G_np(tq)
            t50, t90 = (float(tq[np.searchsorted(Gq, f)]) for f in (0.5, 0.9))
            print(f"Fuente por cauces (etapa 2): SIN volumen inicial | {self.VOLUMEN:.2e} m3 en manchas de sigma = {self.SIG:.0f} m "
                  f"en las cabeceras | pulsos a t = " + ", ".join(f"{m:.0f}" for m in self.PMU) + f" s (sigma {self.PSIG:.0f} s) | "
                  f"entregado: 50 % a t = {t50:.0f} s, 90 % a t = {t90:.0f} s | Q máx de la fuente {self.VOLUMEN * self.Gp_np(tq).max():.0f} m3/s")
            for nm, (x0, y0, V) in self.CAB.items():
                print(f"  {nm:>11}: {V:.2e} m3 en x = {x0:.0f}, y = {y0:.0f} m (r = {np.hypot(x0, y0):.0f} m)")
        if verbose and self.tipo == "anillo":
            print(f"Fuente: anillo r = {c.SRC_R_IN:.0f}-{c.SRC_R_OUT:.0f} m en los rumbos que drenan a los cauces 2015 | "
                  f"H_SRC = {self.H_SRC:.2f} m | área {area_src / 1e6:.2f} de {area_ring / 1e6:.2f} km2 | "
                  f"volumen {self.VOLUMEN:.2e} m3 | {100 * (self.LABEL < 0).mean():.0f} % de los rumbos sin cauce")
            for nm, B in self.BASINS.items():
                print(f"  {nm:>11}: " + ", ".join(f"{a:.0f}°±{h:.0f}°" for a, h in B["sectors"])
                      + f" | {B['area'] / 1e6:.2f} km2 | {B['V']:.2e} m3")
            if self.cola:
                tq = np.linspace(0.0, self.Tmax, 9001)
                Gq = self.G_np(tq)
                t50, t90 = (float(tq[np.searchsorted(Gq, f)]) for f in (0.5, 0.9))
                print(f"Duración de la fuente: pulso {100 * self.FP:.0f} % en t = 0 ({self.FP * self.VOLUMEN:.2e} m3) + cola "
                      f"{100 * (1 - self.FP):.0f} %: {self.VOLUMEN * self.Gp_np(0.0):.0f} m3/s hasta {self.T_PL:.0f} s, después "
                      f"exp(-t/{self.TAU:.0f} s) | inyectado: 50 % a t = {t50:.0f} s, 90 % a t = {t90:.0f} s")
        lam_h = c.rho_f / c.rho_m
        if not lam_h <= c.lambda_0 < 1.0:
            raise ValueError(f"lambda_0 = {c.lambda_0} debe estar en [rho_f/rho_m = {lam_h:.3f}, 1)")

    # ------------------------------------------------------------------ forma (TF, diferenciable)
    def ring(self, x, y):
        c = self.cfg
        r = tf.sqrt(x ** 2 + y ** 2 + 1.0)
        return tf.math.sigmoid((r - c.SRC_R_IN) / c.SRC_EDGE_M) * tf.math.sigmoid((c.SRC_R_OUT - r) / c.SRC_EDGE_M), r

    def sector_mask(self, x, y, r, sectors):
        """Unión suave de sectores [(rumbo_centro, semiancho), ...] en grados (0 = N), en [0, 1]."""
        fuera = tf.ones_like(r)
        for az_c, half in sectors:
            sa, ca = float(np.sin(np.radians(az_c))), float(np.cos(np.radians(az_c)))
            eps = float(np.radians(self.cfg.SRC_SECTOR_EDGE_DEG) * max(np.sin(np.radians(half)), 0.05))
            cos_d = (x * sa + y * ca) / r
            fuera = fuera * (1.0 - tf.math.sigmoid((cos_d - float(np.cos(np.radians(half)))) / eps))
        return 1.0 - fuera

    def forma(self, x, y):
        A, r = self.ring(x, y)
        return A * self.sector_mask(x, y, r, self.SECTORES)

    # ------------------------------------------------------------------ etapa 2: fuente por cauces
    def _preparar_cauces(self):
        c, tp = self.cfg, self.topo
        if not c.CUAD_ALEATORIA:
            raise ValueError("FUENTE_FORMA = 'cauces' necesita CUAD_ALEATORIA = True (subcuadratura densa en las cabeceras)")
        self.FP, self.cola, self.perfil = 0.0, True, "pulsos"
        self.SIG = float(c.FUENTE_CAUCE_SIGMA_M)
        self.R_VEC = 4.0 * self.SIG                       # vecindad de cada cabecera (99.97 % de la mancha)
        self.CAB = {}
        for nm, V in c.FUENTE_CAUCES.items():
            if nm not in tp.RIVERS:
                raise ValueError(f"FUENTE_CAUCES['{nm}']: ese cauce no está en RIVERS_LATLON")
            if not V > 0.0:
                raise ValueError(f"FUENTE_CAUCES['{nm}'] = {V}: el volumen tiene que ser > 0")
            R = tp.RIVERS[nm]
            P = R["xy"][R["inside"]]
            s_in = R["s"][R["inside"]] - R["s"][R["inside"]][0]
            s0 = float(c.FUENTE_CABECERA_S.get(nm, 0.0))      # paso 21: cabecera más abajo en el eje (Turbio)
            if not 0.0 <= s0 < s_in[-1]:
                raise ValueError(f"FUENTE_CABECERA_S['{nm}'] = {s0}: tiene que estar entre 0 y {s_in[-1]:.0f} m")
            k = int(np.searchsorted(s_in, s0))
            x0, y0 = (float(v) for v in P[k])                # aguas arriba: los ejes van de la cabecera hacia abajo
            if not tp.dentro(x0, y0, self.R_VEC):
                raise ValueError(f"La cabecera del {nm} ({x0:.0f}, {y0:.0f}) está a menos de {self.R_VEC:.0f} m del borde")
            self.CAB[nm] = (x0, y0, float(V))
        cab = np.array(list(self.CAB.values()))
        self._CX, self._CY, self._CV = (tf.constant(cab[None, :, k].astype(np.float32)) for k in range(3))
        self.VOLUMEN = float(cab[:, 2].sum())
        self.H_SRC = float(cab[:, 2].max() / (2.0 * np.pi * self.SIG ** 2))     # espesor máximo de la mancha
        T, W = np.asarray(c.FUENTE_PULSOS_T, float), np.asarray(c.FUENTE_PULSOS_W, float)
        if T.shape != W.shape or T.size == 0 or (W < 0).any() or W.sum() <= 0:
            raise ValueError("FUENTE_PULSOS_T y FUENTE_PULSOS_W: mismo largo, pesos >= 0 y suma > 0")
        self.PMU = T + float(c.FUENTE_RETARDO_S)
        self.PW = W / W.sum()
        self.PSIG = float(c.FUENTE_PULSO_SIG_S)
        self._PMU_tf, self._PW_tf = tf.constant(self.PMU.astype(np.float32)), tf.constant(self.PW.astype(np.float32))   # (pulsos,)

    def puntos_np(self):
        """Cuadratura fina de h_total (solo 'cauces'): (x, y, w) con sum w = VOLUMEN exacto. Para las integrales exactas
        de la fuente en el dominio, los discos y los bloques."""
        d = self.SIG / 8.0
        g = np.arange(-6.0 * self.SIG + 0.5 * d, 6.0 * self.SIG, d)
        GX, GY = np.meshgrid(g, g)
        k = np.exp(-0.5 * (GX ** 2 + GY ** 2) / self.SIG ** 2).ravel()
        xs, ys, ws = [], [], []
        for x0, y0, V in self.CAB.values():
            xs.append(x0 + GX.ravel()); ys.append(y0 + GY.ravel()); ws.append(V * k / k.sum())
        return np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)

    def vecindad(self, x, y):
        """1 a menos de R_VEC de alguna cabecera (TF, (N, 1)); 0 si no ('anillo': siempre 0)."""
        if self.tipo != "cauces":
            return tf.zeros_like(x)
        d2 = tf.reduce_min(tf.square(x - self._CX) + tf.square(y - self._CY), axis=1, keepdims=True)
        return tf.cast(d2 < self.R_VEC ** 2, x.dtype)

    # ------------------------------------------------------------------ duración (paso 15)
    def _acum_np(self, t):
        """I(t) = int_0^t perfil, t recortado a [0, Tmax]. meseta: 1 hasta T_PL, luego exp(-(t - T_PL)/TAU);
        pulsos: suma de gaussianas."""
        t = np.clip(np.asarray(t, dtype=float), 0.0, self.Tmax)
        if self.perfil == "pulsos":
            z = (t[..., None] - self.PMU) / self.PSIG
            return (self.PW * (ndtr(z) - ndtr(-self.PMU / self.PSIG))).sum(-1)
        return np.minimum(t, self.T_PL) + self.TAU * (1.0 - np.exp(-np.maximum(t - self.T_PL, 0.0) / self.TAU))

    def _perfil_np(self, t):
        if self.perfil == "pulsos":
            z = (t[..., None] - self.PMU) / self.PSIG
            return (self.PW * np.exp(-0.5 * z ** 2)).sum(-1) / (self.PSIG * np.sqrt(2.0 * np.pi))
        return np.where(t <= self.T_PL, 1.0, np.exp(-np.maximum(t - self.T_PL, 0.0) / self.TAU))

    def G_np(self, t):
        """Fracción de VOLUMEN inyectada hasta t (numpy). 1 sin cola. Con la base de transporte, la que nace en sus submanchas."""
        if self.base is not None:
            return self.base.G_np(t)
        if not self.cola:
            return np.ones_like(np.asarray(t, dtype=float))
        return self.FP + (1.0 - self.FP) * self._acum_np(t) / self._NORM

    def Gp_np(self, t):
        """dG/dt [1/s] (numpy). 0 sin cola o fuera de [0, Tmax]."""
        t = np.asarray(t, dtype=float)
        if self.base is not None:
            return np.where((t >= 0.0) & (t <= self.Tmax), self.base.Gp_np(t), 0.0)
        if not self.cola:
            return np.zeros_like(t)
        return np.where((t >= 0.0) & (t <= self.Tmax), (1.0 - self.FP) * self._perfil_np(t) / self._NORM, 0.0)

    def G(self, t):
        """G(t) en TF, diferenciable: su derivada automática es Gp (lo comprueba pruebas.py)."""
        if self.base is not None:
            return self.base.G(t)
        if not self.cola:
            return tf.ones_like(t)
        tc = tf.clip_by_value(t, 0.0, self.Tmax)
        if self.perfil == "pulsos":
            Phi = lambda z: 0.5 * (1.0 + tf.math.erf(z / np.sqrt(2.0)))
            acum = tf.reduce_sum(self._PW_tf * (Phi((tc[..., None] - self._PMU_tf) / self.PSIG) - Phi(-self._PMU_tf / self.PSIG)),
                                 axis=-1)                                             # misma forma que t
        else:
            acum = tf.minimum(tc, self.T_PL) + self.TAU * (1.0 - tf.exp(-tf.nn.relu(tc - self.T_PL) / self.TAU))
        return self.FP + ((1.0 - self.FP) / self._NORM) * acum

    def Gp(self, t):
        if self.base is not None:
            return self.base.Gp(t)
        if not self.cola:
            return tf.zeros_like(t)
        if self.perfil == "pulsos":
            z = (t[..., None] - self._PMU_tf) / self.PSIG
            perfil = tf.reduce_sum(self._PW_tf * tf.exp(-0.5 * z * z), axis=-1) / (self.PSIG * np.sqrt(2.0 * np.pi))
        else:
            perfil = tf.where(t <= self.T_PL, tf.ones_like(t), tf.exp(-tf.nn.relu(t - self.T_PL) / self.TAU))
        dentro = tf.cast((t >= 0.0) & (t <= self.Tmax), t.dtype)
        return ((1.0 - self.FP) / self._NORM) * perfil * dentro

    def h_total(self, x, y):
        """Espesor de todo lo que entrega la fuente en [0, Tmax] (= h0 hasta el paso 14). x, y: (N, 1)."""
        if self.tipo == "cauces":
            d2 = tf.square(x - self._CX) + tf.square(y - self._CY)                          # (N, cauces)
            return tf.reduce_sum(self._CV / (2.0 * np.pi * self.SIG ** 2) * tf.exp(-0.5 * d2 / self.SIG ** 2), axis=1, keepdims=True)
        return self.H_SRC * self.forma(x, y)

    def h_fuente(self, x, y, t):
        """Espesor inyectado hasta t: el h que habría si nada se moviera. Referencia de las restricciones de volumen."""
        return self.h_total(x, y) * self.G(t)

    def tasa(self, x, y, t):
        """Término fuente de la EDP de masa [m/s]: h_t + div(h u) = tasa. Con la base de transporte (paso 18), la de la base:
        lo que nace donde está cada submancha (99.9 % en la cabecera, con la forma de h_total)."""
        if self.base is not None:
            return self.base.tasa(x, y, t)
        return self.h_total(x, y) * self.Gp(t)

    # ------------------------------------------------------------------ condición inicial
    def h0(self, x, y):
        """Condición inicial: el pulso (todo el volumen con FUENTE_PULSO = 1; nada con la fuente por cauces)."""
        if self.tipo == "cauces":
            return 0.0 * x
        return self.h_total(x, y) if not self.cola else self.FP * self.h_total(x, y)

    def C0(self, x, y):
        """Concentración inicial: C_SRC_BG + C_SRC_PEAK en el centro de la fuente (anillo o manchas de las cabeceras)."""
        c = self.cfg
        if self.base is not None:                    # paso 18: material uniforme (C_t + u.grad C = 0 con la base moviéndose)
            return self.base.C_MAT + 0.0 * (x + y)
        f = self.h_total(x, y) / self.H_SRC if self.tipo == "cauces" else self.forma(x, y)
        return tf.clip_by_value(c.C_SRC_BG + c.C_SRC_PEAK * f, 0.2, 0.75)

    def p0(self, x, y):
        c = self.cfg
        return c.lambda_0 * c.rho_m * c.g * self.h0(x, y)


def _circular_runs(mask):
    """Tramos contiguos (circulares) de True: lista de (índice inicial, largo)."""
    if mask.all():
        return [(0, mask.size)]
    k0 = int(np.argmin(mask))
    m_ = np.roll(mask, -k0)
    runs, i = [], 0
    while i < m_.size:
        if m_[i]:
            j = i
            while j < m_.size and m_[j]:
                j += 1
            runs.append(((i + k0) % m_.size, j - i))
            i = j
        else:
            i += 1
    return runs
