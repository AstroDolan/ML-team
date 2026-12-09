"""Figuras. Las de antes de entrenar usan solo ctx; las de diagnóstico usan ev = evaluacion.evaluar(ctx), que
evalúa la red una sola vez para todas. Cada figura se guarda en la carpeta de la corrida."""
import json
import os
import textwrap

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LightSource, Normalize

from .topografia import RIVER_COLOR, ROUTE_COLOR

SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
XLAB, YLAB = "x: Este desde el cráter [m]", "y: Norte desde el cráter [m]"


def _guardar(fig, ctx_o_dir, nombre):
    d = ctx_o_dir if isinstance(ctx_o_dir, str) else ctx_o_dir.cfg.dir
    os.makedirs(d, exist_ok=True)
    fig.savefig(os.path.join(d, nombre), dpi=130, bbox_inches="tight")


def _limpio(a):
    a.grid(alpha=0.25, lw=0.5)
    for s in ("top", "right"):
        a.spines[s].set_visible(False)


def _caja(tp):
    return np.array([tp.x_min, tp.x_max, tp.x_max, tp.x_min, tp.x_min]), np.array([tp.y_min, tp.y_min, tp.y_max, tp.y_max, tp.y_min])


def _fuente(a, ctx, to_utm=False):
    c, tp = ctx.cfg, ctx.topo
    T = tp.local_to_utm if to_utm else (lambda x, y: (x, y))
    F = ctx.fuente
    if F.tipo == "cauces":                                 # etapa 2: manchas en las cabeceras (círculo de 2 sigma)
        th = np.linspace(0.0, 2.0 * np.pi, 121)
        for k, (nm, (x0, y0, V)) in enumerate(F.CAB.items()):
            a.plot(*T(x0 + 2.0 * F.SIG * np.cos(th), y0 + 2.0 * F.SIG * np.sin(th)), "m-", lw=1.6,
                   label="fuente: cabeceras de los cauces" if k == 0 else None)
            a.plot(*T(np.array([x0]), np.array([y0])), "m*", ms=10)
        return
    th = np.linspace(0.0, 2.0 * np.pi, 241)
    for k, R in enumerate((c.SRC_R_IN, c.SRC_R_OUT)):
        a.plot(*T(R * np.sin(th), R * np.cos(th)), "m-", lw=1.6, label="anillo fuente" if k == 0 else None)
    for az_c, half in ctx.fuente.SECTORES:
        for az in (az_c - half, az_c + half):
            s, cc = np.sin(np.radians(az)), np.cos(np.radians(az))
            a.plot(*T(np.array([c.SRC_R_IN * s, c.SRC_R_OUT * s]), np.array([c.SRC_R_IN * cc, c.SRC_R_OUT * cc])), "m--", lw=1.0)


# ============================================================================ antes de entrenar
def fuente_temporal(ctx):
    """Cuándo entrega la fuente su volumen (paso 15): caudal de la cola y volumen acumulado (pulso + cola)."""
    c, F = ctx.cfg, ctx.fuente
    t = np.linspace(0.0, c.Tmax, 1801)
    fig, ax = plt.subplots(1, 2, figsize=(14, 4.2))
    ax[0].plot(t, F.VOLUMEN * F.Gp_np(t), lw=2, color=SERIES[0],
               label="cola: caudal que entra en el anillo" if F.tipo == "anillo" else "caudal que entra en las cabeceras")
    ax[0].set_ylabel("Q [m³/s]"); ax[0].set_title("Caudal de la cola" + ("" if F.cola else " (sin cola: FUENTE_PULSO = 1)"), loc="left")
    ax[1].plot(t, F.VOLUMEN * F.G_np(t), lw=2, color=SERIES[1], label="pulso + cola" if F.tipo == "anillo" else "entregado")
    ax[1].axhline(F.VOLUMEN, ls=":", c="k", lw=1, label=f"V0 = {F.VOLUMEN:.2e} m³")
    ax[1].set_ylabel("V [m³]"); ax[1].set_title(f"Volumen entregado: {100 * F.FP:.0f} % en t = 0 (pulso)", loc="left")
    if F.tipo == "cauces":
        ax[0].set_title("Caudal de la fuente (suma de los cauces): una descarga por avalancha mixta", loc="left")
        ax[1].set_title("Volumen entregado: nada en t = 0 (etapa 2)", loc="left")
        for a in ax:
            for mu in np.unique(F.PMU):
                a.axvline(mu, color="0.75", lw=0.8, ls=":")
            a.set_xlim(0.0, min(c.Tmax, float(F.PMU.max()) + 6.0 * F.PSIG + 600.0))
    for a in ax:
        a.set_xlabel("t [s]"); a.legend(fontsize=8); _limpio(a)
    plt.tight_layout(); _guardar(fig, ctx, "fuente_temporal.png"); plt.show()


def mapa_dominio(ctx):
    """DEM con el dominio, rutas de máxima pendiente (amarillas: drenan a los cauces 2015), cauces y fuente."""
    tp = ctx.topo
    hill = LightSource(azdeg=315, altdeg=45).hillshade(tp.dem, dx=tp.dem_res, dy=tp.dem_res)
    fig, ax = plt.subplots(1, 2, figsize=(18, 8.5))
    ax[0].imshow(tp.dem, cmap="terrain", extent=tp.ext_dem)
    ax[0].imshow(hill, cmap="gray", alpha=0.35, extent=tp.ext_dem)
    ax[0].plot(*tp.local_to_utm(*_caja(tp)), "r-", lw=2, label="dominio PINN")
    for k, a in enumerate(ax):
        if k == 1:
            cs = a.contourf(tp.xg_zb, tp.yg_zb, tp.zb_grid, levels=40, cmap="terrain")
            a.contour(tp.xg_zb, tp.yg_zb, tp.zb_grid, levels=np.arange(0, 3000, 100), colors="k", linewidths=0.3)
            a.contourf(tp.xg_zb, tp.yg_zb, (tp.river_dist_grid < ctx.cfg.RIVER_HALF_WIDTH).astype(float), levels=[0.5, 1.5],
                       colors=[RIVER_COLOR], alpha=0.45)
        lab = {True: "rutas a los cauces 2015", False: "otras rutas de máx. pendiente"}
        T = tp.local_to_utm if k == 0 else (lambda x, y: (x, y))
        for pxy, rr in zip(tp.paths_xy, tp.route_river):
            a.plot(*T(pxy[:, 0], pxy[:, 1]), "-", color=RIVER_COLOR if rr else ROUTE_COLOR, lw=0.9 if rr else 0.6,
                   alpha=0.9, label=lab.pop(rr is not None, None))
        tp.draw_rivers(a, to_utm=(k == 0), verts=True)
        _fuente(a, ctx, to_utm=(k == 0))
    ax[0].plot(tp.E_cr, tp.N_cr, "k^", ms=9, label="cráter (0, 0)")
    ax[0].set_xlim(tp.ext_dem[:2]); ax[0].set_ylim(tp.ext_dem[2:])
    ax[0].set_title("DEM ALOS PALSAR — dominio centrado en el cráter")
    ax[0].set_xlabel("Este UTM 19S (m)"); ax[0].set_ylabel("Norte UTM 19S (m)"); ax[0].legend(fontsize=8, loc="lower left")
    if len(tp.exit_groups):
        ax[1].plot(tp.exit_groups[:, 0], tp.exit_groups[:, 1], "o", mfc="c", mec="k", ms=8,
                   label=f"salidas de las rutas ({len(tp.exit_groups)})")
    ax[1].plot(0.0, 0.0, "k^", ms=9, label="cráter (0, 0)")
    ax[1].set_xlim(tp.x_min, tp.x_max); ax[1].set_ylim(tp.y_min, tp.y_max); ax[1].set_aspect("equal")
    ax[1].set_title("z_b(x, y) en el marco de la PINN [m]"); ax[1].set_xlabel(XLAB); ax[1].set_ylabel(YLAB)
    ax[1].legend(fontsize=8, loc="upper right")
    plt.colorbar(cs, ax=ax[1], shrink=0.85)
    plt.tight_layout(); _guardar(fig, ctx, "mapa_dominio.png"); plt.show()


def mapa_valle(ctx):
    """Indicador de valle (VALLE_ENTRADA, paso 14): ln(área aportante) que recibe la red, con los cauces 2015 y la fuente.
    Izquierda: el dominio completo. Derecha: acercamiento al cono, donde se ve si las quebradas quedan marcadas."""
    tp, c = ctx.topo, ctx.cfg
    if not c.VALLE_ENTRADA:
        print("VALLE_ENTRADA = False: la red no recibe el indicador de valle")
        return
    V = (tp.valle_grid - ctx.red.VALLE_MEAN) / ctx.red.VALLE_STD
    ext = [tp.xg_valle[0], tp.xg_valle[-1], tp.yg_valle[0], tp.yg_valle[-1]]
    hill = LightSource(azdeg=315, altdeg=45).hillshade(tp.zb_grid, dx=c.ZB_GRID_M, dy=c.ZB_GRID_M)
    fig, ax = plt.subplots(1, 2, figsize=(18, 8.5))
    for a, lim in zip(ax, (None, 8000.0)):
        a.imshow(hill, cmap="gray", origin="lower", extent=[tp.xg_zb[0], tp.xg_zb[-1], tp.yg_zb[0], tp.yg_zb[-1]])
        im = a.imshow(V, cmap="Blues", origin="lower", extent=ext, vmin=-1.0, vmax=4.0, alpha=0.8)
        tp.draw_rivers(a, labels=lim is None, lw=1.6)
        _fuente(a, ctx)
        a.plot(0.0, 0.0, "k^", ms=9)
        if lim is None:
            a.set_xlim(tp.x_min, tp.x_max); a.set_ylim(tp.y_min, tp.y_max)
        else:
            a.set_xlim(max(-lim, tp.x_min), min(lim, tp.x_max)); a.set_ylim(max(-lim, tp.y_min), min(lim, tp.y_max))
        a.set_aspect("equal"); a.set_xlabel(XLAB); a.set_ylabel(YLAB)
    pc, _ = tp._resumen_valle()
    ax[0].set_title(f"valle~ = (ln A - {ctx.red.VALLE_MEAN:.1f}) / {ctx.red.VALLE_STD:.1f}  (A: área aportante MFD, m²)\n"
                    f"ejes 2015 a r > 2.5 km: percentil {100 * pc:.0f} del dominio (mediana)")
    ax[1].set_title("acercamiento a ±8 km del cráter")
    plt.colorbar(im, ax=ax, shrink=0.8, label="valle~ (entrada de la red)")
    _guardar(fig, ctx, "valle.png"); plt.show()


def verificar_cauces(ctx, tabla=False, uphill_m=15.0, long_seg_m=2500.0, no_valley_m=1000.0):
    """Por cauce: zoom con la poligonal original y la ajustada al talweg, perfil longitudinal y resumen."""
    tp, c = ctx.topo, ctx.cfg

    def runs(mask, s):
        out, i0 = [], None
        for i, m in enumerate(np.r_[mask, False]):
            if m and i0 is None:
                i0 = i
            elif not m and i0 is not None:
                out.append((s[i0], s[i - 1])); i0 = None
        return out

    def uphill(s, z):
        out, zmin, smin = [], np.inf, 0.0
        for si, zi in zip(s, z):
            if not np.isfinite(zi):
                continue
            if zi < zmin:
                zmin, smin = zi, si
            elif zi - zmin > uphill_m:
                out.append((smin, si, zi - zmin)); zmin, smin = zi, si
        return out
    ls = LightSource(azdeg=315, altdeg=45)
    fig, axes = plt.subplots(len(tp.RIVERS), 3, figsize=(18, 4.6 * len(tp.RIVERS)), squeeze=False,
                             gridspec_kw=dict(width_ratios=[1.15, 1.6, 1.0]))
    for row, (name, R) in zip(axes, tp.RIVERS.items()):
        V = R["verts"]
        E_v, N_v = tp.local_to_utm(V[:, 0], V[:, 1])
        z_v = tp.dem_sample(tp.dem_s, E_v, N_v)
        if tabla:
            lon_v, lat_v = tp.utm_to_ll(E_v, N_v)
            print(f"\n=== {name} ===\n{'v':>3} {'lat':>9} {'lon':>10} {'x':>7} {'y':>7} {'r[km]':>6} {'z[m]':>6} {'tramo[m]':>9}")
            for i in range(len(V)):
                seg = np.hypot(*(V[i] - V[i - 1])) if i else np.nan
                print(f"{i:>3} {lat_v[i]:9.5f} {lon_v[i]:10.5f} {V[i, 0]:7.0f} {V[i, 1]:7.0f} {np.hypot(*V[i]) / 1e3:6.2f} "
                      f"{z_v[i]:6.0f} {seg:9.0f}" + ("  <- tramo largo" if seg > long_seg_m else ""))
        s_raw = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(R["raw"], axis=0).T))])
        z_raw = tp.zb_np(R["raw"][:, 0], R["raw"][:, 1])
        _, depth, _ = tp.valley_scan(R["xy"])
        a = row[1]
        a.plot(s_raw / 1e3, z_raw, "-", color="0.55", lw=1.5, label="poligonal original")
        a.plot(R["s"] / 1e3, R["z"], "-", color="#b38f00", lw=2.0, label="ajustada al talweg")
        for v, zv in zip(V, z_v):
            a.plot(s_raw[np.argmin(np.hypot(*(R["raw"] - v).T))] / 1e3, zv, "o", mfc=RIVER_COLOR, mec="k", ms=5, zorder=5)
        ups = uphill(R["s"], R["z"])
        for s0, s1, _ in ups:
            a.axvspan(s0 / 1e3, s1 / 1e3, color="#d03b3b", alpha=0.25)
        nov = [(s0, s1) for s0, s1 in runs(~(depth >= c.RIVER_SNAP_MIN_DEPTH) & np.isfinite(R["z"]), R["s"]) if s1 - s0 >= no_valley_m]
        for s0, s1 in nov:
            a.axvspan(s0 / 1e3, s1 / 1e3, ymin=0, ymax=0.06, color="#1f5fbf", alpha=0.8)
        a.set_xlabel("distancia aguas abajo [km]"); a.set_ylabel("cota DEM [m]")
        a.set_title(f"{name}: perfil (rojo: sube > {uphill_m:.0f} m; barra azul: sin valle)", loc="left", fontsize=10)
        a.legend(fontsize=8, frameon=False); _limpio(a)
        a2 = a.twinx()
        a2.plot(R["s"] / 1e3, np.clip(depth, 0, None), ":", color="#1f5fbf", lw=1)
        a2.set_ylabel("profundidad del valle [m]", color="#1f5fbf")
        a = row[0]
        pad = 1500.0
        xs = np.r_[R["raw"][:, 0], R["xy"][:, 0], 0.0]; ys = np.r_[R["raw"][:, 1], R["xy"][:, 1], 0.0]
        x0, x1, y0, y1 = xs.min() - pad, xs.max() + pad, ys.min() - pad, ys.max() + pad
        GX, GY = np.meshgrid(np.arange(x0, x1, 2 * tp.dem_res), np.arange(y1, y0, -2 * tp.dem_res))
        Zg = tp.zb_np(GX, GY)
        Zf = np.where(np.isfinite(Zg), Zg, np.nanmin(Zg))
        a.imshow(ls.shade(Zf, cmap=plt.cm.terrain, vert_exag=2, dx=2 * tp.dem_res, dy=2 * tp.dem_res, blend_mode="soft"),
                 extent=(x0, x1, y0, y1), origin="upper")
        a.contour(GX, GY, Zf, levels=np.arange(0, 3000, 100), colors="k", linewidths=0.3, alpha=0.5)
        a.plot(R["raw"][:, 0], R["raw"][:, 1], "--", color="w", lw=1.4, label="poligonal original")
        a.plot(R["xy"][:, 0], R["xy"][:, 1], "-", color=RIVER_COLOR, lw=2, label="ajustada")
        a.plot(V[:, 0], V[:, 1], "o", mfc=RIVER_COLOR, mec="k", ms=5, zorder=6)
        a.plot(0, 0, "k^", ms=9); a.plot(*_caja(tp), "r-", lw=1)
        a.set_xlim(x0, x1); a.set_ylim(y0, y1); a.set_aspect("equal")
        a.set_title(f"{name}: curvas cada 100 m", loc="left", fontsize=10); a.legend(fontsize=7, loc="lower left")
        a = row[2]; a.axis("off")
        fin = np.isfinite(R["z"])
        d_aj = R["tree"].query(R["raw"])[0]
        txt = [name, f"largo: {s_raw[-1] / 1e3:.1f} km | cota {np.nanmax(R['z']):.0f} -> {np.nanmin(R['z']):.0f} m",
               f"cabecera: r = {np.hypot(*R['xy'][0]) / 1e3:.2f} km del cráter" if fin.any() else "cabecera fuera del DEM",
               f"con valle al ajustar: {100 * R['snap_frac']:.0f} %" if np.isfinite(R['snap_frac']) else "",
               f"desplazamiento del ajuste: mediana {np.median(d_aj):.0f} m, máx {d_aj.max():.0f} m",
               f"subidas > {uphill_m:.0f} m: {len(ups)}" + "".join(f"\n   {s0/1e3:.1f}-{s1/1e3:.1f} km (+{dz:.0f} m)" for s0, s1, dz in ups[:5]),
               f"tramos sin valle >= {no_valley_m / 1e3:.1f} km: {len(nov)}" + "".join(f"\n   {s0/1e3:.1f}-{s1/1e3:.1f} km" for s0, s1 in nov[:5])]
        a.text(0, 1, "\n".join("\n".join(textwrap.fill(l, 46, subsequent_indent="   ") for l in t.split("\n")) for t in txt if t),
               va="top", fontsize=8.5, family="monospace")
    plt.tight_layout(); _guardar(fig, ctx, "verificacion_cauces.png"); plt.show()


def mapa_fuente(ctx):
    """Espesor de la fuente y a qué cauce drena cada rumbo del anillo."""
    c, tp, F = ctx.cfg, ctx.topo, ctx.fuente
    Lm = c.SRC_R_OUT + 2500.0
    g = np.arange(-Lm, Lm + 1.0, 40.0, dtype=np.float32)
    GX, GY = np.meshgrid(g, g)
    import tensorflow as tf
    hm = np.asarray(F.h_total(tf.constant(GX.reshape(-1, 1)), tf.constant(GY.reshape(-1, 1)))).reshape(GX.shape)
    if F.tipo == "cauces":
        Lm = max(Lm, max(np.hypot(x0, y0) for x0, y0, _ in F.CAB.values()) + 1500.0)
        g = np.arange(-Lm, Lm + 1.0, 40.0, dtype=np.float32)
        GX, GY = np.meshgrid(g, g)
        hm = np.asarray(F.h_total(tf.constant(GX.reshape(-1, 1)), tf.constant(GY.reshape(-1, 1)))).reshape(GX.shape)
    sx, sy = (tp.xg_zb >= -Lm) & (tp.xg_zb <= Lm), (tp.yg_zb >= -Lm) & (tp.yg_zb <= Lm)
    fig, ax = plt.subplots(figsize=(8.5, 8))
    ax.contour(tp.xg_zb[sx], tp.yg_zb[sy], tp.zb_grid[np.ix_(sy, sx)], levels=np.arange(0, 3000, 100), colors="0.55", linewidths=0.4)
    im = ax.imshow(np.ma.masked_less(hm, 0.01), origin="lower", extent=[-Lm, Lm, -Lm, Lm], cmap="viridis", alpha=0.85)
    fig.colorbar(im, ax=ax, label="espesor total que entrega la fuente [m]", shrink=0.8)
    rl = c.SRC_R_OUT + 250.0
    if F.tipo == "anillo":
        for k, nm in enumerate(tp.RIVERS):
            s = F.LABEL == k
            ax.scatter(rl * np.sin(np.radians(F.az[s])), rl * np.cos(np.radians(F.az[s])), s=6, color=SERIES[k], label=f"drena al {nm}")
        s = F.LABEL < 0
        ax.scatter(rl * np.sin(np.radians(F.az[s])), rl * np.cos(np.radians(F.az[s])), s=4, color="0.6", label="no drena a un cauce 2015")
    else:
        _fuente(ax, ctx)
    tp.draw_rivers(ax, labels=False, lw=2.0)
    ax.plot(0, 0, "k^", ms=8)
    ax.set_xlim(-Lm, Lm); ax.set_ylim(-Lm, Lm); ax.set_aspect("equal"); ax.set_xlabel(XLAB); ax.set_ylabel(YLAB)
    if F.tipo == "cauces":
        ax.set_title("Fuente por cauces (etapa 2), sin volumen inicial: " + ", ".join(f"{nm} {V:.1e} m3" for nm, (_, _, V) in F.CAB.items())
                     + f"\nmanchas de sigma = {F.SIG:.0f} m en las cabeceras; cuándo entra: fuente_temporal", loc="left", fontsize=10)
    else:
        ax.set_title(f"Fuente: H = {F.H_SRC:.2f} m, V = {F.VOLUMEN:.2e} m3 (puntos: cauce al que drena cada rumbo)"
                     + (f"\n{100 * F.FP:.0f} % como pulso en t = 0 y {100 * (1 - F.FP):.0f} % como cola (fuente_temporal)" if F.cola else ""),
                     loc="left", fontsize=10)
    ax.legend(fontsize=8, loc="lower left")
    plt.tight_layout(); _guardar(fig, ctx, "fuente.png"); plt.show()


def base_transporte(ctx, tiempos=(300.0, 900.0, 1800.0, 4800.0)):
    """Base de transporte (paso 18): por dónde y cuándo baja lo inyectado si la red no corrige nada.
    Izquierda: h de la base en algunos instantes sobre el DEM, con las rutas. Derecha arriba: distancia (LFD) de cada submancha
    en el tiempo (grosor según su masa). Derecha abajo: fondo del cauce a lo largo de cada ruta y dónde termina la masa."""
    import tensorflow as tf
    B = getattr(ctx, "base", None)
    if B is None:
        print("Sin base de transporte (BASE_TRANSPORTE = False)")
        return
    c, tp = ctx.cfg, ctx.topo
    G = 50.0
    xs = np.arange(tp.x_min + G / 2, tp.x_max, G, dtype=np.float32)
    ys = np.arange(tp.y_min + G / 2, tp.y_max, G, dtype=np.float32)
    GX, GY = np.meshgrid(xs, ys)
    col = lambda a_: tf.constant(np.asarray(a_, np.float32).reshape(-1, 1))
    fig = plt.figure(figsize=(16, 8.5))
    ax0 = fig.add_axes([0.03, 0.08, 0.47, 0.84])
    ax1 = fig.add_axes([0.56, 0.56, 0.42, 0.36])
    ax2 = fig.add_axes([0.56, 0.08, 0.42, 0.36])
    ax0.contour(tp.xg_zb, tp.yg_zb, tp.zb_grid, levels=np.arange(0, 3000, 100), colors="0.75", linewidths=0.3)
    for k, t_ in enumerate(tiempos):
        hb = B.campos(col(GX), col(GY), tf.fill((GX.size, 1), float(t_)))[0].numpy().reshape(GX.shape)
        if (hb > 0.05).any():
            ax0.contourf(GX, GY, np.ma.masked_less(hb, 0.05), levels=[0.05, 0.3, 1.0, 100.0], colors=[SERIES[k]] * 3,
                         alpha=0.35 + 0.15 * np.arange(3) / 2)
            ax0.contour(GX, GY, hb, levels=[0.05], colors=[SERIES[k]], linewidths=0.8)
        ax0.plot([], [], "s", color=SERIES[k], label=f"t = {t_:.0f} s: V = {hb.sum() * G * G:.2e} m³")
    for nm, R in B.rutas.items():
        ax0.plot(R["X"], R["Y"], "-", color="k", lw=0.6, alpha=0.6)
    _fuente(ax0, ctx)
    ax0.plot(*_caja(tp), "k-", lw=0.8)
    ax0.plot(0, 0, "k^", ms=8)
    ax0.set_aspect("equal"); ax0.set_xlabel(XLAB); ax0.set_ylabel(YLAB); ax0.legend(fontsize=8, loc="lower left")
    ax0.set_title("Base de transporte: h_b (bordes en 5 cm; tonos: 5-30 cm, 0.3-1 m, > 1 m)", loc="left", fontsize=10)
    for j, (nm, R) in enumerate(B.rutas.items()):
        ks = np.flatnonzero(B.cau == nm)
        w_ = B.Wk[ks] / B.Wk[ks].max()
        for i_, k in enumerate(ks):
            if w_[i_] > 0.01:
                ax1.plot(B.tq, (R["lfd0"] + B.DTAB_np[k]) / 1e3, "-", color=SERIES[j], lw=0.3 + 1.5 * w_[i_], alpha=0.6,
                         label=f"{nm} ({'->'.join(R['cadena'])})" if i_ == int(np.argmax(w_)) else None)
        ax1.axhline((R["lfd0"] + R["s_dominio"]) / 1e3, color=SERIES[j], ls=":", lw=1)
        sdep = R["lfd0"] + B.DTAB_np[ks][:, -1]
        Df = np.arange(0.0, R["s"][-1], 25.0)
        sl_, sn_ = B.sigma_np(sdep - R["lfd0"]), B.sigma_n_np(sdep - R["lfd0"])     # a lo largo y a lo ancho (paso 23)
        hax = (B.Wk[ks][None, :] / (2 * np.pi * sl_ * sn_)
               * np.exp(-0.5 * (Df[:, None] + R["lfd0"] - sdep[None, :]) ** 2 / sl_ ** 2)).sum(1)
        ax2.plot((R["lfd0"] + R["s"]) / 1e3, R["z"], "-", color=SERIES[j], lw=1.2, label=f"fondo del {nm}")
        zt = np.interp(Df, R["s"], R["z"])
        ax2.fill_between((R["lfd0"] + Df) / 1e3, zt, zt + 50.0 * hax, color=SERIES[j], alpha=0.5,
                         label=f"depósito final x 50 (centro {R['centro'] / 1e3:.1f} km, frente {R['frente'] / 1e3:.1f} km)")
    for mk in c.RUNOUT_MARKS:
        if mk.get("activo", True):
            ax1.axhline(mk["lfd"] / 1e3, color="0.4", ls="--", lw=0.8)
            ax1.text(B.tq[-1], mk["lfd"] / 1e3, f" {mk['id']}", fontsize=7, va="bottom", ha="right", color="0.3")
    ax1.set_xlabel("t [s]"); ax1.set_ylabel("LFD [km]"); ax1.legend(fontsize=8, loc="lower right"); _limpio(ax1)
    ax1.set_title("Submanchas: distancia desde el cráter (grosor = masa; punteada: borde del dominio)", loc="left", fontsize=10)
    ax2.set_xlabel("LFD [km]"); ax2.set_ylabel("z [m]"); ax2.legend(fontsize=8); _limpio(ax2)
    ax2.set_title("Fondo del cauce (mínimo de la sección, sin pozos) y depósito de la base a Tmax", loc="left", fontsize=10)
    _guardar(fig, ctx, "base_transporte.png"); plt.show()


def secciones(ctx):
    """Mapa de cada sección de control (curvas cada 20 m) y su perfil transversal."""
    tp, S = ctx.topo, ctx.restr["secciones"]
    if not S.activa:
        return
    fig, axes = plt.subplots(S.G, 2, figsize=(12, 4.2 * S.G), squeeze=False, gridspec_kw=dict(width_ratios=[1.2, 1.0]))
    for (a, b), g in zip(axes, S.gates):
        c0, L = g["xy"][len(g["xy"]) // 2], 1500.0
        sx = (tp.xg_zb >= c0[0] - L) & (tp.xg_zb <= c0[0] + L); sy = (tp.yg_zb >= c0[1] - L) & (tp.yg_zb <= c0[1] + L)
        Z = tp.zb_grid[np.ix_(sy, sx)]
        a.contourf(tp.xg_zb[sx], tp.yg_zb[sy], Z, levels=30, cmap="terrain", alpha=0.85)
        a.contour(tp.xg_zb[sx], tp.yg_zb[sy], Z, levels=np.arange(0, 3000, 20), colors="k", linewidths=0.3, alpha=0.6)
        tp.draw_rivers(a, labels=False, lw=1.8)
        a.plot(g["xy"][:, 0], g["xy"][:, 1], "-", color="#d03b3b", lw=3, label="sección de control")
        a.quiver(c0[0], c0[1], 400 * g["t"][0], 400 * g["t"][1], color="#d03b3b", angles="xy", scale_units="xy", scale=1,
                 width=0.012, zorder=8)
        a.set_xlim(c0[0] - L, c0[0] + L); a.set_ylim(c0[1] - L, c0[1] + L); a.set_aspect("equal")
        a.set_title(f"{g['name']}: sección a r = {g['r'] / 1e3:.1f} km (flecha: aguas abajo)", loc="left", fontsize=10)
        b.plot(g["offs"], g["z"], "-", color="0.3"); b.axvline(0, color="#d03b3b", ls=":")
        b.set_xlabel("distancia a lo largo de la sección [m]"); b.set_ylabel("cota DEM [m]")
        b.set_title(f"perfil transversal (valle de {g['depth']:.0f} m)", loc="left", fontsize=10); _limpio(b)
    plt.tight_layout(); _guardar(fig, ctx, "secciones.png"); plt.show()


# ============================================================================ entrenamiento
def curvas_perdida(run_dir, smooth=50):
    """(1) contribución lambda_k L_k por grupo y total; (2) cada pérdida sin ponderar (EDP: por punto y causal);
    (3) con LRA, lambda de cada término adaptado por época. Con LRA lambda_k es el de cada época (columnas lam_<k>)
    y la leyenda muestra el final."""
    df = pd.read_csv(os.path.join(run_dir, "perdidas.csv"))
    with open(os.path.join(run_dir, "derivados.json"), encoding="utf-8") as f:
        meta = json.load(f)
    w0, terms, ep = meta["pesos"], meta["TERMS"], df["epoca"]
    lam = {t: (df[f"lam_{t}"] if f"lam_{t}" in df.columns else w0[t] + 0.0 * df[t]) for t in terms}
    w = {t: float(lam[t].iloc[-1]) for t in terms}        # lambda final (= LAMBDAS sin LRA)
    sm = lambda s: s.where(s > 0).rolling(smooth, min_periods=1).mean()

    def sty(a, title):
        a.set_yscale("log"); a.set_title(title, loc="left", fontsize=10); a.set_xlabel("época")
        a.axvline(meta["n_full"], color="0.6", ls=":", lw=1); a.axvline(meta["n_hold"], color="0.6", ls="--", lw=1); _limpio(a)
    rivers = sorted({t.split("_", 1)[1] for t in terms if t.startswith(("vel_", "vol_")) and t != "vol_total"})
    groups = [("EDP", ["masa", "mom_x", "mom_y", "C", "p"]),
              ("Restricciones globales", ["BC", "vol_total", "cv_masa", "cv_bloques"] + [t for t in terms if t.startswith("alc_")]),
              ("Cauces (continua = volumen, discontinua = velocidad)", [t for r in rivers for t in (f"vol_{r}", f"vel_{r}") if t in terms])]
    fig, axes = plt.subplots(1, 4, figsize=(20, 4.5))
    for a, (title, ts) in zip(axes, groups):
        for k, t in enumerate(ts):
            if w0[t] == 0:
                continue
            riv = t.startswith(("vel_", "vol_")) and t != "vol_total"
            col = SERIES[rivers.index(t.split("_", 1)[1]) if riv else k % len(SERIES)]
            a.plot(ep, sm(lam[t] * df[t]), "--" if t.startswith("vel_") else "-", color=col, lw=2, label=f"{t} (λ={w[t]:.3g})")
        sty(a, title); a.set_ylabel("λ · L"); a.legend(fontsize=8, frameon=False)
    sty(axes[3], "Total ponderado")
    axes[3].plot(ep, df["total"], color=SERIES[0], lw=0.5, alpha=0.3); axes[3].plot(ep, sm(df["total"]), color=SERIES[0], lw=2)
    plt.tight_layout(); _guardar(fig, run_dir, "perdidas_ponderadas.png"); plt.show()
    ncol = 4
    fig, axes = plt.subplots(int(np.ceil(len(terms) / ncol)), ncol, figsize=(4.6 * ncol, 3.2 * int(np.ceil(len(terms) / ncol))), squeeze=False)
    for a, t in zip(axes.ravel(), terms):
        tp_ = f"{t}_plano" if f"{t}_plano" in df.columns else t
        a.plot(ep, df[tp_].where(df[tp_] > 0), color=SERIES[0], lw=0.5, alpha=0.3)
        a.plot(ep, sm(df[tp_]), color=SERIES[0], lw=2, label="por punto" if tp_ != t else None)
        if tp_ != t:
            a.plot(ep, sm(df[t]), "--", color=SERIES[1], lw=1.2, label="ponderado por w_i (lo que se optimiza)")
            a.legend(fontsize=7, frameon=False)
        sty(a, f"{t} (λ = {w[t]:g})")
    for a in axes.ravel()[len(terms):]:
        a.axis("off")
    plt.tight_layout(); _guardar(fig, run_dir, "perdidas_por_termino.png"); plt.show()
    adapt = meta.get("lra") or []
    if adapt:
        fig, a = plt.subplots(figsize=(11, 4.5))
        for k, t in enumerate(adapt):
            a.plot(ep, lam[t] / w0[t], "--" if t.startswith("vel_") or k >= len(SERIES) else "-",   # 9 términos, 8 colores
                   color=SERIES[k % len(SERIES)], lw=2,
                   label=f"{t}: {w0[t]:g} → {w[t]:.3g}")
        a.axhline(1.0, color="0.6", lw=1)
        if meta.get("lra_desde"):
            a.axvline(meta["lra_desde"], color="0.4", lw=1, ls=":")
            a.annotate(" empieza LRA", (meta["lra_desde"], 1.0), fontsize=8, color="0.3", va="bottom")
        sty(a, "λ adaptativos (LRA) / λ inicial"); a.set_ylabel("λ / λ0")
        a.legend(fontsize=8, frameon=False, ncol=2)
        plt.tight_layout(); _guardar(fig, run_dir, "lambdas_lra.png"); plt.show()
    last = df.tail(smooth).mean(numeric_only=True)
    tot = sum(w[t] * last[t] for t in terms)
    print(f"Últimas {smooth} épocas (sin ponderar | ponderado con λ final | % del total | EDP por punto | λ final) | "
          f"{df['seg'].iloc[-1] / max(len(df), 1):.2f} s por época")
    for t in terms:
        pp = f"{last[t + '_plano']:10.3e}" if t + "_plano" in last.index else " " * 10
        print(f"  {t:>16}: {last[t]:10.3e} | {w[t] * last[t]:10.3e} | {100 * w[t] * last[t] / max(tot, 1e-30):5.1f} % | {pp} | "
              f"{w[t]:.3g}" + (f" (inicial {w0[t]:g})" if t in adapt else ""))


def pesos_causales(run_dir, delta=0.9):
    """(a) w_i por época y ventana, (b) L(t_i) en 5 épocas, (c) frente causal y cambios de eps."""
    z = np.load(os.path.join(run_dir, "causal.npz"))
    df = pd.read_csv(os.path.join(run_dir, "perdidas.csv"))
    ep, W, Lw, Tc, ef = z["epoca"], z["w"], z["L_win"], z["T_cur"], z["edges_frac"]
    mid = 0.5 * (ef[1:] + ef[:-1])
    fig, ax = plt.subplots(1, 3, figsize=(21, 5.2))
    im = ax[0].pcolormesh(ep, mid * float(Tc.max()), W.T, shading="nearest", cmap="viridis", vmin=0.0, vmax=1.0)
    ax[0].set_yscale("symlog", linthresh=100.0); ax[0].set_xlabel("época"); ax[0].set_ylabel("t [s] (centro de la ventana)")
    ax[0].set_title("(a) Pesos causales w_i", loc="left"); fig.colorbar(im, ax=ax[0], label="w_i")
    sel = np.unique(np.linspace(0, len(ep) - 1, 5).astype(int))
    ramp = ["#9ec5f4", "#5f9ee8", "#2a78d6", "#1c5cab", "#0d366b"]
    for c_, k in zip(ramp[-len(sel):], sel):
        ax[1].plot(mid * Tc[k], Lw[k], lw=2, marker="o", ms=3, color=c_, label=f"época {ep[k]}")
    ax[1].set_xscale("symlog", linthresh=100.0); ax[1].set_yscale("log"); ax[1].set_xlabel("t [s]"); ax[1].set_ylabel("L(t_i)")
    ax[1].set_title("(b) Residuo de las EDP por ventana", loc="left"); ax[1].legend(fontsize=8, frameon=False)
    ax[2].plot(df["epoca"], df["t_causal"], lw=1.5, color=SERIES[0], label="frente causal (w ≥ 0.5) [s]")
    for e_ in np.flatnonzero(np.diff(df["eps_causal"].values) != 0):
        ax[2].axvline(df["epoca"].iloc[e_ + 1], color="0.5", ls=":", lw=1)
        ax[2].text(df["epoca"].iloc[e_ + 1], ax[2].get_ylim()[1] * 0.97, f" eps = {df['eps_causal'].iloc[e_ + 1]:.0e}",
                   fontsize=8, va="top", color="0.35")
    ax[2].set_title("(c) Frente causal (líneas: cambio de eps)", loc="left"); ax[2].set_xlabel("época"); ax[2].legend(fontsize=8, frameon=False)
    for a in ax:
        _limpio(a)
    plt.tight_layout(); _guardar(fig, run_dir, "pesos_causales.png"); plt.show()
    print(f"Última época ({ep[-1]}): eps = {df['eps_causal'].iloc[-1]:.0e} | min w = {W[-1].min():.3f} | frente causal "
          f"{df['t_causal'].iloc[-1]:.0f} s | épocas con min w > {delta}: {100 * (df['w_min'] > delta).mean():.0f} %")


# ============================================================================ diagnóstico
def _grilla(ctx, n=161):
    tp = ctx.topo
    X, Y = np.meshgrid(np.linspace(tp.x_min, tp.x_max, n, dtype=np.float32), np.linspace(tp.y_min, tp.y_max, n, dtype=np.float32))
    return X, Y


def condicion_inicial(ctx):
    """h, C, p de la red en t = 0 contra la IC, lambda inicial y movilidad (mu_eff < tan theta)."""
    import tensorflow as tf
    c, tp, F = ctx.cfg, ctx.topo, ctx.fuente
    X, Y = _grilla(ctx)
    h, u, v, C, p = ctx.red.evaluar_np(X, Y, 0.0)
    x_, y_ = tf.constant(X.reshape(-1, 1)), tf.constant(Y.reshape(-1, 1))
    ht, Ct, pt = (np.asarray(f(x_, y_)).reshape(X.shape) for f in (F.h0, F.C0, F.p0))
    print(f"Error máximo de la IC: h {np.abs(ht - h).max():.2e} m | C {np.abs(Ct - C).max():.2e} | p {np.abs(pt - p).max():.2e} Pa")
    wet = h > 0.1
    lam = p / np.maximum(c.rho_m * c.g * h, 1e-9)
    tan = np.hypot(*tp.grad_np(X, Y))
    mu = np.asarray(ctx.fis.mu_eff(*(tf.constant(a.reshape(-1, 1)) for a in (C, p, h)))).reshape(X.shape)
    if wet.any():
        print(f"lambda (h > 0.1 m): {lam[wet].min():.3f}-{lam[wet].max():.3f} | móvil (mu_eff < tan theta): "
              f"{100 * (mu[wet] < tan[wet]).mean():.1f} % (mu_eff mediano {np.median(mu[wet]):.3f} vs tan {np.median(tan[wet]):.3f})")
    else:
        print("Dominio seco en t = 0 (fuente por cauces, etapa 2): la masa entra con la fuente")
    fig, axes = plt.subplots(2, 4, figsize=(22, 10))
    for a, (Z, title) in zip(axes.ravel(), [(ht, "IC: h [m]"), (h, "PINN: h(t=0) [m]"), (np.abs(ht - h), "|h_IC - h_PINN| [m]"),
                                            (tp.zb_np(X, Y), "z_b [m]"), (Ct, "IC: C"), (C, "PINN: C(t=0)"),
                                            (pt / 1e3, "IC: p [kPa]"), (np.ma.masked_where(~wet, lam), "lambda = p/(rho g h) en t=0")]):
        cs = a.contourf(X, Y, Z, levels=40); a.set_title(title); a.set_aspect("equal"); plt.colorbar(cs, ax=a)
    plt.tight_layout(); _guardar(fig, ctx, "condicion_inicial.png"); plt.show()


def temporal(ctx, ev):
    """¿Se mueve, se conserva y por qué flancos baja? dR_c/dt debe ser U_r si la masa se transporta."""
    c = ctx.cfg
    t, V0 = ev["t"], ev["V0"]
    k = sorted(set(int(np.argmin(np.abs(t - tc))) for tc in ev["chk"]["t"]))
    print(f"{'t [s]':>6} {'R_c [m]':>9} {'dRc/dt':>8} {'U_r':>7} {'|u|cuerpo':>10} {'frente':>8} {'lambda':>7} {'%lam>1':>7} "
          f"{'%movil':>7} {'masa':>7} {'m+sal':>7}")
    for j, i in enumerate(k):
        print(f"{t[i]:6.0f} {ev['Rc'][i]:9.1f} {ev['dRc'][i]:8.2f} {ev['Ur'][i]:7.2f} {ev['u_cuerpo'][i]:10.2f} {ev['frente'][i]:8.0f} "
              f"{ev['chk']['lam'][j]:7.3f} {ev['chk']['lam_gt1'][j]:7.1f} {ev['chk']['movil'][j]:7.1f} {ev['V'][i] / V0:7.3f} "
              f"{ev['balance'][i]:7.3f}")
    sect = ev["sect"] / V0
    names = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
    print(f"Flancos con > 5 % de V0 bajo r = {ev['R_DESC']:.0f} m: " + (", ".join(n for n, f in zip(names, sect.max(0)) if f > 0.05) or "ninguno"))
    fig, axes = plt.subplots(1, 5, figsize=(27, 4))
    axes[0].plot(t, ev["Rc"], "-", label="centroide R_c"); axes[0].plot(t, ev["frente"], "--", label=f"frente (h > {ev['H_BODY']:.2f} m)")
    axes[0].set_title("Distancia al cráter [m]")
    cola = bool(np.any(ev.get("Uf", 0.0)))
    axes[1].plot(t, ev["dRc"], "-", label="dR_c/dt")
    axes[1].plot(t, ev["Ur"] + ev.get("Uf", 0.0), "--", label="U_r + U_fuente" if cola else "U_r")
    axes[1].plot(t, ev["u_cuerpo"], ":", label="|u| máx cuerpo")
    axes[1].set_title("Velocidades [m/s] (las dos primeras deben coincidir)")
    tc = ev["chk"]["t"]
    axes[2].plot(tc, ev["chk"]["lam"], "o-", label="lambda medio"); axes[2].axhline(c.lambda_0, ls="--", c="r", label=f"IC {c.lambda_0}")
    axes[2].axhline(1.0, ls=":", c="k", label="litostático"); axes[2].axhline(c.rho_f / c.rho_m, ls="-.", c="b", label="hidrostático")
    b2 = axes[2].twinx(); b2.plot(tc, ev["chk"]["movil"], "g^-"); b2.set_ylim(0, 105); b2.set_ylabel("% móvil", color="g")
    axes[2].set_title("lambda y movilidad")
    axes[3].plot(t, ev["V"] / V0, "-", label="en el dominio")
    if "G" in ev and np.any(ev["G"] < 1.0):
        axes[3].plot(t, ev["G"], "-.", c="0.4", label="inyectado por la fuente")
        axes[3].plot(t, ev["balance"], "--", label="(dominio + salida) / inyectado")
    else:
        axes[3].plot(t, ev["balance"], "--", label="dominio + salida")
    axes[3].axhline(1.0, ls=":", c="r"); axes[3].set_title("Conservación de masa (/V0)")
    for j, n in enumerate(names):
        axes[4].plot(t, sect[:, j], lw=1.5, label=n)
    axes[4].set_title(f"Volumen bajo r = {ev['R_DESC']:.0f} m por sector (/V0)")
    for a in axes:
        a.set_xlabel("t [s]"); a.legend(fontsize=8, ncol=2 if a is axes[4] else 1); _limpio(a)
    plt.tight_layout(); _guardar(fig, ctx, "temporal.png"); plt.show()


def velocidad_cauces(ctx, nt=61):
    """u_s máx y |u| máx a lo largo de cada cauce mientras hay lahar, contra los intervalos de la literatura."""
    c, tp = ctx.cfg, ctx.topo
    tpf = np.linspace(0.0, c.Tmax, nt)
    fig, axes = plt.subplots(1, len(tp.RIVERS), figsize=(6.5 * len(tp.RIVERS), 4.8), squeeze=False)
    print(f"{'cauce':>10} {'km mojados':>11} {'u_s máx med.':>13} {'|u| máx med.':>13} {'en rango':>9} {'1ª llegada [s]':>15}")
    for a, (name, R) in zip(axes[0], tp.RIVERS.items()):
        ins = R["inside"]
        xs = R["xy"][ins]
        h, u, v, _, _ = ctx.red.evaluar_np(np.tile(xs[:, 0], (nt, 1)), np.tile(xs[:, 1], (nt, 1)), tpf[:, None] + 0 * xs[None, :, 0])
        us = u * R["t"][ins, 0][None] + v * R["t"][ins, 1][None]
        sp = np.hypot(u, v)
        wet = h > c.H_VEL_GATE
        reached = wet.any(axis=0)
        us_max = np.where(reached, np.where(wet, us, -np.inf).max(0), np.nan)
        sp_max = np.where(reached, np.where(wet, sp, -np.inf).max(0), np.nan)
        t_arr = np.where(reached, tpf[np.argmax(wet, axis=0)], np.nan)
        rr = R["r"][ins]
        segs = c.VEL_INTERVALS.get(name) or []
        in_rng, has = np.zeros(len(xs), bool), np.zeros(len(xs), bool)
        for k, (r0, r1, v0, v1) in enumerate(segs):
            a.fill_between([r0 / 1e3, r1 / 1e3], v0, v1, color=RIVER_COLOR, alpha=0.45, ec="k", lw=0.6, label="literatura" if k == 0 else None)
            cc = (rr >= r0) & (rr < r1) & reached
            has |= cc
            in_rng |= cc & (us_max >= v0) & (sp_max <= v1)
        a.plot(rr / 1e3, us_max, "-", color=SERIES[0], lw=2, label="u_s máx"); a.plot(rr / 1e3, sp_max, "--", color=SERIES[1], lw=1.5, label="|u| máx")
        a.set_xlabel("distancia al cráter [km]"); a.set_ylabel("velocidad [m/s]"); a.set_title(name, loc="left"); _limpio(a)
        a2 = a.twinx(); a2.plot(rr / 1e3, t_arr, ":", color="0.35", lw=1.5); a2.set_ylabel("llegada [s]", color="0.35"); a2.set_ylim(0, c.Tmax)
        a.legend(fontsize=8, loc="upper left", frameon=False)
        km = float(np.diff(R["s"], prepend=0.0)[ins][reached].sum() / 1e3)
        print(f"{name:>10} {km:11.1f} {np.nanmedian(us_max) if reached.any() else np.nan:13.1f} "
              f"{np.nanmedian(sp_max) if reached.any() else np.nan:13.1f} {(f'{100 * in_rng.sum() / has.sum():.0f} %' if has.any() else '-'):>9} "
              f"{np.nanmin(t_arr) if reached.any() else np.nan:15.0f}")
    plt.tight_layout(); _guardar(fig, ctx, "velocidad_cauces.png"); plt.show()


def hidrogramas(ctx, ev):
    """Hidrograma y volumen acumulado en cada sección; perfil de h máx a lo largo de cada ruta con las marcas."""
    c = ctx.cfg
    S, A = ctx.restr["secciones"], ctx.restr["alcance"]
    if S.activa:
        ts, Q, V = S.hidrograma(ctx.red, c.Tmax, 721)
        fig, axes = plt.subplots(S.G, 2, figsize=(13, 3.6 * S.G), squeeze=False)
        for k, g in enumerate(S.gates):
            a, b = axes[k]
            a.plot(ts, Q[:, k], color=SERIES[0], lw=1.6); a.axhline(0, color="0.5", lw=0.6)
            if g["Qpeak"]:
                a.axhspan(*g["Qpeak"], color=RIVER_COLOR, alpha=0.35, label="Q máx literatura"); a.legend(fontsize=8, frameon=False)
            a.set_title(f"{g['name']}: hidrograma en r = {g['r'] / 1e3:.1f} km", loc="left", fontsize=10); a.set_ylabel("Q [m3/s]")
            lo = g["vmin"] or 0.0
            hi = g["vmax"] if g["vmax"] is not None else max(V[:, k].max(), lo) * 1.2 + 1.0
            b.axhspan(lo, hi, color=RIVER_COLOR, alpha=0.35, label="literatura"); b.plot(ts, V[:, k], color="#b38f00", lw=2, label="PINN")
            b.set_title(f"{g['name']}: volumen acumulado", loc="left", fontsize=10); b.set_ylabel("V [m3]"); b.legend(fontsize=8, frameon=False)
            for x_ in (a, b):
                x_.set_xlabel("t [s]"); _limpio(x_)
        plt.tight_layout(); _guardar(fig, ctx, "hidrogramas.png"); plt.show()
        print(f"Por los cauces restringidos: {V[-1].sum():.3e} m3 ({100 * V[-1].sum() / ctx.V0:.1f} % de V0)")
    RU = ev["rutas"]
    fig, axes = plt.subplots(len(RU), 1, figsize=(12, 3.0 * len(RU)), squeeze=False)
    for a, r in zip(axes[:, 0], RU):
        L = r["lfd"] / 1e3
        a.fill_between(L, 0.0, r["hmax"], color=SERIES[0], alpha=0.25); a.plot(L, r["hmax"], color=SERIES[0], lw=1.8, label="h máx PINN")
        a.axhline(c.RUNOUT_H_MIN, color="0.5", lw=0.8, ls=":", label=f"RUNOUT_H_MIN = {c.RUNOUT_H_MIN:.2f} m")
        a.axhline(0.1, color="0.7", lw=0.8, ls="--", label="0.1 m (huecos del scorecard)")
        for e_ in r["ends"][:-1]:
            a.axvline(r["lfd_eje"][e_] / 1e3, color="0.4", ls=":", lw=1)
        for mk in c.RUNOUT_MARKS:
            if list(mk["ruta"]) != r["ruta"]:
                continue
            sc = (float(r["lfd_eje"][r["ends"][r["ruta"].index(mk["ancla"][0])]]) / float(mk["ancla"][1])) if mk.get("ancla") else 1.0
            act = any(m["id"] == mk["id"] for m in A.marcas) if A.activa else False
            a.axvline(mk["lfd"] * sc / 1e3, color="#1baf7a" if mk["tipo"] == "llego" else "#e34948", ls="-" if act else "--", lw=1.8,
                      label=f"{mk['id']}" + ("" if act else " (inactiva)"))
        reach = float(L[r["hmax"] > c.RUNOUT_H_MIN].max()) if (r["hmax"] > c.RUNOUT_H_MIN).any() else np.nan
        a.set_title(f"{' -> '.join(r['ruta'])}: alcance (h máx > {c.RUNOUT_H_MIN:.2f} m) = {reach:.1f} km de LFD", loc="left", fontsize=10)
        a.set_xlabel("LFD del modelo [km]"); a.set_ylabel("h máx [m]"); a.legend(fontsize=7, frameon=False, ncol=2); _limpio(a)
    plt.tight_layout(); _guardar(fig, ctx, "perfiles_alcance.png"); plt.show()


def donde_esta_la_masa(ctx, ev):
    """Lahar vs película, salida por borde, balance de discos y mapa del error de masa de cada bloque."""
    c, t, V0 = ctx.cfg, ev["t"], ev["V0"]
    print(f"{'t [s]':>6} {'dominio':>8} {'lahar':>7} {'película':>9} {'cauces':>7} " + " ".join(f"{'sal_' + l:>6}" for l in ev["lados"])
          + f" {'balance':>8} {'h pel.':>7} {'% h>2cm':>8}")
    for i in sorted(set(int(np.argmin(np.abs(t - tt))) for tt in np.linspace(0.0, c.Tmax, 11))):
        print(f"{t[i]:6.0f} {ev['V'][i] / V0:8.3f} {ev['V_lahar'][i] / V0:7.3f} {ev['V_pel'][i] / V0:9.3f} {ev['V_cauces'][i] / V0:7.3f} "
              + " ".join(f"{ev['sal_lado'][i, j] / V0:6.3f}" for j in range(4))
              + f" {ev['balance'][i]:8.3f} {100 * ev['h_pel_med'][i]:5.1f}cm {ev['area_2cm'][i]:8.1f}")
    QO = ev["QO"]
    print(f"{'borde':>6} {'salió [V0]':>11} {'como película':>14} {'h medio':>9} {'u_n medio':>10}")
    for j, l in enumerate(ev["lados"]):
        q = QO[j, 0]
        print(f"{l:>6} {q / V0:11.3f} " + (f"{100 * QO[j, 1] / q:13.0f} % {100 * QO[j, 2] / q:6.1f} cm {QO[j, 3] / q:7.1f} m/s"
                                           if q > 1e-6 * V0 else f"{'-':>14} {'-':>9} {'-':>10}"))
    for j, R in enumerate(c.CV_RADII):
        k = int(np.argmax(np.abs(ev["balance_k"][:, j] - 1.0)))
        print(f"Disco R = {R / 1e3:.1f} km: peor balance {ev['balance_k'][k, j]:.3f} a t = {t[k]:.0f} s")
    fig, axes = plt.subplots(1, 3, figsize=(22, 4.6))
    for (lab, s), col in zip([("en el dominio", ev["V"]), ("lahar (h > 0.1 m)", ev["V_lahar"]), ("película (h ≤ 0.1 m)", ev["V_pel"]),
                              ("cauces 2015", ev["V_cauces"])], SERIES):
        axes[0].plot(t, s / V0, lw=2, color=col, label=lab)
    axes[0].set_title("Dónde está el volumen (/V0)", loc="left")
    for j, l in enumerate(ev["lados"]):
        axes[1].plot(t, ev["sal_lado"][:, j] / V0, lw=2, color=SERIES[j], label=f"borde {l}")
    axes[1].set_title("Volumen salido por cada borde (/V0)", loc="left")
    axes[2].plot(t, ev["balance"], lw=2, color=SERIES[0], label="dominio")
    for j, R in enumerate(c.CV_RADII):
        axes[2].plot(t, ev["balance_k"][:, j], lw=2, color=SERIES[j + 1], label=f"disco R = {R / 1e3:.1f} km")
    axes[2].axhline(1.0, color="0.4", lw=1, ls=":"); axes[2].set_title("(adentro + salido) / inicial", loc="left")
    for a in axes:
        a.set_xlabel("t [s]"); a.legend(fontsize=8, frameon=False); _limpio(a)
    plt.tight_layout(); _guardar(fig, ctx, "masa.png"); plt.show()
    fig, axes = plt.subplots(1, 2, figsize=(17, 6.5))
    tp = ctx.topo
    igual = abs(c.CVB_DX - tp.Lx / 10) < 1.0 and abs(c.CVB_DY - tp.Ly / 10) < 1.0 and "err_fina" in ev
    segundo = ("fina", "bloques de 1.1 km (la pérdida usa los de auditoría)") if igual else ("auditoria", "bloques de auditoría del scorecard")
    for a, k, title in [(axes[0], "entrenamiento", f"bloques de la pérdida ({c.CVB_DX / 1e3:.1f} km)"), (axes[1], *segundo)]:
        e, P = ev["err_" + k], ev["part_" + k]
        kb = np.argmax(np.abs(e), axis=0)
        worst = e[kb, np.arange(e.shape[1])]
        vm = max(0.02, float(np.abs(worst).max()))
        im = a.imshow(100 * worst.reshape(P["nby"], P["nbx"]), origin="lower", cmap="RdBu_r", vmin=-100 * vm, vmax=100 * vm,
                      extent=[tp.x_min / 1e3, tp.x_max / 1e3, tp.y_min / 1e3, tp.y_max / 1e3])
        if len(worst) <= 64:
            for b in range(len(worst)):
                a.text(P["cx"][b] / 1e3, P["cy"][b] / 1e3, f"{100 * worst[b]:+.0f}", ha="center", va="center", fontsize=7,
                       color="black" if abs(worst[b]) < 0.6 * vm else "white")
        a.plot(0, 0, "k^", ms=8); a.set_xlabel("x [km]"); a.set_ylabel("y [km]")
        a.set_title(f"Peor error de masa, {title} [% V0]: rojo creada, azul destruida", loc="left", fontsize=10)
        fig.colorbar(im, ax=a, label="% de V0")
        print(f"Bloques {k}: {int((np.abs(worst) > 0.02).sum())} de {len(worst)} con |error| > 2 % de V0 | suma |peor| = "
              f"{np.abs(worst).sum():.3f} V0")
    plt.tight_layout(); _guardar(fig, ctx, "masa_bloques.png"); plt.show()


def animacion(ctx, n_frames=60, mostrar=True):
    """GIF de h, |u|, C y lambda con niveles fijos. Grilla de ~50 m: con la de 137 m (n = 161) las submanchas de 50 m de la base
    de transporte (paso 18) caían entre dos puntos y el lahar casi no se veía. Con la base angosta (paso 23, sigma 20 m a lo
    ancho) la grilla es de ~25 m."""
    import matplotlib.animation as animation
    c, tp = ctx.cfg, ctx.topo
    B = getattr(ctx, "base", None)
    paso = 25.0 if (B is not None and getattr(B, "ANISO", False)) else 50.0
    X, Y = _grilla(ctx, n=int(np.ceil(max(tp.Lx, tp.Ly) / paso)) + 1)
    zb = tp.zb_np(X, Y)
    H = min(8.0, max(4.0, 2.5 * ctx.fuente.H_SRC))
    lv = dict(h=np.linspace(0.0, H, 41), u=np.linspace(0.0, 20.0, 41), C=np.linspace(0.2, c.Cmax, 41), lam=np.linspace(0.0, 1.5, 41))
    fig, axes = plt.subplots(2, 2, figsize=(16, 14))
    fig.suptitle(f"{c.RUN_NAME} — {c.CAMBIO}")
    tv_ = np.linspace(0.0, c.Tmax, n_frames)

    def update(k):
        h, u, v, C, p = ctx.red.evaluar_np(X, Y, tv_[k])
        U, lam = np.hypot(u, v), p / np.maximum(c.rho_m * c.g * h, 1e-9)
        dry = h < 0.05
        for a in axes.ravel():
            a.clear(); a.set_facecolor("lightgrey")
        axes[0, 0].contourf(X, Y, h, levels=lv["h"], cmap="viridis", extend="max"); axes[0, 0].set_title(f"h [m]  t = {tv_[k]:.0f} s")
        axes[0, 1].contourf(X, Y, np.ma.masked_where(dry, U), levels=lv["u"], cmap="magma", extend="max"); axes[0, 1].set_title("|u| [m/s]")
        axes[1, 0].contourf(X, Y, np.ma.masked_where(dry, C), levels=lv["C"], cmap="plasma", extend="both"); axes[1, 0].set_title("C")
        axes[1, 1].contourf(X, Y, np.ma.masked_where(dry, lam), levels=lv["lam"], cmap="cividis", extend="max")
        axes[1, 1].set_title("lambda = p/(rho g h)")
        for a in axes.ravel():
            a.contour(X, Y, zb, levels=15, colors="k", linewidths=0.4, alpha=0.5)
            tp.draw_rivers(a, labels=False, fondo=True)
            a.set_xlim(tp.x_min, tp.x_max); a.set_ylim(tp.y_min, tp.y_max); a.set_aspect("equal")
    ani = animation.FuncAnimation(fig, update, frames=n_frames, interval=100)
    path = os.path.join(c.dir, "animacion.gif")
    os.makedirs(c.dir, exist_ok=True)
    ani.save(path, writer="pillow", fps=10)
    plt.close(fig)
    print(f"GIF: {path}")
    if mostrar:
        from IPython.display import Image, display
        display(Image(filename=path))


def mapa_inundacion(ctx, ev):
    """h y |u| máximos en [0, Tmax] (grilla de 100 m de evaluar) sobre el relieve, en UTM. La escala de h se corta en el
    percentil 99 de lo inundado: los depósitos apilados de la base (hasta ~18 m en el paso 20) dejaban todo el resto en un solo color."""
    tp = ctx.topo
    hill = LightSource(azdeg=315, altdeg=45).hillshade(tp.dem, dx=tp.dem_res, dy=tp.dem_res)
    EG, NG = tp.local_to_utm(ev["X"], ev["Y"])
    cE, cN = tp.local_to_utm(*_caja(tp))
    fig, axes = plt.subplots(1, 2, figsize=(18, 8.5))
    for a, Z, lab, cmap in [(axes[0], ev["hmax"], "h máx [m]", "viridis"), (axes[1], ev["umax"], "|u| máx [m/s]", "magma")]:
        a.imshow(hill, cmap="gray", extent=tp.ext_dem)
        inund = ev["hmax"] >= 0.1
        vmax = float(np.percentile(Z[inund], 99)) if inund.any() else None
        pc = a.pcolormesh(EG, NG, np.ma.masked_where(~inund, Z), cmap=cmap, shading="auto", alpha=0.9, vmax=vmax, zorder=3)
        a.plot(cE, cN, "r-", lw=1)
        tp.draw_rivers(a, to_utm=True, labels=False, fondo=True); _fuente(a, ctx, to_utm=True)
        a.plot(tp.E_cr, tp.N_cr, "k^", ms=8)
        a.set_xlim(max(cE.min() - 1000, tp.ext_dem[0]), min(cE.max() + 1000, tp.ext_dem[1]))
        a.set_ylim(max(cN.min() - 1000, tp.ext_dem[2]), min(cN.max() + 1000, tp.ext_dem[3]))
        a.set_aspect("equal"); a.tick_params(axis="x", labelrotation=30)
        a.set_title(f"{lab} en [0, {ctx.cfg.Tmax:.0f}] s (h > 0.1 m; escala hasta el percentil 99, máx {float(Z[inund].max()) if inund.any() else 0:.1f})")
        plt.colorbar(pc, ax=a, label=lab, extend="max")
    plt.tight_layout(); _guardar(fig, ctx, "inundacion.png"); plt.show()


def banderas_volumen(ctx, ev, dkm=0.5):
    """Banderas de volumen por cauce (paso 22, solo diagnóstico). Izquierda: h al final por zona de cauce, con una bandera donde
    termina cada una (h > 0.1 m). Centro: volumen de cada zona en el tiempo (punteado: lo inyectado en las que tienen cabecera).
    Derecha: depósito final por tramo de dkm km de LFD, con las banderas y las marcas de alcance."""
    from .evaluacion import banderas, H_LAHAR
    if "zonas" not in ev:
        print("Sin zonas de cauce (solo con la fuente por cauces)")
        return
    c, tp = ctx.cfg, ctx.topo
    Z, X, Y = ev["zonas"], ev["X"], ev["Y"]
    band, grupos = banderas(ctx, ev)
    hf = ev["h_fin"]
    zona = Z["zona"].reshape(hf.shape)
    fig, ax = plt.subplots(1, 3, figsize=(20, 7.2), gridspec_kw=dict(width_ratios=[1.1, 1.0, 1.2]))
    a = ax[0]
    a.contour(tp.xg_zb, tp.yg_zb, tp.zb_grid, levels=np.arange(0, 3000, 100), colors="0.75", linewidths=0.3)
    tp.draw_rivers(a, labels=False, fondo=True)
    for j, nm in enumerate(Z["nombres"]):
        col = SERIES[j % len(SERIES)]
        sel = (zona == j) & (hf > H_LAHAR)
        if sel.any():
            a.scatter(X[sel], Y[sel], s=4 + 10 * np.clip(hf[sel] / 2.0, 0, 1), color=col, alpha=0.8, lw=0, label=nm)
            k = np.flatnonzero(sel.ravel())[int(np.argmax(Z["lfd"][sel.ravel()]))]
            xb, yb = X.ravel()[k], Y.ravel()[k]
            a.plot([xb, xb], [yb, yb + 900], "-", color="k", lw=1.2)
            a.plot(xb, yb + 900, ">", color=col, ms=11, mec="k")
            a.text(xb + 250, yb + 900, f"{band[nm]['km_parada']:.1f} km", fontsize=8, va="center",
                   bbox=dict(fc="w", ec=col, lw=0.8, boxstyle="round,pad=0.2"))
    a.plot(*_caja(tp), "k-", lw=0.8); a.plot(0, 0, "k^", ms=8)
    a.set_aspect("equal"); a.set_xlabel(XLAB); a.set_ylabel(YLAB); a.legend(fontsize=8, loc="lower left", markerscale=3)
    a.set_title(f"h al final (t = {ev['t'][-1]:.0f} s, h > {H_LAHAR:.1f} m) por zona de cauce y dónde termina", loc="left", fontsize=10)
    a = ax[1]
    for j, nm in enumerate(Z["nombres"]):
        col = SERIES[j % len(SERIES)]
        a.plot(ev["t"], ev["V_zona"][:, j], "-", color=col, lw=1.8, label=f"{nm}: {band[nm]['V_final']:.2e} m³ al final")
        if nm in Z["iny"]:
            a.plot(ev["t"], Z["iny"][nm] * ctx.fuente.G_np(ev["t"]), ":", color=col, lw=1.2)
        tf_ = band[nm]["t_fin_movimiento"]
        if np.isfinite(tf_):
            a.axvline(tf_, color=col, lw=0.8, ls="--", alpha=0.6)
    a.set_xlabel("t [s]"); a.set_ylabel("volumen en la zona [m³]"); a.legend(fontsize=8, loc="center right"); _limpio(a)
    a.set_title("Volumen por zona (punteado: inyectado en su cabecera; vertical: deja de moverse)", loc="left", fontsize=10)
    txt = "\n".join(f"{g}: {b['V_final']:.2e} de {b['V_inyectado']:.2e} m³ ({100 * b['V_final'] / b['V_inyectado']:.0f} %)"
                    for g, b in grupos.items())
    a.text(0.98, 0.03, txt, transform=a.transAxes, va="bottom", ha="right", fontsize=8, bbox=dict(fc="w", ec="0.6", lw=0.6))
    a = ax[2]
    bins = np.arange(0.0, np.nanmax(Z["lfd"]) / 1e3 + dkm, dkm)
    cell = float(ev["cell"])
    for j, nm in enumerate(Z["nombres"]):
        col = SERIES[j % len(SERIES)]
        sel = zona.ravel() == j
        if not sel.any():
            continue
        Vb, _ = np.histogram(Z["lfd"][sel] / 1e3, bins=bins, weights=hf.ravel()[sel] * cell)
        a.step(bins[:-1], Vb, where="post", color=col, lw=1.6, label=nm)
        if np.isfinite(band[nm]["km_parada"]):
            a.axvline(band[nm]["km_parada"], color=col, lw=1.0, ls="--")
    for mk in c.RUNOUT_MARKS:
        if mk.get("activo", True):
            a.axvline(mk["lfd"] / 1e3, color="0.3", lw=0.8, ls=":")
            a.text(mk["lfd"] / 1e3, a.get_ylim()[1] if a.get_ylim()[1] > 0 else 1.0, f" {mk['id']}", fontsize=7, rotation=90, va="top")
    a.set_xlabel("LFD [km]"); a.set_ylabel(f"depósito final por tramo de {dkm:g} km [m³]"); a.legend(fontsize=8); _limpio(a)
    a.set_title("Depósito final a lo largo de cada cauce (punteadas: marcas de alcance; trazos: banderas)", loc="left", fontsize=10)
    plt.tight_layout(); _guardar(fig, ctx, "banderas_volumen.png"); plt.show()


def espesor_vera(ctx, sec=None, solo_base=False):
    """Paso 23: secciones transversales cada 500 m de cada ruta de la base (evaluacion.secciones_espesor) contra Vera (2018).
    Paneles: espesor máximo, área máxima, caudal máximo, ancho mojado (h > 0.1 m) y depósito final, contra la distancia al cráter.
    Línea llena: la red; trazos: la base sola. Gris: el intervalo medido por Vera; puntos: secciones con distancia conocida.
    solo_base=True: solo la base (antes de entrenar)."""
    from .evaluacion import VERA_2018, secciones_espesor
    sec = secciones_espesor(ctx, solo_base=solo_base) if sec is None else sec
    V = VERA_2018
    fig, ax = plt.subplots(2, 3, figsize=(18, 10))
    ax = ax.ravel()
    pan = [("h_max", "espesor máximo [m]", V["marcas"], "marcas de altura máx."),
           ("A_max", "área máxima de la sección [m²]", (min(r[3] for r in V["secciones"]), max(r[3] for r in V["secciones"])), "áreas"),
           ("Q_max", "caudal máximo [m³/s]", (min(r[4] for r in V["secciones"]), max(r[4] for r in V["secciones"])), "caudales"),
           ("ancho", "ancho mojado (h > 0.1 m) en el área máx. [m]", V["ancho"], "ancho de los canales"),
           ("h_fin", "espesor máximo al final [m]", (min(d[3] for d in V["depositos"]), max(d[4] for d in V["depositos"])), "depósitos"),
           ("U_Qmax", "velocidad en el caudal máx. (Q/A) [m/s]", V["velocidad"], "velocidades")]
    nombres = list(sec)
    for a, (k, lab, rango, txt) in zip(ax, pan):
        f_ = lambda v: f"{v:.0f}" if v >= 10 else f"{v:g}"
        a.axhspan(*rango, color="0.85", zorder=0, label=f"Vera 2018: {txt} {f_(rango[0])}-{f_(rango[1])}")
        for j, nm in enumerate(nombres):
            S, col = sec[nm], SERIES[j % len(SERIES)]
            et = f"{nm} ({'->'.join(S['cadena'])})"
            if "red" in S:
                a.plot(S["r"] / 1e3, S["red"][k], "-", color=col, lw=1.8, label=f"{et}: red")
            a.plot(S["r"] / 1e3, S["base"][k], "--", color=col, lw=1.0, alpha=0.8, label=f"{et}: base" if "red" not in S else None)
        a.set_xlabel("distancia al cráter [km]"); a.set_ylabel(lab); _limpio(a)
    col_de = {nm: SERIES[j % len(SERIES)] for j, nm in enumerate(nombres)}
    for (cau, pto, r, A, Q, W, mk) in V["secciones"]:
        if r is None:
            continue
        cc = col_de.get(cau, "k")
        ax[1].plot(r, A, "o", color=cc, mec="k", ms=7); ax[1].annotate(pto, (r, A), fontsize=8, xytext=(4, 4), textcoords="offset points")
        ax[2].plot(r, Q, "o", color=cc, mec="k", ms=7); ax[2].annotate(pto, (r, Q), fontsize=8, xytext=(4, 4), textcoords="offset points")
        if W is not None:
            ax[3].plot(r, W, "o", color=cc, mec="k", ms=7); ax[3].annotate(pto, (r, W), fontsize=8, xytext=(4, 4), textcoords="offset points")
            ax[0].plot(r, A / W, "s", color=cc, mec="k", ms=7)
            ax[0].annotate(f"{pto}: área/ancho", (r, A / W), fontsize=8, xytext=(4, -10), textcoords="offset points")
        if mk is not None:
            ax[0].vlines(r, *mk, color=cc, lw=3, alpha=0.7)
    for (cau, pto, r, h0, h1) in V["depositos"]:
        if r is not None:
            ax[4].vlines(r, h0, h1 + 0.02, color=col_de.get(cau, "k"), lw=4, alpha=0.8)
            ax[4].annotate(pto, (r, h1), fontsize=8, xytext=(4, 2), textcoords="offset points")
    ax[0].legend(fontsize=7, loc="upper right")
    for a in ax[1:]:
        h_, l_ = a.get_legend_handles_labels()
        a.legend(h_[:1], l_[:1], fontsize=7, loc="upper right")
    fig.suptitle(f"{ctx.cfg.RUN_NAME}: secciones cada 500 m contra Vera Rivadeneira (2018) — llena: red, trazos: base sola", fontsize=11)
    plt.tight_layout(); _guardar(fig, ctx, "espesor_vera.png"); plt.show()
    for nm, S in sec.items():
        k_ = "red" if "red" in S else "base"
        cerca = (S["r"] > 3000.0) & (S["r"] < 6000.0)
        if cerca.any():
            print(f"{nm:>11} ({k_}, 3-6 km del cráter): h máx {S[k_]['h_max'][cerca].max():.1f} m, área {np.median(S[k_]['A_max'][cerca]):.0f} m², "
                  f"Q {np.median(S[k_]['Q_max'][cerca]):.0f} m³/s, ancho {np.median(S[k_]['ancho'][cerca]):.0f} m, "
                  f"U {np.median(S[k_]['U_Qmax'][cerca]):.1f} m/s (medianas; h máx: el mayor)")
    return sec


def gif_3d(ctx, res=30.0, res_3d=100.0, margen=1500.0, n_frames=40, n_snaps=6, vert_exag=1.5, elev=35.0, desde=20.0, mostrar=True,
           t_snaps=None):
    """Instantáneas sobre el DEM y GIF con mapa + vista 3D (desde el rumbo 'desde', 20 = NNE).
    t_snaps: instantes de las instantáneas. Por defecto, con la fuente por cauces, 300, 600, 1200, 2400, 4800 s y Tmax (cuando el
    lahar está bajando); con el anillo, n_snaps instantes parejos en [0, Tmax]."""
    import matplotlib.animation as animation
    c, tp = ctx.cfg, ctx.topo
    H = min(8.0, max(4.0, 2.5 * ctx.fuente.H_SRC))
    cmap, norm = plt.cm.YlOrRd, Normalize(0.0, H)
    cE, cN = tp.local_to_utm(*_caja(tp))
    lo = (max(min(cE.min(), tp.E_cr) - margen, tp.ext_dem[0]), max(min(cN.min(), tp.N_cr) - margen, tp.ext_dem[2]))
    hi = (min(max(cE.max(), tp.E_cr) + margen, tp.ext_dem[1]), min(max(cN.max(), tp.N_cr) + margen, tp.ext_dem[3]))
    ls = LightSource(azdeg=315, altdeg=45)

    def grid(r):
        EE, NN = np.meshgrid(np.arange(lo[0] + r / 2, hi[0], r), np.arange(hi[1] - r / 2, lo[1], -r))
        zz = tp.dem_sample(tp.dem, EE, NN)
        xl, yl = tp.utm_to_local(EE, NN)
        return EE, NN, zz, xl, yl, tp.dentro(xl, yl)

    def h_on(g, tv, sub=0.0):
        """h en la grilla g. sub > 0: máximo de 3 x 3 submuestras separadas sub metros (la vista 3D usa celdas de 100 m y una
        submancha de 50 m podía caer entre dos nodos)."""
        h = np.zeros(g[3].shape, np.float32)
        offs = [(dx, dy) for dx in (-sub, 0.0, sub) for dy in (-sub, 0.0, sub)] if sub > 0 else [(0.0, 0.0)]
        for dx, dy in offs:
            h[g[5]] = np.maximum(h[g[5]], ctx.red.evaluar_np(g[3][g[5]] + dx, g[4][g[5]] + dy, tv)[0])
        return h

    def rgb(zz, r):
        return ls.shade(zz, cmap=plt.cm.gist_earth, blend_mode="soft", vert_exag=2, dx=r, dy=r, vmin=zz.min() - 300, vmax=zz.max() + 300)

    def blend(base, h):
        out = base.copy()
        wet = h > 0.1
        a = np.clip(0.55 + 0.45 * h / H, 0.0, 1.0)[..., None]
        out[wet] = (1 - a[wet]) * base[wet] + a[wet] * cmap(norm(h[wet]))
        return out
    g2, g3 = grid(res), grid(res_3d)
    b2, b3 = rgb(g2[2], res), rgb(g3[2], res_3d)
    ext = (g2[0][0, 0] - res / 2, g2[0][0, -1] + res / 2, g2[1][-1, 0] - res / 2, g2[1][0, 0] + res / 2)

    def draw(ax, h, tv):
        ax.imshow(blend(b2, h), extent=ext, interpolation="bilinear")
        ax.contour(g2[0], g2[1], g2[2], levels=np.arange(0, 3000, 100), colors="k", linewidths=0.25, alpha=0.4)
        ax.plot(cE, cN, "w--", lw=1); tp.draw_rivers(ax, to_utm=True, labels=False, fondo=True); ax.plot(tp.E_cr, tp.N_cr, "k^", ms=8)
        ax.set_xlim(ext[:2]); ax.set_ylim(ext[2:]); ax.set_title(f"t = {tv:.0f} s", fontsize=11); ax.set_xticks([]); ax.set_yticks([])
    if t_snaps is None:
        t_snaps = [300.0, 600.0, 1200.0, 2400.0, 4800.0, c.Tmax] if ctx.fuente.tipo == "cauces" else np.linspace(0.0, c.Tmax, n_snaps)
    n_snaps = len(t_snaps)
    fig, axes = plt.subplots(1, n_snaps, figsize=(4.2 * n_snaps, 6.0))
    for a, tv in zip(axes, t_snaps):
        draw(a, h_on(g2, tv), tv)
    fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=axes, shrink=0.8, label="h [m]", pad=0.01)
    _guardar(fig, ctx, "instantaneas_dem.png"); plt.show()
    fig = plt.figure(figsize=(16, 7.5))
    ax_m, ax_3 = fig.add_subplot(1, 2, 1), fig.add_subplot(1, 2, 2, projection="3d")
    fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=ax_m, shrink=0.75, label="h [m]")
    surf = ax_3.plot_surface(g3[0], g3[1], g3[2] * vert_exag, facecolors=b3, rstride=1, cstride=1, linewidth=0, antialiased=False, shade=False)
    ax_3.view_init(elev=elev, azim=90.0 - desde)
    ax_3.set_box_aspect((np.ptp(g3[0]), np.ptp(g3[1]), vert_exag * np.ptp(g3[2]))); ax_3.set_axis_off()
    title = ax_3.set_title("", fontsize=11)
    tv_ = np.linspace(0.0, c.Tmax, n_frames)

    def update(k):
        ax_m.clear(); draw(ax_m, h_on(g2, tv_[k]), tv_[k])
        surf.set_facecolor(blend(b3, h_on(g3, tv_[k], sub=res_3d / 3.0))[:-1, :-1].reshape(-1, 4))
        title.set_text(f"Vista 3D (x{vert_exag:g}) — t = {tv_[k]:.0f} s")
        return []
    fig.suptitle(f"{c.RUN_NAME} — lahar sobre el DEM ALOS PALSAR"); plt.tight_layout()
    ani = animation.FuncAnimation(fig, update, frames=n_frames, interval=150)
    path = os.path.join(c.dir, "lahar_dem_3d.gif")
    ani.save(path, writer="pillow", fps=8)
    plt.close(fig)
    print(f"GIF: {path}")
    if mostrar:
        from IPython.display import Image, display
        display(Image(filename=path))
