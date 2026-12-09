"""Red: (x, y, t) -> [crudas, z_b~, Fourier features] -> MLP -> ansatz duro -> (h, u, v, C, p).

Entrada (N_IN = 4 + 2*(3*FF_M_XY) + 2*(2*FF_M_T) = 452; 453 con VALLE_ENTRADA):
  - crudas: x~, y~ (centro del dominio -> 0, bordes -> ±1), z_b~ = (z_b - media)/desv, [valle~], tau
    valle~ (paso 14) = (ln área aportante - media)/desv (topografia._preparar_valle): alto en las quebradas. Con
    Fourier features de longitud de onda >= ~220 m la red no puede dibujar un cauce de 100-200 m que serpentea
    10 km; con valle~ le basta una función creciente de una entrada
  - Fourier espaciales: [cos, sin](2 pi B_xy [x, y]/FF_L), B_xy ~ N(0, sigma^2) con sigma en FF_SIGMAS_XY
  - Fourier temporales: [cos, sin](2 pi B_t tau)
  tau = log(1 + t/T_LOG0)/log(1 + Tmax/T_LOG0) con LOG_TIME (si no, t/Tmax): con T_LOG0 = 60 s los primeros
  600 s ocupan ~48 % del rango de entrada en vez del 7 %. omega y las EDP usan el t físico.
  z_b~ (y valle~) tienen derivada propia (tf.custom_gradient) con el gradiente interpolado de su grilla, porque
  zb_interp corta el gradiente: sin eso dh/dx quedaría incompleta en las EDP.
Ansatz (última capa en cero: en la época 0 la red ES la condición inicial; en t = 0 lo es siempre):
  omega = 1 - exp(-t/t_ramp)
  h = softplus(softplus^-1(h0) + omega h_raw h_scale)                      h >= 0
      con la fuente por cauces (etapa 2, paso 16) la base es h_fuente(x, y, t) = h_total G(t), lo inyectado hasta t, en vez
      de h0 = 0: en t = 0 vale 0 y en la época 0 la red es la fuente acumulándose en el lugar (cumple la masa con su término
      fuente). Con h0 = 0 de base, softplus(-16) tiene gradiente ~1e-7 y la red no puede encender la fuente: en 300 épocas
      no generaba nada de volumen (la solución trivial). El anillo (pasos <= 15) sigue con h0
  u = omega u_raw u_scale,  v = omega v_raw u_scale
  Base de transporte (paso 18, BASE_TRANSPORTE): h0 = h_b (lo inyectado BAJANDO por los cauces, lahar/transporte.py) y
      u = q_b/h_b + omega u_raw u_scale: con la última capa en cero la red ES la base, que cumple la masa exacta y da cero en
      todas las restricciones integrales. C0 = TR_C_MAT uniforme
  Cierre fijo (paso 19, TR_CIERRE_FIJO): C = TR_C_MAT sin corrección (la salida C_raw no se usa) y
      p = rho_m g h [lam_lo + (lam_hi - lam_lo) sigmoid(logit s1 + omega p_raw)],  lam_lo = rho_f/rho_m,
      lam_hi = lam_lo + chi_p (1 - lam_lo) C/(C + C_star) = máximo de p_eq/(rho_m g h) del cierre (~0.70), s1 tal que lambda = lambda_0
      en t = 0. En el paso 18 la red bajó C a 0.03 y subió lambda a 1 para quitarle fricción al flujo
  p = g h [rho_f + (rho_m - rho_f) sigmoid(logit s0 + omega p_raw)]         rho_f/rho_m < lambda < 1
  C = Cmax sigmoid(logit(C0/Cmax) + omega C_raw)
"""
import numpy as np
import tensorflow as tf

SPEC = tf.TensorSpec([None, 1], tf.float32)


class Red:
    def __init__(self, topo, fuente, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.fuente = topo, fuente
        self.FF_L = max(topo.x_scale, topo.y_scale)
        rng = np.random.default_rng(c.FF_SEED)
        self.B_XY = np.concatenate([rng.normal(0.0, s, (2, c.FF_M_XY)) for s in c.FF_SIGMAS_XY], 1).astype(np.float32)
        self.B_T = np.concatenate([rng.normal(0.0, s, (1, c.FF_M_T)) for s in c.FF_SIGMAS_T], 1).astype(np.float32)
        self._BXY = tf.constant(2.0 * np.pi * self.B_XY)
        self._BT = tf.constant(2.0 * np.pi * self.B_T)
        GX, GY = np.meshgrid(np.linspace(topo.x_min, topo.x_max, 121, dtype=np.float32),
                             np.linspace(topo.y_min, topo.y_max, 121, dtype=np.float32))
        zs = np.asarray(topo.zb(tf.constant(GX.reshape(-1, 1)), tf.constant(GY.reshape(-1, 1)))).ravel()
        self.ZB_MEAN, self.ZB_STD = float(zs.mean()), float(max(zs.std(), 1e-3))
        self.VALLE = bool(c.VALLE_ENTRADA)
        self.VALLE_MEAN = self.VALLE_STD = None
        if self.VALLE:
            vs = np.asarray(topo.valle_interp(tf.constant(GX.reshape(-1, 1)), tf.constant(GY.reshape(-1, 1))))[:, 0]
            self.VALLE_MEAN, self.VALLE_STD = float(vs.mean()), float(max(vs.std(), 1e-3))
        self.N_IN = 4 + int(self.VALLE) + 2 * self.B_XY.shape[1] + 2 * self.B_T.shape[1]
        self._log_den = float(np.log1p(c.Tmax / c.T_LOG0))
        s0 = (c.lambda_0 * c.rho_m - c.rho_f) / (c.rho_m - c.rho_f)
        self.P_LOGIT_S0 = float(np.log(s0 / (1.0 - s0)))
        # paso 19 (TR_CIERRE_FIJO): C fija y lambda = p/(rho_m g h) en [rho_f/rho_m, lambda_eq,max]
        self.CIERRE_FIJO = bool(c.TR_CIERRE_FIJO)
        self.LAM_LO, self.LAM_HI = c.rho_f / c.rho_m, 1.0
        if self.CIERRE_FIJO:
            if fuente.base is None:
                raise ValueError("TR_CIERRE_FIJO = True necesita BASE_TRANSPORTE = True (C fija = la del material de la base)")
            Cm = float(fuente.base.C_MAT)
            self.LAM_HI = self.LAM_LO + c.chi_p * (1.0 - self.LAM_LO) * Cm / (Cm + c.C_star)    # p_eq con |u| -> infinito
            if not self.LAM_LO < c.lambda_0 < self.LAM_HI:
                raise ValueError(f"lambda_0 = {c.lambda_0} tiene que estar en ({self.LAM_LO:.3f}, {self.LAM_HI:.3f}) con TR_CIERRE_FIJO")
            s1 = (c.lambda_0 - self.LAM_LO) / (self.LAM_HI - self.LAM_LO)
            self.P_LOGIT_S0 = float(np.log(s1 / (1.0 - s1)))

        inp = tf.keras.Input(shape=(self.N_IN,))
        z = inp
        for _ in range(c.N_LAYERS):
            z = tf.keras.layers.Dense(c.N_HIDDEN, activation="swish")(z)
        out = tf.keras.layers.Dense(5, activation="linear", kernel_initializer="zeros", bias_initializer="zeros")(z)
        self.model = tf.keras.Model(inputs=inp, outputs=out)
        self.evaluar = tf.function(self.campos, input_signature=[SPEC] * 3)   # para diagnósticos (una sola traza)

        zb_in = self

        @tf.custom_gradient
        def _zb_feature(xm, ym):
            out_ = zb_in.topo.zb_interp(xm, ym)
            gx, gy = out_[:, 1:2] / zb_in.ZB_STD, out_[:, 2:3] / zb_in.ZB_STD

            def grad(dz):
                return dz * gx, dz * gy
            return (out_[:, 0:1] - zb_in.ZB_MEAN) / zb_in.ZB_STD, grad
        self._zb_feature = _zb_feature

        @tf.custom_gradient
        def _valle_feature(xm, ym):
            out_ = zb_in.topo.valle_interp(xm, ym)
            gx, gy = out_[:, 1:2] / zb_in.VALLE_STD, out_[:, 2:3] / zb_in.VALLE_STD

            def grad(dz):
                return dz * gx, dz * gy
            return (out_[:, 0:1] - zb_in.VALLE_MEAN) / zb_in.VALLE_STD, grad
        self._valle_feature = _valle_feature
        if verbose:
            vtxt = f" y valle~ [ln A {self.VALLE_MEAN:.1f} ± {self.VALLE_STD:.1f}]" if self.VALLE else ""
            print(f"Red {c.N_LAYERS} x {c.N_HIDDEN} | {self.N_IN} entradas ({4 + int(self.VALLE)} crudas con z_b~ "
                  f"[{self.ZB_MEAN:.0f} ± {self.ZB_STD:.0f} m]{vtxt}, {2 * self.B_XY.shape[1]} Fourier espaciales, "
                  f"{2 * self.B_T.shape[1]} temporales) | tiempo {'logarítmico, T_LOG0 = %.0f s' % c.T_LOG0 if c.LOG_TIME else 'lineal t/Tmax'}")

    def tau(self, t):
        c = self.cfg
        return tf.math.log1p(t / c.T_LOG0) / self._log_den if c.LOG_TIME else t / c.Tmax

    def entrada(self, x, y, t):
        T = self.topo
        tn = self.tau(t)
        ph_xy = tf.matmul(tf.concat([(x - T.x_center) / self.FF_L, (y - T.y_center) / self.FF_L], axis=1), self._BXY)
        ph_t = tf.matmul(tn, self._BT)
        crudas = [(x - T.x_center) / T.x_scale, (y - T.y_center) / T.y_scale, self._zb_feature(x, y)]
        if self.VALLE:
            crudas.append(self._valle_feature(x, y))
        return tf.concat(crudas + [tn, tf.cos(ph_xy), tf.sin(ph_xy), tf.cos(ph_t), tf.sin(ph_t)], axis=1)

    def campos(self, x, y, t):
        """(h, u, v, C, p) en (x, y, t) físicos [m, m, s], tensores (N, 1). Diferenciable en x, y, t."""
        c, F = self.cfg, self.fuente
        raw = self.model(self.entrada(x, y, t))
        omega = 1.0 - tf.exp(-t / c.t_ramp)
        ub = vb = 0.0
        if F.base is not None:                                             # paso 18: lo inyectado bajando por los cauces
            h0, qx, qy = F.base.campos(x, y, t)
            ub, vb = qx / (h0 + 1e-6), qy / (h0 + 1e-6)                    # velocidad de la base (0 lejos de ella)
        else:
            h0 = F.h_fuente(x, y, t) if F.tipo == "cauces" else F.h0(x, y)  # base del ansatz: h0, o lo inyectado hasta t
        inv_sp_h0 = h0 + tf.math.log(tf.clip_by_value(1.0 - tf.exp(-h0), 1e-7, 1.0))
        h = tf.nn.softplus(inv_sp_h0 + omega * raw[:, 0:1] * c.h_scale)
        u = ub + omega * raw[:, 1:2] * c.u_scale
        v = vb + omega * raw[:, 2:3] * c.u_scale
        if self.CIERRE_FIJO:                                               # paso 19: C y lambda no son perillas de fricción
            C = F.base.C_MAT + 0.0 * h
            lam = self.LAM_LO + (self.LAM_HI - self.LAM_LO) * tf.math.sigmoid(self.P_LOGIT_S0 + omega * raw[:, 4:5])
            return h, u, v, C, c.rho_m * c.g * tf.nn.relu(h) * lam
        C0n = tf.clip_by_value(F.C0(x, y) / c.Cmax, 1e-7, 1.0 - 1e-7)
        C = c.Cmax * tf.math.sigmoid(tf.math.log(C0n / (1.0 - C0n)) + omega * raw[:, 3:4])
        p = c.g * tf.nn.relu(h) * (c.rho_f + (c.rho_m - c.rho_f) * tf.math.sigmoid(self.P_LOGIT_S0 + omega * raw[:, 4:5]))
        return h, u, v, C, p

    def evaluar_np(self, x, y, t, chunk=65536):
        """Igual que campos, con arrays numpy de cualquier forma (t escalar o array). Devuelve 5 arrays numpy."""
        x = np.asarray(x, np.float32)
        shp = x.shape
        x = x.reshape(-1, 1)
        y = np.asarray(y, np.float32).reshape(-1, 1)
        t = np.broadcast_to(np.asarray(t, np.float32), shp).reshape(-1, 1)
        outs = [[] for _ in range(5)]
        for i in range(0, x.shape[0], chunk):
            F = self.evaluar(tf.constant(x[i:i + chunk]), tf.constant(y[i:i + chunk]), tf.constant(t[i:i + chunk]))
            for k in range(5):
                outs[k].append(np.asarray(F[k]))
        return tuple(np.concatenate(o).reshape(shp) for o in outs)

    def guardar(self, path):
        np.savez(path, *self.model.get_weights(), B_XY=self.B_XY, B_T=self.B_T)

    def cargar(self, path):
        d = np.load(path)
        if not (np.array_equal(d["B_XY"], self.B_XY) and np.array_equal(d["B_T"], self.B_T)):
            raise ValueError("Las Fourier features guardadas no coinciden con FF_SEED/FF_* de la config")
        n = len([k for k in d.files if k.startswith("arr_")])
        self.model.set_weights([d[f"arr_{i}"] for i in range(n)])
