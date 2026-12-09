"""Topografía fija z_b(x, y) desde el DEM ALOS PALSAR y cauces del evento 2015.

Marco local: TRASLACIÓN pura de UTM 19S con origen en el cráter (x = Este - E_cr, y = Norte - N_cr) [m].
z_b y su gradiente se precalculan en una grilla regular (ZB_GRID_M) desde el DEM suavizado (ZB_SMOOTH_M) y
se interpolan bilinealmente en TensorFlow. El gradiente se INTERPOLA desde la grilla del gradiente (no se
deriva la interpolación, que sería constante por celda): así g dz_b/dx es continuo.
"""
import numpy as np
import tensorflow as tf
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import cKDTree

RIVER_COLOR = "#FFD400"     # cauces 2015 y rutas que drenan a ellos
ROUTE_COLOR = "#1f5fbf"     # el resto de las rutas de máxima pendiente


def _leer_dem(path):
    import rasterio
    with rasterio.open(path) as src:
        return src.read(1).astype(np.float64), src.transform, src.crs


def _transformador(crs_from, crs_to):
    from pyproj import Transformer
    t = Transformer.from_crs(crs_from, crs_to, always_xy=True)
    return lambda a, b: t.transform(a, b)


class Topografia:
    """dem: (array, transform, crs) para no leer el GeoTIFF (pruebas); ll_to_utm / utm_to_ll: (lon, lat) <-> (E, N)."""

    def __init__(self, cfg, dem=None, ll_to_utm=None, utm_to_ll=None, verbose=True):
        c = self.cfg = cfg
        # ---- dominio ----
        self.x_min, self.x_max, self.y_min, self.y_max = c.DOM_X_MIN, c.DOM_X_MAX, c.DOM_Y_MIN, c.DOM_Y_MAX
        self.Lx, self.Ly = self.x_max - self.x_min, self.y_max - self.y_min
        self.x_center, self.y_center = 0.5 * (self.x_min + self.x_max), 0.5 * (self.y_min + self.y_max)
        self.x_scale, self.y_scale = 0.5 * self.Lx, 0.5 * self.Ly
        if not (self.x_min < 0.0 < self.x_max and self.y_min < 0.0 < self.y_max):
            raise ValueError("El cráter (0, 0) debe quedar dentro del dominio.")

        # ---- DEM suavizado y su gradiente en UTM ----
        dem_, tr, crs = dem if dem is not None else _leer_dem(c.DEM_PATH)
        if np.isnan(dem_).any():
            raise ValueError(f"{c.DEM_PATH} tiene píxeles sin dato: regenera el DEM sin allow_nan.")
        if abs(tr.b) > 1e-9 or abs(tr.d) > 1e-9 or abs(tr.a + tr.e) > 1e-6 * abs(tr.a):
            raise ValueError(f"Se espera un ráster norte-arriba con píxeles cuadrados (transform = {tr}).")
        self.dem, self.dem_tr, self.dem_crs = dem_, tr, crs
        self.dem_res = res = tr.a
        self.dem_s = gaussian_filter(dem_, c.ZB_SMOOTH_M / res, mode="nearest")
        self.dzdE = np.gradient(self.dem_s, res, axis=1)
        self.dzdN = -np.gradient(self.dem_s, res, axis=0)          # las filas crecen hacia el sur
        self.ext_dem = (tr.c, tr.c + dem_.shape[1] * res, tr.f - dem_.shape[0] * res, tr.f)
        self._ll_to_utm = ll_to_utm or _transformador("EPSG:4326", crs)
        self._utm_to_ll = utm_to_ll if (utm_to_ll is not None or dem is not None) else _transformador(crs, "EPSG:4326")

        # ---- cráter = origen ----
        r_top, c_top = np.unravel_index(np.argmax(self.dem_s), dem_.shape)
        if c.CRATER_LON is None:
            self.E_cr, self.N_cr = float(tr.c + (c_top + 0.5) * res), float(tr.f - (r_top + 0.5) * res)
        else:
            E, N = self._ll_to_utm(c.CRATER_LON, c.CRATER_LAT)
            self.E_cr, self.N_cr = float(E), float(N)
        self.z_cr = float(self.dem_sample(self.dem_s, self.E_cr, self.N_cr))

        # ---- grillas de z_b y su gradiente (con margen) ----
        m = 2 * c.ZB_GRID_M
        self.xg_zb = np.arange(self.x_min - m, self.x_max + m + 0.5 * c.ZB_GRID_M, c.ZB_GRID_M)
        self.yg_zb = np.arange(self.y_min - m, self.y_max + m + 0.5 * c.ZB_GRID_M, c.ZB_GRID_M)
        XZ, YZ = np.meshgrid(self.xg_zb, self.yg_zb)
        EZ, NZ = self.local_to_utm(XZ, YZ)
        self.zb_grid = self.dem_sample(self.dem_s, EZ, NZ)
        if np.isnan(self.zb_grid).any():
            x0, y1 = self.utm_to_local(tr.c, tr.f)
            raise ValueError(f"El dominio se sale del DEM: desde el cráter el DEM cubre x en [{float(x0):.0f}, "
                             f"{float(x0) + dem_.shape[1] * res:.0f}] e y en [{float(y1) - dem_.shape[0] * res:.0f}, "
                             f"{float(y1):.0f}] m (menos ~{m + res:.0f} m de margen).")
        self.zbx_grid = self.dem_sample(self.dzdE, EZ, NZ)
        self.zby_grid = self.dem_sample(self.dzdN, EZ, NZ)
        self._zb_stack = tf.constant(np.stack([self.zb_grid, self.zbx_grid, self.zby_grid], -1)
                                     .reshape(-1, 3).astype(np.float32))
        self._gx0, self._gy0 = float(self.xg_zb[0]), float(self.yg_zb[0])
        self._gnx, self._gny = len(self.xg_zb), len(self.yg_zb)

        # ---- rutas de máxima pendiente desde el medio del anillo (S_ref y figuras; no restringen a la PINN) ----
        az = np.arange(c.N_RUTAS) * (360.0 / c.N_RUTAS)
        r0 = 0.5 * (c.SRC_R_IN + c.SRC_R_OUT)
        P = self.flow_paths(*self.local_to_utm(r0 * np.sin(np.radians(az)), r0 * np.cos(np.radians(az))),
                            2.0 * max(self.Lx, self.Ly), 0.5 * res)
        self.paths_xy, exits = [], []
        for k in range(c.N_RUTAS):
            px, py = self.utm_to_local(P[:, k, 0], P[:, k, 1])
            ok = np.isfinite(px) & self.dentro(px, py)
            n_in = int(np.argmin(ok)) if not ok.all() else ok.size
            self.paths_xy.append(np.c_[px[:n_in], py[:n_in]])
            if 0 < n_in < ok.size and np.isfinite(px[n_in]):
                exits.append(self.paths_xy[-1][-1])
        self.exit_groups = []
        for e in np.array(exits).reshape(-1, 2):          # salidas a < 500 m entre sí = misma quebrada
            if not any(np.hypot(*(e - q)) < 500.0 for q in self.exit_groups):
                self.exit_groups.append(e)
        self.exit_groups = np.array(self.exit_groups).reshape(-1, 2)
        pp = np.concatenate([p for p in self.paths_xy if len(p)])
        self.S_ref = float(np.median(np.hypot(*self.grad_np(pp[:, 0], pp[:, 1]))))

        # ---- cauces 2015 ----
        self.RIVERS = {}
        for name, pts in c.RIVERS_LATLON.items():
            lat, lon = np.array(pts, dtype=float).T
            verts = np.column_stack(self.utm_to_local(*self._ll_to_utm(lon, lat)))
            raw = _resample(verts, c.RIVER_DS)[0]
            P_, snap = (self._snap_thalweg(raw) if c.RIVER_SNAP_M > 0 else (raw, np.nan))
            z = self.dem_sample(self.dem_s, *self.local_to_utm(P_[:, 0], P_[:, 1]))
            zf = z[np.isfinite(z)]
            if zf.size >= 2 and zf[0] < zf[-1]:          # de aguas arriba a aguas abajo
                P_, z, verts, raw = P_[::-1], z[::-1], verts[::-1], raw[::-1]
            T = _unit_tangents(P_)
            self.RIVERS[name] = dict(
                xy=P_, t=T, n=np.c_[-T[:, 1], T[:, 0]], z=z, verts=verts, raw=raw, snap_frac=snap,
                s=np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P_, axis=0).T))]),
                r=np.hypot(P_[:, 0], P_[:, 1]), inside=self.dentro(P_[:, 0], P_[:, 1]), tree=cKDTree(P_))
        # rutas que drenan a cada cauce: >= 30 % de sus puntos a < 2 RIVER_HALF_WIDTH
        self.route_river = []
        for pxy in self.paths_xy:
            best, bf = None, 0.0
            if len(pxy) >= 5:
                for name, R in self.RIVERS.items():
                    f = float((R["tree"].query(pxy)[0] < 2.0 * c.RIVER_HALF_WIDTH).mean())
                    if f > bf:
                        best, bf = name, f
            self.route_river.append(best if bf >= 0.3 else None)
        q = np.c_[XZ.ravel(), YZ.ravel()]
        self.river_dist_grid = np.min([R["tree"].query(q)[0] for R in self.RIVERS.values()], axis=0).reshape(XZ.shape)
        if verbose:
            self.resumen()

    # ------------------------------------------------------------------ coordenadas
    def local_to_utm(self, x, y):
        return self.E_cr + np.asarray(x, dtype=float), self.N_cr + np.asarray(y, dtype=float)

    def utm_to_local(self, E, N):
        return np.asarray(E, dtype=float) - self.E_cr, np.asarray(N, dtype=float) - self.N_cr

    def utm_to_ll(self, E, N):
        return self._utm_to_ll(E, N) if self._utm_to_ll else (np.full_like(np.asarray(E, float), np.nan),) * 2

    def dentro(self, x, y, m=0.0):
        return ((x >= self.x_min + m) & (x <= self.x_max - m) & (y >= self.y_min + m) & (y <= self.y_max - m))

    def dem_sample(self, A, E, N):
        """Interpola A (grilla del DEM) en (E, N) UTM. Fuera del DEM -> NaN."""
        E, N = np.asarray(E, dtype=float), np.asarray(N, dtype=float)
        r = (self.dem_tr.f - N) / self.dem_res - 0.5
        cc = (E - self.dem_tr.c) / self.dem_res - 0.5
        return map_coordinates(A, [r.ravel(), cc.ravel()], order=1, mode="constant", cval=np.nan).reshape(E.shape)

    def zb_np(self, x, y):
        return self.dem_sample(self.dem_s, *self.local_to_utm(x, y))

    def grad_np(self, x, y):
        E, N = self.local_to_utm(x, y)
        return self.dem_sample(self.dzdE, E, N), self.dem_sample(self.dzdN, E, N)

    # ------------------------------------------------------------------ TensorFlow
    def zb_interp(self, xm, ym):
        """(z_b, dz_b/dx, dz_b/dy) en (xm, ym) de forma (N, 1). Devuelve (N, 3), sin gradiente."""
        G = self.cfg.ZB_GRID_M
        fx = tf.clip_by_value((xm - self._gx0) / G, 0.0, self._gnx - 1.001)
        fy = tf.clip_by_value((ym - self._gy0) / G, 0.0, self._gny - 1.001)
        i0, j0 = tf.floor(fx), tf.floor(fy)
        wx, wy = fx - i0, fy - j0
        idx = tf.cast(j0, tf.int32) * self._gnx + tf.cast(i0, tf.int32)
        g = lambda k: tf.reshape(tf.gather(self._zb_stack, k), (-1, 3))
        out = ((1 - wy) * ((1 - wx) * g(idx) + wx * g(idx + 1))
               + wy * ((1 - wx) * g(idx + self._gnx) + wx * g(idx + self._gnx + 1)))
        return tf.stop_gradient(out)

    def zb(self, x, y):
        return self.zb_interp(x, y)[:, 0:1]

    # ------------------------------------------------------------------ rutas y cauces
    def flow_paths(self, E0, N0, L, ds):
        """Integra varias líneas de máxima pendiente. Devuelve (pasos, rutas, 2) en UTM, NaN al terminar."""
        E, N = np.array(E0, dtype=float), np.array(N0, dtype=float)
        alive = np.ones(E.shape, dtype=bool)
        P = [np.stack([E, N], axis=-1)]
        for _ in range(int(L / ds)):
            gE, gN = self.dem_sample(self.dzdE, E, N), self.dem_sample(self.dzdN, E, N)
            gn = np.hypot(gE, gN)
            alive &= np.isfinite(gn) & (gn >= 1e-3)
            if not alive.any():
                break
            step = np.where(alive, ds / np.where(alive, gn, 1.0), 0.0)
            E = np.where(alive, E - step * gE, np.nan)
            N = np.where(alive, N - step * gN, np.nan)
            P.append(np.stack([E, N], axis=-1))
        return np.array(P)

    def valley_scan(self, P):
        """Perfil transversal (±RIVER_SNAP_M) en cada punto de P. Devuelve (desplazamiento al fondo, profundidad, normal).
        Profundidad = min(cota máx. izquierda, cota máx. derecha) - fondo; -inf si el mínimo cae en el borde."""
        T = _unit_tangents(P)
        Nrm = np.c_[-T[:, 1], T[:, 0]]
        step = 0.5 * self.dem_res
        offs = np.arange(-self.cfg.RIVER_SNAP_M, self.cfg.RIVER_SNAP_M + 0.5 * step, step)
        cand = P[:, None, :] + offs[None, :, None] * Nrm[:, None, :]
        z = self.zb_np(cand[..., 0], cand[..., 1])
        fin = np.isfinite(z)
        k = np.argmin(np.where(fin, z + 1e-3 * np.abs(offs)[None, :], np.inf), axis=1)
        idx = np.arange(len(offs))[None, :]
        zl = np.where(fin & (idx < k[:, None]), z, -np.inf).max(axis=1)
        zr = np.where(fin & (idx > k[:, None]), z, -np.inf).max(axis=1)
        with np.errstate(invalid="ignore"):
            depth = np.minimum(zl, zr) - z[np.arange(len(P)), k]
        depth[~fin.all(axis=1)] = -np.inf
        return offs[k], depth, Nrm

    def _snap_thalweg(self, P):
        """Corre cada punto al fondo del valle SOLO donde hay valle (profundidad >= RIVER_SNAP_MIN_DEPTH)."""
        c = self.cfg
        off, depth, Nrm = self.valley_scan(P)
        ok = depth >= c.RIVER_SNAP_MIN_DEPTH
        shift = np.where(ok, off, 0.0)
        w = max(3, int(c.RIVER_SNAP_M / c.RIVER_DS)) | 1
        shift = np.convolve(np.pad(shift, w // 2, mode="edge"), np.ones(w) / w, "valid")
        return _resample(P + shift[:, None] * Nrm, c.RIVER_DS)[0], float(ok.mean())

    def river_chain(self, names, verbose=False):
        """Une los ejes de varios cauces. Devuelve (xy, tangentes, LFD, índice del final de cada tramo)."""
        xy, tt = self.RIVERS[names[0]]["xy"].copy(), self.RIVERS[names[0]]["t"].copy()
        ends = [len(xy) - 1]
        for nm in names[1:]:
            R = self.RIVERS[nm]
            j = int(np.argmin(np.hypot(*(R["xy"] - xy[-1]).T)))
            gap = float(np.hypot(*(R["xy"][j] - xy[-1])))
            if verbose and gap > 600.0:
                print(f"  ! {names}: el {nm} pasa a {gap:.0f} m del final del tramo anterior (¿se juntan?)")
            xy, tt = np.vstack([xy, R["xy"][j + 1:]]), np.vstack([tt, R["t"][j + 1:]])
            ends.append(len(xy) - 1)
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
        return xy, tt, float(np.hypot(*xy[0])) + s, ends

    def normal_at(self, xy, tt, i):
        """Tangente media en ±GATE_TAN_M alrededor del punto i y su normal."""
        k = max(1, int(self.cfg.GATE_TAN_M / self.cfg.RIVER_DS))
        tv = tt[max(0, i - k): i + k + 1].mean(axis=0)
        tv = tv / np.hypot(*tv)
        return tv, np.array([-tv[1], tv[0]])

    def draw_rivers(self, a, to_utm=False, labels=True, lw=2.4, verts=False):
        import matplotlib.patheffects as pe
        T = self.local_to_utm if to_utm else (lambda x, y: (x, y))
        PE = [pe.Stroke(linewidth=4.0, foreground="k"), pe.Normal()]
        for k, (name, R) in enumerate(self.RIVERS.items()):
            a.plot(*T(R["xy"][:, 0], R["xy"][:, 1]), "-", color=RIVER_COLOR, lw=lw, path_effects=PE, zorder=6,
                   label="cauces 2015" if (k == 0 and labels) else None)
            if verts:
                a.plot(*T(R["verts"][:, 0], R["verts"][:, 1]), "o", mfc=RIVER_COLOR, mec="k", ms=4, zorder=7)
            if labels:
                sel = np.flatnonzero(R["inside"]) if R["inside"].any() else np.arange(len(R["xy"]))
                xl, yl = T(*R["xy"][sel[len(sel) // 2]])
                a.text(float(xl), float(yl), name, fontsize=8, zorder=8, ha="left", va="bottom",
                       bbox=dict(fc=RIVER_COLOR, ec="k", lw=0.5, boxstyle="round,pad=0.2"))

    def resumen(self):
        c = self.cfg
        print(f"DEM: {self.dem.shape[0]} x {self.dem.shape[1]} px de {self.dem_res:.1f} m | cráter E={self.E_cr:.0f} "
              f"N={self.N_cr:.0f}, z={self.z_cr:.0f} m | dominio {self.Lx / 1e3:.1f} x {self.Ly / 1e3:.1f} km")
        print(f"z_b {np.nanmin(self.zb_grid):.0f}-{np.nanmax(self.zb_grid):.0f} m | S_ref = {self.S_ref:.3f} | "
              f"{c.N_RUTAS} rutas, {len(self.exit_groups)} salidas distintas")
        for name, R in self.RIVERS.items():
            ds = np.diff(R["s"], prepend=0.0)
            print(f"  {name:>10}: {R['s'][-1] / 1e3:5.1f} km ({ds[R['inside']].sum() / 1e3:5.1f} km en el dominio)"
                  f" | rutas que drenan a él: {sum(rr == name for rr in self.route_river)}"
                  + (f" | con valle al ajustar: {100 * R['snap_frac']:.0f} %" if np.isfinite(R['snap_frac']) else ""))


def _resample(P, ds):
    """Poligonal P (M, 2) a paso uniforme ds. Devuelve (puntos, abscisa curvilínea)."""
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
    n = max(2, int(np.ceil(s[-1] / ds)) + 1)
    si = np.linspace(0.0, s[-1], n)
    return np.c_[np.interp(si, s, P[:, 0]), np.interp(si, s, P[:, 1])], si


def _unit_tangents(P):
    T = np.gradient(P, axis=0)
    return T / np.maximum(np.hypot(T[:, 0], T[:, 1]), 1e-9)[:, None]
