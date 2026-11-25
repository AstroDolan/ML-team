"""Evaluación de una corrida entrenada y scorecard (las mismas métricas y umbrales para TODAS las corridas).

evaluar(ctx) evalúa la red UNA vez en una grilla de 100 m y ~270 instantes (cada 20 s hasta 30 min, luego cada
50 s) y guarda solo reducciones: volumen, salida por cada borde, balance de discos y bloques, centroide, perfiles
a lo largo de los cauces, h y |u| máximos. Lo usan el scorecard y los gráficos de diagnóstico.

Scorecard (aprobado / reprobado):
  balance_global     max_t |(V + salida)/V0 - 1|                     la masa total se conserva
  discos             max_k,t |(V_k + salida_k)/V_k(0) - 1|           ...alrededor del cráter
  bloques_auditoria  max_b,t |V_b + salida_b - V_b(0)| / V0 en bloques de Lx/10 x Ly/10 (~2.2 km), MÁS FINOS
                     que los de la pérdida (5.5 km): ve el teletransporte dentro de un bloque de entrenamiento
  huecos_km          tramo seco (h máx < 0.1 m) más largo entre LFD = RUNOUT_TRAZA_L0 y el punto mojado más
                     lejano de cada ruta: masa que aparece aguas abajo sin haber pasado por aguas arriba
  secciones          todos los cauces con V(Tmax) dentro de [V_min, V_max]
  cinematica         media |dR_c/dt - U_r| mientras sale < 1 % de V0: el centroide se mueve con el flujo
  masa_aislada       max_t volumen en manchas (h > 0.1 m) que NO vienen de la fuente / V0. Rastreo en
                     espacio-tiempo: en t = 0 la masa rastreada es la fuente; en cada instante, una mancha es
                     rastreada si toca la masa rastreada del instante anterior dilatada en |u| dt + 1 celda.
                     Una mancha que aparece lejos sin que nada llegue ahí es masa creada.
  salida_rastreada   fracción del volumen que sale por los bordes desde manchas rastreadas (no película ni
                     manchas aisladas)

Información (no cuenta como métrica): trampa_cuadratura = max_t |V en los centros FIJOS de las celdas de la pérdida
(VOL_DX) - V en la grilla de evaluación| / V0. Grande = la red aprendió dónde se mide la masa (paso8_logtime: ~0.35).
  teletransporte_V0 (y _1km_V0)  ½ sum_b |error del bloque b a Tmax| en bloques de 2.2 km (y de 1.1 km): masa creada en
                     unos bloques y destruida en otros. Coincide con la integral de h_t + div(h u) en cada bloque
                     (comprobado con Monte Carlo en paso9 y paso10b): no es error de la cuadratura de las caras
  traza              por marca de alcance: fracción de estaciones que cumplen y fracción a mitad de camino entre ellas
  compuertas_corridas  V en cada compuerta y en la misma sección corrida +-150 y +-300 m a lo largo del cauce
"""
import json
import os

import numpy as np
import tensorflow as tf
from scipy import ndimage

from .restricciones import particion

_trapz = getattr(np, "trapezoid", None) or np.trapz      # numpy < 2 no tiene trapezoid

H_LAHAR = 0.10
UMBRALES = dict(balance_global=0.05, discos=0.05, bloques_auditoria=0.02, huecos_km=0.5, secciones=1.0,
                cinematica=0.5, masa_aislada=0.05, salida_rastreada=0.8)


def tiempos_eval(Tmax):
    return np.unique(np.r_[np.arange(0.0, min(1800.0, Tmax), 20.0), np.linspace(0.0, Tmax, 181)])


def rutas(ctx):
    """Rutas para los perfiles: las de RUNOUT_MARKS y cada cauce solo. Estaciones cada 100 m, 3 puntos de ancho."""
    tp, c = ctx.topo, ctx.cfg
    rr = []
    for mk in c.RUNOUT_MARKS:
        if list(mk["ruta"]) not in rr and all(n in tp.RIVERS for n in mk["ruta"]):
            rr.append(list(mk["ruta"]))
    for n in tp.RIVERS:
        if not any(r[0] == n for r in rr):
            rr.append([n])
    out = []
    for ruta in rr:
        xy, tt, lfd, ends = tp.river_chain(ruta)
        L = np.arange(lfd[0], lfd[-1], 100.0)
        idx = np.clip(np.searchsorted(lfd, L), 0, len(xy) - 1)
        pts, lf = [], []
        for i in idx:
            p3 = xy[i] + np.array([-c.RUNOUT_TRAZA_HW, 0.0, c.RUNOUT_TRAZA_HW])[:, None] * tp.normal_at(xy, tt, i)[1]
            if tp.dentro(p3[:, 0], p3[:, 1], 50.0).all():
                pts.append(p3)
                lf.append(lfd[i])
        out.append(dict(ruta=ruta, xy=xy, lfd_eje=lfd, ends=ends, pts=np.array(pts).reshape(-1, 3, 2), lfd=np.array(lf)))
    return out


def evaluar(ctx, dx=100.0, t_eval=None, n_check=25, verbose=True):
    c, tp, red = ctx.cfg, ctx.topo, ctx.red
    t_eval = tiempos_eval(c.Tmax) if t_eval is None else np.asarray(t_eval, float)
    nx, ny = int(round(tp.Lx / dx)), int(round(tp.Ly / dx))
    dxe, dye = tp.Lx / nx, tp.Ly / ny
    cell = dxe * dye
    gx, gy = tp.x_min + (np.arange(nx) + 0.5) * dxe, tp.y_min + (np.arange(ny) + 0.5) * dye
    X, Y = np.meshgrid(gx, gy)
    Xf, Yf = X.ravel(), Y.ravel()
    Rr = np.hypot(Xf, Yf)
    ng = Xf.size
    # borde: S, N, O, E (mismo orden que restricciones.Volumen) y celda de la grilla junto a cada punto
    borde = dict(x=np.r_[gx, gx, np.full(ny, tp.x_min), np.full(ny, tp.x_max)],
                 y=np.r_[np.full(nx, tp.y_min), np.full(nx, tp.y_max), gy, gy],
                 nx=np.r_[np.zeros(2 * nx), -np.ones(ny), np.ones(ny)], ny=np.r_[-np.ones(nx), np.ones(nx), np.zeros(2 * ny)],
                 ds=np.r_[np.full(2 * nx, dxe), np.full(2 * ny, dye)])
    bcell = np.r_[np.arange(nx), (ny - 1) * nx + np.arange(nx), np.arange(ny) * nx, np.arange(ny) * nx + nx - 1]
    lados = {"S": slice(0, nx), "N": slice(nx, 2 * nx), "O": slice(2 * nx, 2 * nx + ny), "E": slice(2 * nx + ny, None)}
    nb = borde["x"].size
    # discos
    th = np.linspace(0.0, 2.0 * np.pi, c.CV_NPTS, endpoint=False)
    K = len(c.CV_RADII)
    cvx = np.concatenate([R * np.sin(th) for R in c.CV_RADII])
    cvy = np.concatenate([R * np.cos(th) for R in c.CV_RADII])
    cvn = (cvx / np.hypot(cvx, cvy), cvy / np.hypot(cvx, cvy))
    cvds = np.repeat(2.0 * np.pi * np.asarray(c.CV_RADII) / c.CV_NPTS, c.CV_NPTS)
    mask_cv = np.clip((np.asarray(c.CV_RADII)[None, :] - Rr[:, None]) / dx + 0.5, 0.0, 1.0)
    # particiones: la de la pérdida, la de auditoría (10 x 10) y una más fina (20 x 20, solo información)
    tam = {"entrenamiento": (c.CVB_DX, c.CVB_DY), "auditoria": (tp.Lx / 10, tp.Ly / 10), "fina": (tp.Lx / 20, tp.Ly / 20)}
    parts = {k: particion(tp, DX, DY, dx, borde) for k, (DX, DY) in tam.items()}
    for k, (DX, DY) in tam.items():
        if abs(DX / dxe - round(DX / dxe)) > 1e-6 or abs(DY / dye - round(DY / dye)) > 1e-6:
            print(f"  ! bloques de {k} ({DX:.0f} m) no son múltiplo de la celda ({dxe:.0f} m): su balance tendrá error de cuadratura")
    masks = {k: P["mask"](Xf, Yf) for k, P in parts.items()}
    # perfiles
    RU = rutas(ctx)
    rx = np.concatenate([r["pts"][:, :, 0].ravel() for r in RU]) if RU else np.zeros(0)
    ry = np.concatenate([r["pts"][:, :, 1].ravel() for r in RU]) if RU else np.zeros(0)
    # todos los puntos de un instante
    seg = [("g", Xf, Yf), ("b", borde["x"], borde["y"]), ("c", cvx, cvy)]
    seg += [(k, P["x"], P["y"]) for k, P in parts.items()] + [("r", rx, ry)]
    PX = np.concatenate([s[1] for s in seg])
    PY = np.concatenate([s[2] for s in seg])
    cut = np.cumsum([0] + [s[1].size for s in seg])
    sl = {s[0]: slice(cut[i], cut[i + 1]) for i, s in enumerate(seg)}
    h0 = np.asarray(ctx.fuente.h0(tf.constant(Xf.reshape(-1, 1), tf.float32), tf.constant(Yf.reshape(-1, 1), tf.float32))).ravel()
    H_BODY = min(1.0, 0.3 * float(h0.max()))
    R_DESC = c.SRC_R_OUT + 3.0 * c.SRC_EDGE_M
    sect = (((np.degrees(np.arctan2(Xf, Yf)) % 360.0) + 22.5) // 45.0).astype(int) % 8
    erx, ery = Xf / np.maximum(Rr, 1.0), Yf / np.maximum(Rr, 1.0)
    in_riv = np.min([R["tree"].query(np.c_[Xf, Yf])[0] for R in tp.RIVERS.values()], axis=0) < c.RIVER_HALF_WIDTH
    tan = np.hypot(*tp.grad_np(Xf, Yf))
    k_chk = set(int(np.argmin(np.abs(t_eval - tc))) for tc in np.linspace(0.0, c.Tmax, n_check))
    est = np.ones((3, 3), bool)
    conn, sp_conn = None, 0.0
    nt = len(t_eval)
    A = {k: np.zeros(nt) for k in ("V", "V_lahar", "V_pel", "V_cauces", "area_2cm", "h_pel_med", "Rc", "Ur", "u_cuerpo",
                                   "frente", "q_pos", "q_conn", "V_aisl")}
    A.update(q_lado=np.zeros((nt, 4)), q_pos_lado=np.zeros((nt, 4)), q_pel_lado=np.zeros((nt, 4)), qh_lado=np.zeros((nt, 4)),
             qu_lado=np.zeros((nt, 4)), Vk=np.zeros((nt, K)), Qk=np.zeros((nt, K)), sect=np.zeros((nt, 8)))
    for k, P in parts.items():
        A["Vb_" + k], A["Qb_" + k] = np.zeros((nt, P["nb"])), np.zeros((nt, P["nb"]))
    chk = {k: [] for k in ("t", "lam", "lam_gt1", "movil")}
    hmax, umax = np.zeros(ng), np.zeros(ng)
    hmax_r = np.zeros(rx.size)
    for i, tv in enumerate(t_eval):
        h, u, v, C, p = red.evaluar_np(PX, PY, tv)
        hp = np.maximum(h, 0.0)
        hg, ug, vg = h[sl["g"]], u[sl["g"]], v[sl["g"]]
        hpg = hp[sl["g"]]
        A["V"][i] = hpg.sum() * cell
        lah = hg > H_LAHAR
        A["V_lahar"][i], A["V_pel"][i] = hpg[lah].sum() * cell, hpg[~lah].sum() * cell
        A["V_cauces"][i], A["area_2cm"][i] = hpg[in_riv].sum() * cell, 100.0 * float((hpg > 0.02).mean())
        pel = (hpg > 0.005) & ~lah
        A["h_pel_med"][i] = float(np.median(hpg[pel])) if pel.any() else 0.0
        b = sl["b"]
        un = u[b] * borde["nx"] + v[b] * borde["ny"]
        q = hp[b] * un * borde["ds"]
        qp = np.maximum(q, 0.0)
        L2 = lah.reshape(ny, nx)
        if conn is None:                               # t = 0: lo rastreado es la fuente
            conn = L2.copy()
        else:
            r = int(np.ceil(sp_conn * (tv - t_eval[i - 1]) / dx)) + 1
            dil = ndimage.binary_dilation(conn, structure=est, iterations=r) if conn.any() else conn
            lab, _ = ndimage.label(L2, structure=est)
            conn = np.isin(lab, np.unique(lab[dil & (lab > 0)])) & (lab > 0)
        cf = conn.ravel()
        sp_conn = float(np.hypot(ug[cf], vg[cf]).max()) if cf.any() else 0.0
        A["V_aisl"][i] = hpg[lah & ~cf].sum() * cell
        A["q_pos"][i], A["q_conn"][i] = qp.sum(), qp[cf[bcell]].sum()
        for j, s_ in enumerate(lados.values()):
            A["q_lado"][i, j], A["q_pos_lado"][i, j] = q[s_].sum(), qp[s_].sum()
            A["q_pel_lado"][i, j] = qp[s_][hp[b][s_] <= H_LAHAR].sum()
            A["qh_lado"][i, j], A["qu_lado"][i, j] = (qp[s_] * hp[b][s_]).sum(), (qp[s_] * un[s_]).sum()
        cs = sl["c"]
        qc = hp[cs] * (u[cs] * cvn[0] + v[cs] * cvn[1]) * cvds
        A["Vk"][i], A["Qk"][i] = hpg @ mask_cv * cell, qc.reshape(K, -1).sum(axis=1)
        for k, P in parts.items():
            s_ = sl[k]
            qi = hp[s_] * (u[s_] * P["nx"] + v[s_] * P["ny"]) * P["ds"]
            A["Vb_" + k][i], A["Qb_" + k][i] = hpg @ masks[k] * cell, P["D"] @ np.r_[qi, q]
        w = np.where(hg > 1e-4, hg, 0.0)
        W = max(w.sum(), 1e-12)
        A["Rc"][i], A["Ur"][i] = float((Rr * w).sum() / W), float((w * (ug * erx + vg * ery)).sum() / W)
        core = hg > H_BODY
        A["u_cuerpo"][i] = float(np.hypot(ug[core], vg[core]).max()) if core.any() else 0.0
        A["frente"][i] = float(Rr[core].max()) if core.any() else np.nan
        A["sect"][i] = np.bincount(sect, weights=w * (Rr > R_DESC), minlength=8) * cell
        hmax, umax = np.maximum(hmax, hg), np.maximum(umax, np.hypot(ug, vg))
        hmax_r = np.maximum(hmax_r, h[sl["r"]])
        if i in k_chk:
            wet = hg > 0.1
            Cg, pg = C[sl["g"]], p[sl["g"]]
            lam = pg[wet] / (c.rho_m * c.g * hg[wet])
            mu = np.asarray(ctx.fis.mu_eff(*(tf.constant(a.reshape(-1, 1)) for a in (Cg[wet], pg[wet], hpg[wet])))).ravel()
            chk["t"].append(tv)
            chk["lam"].append(float(lam.mean()) if wet.any() else np.nan)
            chk["lam_gt1"].append(100.0 * float((lam > 1.0).mean()) if wet.any() else np.nan)
            chk["movil"].append(100.0 * float((mu < tan[wet]).mean()) if wet.any() else np.nan)
    acum = lambda Q: np.concatenate([np.zeros((1,) + Q.shape[1:]),
                                     np.cumsum(0.5 * (Q[1:] + Q[:-1]) * np.diff(t_eval).reshape((-1,) + (1,) * (Q.ndim - 1)), axis=0)])
    ev = dict(t=t_eval, dx=dx, nx=nx, ny=ny, cell=cell, X=X, Y=Y, V0=ctx.V0, H_BODY=H_BODY, R_DESC=R_DESC,
              lados=list(lados), hmax=hmax.reshape(ny, nx), umax=umax.reshape(ny, nx), chk={k: np.array(v) for k, v in chk.items()},
              h0=h0.reshape(ny, nx), **A)
    ev["sal_lado"] = acum(A["q_lado"])
    ev["sal"] = ev["sal_lado"].sum(axis=1)
    ev["balance"] = (A["V"] + ev["sal"]) / ctx.V0
    ev["Vk0"] = h0 @ mask_cv * cell
    ev["balance_k"] = (A["Vk"] + acum(A["Qk"])) / np.maximum(ev["Vk0"][None, :], 1e-9)
    for k, P in parts.items():
        Vb0 = h0 @ masks[k] * cell
        ev["err_" + k] = (A["Vb_" + k] + acum(A["Qb_" + k]) - Vb0[None, :]) / ctx.V0
        ev["part_" + k] = dict(nbx=P["nbx"], nby=P["nby"], cx=P["cx"], cy=P["cy"])
    ev["sal_pos"], ev["sal_conn"] = float(_trapz(A["q_pos"], t_eval)), float(_trapz(A["q_conn"], t_eval))
    ev["QO"] = np.stack([_trapz(A[k], t_eval, axis=0) for k in ("q_pos_lado", "q_pel_lado", "qh_lado", "qu_lado")], 1)
    ev["dRc"] = np.gradient(A["Rc"], t_eval)
    k0 = 0
    for r in RU:
        n = 3 * len(r["lfd"])
        r["hmax"] = hmax_r[k0:k0 + n].reshape(-1, 3).max(axis=1)
        k0 += n
    ev["rutas"] = RU
    if verbose:
        print(f"Evaluada en {nt} instantes x {PX.size} puntos (grilla de {dx:.0f} m)")
    return ev


def _huecos(r, L0, H=H_LAHAR):
    """(alcance [km LFD], tramo seco más largo [km] entre L0 y el punto mojado más lejano)."""
    sel = r["lfd"] >= L0
    if not sel.any():
        return np.nan, 0.0
    lf, wet = r["lfd"][sel], r["hmax"][sel] > H
    if not wet.any():
        return 0.0, 0.0
    k = int(np.flatnonzero(wet)[-1])
    best, run = 0, 0
    for w in wet[:k + 1]:
        run = 0 if w else run + 1
        best = max(best, run)
    return float(lf[k] / 1e3), best * 0.1


def trampa_cuadratura(ctx, ev):
    """(max_t |V_fija - V_eval| / V0, t del máximo): V_fija en los centros de las celdas de VOL_DX, los puntos que la
    pérdida usaba con CUAD_ALEATORIA = False; V_eval en la grilla de evaluar()."""
    Vol = ctx.restr["volumen"]
    xc, yc = np.asarray(Vol.XV).ravel(), np.asarray(Vol.YV).ravel()
    Vf = np.array([np.maximum(ctx.red.evaluar_np(xc, yc, t)[0], 0.0).sum() * Vol.dA for t in ev["t"]])
    d = np.abs(Vf - ev["V"]) / ctx.V0
    k = int(np.argmax(d))
    return float(d[k]), float(ev["t"][k])


def traza_entre_estaciones(ctx, nt=61):
    """Por marca de alcance: fracción de las estaciones de la traza que cumplen (h máx >= H en [0, Tmax]; son los
    puntos que ve la pérdida) y fracción de puntos a mitad de camino entre estaciones (125 m más allá, que la pérdida
    no ve). Un lahar de verdad da fracciones parecidas; si la segunda es mucho menor, la red cumple solo en los puntos."""
    A = ctx.restr["alcance"]
    out = {}
    if not A.activa:
        return out
    ts = np.linspace(0.0, ctx.cfg.Tmax, nt)
    for m in A.marcas:
        st = m["st_xy"]
        if len(st) < 2:
            continue
        hm = []
        for pts in (st, 0.5 * (st[1:] + st[:-1])):
            x, y = pts[:, :, 0].ravel(), pts[:, :, 1].ravel()
            h = np.zeros(x.size)
            for tv in ts:
                h = np.maximum(h, ctx.red.evaluar_np(x, y, tv)[0])
            hm.append(h.reshape(-1, 3).max(axis=1))
        ok = (lambda h: h >= m["H"]) if m["tipo"] == "llego" else (lambda h: h <= m["H"])
        out[m["id"]] = dict(estaciones=float(ok(hm[0]).mean()), entre=float(ok(hm[1]).mean()), H=m["H"])
    return out


def compuertas_corridas(ctx, offs=(-300.0, -150.0, 150.0, 300.0), n=51, nt=361):
    """Volumen que cruza cada compuerta de Secciones (25 puntos fijos, lo que ve la pérdida) y el que cruza la misma
    sección corrida a lo largo del cauce (51 puntos, mismo ancho). Un flujo de verdad da valores parecidos (menos lo
    que se deposita entre ambas); si solo la compuerta cumple, la red aprendió dónde se mide."""
    S, tp, c = ctx.restr["secciones"], ctx.topo, ctx.cfg
    if not S.activa:
        return {}
    ts = np.linspace(0.0, c.Tmax, nt).astype(np.float32)
    _, _, Vg = S.hidrograma(ctx.red, c.Tmax, nt)
    out = {}
    for k, g in enumerate(S.gates):
        R = tp.RIVERS[g["name"]]
        W = float(np.max(np.abs(g["offs"])))
        V = {}
        for o in offs:
            i = int(np.clip(np.searchsorted(R["s"], R["s"][g["i"]] + o), 0, len(R["xy"]) - 1))
            tv, nv = tp.normal_at(R["xy"], R["t"], i)
            pts = R["xy"][i] + np.linspace(-W, W, n)[:, None] * nv
            if not tp.dentro(pts[:, 0], pts[:, 1], 0.0).all():
                V[int(o)] = np.nan
                continue
            F = ctx.red.evaluar_np(np.tile(pts[:, 0], nt), np.tile(pts[:, 1], nt), np.repeat(ts, n))
            h, u, v = (f.reshape(nt, n) for f in F[:3])
            heff = np.maximum(h, 0.0) * np.clip(h / c.GATE_H_MIN - 1.0, 0.0, 1.0)
            q = (heff * (u * tv[0] + v * tv[1])).sum(axis=1) * (2.0 * W / (n - 1))
            V[int(o)] = float(_trapz(q, ts))
        out[g["name"]] = dict(compuerta=float(Vg[-1, k]), corridas=V)
    return out


def scorecard(ctx, ev=None, guardar=True):
    """Métricas aprobado/reprobado (UMBRALES) + información. Guarda scorecard.json en la carpeta de la corrida."""
    c = ctx.cfg
    ev = evaluar(ctx) if ev is None else ev
    M, info = {}, {}

    def met(k, valor, ok, nota=""):
        M[k] = dict(valor=float(valor) if valor is not None else None, umbral=UMBRALES[k], ok=bool(ok), nota=nota)

    b = float(np.max(np.abs(ev["balance"] - 1.0)))
    kb = int(np.argmax(np.abs(ev["balance"] - 1.0)))
    met("balance_global", b, b <= UMBRALES["balance_global"], f"peor a t = {ev['t'][kb]:.0f} s ({ev['balance'][kb]:.3f})")
    d = np.abs(ev["balance_k"] - 1.0)
    met("discos", float(d.max()), d.max() <= UMBRALES["discos"],
        f"peor: R = {c.CV_RADII[int(np.argmax(d.max(0)))] / 1e3:.1f} km a t = {ev['t'][int(np.argmax(d.max(1)))]:.0f} s")
    e = ev["err_auditoria"]
    i, j = np.unravel_index(np.argmax(np.abs(e)), e.shape)
    P = ev["part_auditoria"]
    met("bloques_auditoria", float(np.abs(e).max()), np.abs(e).max() <= UMBRALES["bloques_auditoria"],
        f"{100 * e[i, j]:+.1f} % V0 en x = {P['cx'][j] / 1e3:+.1f}, y = {P['cy'][j] / 1e3:+.1f} km a t = {ev['t'][i]:.0f} s")
    info["bloques_entrenamiento_peor"] = float(np.abs(ev["err_entrenamiento"]).max())
    info["teletransporte_V0"] = float(0.5 * np.abs(e[-1]).sum())        # creada en unos bloques = destruida en otros
    if "err_fina" in ev:
        info["teletransporte_1km_V0"] = float(0.5 * np.abs(ev["err_fina"][-1]).sum())
        info["bloques_1km_peor"] = float(np.abs(ev["err_fina"]).max())
    info["trampa_cuadratura"], info["trampa_cuadratura_t"] = trampa_cuadratura(ctx, ev)
    info["traza"] = traza_entre_estaciones(ctx)
    info["compuertas_corridas"] = compuertas_corridas(ctx)
    hu, alc = [], {}
    for r in ev["rutas"]:
        a, g = _huecos(r, c.RUNOUT_TRAZA_L0)
        alc["->".join(r["ruta"])] = dict(alcance_km=a, hueco_km=g)
        hu.append(g)
    info["rutas"] = alc
    gmax = max(hu) if hu else 0.0
    met("huecos_km", gmax, gmax <= UMBRALES["huecos_km"],
        ", ".join(f"{k}: {v['hueco_km']:.1f} km (alcance {v['alcance_km']:.1f} km)" for k, v in alc.items()))
    S = ctx.restr["secciones"]
    if S.activa:
        _, _, Vc = S.hidrograma(ctx.red, c.Tmax, 721)
        okg = [(g["vmin"] is None or Vc[-1, k] >= g["vmin"]) and (g["vmax"] is None or Vc[-1, k] <= g["vmax"])
               for k, g in enumerate(S.gates)]
        info["secciones"] = {g["name"]: float(Vc[-1, k]) for k, g in enumerate(S.gates)}
        met("secciones", float(np.mean(okg)), all(okg),
            ", ".join(f"{g['name']} {Vc[-1, k]:.1e}" + ("" if ok else " (fuera)") for k, (g, ok) in enumerate(zip(S.gates, okg))))
    pre = (ev["sal"] / ctx.V0 < 0.01) & (ev["t"] > 0)
    inc = float(np.abs(ev["dRc"] - ev["Ur"])[pre].mean()) if pre.any() else np.nan
    met("cinematica", inc, (not np.isfinite(inc)) or inc <= UMBRALES["cinematica"],
        f"{pre.sum()} instantes antes de que salga 1 % de V0")
    va = ev["V_aisl"] / ctx.V0
    ka = int(np.argmax(va))
    met("masa_aislada", float(va.max()), va.max() <= UMBRALES["masa_aislada"], f"máx a t = {ev['t'][ka]:.0f} s")
    tot = ev["sal_pos"] / ctx.V0
    fc = ev["sal_conn"] / ev["sal_pos"] if ev["sal_pos"] > 0 else np.nan
    met("salida_rastreada", fc if tot >= 0.01 else None, tot < 0.01 or fc >= UMBRALES["salida_rastreada"],
        f"salió {tot:.3f} V0" + ("" if tot >= 0.01 else " (< 1 %: no aplica)"))
    info["salida_por_borde_V0"] = {l: float(ev["sal_lado"][-1, j] / ctx.V0) for j, l in enumerate(ev["lados"])}
    info["salida_como_pelicula"] = float(ev["QO"][:, 1].sum() / max(ev["QO"][:, 0].sum(), 1e-12))
    info["masa_final_V0"] = float(ev["V"][-1] / ctx.V0)
    info["pelicula_max_V0"] = float(ev["V_pel"].max() / ctx.V0)
    info["frente_max_m"] = float(np.nanmax(ev["frente"])) if np.isfinite(ev["frente"]).any() else np.nan
    info["velocidad"] = ctx.restr["velocidad"].validacion(ctx.red)
    n_ok = sum(m["ok"] for m in M.values())
    print(f"SCORECARD '{c.RUN_NAME}' ({c.CAMBIO}): {n_ok}/{len(M)} aprobadas")
    for k, m in M.items():
        v = "  n/a  " if m["valor"] is None else f"{m['valor']:7.3f}"
        print(f"  {'✓' if m['ok'] else '✗'} {k:<18} {v}  (umbral {m['umbral']:g})  {m['nota']}")
    print(f"  info: masa final {info['masa_final_V0']:.3f} V0 | película máx {info['pelicula_max_V0']:.3f} V0 | "
          f"bloques de la pérdida ({c.CVB_DX / 1e3:.1f} km) peor {info['bloques_entrenamiento_peor']:.3f} V0 | salida como película "
          f"{100 * info['salida_como_pelicula']:.0f} % | por borde " + " ".join(f"{k} {v:.3f}" for k, v in info["salida_por_borde_V0"].items()))
    print(f"  info: trampa de cuadratura {info['trampa_cuadratura']:.3f} V0 a t = {info['trampa_cuadratura_t']:.0f} s "
          f"(V en la grilla fija de {ctx.restr['volumen'].dxv:.0f} m vs grilla de evaluación; ~0 = la red no sabe dónde se mide)")
    print(f"  info: masa movida sin cruzar caras (½ Σ|error de bloque| a Tmax): bloques de 2.2 km "
          f"{info['teletransporte_V0']:.2f} V0" + (f", de 1.1 km {info['teletransporte_1km_V0']:.2f} V0 (peor bloque de 1.1 km "
                                                    f"{info['bloques_1km_peor']:.2f} V0)" if "teletransporte_1km_V0" in info else ""))
    for k, s in info["traza"].items():
        print(f"  info: traza {k}: h máx >= {s['H']:g} m en {100 * s['estaciones']:.0f} % de las estaciones y en "
              f"{100 * s['entre']:.0f} % a mitad de camino (mucho menor = la cumple solo en los puntos de la pérdida)")
    for k, s in info["compuertas_corridas"].items():
        print(f"  info: compuerta {k}: {s['compuerta']:.2e} m3 | la misma sección corrida "
              + " ".join(f"{o:+d} m {v:.2e}" for o, v in s["corridas"].items()))
    for rio, s in info["velocidad"].items():
        print(f"  info: vel {rio}: mojado {100 * s['mojado']:.0f} %, u_s mediana {s['us_mediana']:.1f} m/s, en rango "
              f"{100 * s['en_rango']:.0f} %")
    out = _json(dict(run=c.RUN_NAME, cambio=c.CAMBIO, aprobadas=n_ok, total=len(M), metricas=M, info=info))
    if guardar:
        os.makedirs(c.dir, exist_ok=True)
        with open(os.path.join(c.dir, "scorecard.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
    return out


def comparar(*paths):
    """Tabla de scorecards de varias corridas (carpetas o scorecard.json)."""
    S = []
    for p in paths:
        with open(os.path.join(p, "scorecard.json") if os.path.isdir(p) else p, encoding="utf-8") as f:
            S.append(json.load(f))
    keys = list(UMBRALES)
    w = max(12, *(len(s["run"]) for s in S))
    print(f"{'métrica':<18} {'umbral':>7} " + " ".join(f"{s['run'][:w]:>{w}}" for s in S))
    for k in keys:
        row = []
        for s in S:
            m = s["metricas"].get(k)
            row.append("-" if m is None else ("n/a" if m["valor"] is None else f"{m['valor']:.3f}") + (" ✓" if m and m["ok"] else " ✗"))
        print(f"{k:<18} {UMBRALES[k]:>7g} " + " ".join(f"{r:>{w}}" for r in row))
    print(f"{'aprobadas':<18} {'':>7} " + " ".join(f"{str(s['aprobadas']) + '/' + str(s['total']):>{w}}" for s in S))
    for nombre, k in (("masa final [V0]", "masa_final_V0"), ("teletransp. 2.2km", "teletransporte_V0"),
                      ("teletransp. 1.1km", "teletransporte_1km_V0"), ("trampa cuadrat.", "trampa_cuadratura")):
        vals = [s.get("info", {}).get(k) for s in S]
        if any(v is not None for v in vals):
            print(f"{nombre:<18} {'info':>7} " + " ".join(f"{'-' if v is None else f'{v:.3f}':>{w}}" for v in vals))
    print(f"{'cambio':<18} {'':>7} " + " ".join(f"{s['cambio'][:w]:>{w}}" for s in S))


def _json(o):
    if isinstance(o, dict):
        return {k: _json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, np.ndarray)):
        return [_json(v) for v in o]
    if isinstance(o, (np.floating, np.integer, np.bool_)):
        o = o.item()
    if isinstance(o, float) and not np.isfinite(o):
        return None
    return o
