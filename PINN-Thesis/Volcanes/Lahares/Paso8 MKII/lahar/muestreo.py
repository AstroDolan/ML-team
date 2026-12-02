"""Puntos de colocación de las EDP: lote NUEVO en cada paso, por estratos.

  fuente   : h_total > SAMPLE_SRC_H máx(h_total)     (h_total = todo lo que entrega la fuente; = h0 hasta el paso 14)
  bordes   : |grad h_total| > SAMPLE_EDGE_G máx     (gradientes de h, C y p en el borde de la fuente)
  cauces   : corredor ±RIVER_HALF_WIDTH de los cauces 2015 y de las rutas de máxima pendiente, fuera de la fuente
  mojado   : pool de puntos (x, y, t) donde la red ACTUAL predice h > WET_H, con probabilidad ∝ min(h, WET_H_CAP);
             se rehace cada WET_EVERY épocas y cada punto lleva un jitter (sigue a la solución)
  uniforme : todo el dominio, el resto del lote (25 % en [0, t_early])
Cada estrato espacial es un conjunto de celdas de SAMPLE_GRID_M: celda al azar + punto uniforme dentro. En el
tiempo, la mitad de cada estrato cae en su ventana [0, min(T_cur, SAMPLE_T_WIN)] y la otra mitad en [0, T_cur].
Sin reponderar: la media de cada residuo da más peso al lahar a propósito.
"""
import numpy as np
import tensorflow as tf
from scipy.spatial import cKDTree


class Muestreo:
    def __init__(self, topo, fuente, red, T_cur, verbose=True):
        c = self.cfg = topo.cfg
        self.topo, self.red, self.T_cur = topo, red, T_cur
        G = c.SAMPLE_GRID_M
        SX, SY = np.meshgrid(np.arange(topo.x_min + 0.5 * G, topo.x_max, G), np.arange(topo.y_min + 0.5 * G, topo.y_max, G))
        h0 = np.asarray(fuente.h_total(tf.constant(SX.reshape(-1, 1), tf.float32),
                                       tf.constant(SY.reshape(-1, 1), tf.float32))).reshape(SX.shape)
        gh = np.hypot(*np.gradient(h0, G))
        lines = [R["xy"] for R in topo.RIVERS.values()] + [q for q in topo.paths_xy if len(q)]
        riv = (cKDTree(np.concatenate(lines)).query(np.c_[SX.ravel(), SY.ravel()])[0] < c.RIVER_HALF_WIDTH).reshape(SX.shape)
        mask = {"fuente": h0 > c.SAMPLE_SRC_H * h0.max(), "bordes": gh > c.SAMPLE_EDGE_G * gh.max()}
        mask["cauces"] = riv & ~mask["fuente"]
        self.pools, self.n = {}, {}
        for k, f in c.SAMPLE_FRAC.items():
            if f > 0 and mask[k].any():
                self.pools[k] = tf.constant(np.c_[SX[mask[k]], SY[mask[k]]].astype(np.float32))
                self.n[k] = int(round(f * c.pde_batch))
        self._src_np = np.asarray(self.pools["fuente"])
        self.n_wet = int(round(c.WET_FRAC * c.pde_batch))
        self.n_unif = c.pde_batch - sum(self.n.values()) - self.n_wet
        assert self.n_unif >= 0, "SAMPLE_FRAC + WET_FRAC suman más de 1"
        self.WET_POOL = tf.Variable(tf.zeros((c.WET_POOL_N, 3), tf.float32), trainable=False)
        self.JIT = tf.constant([[c.WET_JIT_XY, c.WET_JIT_XY, c.WET_JIT_T]], tf.float32)
        if verbose:
            A = topo.Lx * topo.Ly
            txt = []
            for k in list(c.SAMPLE_FRAC) + ["mojado", "uniforme"]:
                n = {"mojado": self.n_wet, "uniforme": self.n_unif}.get(k, self.n.get(k, 0))
                a = float(mask[k].sum()) * G ** 2 if k in mask else A
                txt.append(f"{k} {n}" + (f" (x{(n / c.pde_batch) / (a / A):.0f} densidad)" if k in mask and a > 0 else ""))
            print(f"Lote de {c.pde_batch} puntos de EDP: " + " | ".join(txt))

    def refrescar_mojado(self, T_end):
        """Rehace el pool del estrato mojado con la red actual. Devuelve la fracción de candidatos mojados."""
        c = self.cfg
        n = c.WET_CAND_N
        xs = np.random.uniform(self.topo.x_min, self.topo.x_max, n).astype(np.float32)
        ys = np.random.uniform(self.topo.y_min, self.topo.y_max, n).astype(np.float32)
        ts = np.random.uniform(0.0, T_end, n).astype(np.float32)
        h = self.red.evaluar_np(xs, ys, ts, chunk=20_000)[0]
        w = np.where(h > c.WET_H, np.minimum(h, c.WET_H_CAP), 0.0)
        if w.sum() > 0.0:
            idx = np.random.choice(n, c.WET_POOL_N, p=w / w.sum())
            pool = np.c_[xs[idx], ys[idx], ts[idx]]
        else:   # nada mojado (no debería pasar: la IC tiene la fuente)
            cc = self._src_np[np.random.randint(0, len(self._src_np), c.WET_POOL_N)]
            pool = np.c_[cc, np.random.uniform(0.0, T_end, c.WET_POOL_N)]
        self.WET_POOL.assign(pool.astype(np.float32))
        return float((h > c.WET_H).mean())

    def _estrato(self, pool, n, t_win):
        G, tp, T = self.cfg.SAMPLE_GRID_M, self.topo, self.T_cur
        cc = tf.gather(pool, tf.random.uniform((n,), 0, int(pool.shape[0]), dtype=tf.int32))
        xy = cc + tf.random.uniform((n, 2), -0.5, 0.5) * G
        nw = n // 2
        t = tf.concat([tf.random.uniform((nw, 1)) * tf.minimum(T, t_win), tf.random.uniform((n - nw, 1)) * T], axis=0)
        return (tf.clip_by_value(xy[:, 0:1], tp.x_min, tp.x_max), tf.clip_by_value(xy[:, 1:2], tp.y_min, tp.y_max), t)

    def lote(self):
        """(x, y, t) del lote de este paso, en el orden fuente, cauces, bordes, mojado, uniforme."""
        c, tp, T = self.cfg, self.topo, self.T_cur
        parts = [self._estrato(self.pools[k], self.n[k], c.SAMPLE_T_WIN[k]) for k in self.n]
        if self.n_wet:
            p = tf.gather(self.WET_POOL, tf.random.uniform((self.n_wet,), 0, c.WET_POOL_N, dtype=tf.int32))
            p = p + tf.random.uniform((self.n_wet, 3), -0.5, 0.5) * self.JIT
            parts.append((tf.clip_by_value(p[:, 0:1], tp.x_min, tp.x_max), tf.clip_by_value(p[:, 1:2], tp.y_min, tp.y_max),
                          tf.clip_by_value(p[:, 2:3], 0.0, T)))
        nu = self.n_unif
        ne = nu // 4
        parts.append((tf.random.uniform((nu, 1), tp.x_min, tp.x_max), tf.random.uniform((nu, 1), tp.y_min, tp.y_max),
                      tf.concat([tf.random.uniform((nu - ne, 1)) * T, tf.random.uniform((ne, 1)) * tf.minimum(T, c.t_early)], 0)))
        return tuple(tf.concat([p[j] for p in parts], axis=0) for j in range(3))
