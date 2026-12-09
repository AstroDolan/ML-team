"""Fuente del lahar y condición inicial: anillo de fusión SOLO en los rumbos que drenan a los cauces 2015.

    h0(x, y) = H_SRC * A(r) * S(rumbo)
    A(r) = sigmoid((r - R_in)/w) sigmoid((R_out - r)/w)      anillo con bordes suaves
    S    = unión suave de los sectores del anillo que drenan a algún cauce 2015

Asignación de rumbos: desde semillas en SRC_BASIN_RADII se trazan rutas de máxima pendiente; la ruta
pertenece al PRIMER cauce al que entra y en el que se queda (< SRC_BASIN_CAPTURE_M durante SRC_BASIN_RUN_M).
Entre radios se vota por mayoría. Con SRC_KEEP = "espesor" el espesor es el del anillo completo de
SRC_VOLUME_RING (~1.66 m) y el volumen resultante es menor.
u = v = 0, C0 = C_SRC_BG + C_SRC_PEAK S A, p0 = lambda_0 rho_m g h0. Todo es analítico y diferenciable.
"""
import numpy as np
import tensorflow as tf


class Fuente:
    def __init__(self, topo, verbose=True):
        c = self.cfg = topo.cfg
        self.topo = topo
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
        for nm, B in self.BASINS.items():
            B["area"] = float(tf.reduce_sum(A_s * self.sector_mask(SXt, SYt, r_s, B["sectors"]))) * 100.0
            B["H"], B["V"] = self.H_SRC, self.H_SRC * B["area"]
        if verbose:
            print(f"Fuente: anillo r = {c.SRC_R_IN:.0f}-{c.SRC_R_OUT:.0f} m en los rumbos que drenan a los cauces 2015 | "
                  f"H_SRC = {self.H_SRC:.2f} m | área {area_src / 1e6:.2f} de {area_ring / 1e6:.2f} km2 | "
                  f"volumen {self.VOLUMEN:.2e} m3 | {100 * (self.LABEL < 0).mean():.0f} % de los rumbos sin cauce")
            for nm, B in self.BASINS.items():
                print(f"  {nm:>11}: " + ", ".join(f"{a:.0f}°±{h:.0f}°" for a, h in B["sectors"])
                      + f" | {B['area'] / 1e6:.2f} km2 | {B['V']:.2e} m3")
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

    # ------------------------------------------------------------------ condición inicial
    def h0(self, x, y):
        return self.H_SRC * self.forma(x, y)

    def C0(self, x, y):
        c = self.cfg
        return tf.clip_by_value(c.C_SRC_BG + c.C_SRC_PEAK * self.forma(x, y), 0.2, 0.75)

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
