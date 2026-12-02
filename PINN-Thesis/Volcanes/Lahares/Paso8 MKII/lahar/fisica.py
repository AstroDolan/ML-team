"""Aguas someras 2D con z_b fijo, 5 EDP para (h, u, v, C, p).

  masa    h_t + (hu)_x + (hv)_y = tasa(x, y, t)        (tasa = 0 salvo con la cola de la fuente, paso 15)
  mom_x   u_t + u u_x + v u_y + g (h + z_b)_x + mu_eff g cos(theta) w u/|u| + g |u| u / (xi (h + h_dry)) = 0
  mom_y   (igual en y)
  C       C_t + u C_x + v C_y = 0                                     (kappa_C = 0: transporte puro)
  p       p_t + u p_x + v p_y = (p_eq - p) / tau_p
  mu_eff = mu0 (1 + alpha_C (C - C0)) exp(-alpha_p p / (rho_m g h + p_ref))
  p_eq   = rho_f g h + chi_p (rho_m - rho_f) g h C/(C + C_star) |u|/(|u| + u_star)
  w      = h/(h + H_WET)  apaga la fricción de Coulomb de forma suave en lo seco

Fricción con reposo (paso 25, MU_ESTATICA): con la regularización mu g u/|u| la fricción de un depósito quieto es 0 y el residuo de
momento ahí es todo el empuje g grad(h + z_b): la ecuación pedía que reptara a ~sqrt(eps_u) = 0.03 m/s (y eso movía masa). La ley de
Coulomb real es de conjunto: en reposo la fricción T toma cualquier valor con |T| <= tau, y en movimiento T = tau u/|u|. Se escribe como
T = Proj_B(tau)(T + gamma u) para cualquier gamma > 0. Con R = todo el momento menos Coulomb y T = -R, el residuo es
    r = R + Proj_B(tau)(-R + gamma u),      tau = g cos(theta) w [mu_eff + (MU_ESTATICA - mu_eff) exp(-|u|^2/FRIC_UC^2)]
  quieto, |R| <= tau: r = 0 exacto | quieto, |R| > tau: r = R (1 - tau/|R|), el empuje que sobra
  reptando a u con |R| <= tau: r = gamma u (cuesta, no es gratis) | moviéndose: r = R + tau u/|u| (la ley de siempre, con gamma |u| >> |R|)

Los parámetros del cierre son tf.Variable: una tf.function los lee en cada llamada. Antes eran globales de
Python, que tf.function congela al trazar: cambiar mu0 en una celda no cambiaba el entrenamiento ya trazado.
La cola de la fuente (paso 15) solo entra en la masa: el material nuevo toma C y p del lugar donde entra (el anillo, que
aguas arriba no tiene nada más: su C es el de la fuente) y p relaja a p_eq en tau_p = 120 s, mucho menos que la cola.
Derivadas: una llamada a tape.gradient por campo con [x, y, t] (5 en total; antes 14 + 2 de segundo orden para
kappa_C, que valía 0). (hu)_x se arma con la regla del producto: h_x u + h u_x.
"""
import tensorflow as tf

PARAMS = ["mu0", "alpha_C", "alpha_p", "C0", "p_ref", "tau_p", "chi_p", "rho_m", "rho_f",
          "xi_voellmy", "h_dry", "H_WET", "u_star", "C_star", "eps_u"]


class Fisica:
    def __init__(self, topo, fuente=None):
        c = self.cfg = topo.cfg
        self.topo = topo
        self.fuente = fuente if (fuente is not None and fuente.cola) else None     # solo hace falta con cola
        self.g = float(c.g)
        self.par = {k: tf.Variable(float(c[k]), dtype=tf.float32, trainable=False, name=k) for k in PARAMS}
        p_scale = c.rho_m * c.g * c.h_scale
        # escalas de los residuos (masa, mom_x, mom_y, C, p)
        self.SC_PDE = [c.h_scale / c.Tmax, 0.1 * c.g * topo.S_ref, 0.1 * c.g * topo.S_ref, c.Cmax / c.Tmax, p_scale / c.Tmax]
        self.ESTATICA = c.MU_ESTATICA is not None               # paso 25: fricción de Coulomb con reposo
        if self.ESTATICA:
            if min(float(c.MU_ESTATICA), float(c.FRIC_GAMMA), float(c.FRIC_UC)) <= 0.0:
                raise ValueError("MU_ESTATICA, FRIC_GAMMA y FRIC_UC tienen que ser > 0 (MU_ESTATICA = None para apagarla)")
            self.par.update({k: tf.Variable(float(c[k]), dtype=tf.float32, trainable=False, name=k)
                             for k in ("MU_ESTATICA", "FRIC_GAMMA", "FRIC_UC")})

    def __getattr__(self, k):
        par = self.__dict__.get("par", {})
        if k in par:
            return par[k]
        raise AttributeError(k)

    # ------------------------------------------------------------------ cierres
    def mu_eff(self, C, p, h):
        return self.mu0 * (1.0 + self.alpha_C * (C - self.C0)) * tf.exp(-self.alpha_p * p / (self.rho_m * self.g * h + self.p_ref))

    def p_eq(self, h, C, u, v):
        speed = tf.sqrt(u ** 2 + v ** 2 + self.eps_u)
        phiC = C / (C + self.C_star)
        return self.rho_f * self.g * h + self.chi_p * (self.rho_m - self.rho_f) * self.g * h * phiC * speed / (speed + self.u_star)

    def coulomb_con_reposo(self, Rx, Ry, u, v, mu, gcw):
        """(f_mx, f_my) con la fricción de Coulomb en la forma de proyección (paso 25). mu: mu_eff; gcw = g cos(theta) w."""
        s2 = u ** 2 + v ** 2
        mu_s = tf.maximum(self.MU_ESTATICA, mu)                        # nunca por debajo de la dinámica
        tau = gcw * (mu + (mu_s - mu) * tf.exp(-s2 / self.FRIC_UC ** 2))
        ax, ay = -Rx + self.FRIC_GAMMA * u, -Ry + self.FRIC_GAMMA * v
        k = tf.minimum(1.0, tau / tf.sqrt(ax ** 2 + ay ** 2 + 1e-12))  # proyección a la bola de radio tau
        return Rx + k * ax, Ry + k * ay

    # ------------------------------------------------------------------ residuos
    @staticmethod
    def derivadas(campos, x, y, t):
        """Campos y sus derivadas primeras: dict con h, u, v, C, p y d[campo] = (_x, _y, _t)."""
        with tf.GradientTape(persistent=True) as tape:
            tape.watch([x, y, t])
            F = campos(x, y, t)
        d = {}
        for n, f in zip("huvCp", F):
            d[n] = tape.gradient(f, [x, y, t], unconnected_gradients=tf.UnconnectedGradients.ZERO)
        del tape
        return dict(zip("huvCp", F)), d

    def residuos_de(self, F, d, zbx, zby, tasa=None):
        """Álgebra de las 5 EDP con campos F y derivadas d dadas (sirve para la red o para campos analíticos).
        tasa: término fuente de la masa en esos puntos (None = 0)."""
        g = self.g
        h, u, v, C, p = (F[k] for k in "huvCp")
        (h_x, h_y, h_t), (u_x, u_y, u_t), (v_x, v_y, v_t), (C_x, C_y, C_t), (p_x, p_y, p_t) = (d[k] for k in "huvCp")
        f_mass = h_t + (h_x * u + h * u_x) + (h_y * v + h * v_y)
        if tasa is not None:
            f_mass = f_mass - tasa
        h_p = tf.nn.relu(h)
        wet = h_p / (h_p + self.H_WET)
        speed = tf.sqrt(u ** 2 + v ** 2 + self.eps_u)
        turb = g * speed / (self.xi_voellmy * (h_p + self.h_dry))
        if self.ESTATICA:                                              # paso 25: Coulomb con reposo (ver arriba)
            Rx = u_t + u * u_x + v * u_y + g * (h_x + zbx) + turb * u
            Ry = v_t + u * v_x + v * v_y + g * (h_y + zby) + turb * v
            f_mx, f_my = self.coulomb_con_reposo(Rx, Ry, u, v, self.mu_eff(C, p, h_p),
                                                 g / tf.sqrt(1.0 + zbx ** 2 + zby ** 2) * wet)
        else:
            fric = self.mu_eff(C, p, h_p) * g / tf.sqrt(1.0 + zbx ** 2 + zby ** 2) * wet / (speed + self.eps_u)
            f_mx = u_t + u * u_x + v * u_y + g * (h_x + zbx) + (fric + turb) * u
            f_my = v_t + u * v_x + v * v_y + g * (h_y + zby) + (fric + turb) * v
        f_C = C_t + u * C_x + v * C_y
        f_p = p_t + u * p_x + v * p_y - (self.p_eq(h_p, C, u, v) - p) / self.tau_p
        return f_mass, f_mx, f_my, f_C, f_p

    def residuos(self, campos, x, y, t):
        """(f_mass, f_mx, f_my, f_C, f_p) y h en los puntos (x, y, t)."""
        F, d = self.derivadas(campos, x, y, t)
        zb = self.topo.zb_interp(x, y)
        tasa = self.fuente.tasa(x, y, t) if self.fuente is not None else None
        return self.residuos_de(F, d, zb[:, 1:2], zb[:, 2:3], tasa), F["h"]
