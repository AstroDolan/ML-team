"""Aguas someras 2D con z_b fijo, 5 EDP para (h, u, v, C, p).

  masa    h_t + (hu)_x + (hv)_y = 0
  mom_x   u_t + u u_x + v u_y + g (h + z_b)_x + mu_eff g cos(theta) w u/|u| + g |u| u / (xi (h + h_dry)) = 0
  mom_y   (igual en y)
  C       C_t + u C_x + v C_y = 0                                     (kappa_C = 0: transporte puro)
  p       p_t + u p_x + v p_y = (p_eq - p) / tau_p
  mu_eff = mu0 (1 + alpha_C (C - C0)) exp(-alpha_p p / (rho_m g h + p_ref))
  p_eq   = rho_f g h + chi_p (rho_m - rho_f) g h C/(C + C_star) |u|/(|u| + u_star)
  w      = h/(h + H_WET)  apaga la fricción de Coulomb de forma suave en lo seco

Los parámetros del cierre son tf.Variable: una tf.function los lee en cada llamada. Antes eran globales de
Python, que tf.function congela al trazar: cambiar mu0 en una celda no cambiaba el entrenamiento ya trazado.
Derivadas: una llamada a tape.gradient por campo con [x, y, t] (5 en total; antes 14 + 2 de segundo orden para
kappa_C, que valía 0). (hu)_x se arma con la regla del producto: h_x u + h u_x.
"""
import tensorflow as tf

PARAMS = ["mu0", "alpha_C", "alpha_p", "C0", "p_ref", "tau_p", "chi_p", "rho_m", "rho_f",
          "xi_voellmy", "h_dry", "H_WET", "u_star", "C_star", "eps_u"]


class Fisica:
    def __init__(self, topo):
        c = self.cfg = topo.cfg
        self.topo = topo
        self.g = float(c.g)
        self.par = {k: tf.Variable(float(c[k]), dtype=tf.float32, trainable=False, name=k) for k in PARAMS}
        p_scale = c.rho_m * c.g * c.h_scale
        # escalas de los residuos (masa, mom_x, mom_y, C, p)
        self.SC_PDE = [c.h_scale / c.Tmax, 0.1 * c.g * topo.S_ref, 0.1 * c.g * topo.S_ref, c.Cmax / c.Tmax, p_scale / c.Tmax]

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

    def residuos_de(self, F, d, zbx, zby):
        """Álgebra de las 5 EDP con campos F y derivadas d dadas (sirve para la red o para campos analíticos)."""
        g = self.g
        h, u, v, C, p = (F[k] for k in "huvCp")
        (h_x, h_y, h_t), (u_x, u_y, u_t), (v_x, v_y, v_t), (C_x, C_y, C_t), (p_x, p_y, p_t) = (d[k] for k in "huvCp")
        f_mass = h_t + (h_x * u + h * u_x) + (h_y * v + h * v_y)
        h_p = tf.nn.relu(h)
        wet = h_p / (h_p + self.H_WET)
        speed = tf.sqrt(u ** 2 + v ** 2 + self.eps_u)
        fric = self.mu_eff(C, p, h_p) * g / tf.sqrt(1.0 + zbx ** 2 + zby ** 2) * wet / (speed + self.eps_u)
        turb = g * speed / (self.xi_voellmy * (h_p + self.h_dry))
        f_mx = u_t + u * u_x + v * u_y + g * (h_x + zbx) + (fric + turb) * u
        f_my = v_t + u * v_x + v * v_y + g * (h_y + zby) + (fric + turb) * v
        f_C = C_t + u * C_x + v * C_y
        f_p = p_t + u * p_x + v * p_y - (self.p_eq(h_p, C, u, v) - p) / self.tau_p
        return f_mass, f_mx, f_my, f_C, f_p

    def residuos(self, campos, x, y, t):
        """(f_mass, f_mx, f_my, f_C, f_p) y h en los puntos (x, y, t)."""
        F, d = self.derivadas(campos, x, y, t)
        zb = self.topo.zb_interp(x, y)
        return self.residuos_de(F, d, zb[:, 1:2], zb[:, 2:3]), F["h"]
