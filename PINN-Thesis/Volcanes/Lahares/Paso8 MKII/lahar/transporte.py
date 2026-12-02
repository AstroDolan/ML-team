"""Base de transporte (paso 18, BASE_TRANSPORTE): lo inyectado BAJA por los cauces en vez de quedarse en la cabecera.

Por qué (pasos 16 y 17): la base del ansatz era la fuente acumulándose en el lugar (h_fuente) y esa misma base era la referencia
de todas las restricciones integrales. La masa quieta daba cero EXACTO en volumen total, discos, bloques y volúmenes al azar;
cualquier transporte representado por la red pagaba sus errores locales de conservación, amplificados por esas restricciones
(lambda = 1000, normalizadas por V0 = 2.8e5 m3). La red se quedaba quieta o borraba la masa. Aquí el transporte es el cero.

Construcción (todo analítico y diferenciable, una vez al construir):
  - Ruta de cada cauce de la fuente: los ejes 2015 de TR_RUTAS (Pedregoso sigue por el Turbio), desde la cabecera hasta el borde
    del dominio, prolongada TR_PROLONGA_M en línea recta para que lo que llega al borde pueda salir.
  - Cada pulso de la fuente se parte en TR_K_SUB submanchas: la k nace en la cabecera con masa
    m_k(t) = W_k [Phi((t - tau_k)/delta) - Phi(-tau_k/delta)] / [1 - Phi(-tau_k/delta)]   (0 en t = 0, W_k al final)
    (los tau_k cubren el pulso gaussiano, +-TR_Z_MAX sigma_t) y sale 3 delta después.
  - Viaja por la ruta: centro c_k(t) = P(D_k(t)), con D_k(t) de un punto material de Voellmy (Perla et al. 1980) con la MISMA
    fricción de la EDP y el espesor que la base tiene en su centro (la suma de todas las submanchas de su cauce):
        dU/dt = g (S - mu_eff(h, C_mat, lambda_0) cos) - g U^2 / (xi (h + h_dry))
    S = pendiente del fondo del cauce (mínimo de z en +-TR_SECCION_M de la sección, sin pozos, suavizado en TR_SUAVE_M).
    Se integra con paso de 1 s y queda como tabla D_k(t).
    Con TR_PRESION (paso 22) se suma la presión a lo largo de la ruta, -g dh/ds, con h la de la base: empuja el frente de cada cuerpo
    y frena su cola, y el lahar queda continuo (sin ella, cada pedazo iba a la velocidad de su propio espesor y quedaba en pedazos).
  - Se angosta al entrar al cauce: sigma(D) = TR_SIG_CAUCE + (sigma_fuente - TR_SIG_CAUCE) exp(-D / TR_L_CONV).

Exactitud: una gaussiana isótropa que se traslada y cambia de sigma con el campo lineal u = c' + (sigma'/sigma)(x - c) cumple
h_t + div(h u) = 0 exacto. Con
    h_b = sum m_k N_k,   q_b = sum m_k N_k (c_k' + (sigma_k'/sigma_k)(x - c_k)),   tasa_b = sum m_k' N_k
vale h_b,t + div q_b = tasa_b en todo punto (pruebas: "base: masa exacta"). tasa_b es la fuente de la EDP de masa: lo que nace
donde está cada submancha (el 99.9 % en la cabecera, con la forma de h_total).

Uso: la red corrige la base (red.campos): h = softplus(softplus^-1(h_b) + ...), u = q_b/h_b + ..., C = C_mat + ... Las restricciones
integrales comparan la red con la base en los MISMOS puntos: sum (h - h_b) dA + int contorno (h u - q_b).n. Vale lo mismo que la
restricción original (la diferencia es la de la base, que es cero) y la base da cero exacto, sin ruido de cuadratura.

Paso 23 (TR_SIG_ANCHO, TR_TALWEG): la submancha es una ELIPSE orientada con la ruta, sigma TR_SIG_CAUCE a lo largo y TR_SIG_ANCHO a
lo ancho, y la ruta va por el fondo del cauce del DEM de la PINN (_talweg). Con Sigma = R(th) diag(s^2, sn^2) R(th)^T y el campo afín
    u = c' + th' J (x - c) + (s'/s) a t + (sn'/sn) b n        (a, b: coordenadas a lo largo y a lo ancho; J = giro de 90°)
vale Sigma' = A Sigma + Sigma A^T (A = th' J + R diag(s'/s, sn'/sn) R^T) y por eso h_t + div(h u) = 0 sigue siendo exacto. th se
interpola entre nodos igual que la posición (th' = (th_1 - th_0) D'/DS), así la derivada automática y el campo coinciden.
Motivo (paso 22 contra Vera 2018): área de la sección y caudal del orden de los medidos, pero 210-330 m de ancho mojado contra 19-67 m
de los cauces, y por eso 1.0-1.9 m de espesor contra marcas de 2-7.4 m; con el espesor 2.5 veces mayor la velocidad de Voellmy
(U ~ sqrt(xi h S)) sube ~1.6 veces, hacia los 13-17 m/s medidos.

Supuestos (sin dato): TR_SIG_CAUCE = 50 m fija el espesor y por eso la velocidad y el alcance de la base. Con manchas alargadas a
lo largo del cauce (sigma 200-400 m) la base queda más delgada y el Correntoso se detiene en ~6.6 km en vez de ~13.7 km.
Velocidades de la base 3.5-7 m/s con xi = 500 (Vera 2018: 12-16 m/s): es el mismo límite que tienen las EDP.
Sensibilidad: la dinámica de las submanchas tiene umbrales (una se detiene, o un grupo más profundo la vuelve a poner en marcha) y
perturbaciones de 1e-5 en los pesos o el redondeo a float32 mueven el centro de masa final del Correntoso entre ~10 y ~11.9 km y su
frente entre 13.7 y 15.3 km (Pedregoso: 12.8-13.6 y 14.3-14.7 km). Es determinista en una misma máquina; la tabla D_k(t) se guarda
con la corrida (base_transporte.npz) y cargar_corrida la reutiliza, así la red siempre se evalúa sobre la base con que se entrenó.
"""
import numpy as np
import tensorflow as tf
from scipy.special import ndtr

BLOQUE = 96      # submanchas por bloque al evaluar la base: cada cauce se calcula en bloques de a lo más BLOQUE, uno tras otro (memoria)


def _talweg(topo, X, Y, W, pen, ds):
    """Paso 23: corre la ruta (X, Y) (nodos cada ds) al fondo del cauce del DEM de la PINN. En cada nodo se mira la sección a +-W
    (cada 5 m) y, en cada punto, la profundidad del cauce local: min(máximo a la izquierda, máximo a la derecha en 50 m) - z (0 en
    una ladera, así no se va al lado bajo de una sección inclinada). El camino es el más encajado sumado, con costo pen (corrimiento
    entre nodos)^2 y 0.01 m por metro de distancia al eje (sin cauce cerca, se queda en el eje), por programación dinámica. La
    cabecera (nodo 0) no se mueve. Devuelve la ruta corrida remuestreada cada ds y un resumen (corrimiento, profundidad elegida).
    Ojo: el DEM ALOS (12.5 m, de datos de ~30 m) muestra un cauce >= 2 m de hondo a +-100 m del eje solo en ~40-50 % de la ruta."""
    k = int(round(100.0 / ds))
    ker = np.ones(2 * k + 1) / (2 * k + 1)
    tx, ty = (np.convolve(np.pad(np.gradient(a), k, mode="edge"), ker, "valid") for a in (X, Y))
    nn = np.hypot(tx, ty)
    tx, ty = tx / nn, ty / nn
    off = np.arange(-W, W + 0.1, 5.0)
    Z = topo.dem_sample(topo.dem_s, *topo.local_to_utm(X[:, None] - off[None, :] * ty[:, None], Y[:, None] + off[None, :] * tx[:, None]))
    Z = np.where(np.isfinite(Z), Z, np.nanmax(Z))
    n, m = Z.shape
    w = int(round(50.0 / 5.0))                                             # profundidad del cauce local en +-50 m: 0 en una ladera
    dep = np.minimum(np.stack([Z[:, max(0, j - w):j + 1].max(1) for j in range(m)], 1),
                     np.stack([Z[:, j:j + w + 1].max(1) for j in range(m)], 1)) - Z
    Zr = -dep + 0.01 * np.abs(off)[None, :]                                # el más encajado; sin cauce, se queda en el eje
    P = pen * (off[:, None] - off[None, :]) ** 2
    cost = np.where(off == 0.0, Zr[0], np.inf)
    back = np.zeros((n, m), dtype=int)
    for i in range(1, n):
        tot = cost[None, :] + P
        back[i] = np.argmin(tot, axis=1)
        cost = Zr[i] + tot[np.arange(m), back[i]]
    j = int(np.argmin(cost))
    path = [j]
    for i in range(n - 1, 0, -1):
        j = back[i, j]
        path.append(j)
    jj = np.array(path[::-1])
    o = off[jj]
    o = np.convolve(np.pad(o, 1, mode="edge"), np.ones(3) / 3.0, "valid")      # quita el escalón de 5 m
    o[0] = 0.0                                                                  # la cabecera no se mueve
    Xn, Yn = X - o * ty, Y + o * tx
    s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(Xn), np.diff(Yn)))])
    su = np.arange(0.0, s[-1], ds)
    prof = dep[np.arange(n), jj]                                           # profundidad del cauce elegido
    res = dict(eje_encajado=float(np.mean(dep[:, int(np.argmin(np.abs(off)))] >= 2.0)),corrimiento_med=float(np.median(np.abs(o))), corrimiento_p90=float(np.percentile(np.abs(o), 90)),
               en_borde=float(np.mean(np.abs(off[jj]) >= W - 1.0)), prof_med=float(np.median(prof)),
               encajado=float(np.mean(prof >= 2.0)), offs=o, s_orig=ds * np.arange(n))
    return np.interp(su, s, Xn), np.interp(su, s, Yn), res


class BaseTransporte:
    def __init__(self, topo, fuente, verbose=True, tabla=None):
        """tabla: base_transporte.npz de una corrida (D_k(t) guardado al entrenar). Si se da, se usa en vez de integrar."""
        c = self.cfg = topo.cfg
        if fuente.tipo != "cauces":
            raise ValueError("BASE_TRANSPORTE = True necesita FUENTE_FORMA = 'cauces' (la base parte de las cabeceras)")
        self.topo, self.F = topo, fuente
        g, xi = c.g, c.xi_voellmy
        self.DS, self.DT = 25.0, 2.0
        self.SIG0, self.SIG_C, self.L_CONV = float(fuente.SIG), float(c.TR_SIG_CAUCE), float(c.TR_L_CONV)
        self.C_MAT = float(c.TR_C_MAT)
        self.amax = float(c.Tmax) + 400.0
        # ---------------- rutas ----------------
        self.SIG_N = float(c.TR_SIG_ANCHO) if c.TR_SIG_ANCHO is not None else self.SIG_C
        self.ANISO = c.TR_SIG_ANCHO is not None                  # paso 23: submanchas elípticas (angostas a lo ancho del cauce)
        self.rutas = {}
        PX, PY, PTH, offP, nP = [], [], [], {}, 0
        for nm in fuente.CAB:
            cadena = list(c.TR_RUTAS.get(nm, [nm]))
            if cadena[0] != nm or any(n not in topo.RIVERS for n in cadena):
                raise ValueError(f"TR_RUTAS['{nm}'] = {cadena}: tiene que empezar en '{nm}' y usar cauces de RIVERS_LATLON")
            xy, _, lfd, _ = topo.river_chain(cadena)
            ins = topo.dentro(xy[:, 0], xy[:, 1])
            k0 = int(np.argmax(ins))
            k1 = k0 + int(np.argmin(ins[k0:])) if not ins[k0:].all() else len(xy)
            s0 = float(c.FUENTE_CABECERA_S.get(nm, 0.0))        # paso 21: la ruta parte en la cabecera corrida (Turbio)
            if s0 > 0.0:
                sc_ = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy[k0:k1], axis=0).T))])
                k0 = k0 + int(np.searchsorted(sc_, s0))
            x0, y0, _ = fuente.CAB[nm]
            if np.hypot(*(xy[k0] - np.array([x0, y0]))) > 1.0:
                raise ValueError(f"La ruta de la base del {nm} no parte en su cabecera ({x0:.0f}, {y0:.0f})")
            xy = xy[k0:k1]
            s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
            su = np.arange(0.0, s[-1], self.DS)
            X, Y = np.interp(su, s, xy[:, 0]), np.interp(su, s, xy[:, 1])
            tal = None
            if c.TR_TALWEG:                                          # paso 23: la ruta al fondo del cauce del DEM de la PINN
                X, Y, tal = _talweg(topo, X, Y, float(c.TR_TALWEG_M), float(c.TR_TALWEG_PEN), self.DS)
                su = self.DS * np.arange(len(X))
                s = su
            tx, ty = np.gradient(X), np.gradient(Y)
            nn = np.hypot(tx, ty)
            tx, ty = tx / nn, ty / nn
            W = float(c.TR_SECCION_M)
            off = np.linspace(-W, W, int(2 * W / 12.5) + 1)
            Z = np.array([topo.dem_sample(topo.dem_s, *topo.local_to_utm(X - o * ty, Y + o * tx)) for o in off])
            zf = np.fmin.accumulate(np.nanmin(Z, axis=0))                 # fondo de la sección, sin pozos
            w = int(c.TR_SUAVE_M / self.DS) | 1
            zp = np.convolve(np.pad(zf, w // 2, mode="edge"), np.ones(w) / w, "valid")
            S = -np.gradient(zp, su)
            ne = int(c.TR_PROLONGA_M / self.DS)                          # prolongación recta fuera del dominio
            ex = self.DS * np.arange(1, ne + 1)
            X, Y = np.r_[X, X[-1] + tx[-1] * ex], np.r_[Y, Y[-1] + ty[-1] * ex]
            S = np.r_[S, np.full(ne, np.mean(S[-int(1000.0 / self.DS):]))]
            su = np.r_[su, su[-1] + ex]
            # orientación de las submanchas (paso 23, solo con TR_SIG_ANCHO): ángulo de la tangente suavizada en +-50 m, continuo
            k_ = int(round(50.0 / self.DS))
            ker = np.ones(2 * k_ + 1) / (2 * k_ + 1)
            gx_, gy_ = (np.convolve(np.pad(np.gradient(a), k_, mode="edge"), ker, "valid") for a in (X, Y))
            TH = np.unwrap(np.arctan2(gy_, gx_))
            self.rutas[nm] = dict(cadena=cadena, s=su, X=X, Y=Y, S=S, z=np.r_[zp, zp[-1] - np.cumsum(S[-ne:] * self.DS)],
                                  lfd0=float(lfd[k0]), s_dominio=float(s[-1]), TH=TH, talweg=tal)
            offP[nm] = nP
            nP += len(su)
            PX.append(X); PY.append(Y); PTH.append(TH)
        self.PX = tf.constant(np.concatenate(PX).astype(np.float32))
        self.PY = tf.constant(np.concatenate(PY).astype(np.float32))
        self.PTH = tf.constant(np.concatenate(PTH).astype(np.float32))
        # ---------------- submanchas (pulsos con la misma hora se juntan) ----------------
        horas = {}
        for m_, w_ in zip(fuente.PMU, fuente.PW):
            horas[round(float(m_), 3)] = horas.get(round(float(m_), 3), 0.0) + float(w_)
        z = np.linspace(-c.TR_Z_MAX, c.TR_Z_MAX, int(c.TR_K_SUB))
        phi = np.exp(-0.5 * z ** 2)
        phi /= phi.sum()
        self.DELTA = float(fuente.PSIG * (z[1] - z[0]) / 2.0)               # nacimiento de cada submancha
        self.DEP = 3.0 * self.DELTA                                         # sale 3 delta después
        tau, Wk, oP, nmax, cau = [], [], [], [], []
        for nm, (x0, y0, V) in fuente.CAB.items():
            for m_, w_ in horas.items():
                for zk, pk in zip(z, phi):
                    tau.append(m_ + fuente.PSIG * zk); Wk.append(V * w_ * pk)
                    oP.append(offP[nm]); nmax.append(len(self.rutas[nm]["s"]) - 2); cau.append(nm)
        self.tau, self.Wk, self.cau = np.asarray(tau), np.asarray(Wk), np.asarray(cau)
        self.K = len(tau)
        self.VOL = float(self.Wk.sum())
        self.P0 = ndtr(-self.tau / self.DELTA)                              # lo que habría nacido antes de t = 0: se descuenta
        self.Ak = self.Wk / (1.0 - self.P0)
        self.TAU = tf.constant(self.tau.astype(np.float32)[None, :])
        self.W = tf.constant(self.Ak.astype(np.float32)[None, :])
        self.P0_tf = tf.constant(self.P0.astype(np.float32)[None, :])
        self.OP = tf.constant(np.asarray(oP, np.int32)[None, :])
        self.NMAX = tf.constant(np.asarray(nmax, np.float32)[None, :])
        self._oP, self._nmax = np.asarray(oP, np.int32), np.asarray(nmax, np.float32)
        # ---------------- punto material autoconsistente (o la tabla guardada con la corrida) ----------------
        tq = np.arange(0.0, self.amax + self.DT, self.DT)
        self.NT = len(tq)
        self.de_tabla = tabla is not None
        if self.de_tabla:
            d = np.load(tabla)
            DTAB = np.asarray(d["D"], dtype=float)
            if DTAB.shape != (self.K, self.NT) or not np.allclose(d["tau"], self.tau) or not np.allclose(d["W"], self.Wk):
                raise ValueError(f"{tabla}: la tabla de la base no corresponde a esta config (submanchas o pulsos distintos)")
        else:
            DTAB = self._integrar(tq)
        for nm, R in self.rutas.items():
            ks = np.flatnonzero(self.cau == nm)
            Wc = self.Wk[ks]
            Df = DTAB[ks][:, -1]
            v = np.diff(DTAB[ks], axis=1) / self.DT
            R.update(ks=ks, frente=float(R["lfd0"] + Df.max()), centro=float(R["lfd0"] + (Wc * Df).sum() / Wc.sum()),
                     U_med=float(np.median(v[v > 0.5])) if (v > 0.5).any() else 0.0,
                     U_p90=float(np.percentile(v[v > 0.5], 90)) if (v > 0.5).any() else 0.0,
                     sale=float(Wc[Df > R["s_dominio"]].sum() / Wc.sum()))
        self.tq, self.DTAB_np = tq, DTAB
        self.DTAB = tf.constant(DTAB.astype(np.float32).ravel())
        self.OT = tf.constant((np.arange(self.K, dtype=np.int32) * self.NT)[None, :])
        # ---------------- máscara POR CAUCE: solo cerca de su ruta hay masa de sus submanchas ----------------
        # Cada punto se evalúa solo con las submanchas del cauce cuya ruta tiene cerca, y los cauces van uno después del otro
        # (campos). Con una sola máscara y todas las submanchas juntas, el paso 21 (3 cauces, 288 submanchas) armaba ~14 matrices
        # de ~420 000 puntos x 288 (464 MB cada una) a la vez y no cabía en los 12.9 GiB que TF tiene en la GPU.
        from scipy.spatial import cKDTree
        self.R_MASK = float(c.TR_R_MASK_SIG) * max(self.SIG0, self.SIG_C)
        self.GM = 50.0
        gx = np.arange(topo.x_min - 500.0, topo.x_max + 500.0, self.GM)
        gy = np.arange(topo.y_min - 500.0, topo.y_max + 500.0, self.GM)
        GX, GY = np.meshgrid(gx + 0.5 * self.GM, gy + 0.5 * self.GM)
        celdas = np.c_[GX.ravel(), GY.ravel()]
        self._mg = (float(gx[0]), float(gy[0]), len(gx), len(gy))
        self.grupos = []
        for nm, R in self.rutas.items():
            dm = cKDTree(np.c_[R["X"], R["Y"]]).query(celdas)[0] - 0.75 * self.GM
            MASK = tf.constant((dm < self.R_MASK).astype(np.float32))
            f32 = lambda a: tf.constant(np.asarray(a, np.float32)[None, :])
            todas = np.flatnonzero(self.cau == nm)
            for ks in np.array_split(todas, int(np.ceil(len(todas) / BLOQUE))):      # paso 22: bloques de a lo más BLOQUE
                self.grupos.append(dict(nombre=nm, MASK=MASK, TAU=f32(self.tau[ks]), W=f32(self.Ak[ks]), P0=f32(self.P0[ks]),
                                        NMAX=f32(self._nmax[ks]), OP=tf.constant(self._oP[ks][None, :]),
                                        OT=tf.constant((ks.astype(np.int32) * self.NT)[None, :])))
        if verbose:
            print(("Base de transporte (paso 18, tabla D_k(t) leída de la corrida): " if self.de_tabla else "Base de transporte (paso 18): ")
                  + f"{self.K} submanchas ({len(horas)} horas de pulso x {c.TR_K_SUB} x {len(fuente.CAB)} cauces) | "
                  f"sigma {self.SIG0:.0f} -> {self.SIG_C:.0f} m en {self.L_CONV:.0f} m"
                  + (f" a lo largo y {self.SIG_N:.0f} m a lo ancho" if self.ANISO else "") + f" | C del material {self.C_MAT:.2f} | "
                  f"velocidad de Voellmy con el espesor de la base (punto material)" + (" y la presión a lo largo de la ruta" if c.TR_PRESION else ""))
            for nm, R in self.rutas.items():
                print(f"  {nm:>11} ({'->'.join(R['cadena'])}): frente LFD {R['frente'] / 1e3:.1f} km, centro de masa final "
                      f"{R['centro'] / 1e3:.1f} km | U mediana {R['U_med']:.1f} m/s, p90 {R['U_p90']:.1f} | sale del dominio {100 * R['sale']:.0f} %")
                if R["talweg"] is not None:
                    T_ = R["talweg"]
                    print(f"  {'':>11}  talweg: corrida {T_['corrimiento_med']:.0f} m (p90 {T_['corrimiento_p90']:.0f}, en el borde de +-"
                          f"{c.TR_TALWEG_M:.0f} m {100 * T_['en_borde']:.0f} %) | cauce encajado >= 2 m en {100 * T_['encajado']:.0f} % "
                          f"(en el eje 2015: {100 * T_['eje_encajado']:.0f} %; profundidad mediana {T_['prof_med']:.1f} m)")

    def _integrar(self, tq):
        """D_k(t) de cada submancha: punto material de Voellmy con el espesor de la base en su centro (paso de 1 s, semi-implícito
        en la fricción turbulenta). Ojo: el resultado depende de umbrales (una submancha que se detiene, o que un grupo más
        profundo vuelve a poner en marcha), y perturbaciones de 1e-5 en los pesos mueven el centro de masa final del Correntoso
        ~1 km. Es determinista en una misma máquina; por eso la tabla se guarda con la corrida (guardar) y cargar_corrida la lee."""
        c = self.cfg
        g, xi, rmg = c.g, c.xi_voellmy, c.rho_m * c.g

        def mu_eff(h):
            return c.mu0 * (1 + c.alpha_C * (self.C_MAT - c.C0)) * np.exp(-c.alpha_p * c.lambda_0 * rmg * h / (rmg * h + c.p_ref))
        DTAB = np.zeros((self.K, len(tq)))
        ti = np.arange(0.0, self.amax + 2.0, 1.0)
        for nm, R in self.rutas.items():
            ks = np.flatnonzero(self.cau == nm)
            tk, Wc = self.tau[ks], self.Wk[ks]
            D, U = np.zeros(len(ks)), np.zeros(len(ks))
            hist = np.zeros((len(ti), len(ks)))
            for it, t in enumerate(ti):
                hist[it] = D
                m = self.Ak[ks] * (ndtr((t - tk) / self.DELTA) - self.P0[ks])
                sj, nj = self.sigma_np(D), self.sigma_n_np(D)        # a lo largo y a lo ancho (iguales hasta el paso 22)
                dd = D[:, None] - D[None, :]
                e = m[None, :] / (2 * np.pi * sj[None, :] * nj[None, :]) * np.exp(-0.5 * dd ** 2 / sj[None, :] ** 2)
                h = e.sum(1)
                dhds = (-e * dd / sj[None, :] ** 2).sum(1) if c.TR_PRESION else 0.0       # paso 22: presión a lo largo de la ruta
                Sk = np.interp(D, R["s"], R["S"])
                act = t > tk + self.DEP
                Un = (U + g * (Sk - dhds - mu_eff(np.maximum(h, 1e-3)) / np.sqrt(1 + Sk ** 2))) / (1 + g * U / (xi * (h + c.h_dry)))
                Un = np.where(act, np.maximum(Un, 0.0), 0.0)
                D = np.minimum(D + 0.5 * (U + Un), R["s"][-2])
                U = Un
            DTAB[ks] = np.stack([np.interp(tq, ti, hist[:, j]) for j in range(len(ks))])
        return DTAB

    def guardar(self, path):
        """Tabla D_k(t) (y con qué submanchas se hizo): cargar_corrida la usa para reconstruir exactamente la misma base."""
        np.savez(path, D=self.DTAB_np, tau=self.tau, W=self.Wk, t=self.tq)

    # ------------------------------------------------------------------ numpy
    def sigma_np(self, D):
        """sigma a lo largo de la ruta."""
        return self.SIG_C + (self.SIG0 - self.SIG_C) * np.exp(-np.asarray(D) / self.L_CONV)

    def sigma_n_np(self, D):
        """sigma a lo ancho del cauce (paso 23; = sigma_np con TR_SIG_ANCHO = None)."""
        return self.SIG_N + (self.SIG0 - self.SIG_N) * np.exp(-np.asarray(D) / self.L_CONV)

    def G_np(self, t):
        """Fracción del volumen nacida hasta t."""
        t = np.maximum(np.asarray(t, dtype=float), 0.0)
        return (self.Ak * (ndtr((t[..., None] - self.tau) / self.DELTA) - self.P0)).sum(-1) / self.VOL

    def Gp_np(self, t):
        t = np.asarray(t, dtype=float)
        z = (t[..., None] - self.tau) / self.DELTA
        return (self.Ak * np.exp(-0.5 * z * z)).sum(-1) / (self.DELTA * np.sqrt(2.0 * np.pi) * self.VOL)

    # ------------------------------------------------------------------ TF
    def G(self, t):
        zt = (tf.maximum(t, 0.0)[..., None] - self.TAU[0]) / self.DELTA
        return tf.reduce_sum(self.W[0] * (0.5 * (1.0 + tf.math.erf(zt / np.sqrt(2.0))) - self.P0_tf[0]), axis=-1) / self.VOL

    def Gp(self, t):
        zt = (t[..., None] - self.TAU[0]) / self.DELTA
        return tf.reduce_sum(self.W[0] * tf.exp(-0.5 * zt * zt), axis=-1) / (self.DELTA * np.sqrt(2.0 * np.pi) * self.VOL)

    def campos(self, x, y, t, tasa=False):
        """(h_b, qx_b, qy_b) [y tasa_b] en (x, y, t) de forma (N, 1). Solo se calcula en los puntos a menos de R_MASK de alguna
        ruta (en el resto vale 0: a 6 sigma la gaussiana es < 1e-8 de su máximo)."""
        x0, y0, nx, ny = self._mg
        ix = tf.clip_by_value(tf.cast(tf.floor((x[:, 0] - x0) / self.GM), tf.int32), 0, nx - 1)
        iy = tf.clip_by_value(tf.cast(tf.floor((y[:, 0] - y0) / self.GM), tf.int32), 0, ny - 1)
        celda = iy * nx + ix
        n = tf.shape(x, out_type=tf.int64)[0:1]
        outs = None
        for g in self.grupos:                      # un bloque a la vez: el siguiente espera al anterior (control_dependencies)
            with tf.control_dependencies([] if outs is None else [outs[0]]):
                idx = tf.where(tf.gather(g["MASK"], celda) > 0.5)
            sel = lambda a, idx=idx: tf.gather(a[:, 0], idx[:, 0])[:, None]
            o = [tf.scatter_nd(idx, oi, n) for oi in self._campos(sel(x), sel(y), sel(t), tasa, g)]
            outs = o if outs is None else [a + b for a, b in zip(outs, o)]
        return tuple(tf.reshape(o, (-1, 1)) for o in outs)

    def tasa(self, x, y, t):
        return self.campos(x, y, t, tasa=True)[3]

    def _campos(self, x, y, t, tasa, g):
        # distancia recorrida: tabla D_k(t) (la derivada de la interpolación lineal es la de la derivada automática)
        tc = tf.clip_by_value(t, 0.0, self.amax - 1e-3)
        it = tf.floor(tc / self.DT)
        ft = tc / self.DT - it
        i0 = tf.cast(it, tf.int32) + g["OT"]                                  # (M, K del cauce)
        D0, D1 = tf.gather(self.DTAB, i0), tf.gather(self.DTAB, i0 + 1)
        D = D0 + ft * (D1 - D0)
        dD = (D1 - D0) / self.DT * tf.cast((t > 0.0) & (t < self.amax - 1e-3), t.dtype)
        # posición sobre la ruta
        js = tf.minimum(tf.floor(D / self.DS), g["NMAX"])
        fs = D / self.DS - js
        j0 = tf.cast(js, tf.int32) + g["OP"]
        X0, X1 = tf.gather(self.PX, j0), tf.gather(self.PX, j0 + 1)
        Y0, Y1 = tf.gather(self.PY, j0), tf.gather(self.PY, j0 + 1)
        cx, cy = X0 + fs * (X1 - X0), Y0 + fs * (Y1 - Y0)
        vx, vy = (X1 - X0) * (dD / self.DS), (Y1 - Y0) * (dD / self.DS)
        # ancho
        ex = tf.exp(-D / self.L_CONV)
        s = self.SIG_C + (self.SIG0 - self.SIG_C) * ex
        rate = -(self.SIG0 - self.SIG_C) / self.L_CONV * ex * dD / s         # sigma'/sigma
        zt = (t - g["TAU"]) / self.DELTA
        m = g["W"] * (0.5 * (1.0 + tf.math.erf(zt / np.sqrt(2.0))) - g["P0"])
        dx, dy = x - cx, y - cy
        if self.ANISO:
            # paso 23: elipse orientada con la ruta (angulo th, interpolado como la posición: gira a om = th') con sigma s a lo largo
            # y sn a lo ancho. Campo afín u = c' + om J (x - c) + (s'/s) a t + (sn'/sn) b n (a, b: coordenadas a lo largo y a lo
            # ancho): con Sigma = R diag(s^2, sn^2) R^T, Sigma' = A Sigma + Sigma A^T y h_t + div(h u) = 0 exacto (como el isótropo)
            T0, T1 = tf.gather(self.PTH, j0), tf.gather(self.PTH, j0 + 1)
            th = T0 + fs * (T1 - T0)
            om = (T1 - T0) * (dD / self.DS)
            ct, st = tf.cos(th), tf.sin(th)
            sn = self.SIG_N + (self.SIG0 - self.SIG_N) * ex
            rn = -(self.SIG0 - self.SIG_N) / self.L_CONV * ex * dD / sn
            a = dx * ct + dy * st
            b = dy * ct - dx * st
            N = tf.exp(-0.5 * (tf.square(a / s) + tf.square(b / sn))) / (2.0 * np.pi * s * sn)
            mN = m * N
            ra, rb = rate * a, rn * b
            qx = tf.reduce_sum(mN * (vx - om * dy + ra * ct - rb * st), axis=1)
            qy = tf.reduce_sum(mN * (vy + om * dx + ra * st + rb * ct), axis=1)
        else:
            N = tf.exp(-0.5 * (tf.square(dx) + tf.square(dy)) / tf.square(s)) / (2.0 * np.pi * tf.square(s))
            mN = m * N
            qx = tf.reduce_sum(mN * (vx + rate * dx), axis=1)
            qy = tf.reduce_sum(mN * (vy + rate * dy), axis=1)
        h = tf.reduce_sum(mN, axis=1)
        if not tasa:
            return h, qx, qy
        md = g["W"] * tf.exp(-0.5 * zt * zt) / (self.DELTA * np.sqrt(2.0 * np.pi))
        return h, qx, qy, tf.reduce_sum(md * N, axis=1)

    def resumen(self):
        """Valores para derivados.json."""
        return {nm: dict(cadena=R["cadena"], frente_lfd_m=R["frente"], centro_final_lfd_m=R["centro"], U_mediana=R["U_med"],
                         U_p90=R["U_p90"], sale_del_dominio=R["sale"], sigma_ancho=self.SIG_N,
                         talweg=None if R["talweg"] is None else {k: v for k, v in R["talweg"].items() if not isinstance(v, np.ndarray)})
                for nm, R in self.rutas.items()}
