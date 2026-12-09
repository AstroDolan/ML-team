"""Entrenamiento: pérdida total = sum_k lambda_k L_k, currículo en el horizonte T_cur y pesos causales.

Pesos causales (Wang, Sankaran y Perdikaris, CMAME 2024): [0, T_cur] se parte en CAUSAL_NT ventanas
(estiradas con CAUSAL_GAMMA: la primera ~10 s, la última ~1300 s) y la pérdida de las EDP es
    L_EDP = (1/N_t) sum_i w_i L(t_i),     w_i = exp(-eps sum_{k<i} L(t_k))   (sin gradiente)
con L(t_i) la suma lambda-ponderada de los 5 residuos en la ventana i. eps sube por CAUSAL_EPS_LIST solo cuando
min_i w_i > CAUSAL_DELTA (media de CAUSAL_AVG épocas): avanza mientras la red pueda pagar el endurecimiento.
Currículo: T_cur crece de T_curr0 a T_HOLD en CURRICULUM_HOLD_FRAC de las épocas y luego hasta Tmax en
CURRICULUM_FRAC; desde ahí (n_full) se exigen las cotas inferiores de volumen y alcance (cota_inf = 1).

Cada corrida guarda en DIR_CORRIDAS/RUN_NAME/: config.json, derivados.json, perdidas.csv (una fila por época),
causal.npz (w_i y L(t_i) cada CAUSAL_LOG_EVERY épocas) y pesos.npz (cada REPORT_EVERY épocas y al final).
"""
import json
import os
import time

import numpy as np
import pandas as pd
import tensorflow as tf

from . import restricciones as R
from .config import guardar_config

PDE_TERMS = ["masa", "mom_x", "mom_y", "C", "p"]


def lambda_de(term, L):
    if term.startswith("vel_"):
        return L["vel"]
    if term.startswith("vol_") and term != "vol_total":
        return L["vol_rio"]
    if term.startswith("alc_"):
        return L["alcance"]
    return L[term]


class Entrenamiento:
    def __init__(self, ctx):
        self.ctx = ctx
        c = self.cfg = ctx.cfg
        self.todas = [r for r in ctx.restr.values() if r.nombres]
        self.TERMS = PDE_TERMS + [n for r in self.todas for n in r.nombres]
        self.pesos = {t: float(lambda_de(t, c.LAMBDAS)) for t in self.TERMS}
        self.W = tf.Variable([self.pesos[t] for t in self.TERMS], dtype=tf.float32, trainable=False)
        self.activas = [r for r in self.todas if any(self.pesos[n] > 0 for n in r.nombres)]
        self.W_PDE = tf.constant([self.pesos[n] for n in PDE_TERMS], tf.float32)
        g = c.CAUSAL_GAMMA
        self.CS = (np.expm1(g * np.arange(c.CAUSAL_NT + 1) / c.CAUSAL_NT) / np.expm1(g) if g > 0
                   else np.linspace(0.0, 1.0, c.CAUSAL_NT + 1))
        self.CAUSAL_S = tf.constant(self.CS[1:-1].astype(np.float32))
        self.EPS = tf.Variable(c.CAUSAL_EPS_LIST[0], dtype=tf.float32, trainable=False)
        self.lr = tf.keras.optimizers.schedules.ExponentialDecay(c.LR0, c.LR_DECAY_STEPS, c.LR_DECAY_RATE, staircase=False)
        self.opt = tf.keras.optimizers.Adam(learning_rate=self.lr)
        self.n_hold = max(1, int(c.CURRICULUM_HOLD_FRAC * c.N_EPOCHS))
        self.n_full = self.n_hold + max(1, int(c.CURRICULUM_FRAC * c.N_EPOCHS))
        self.paso = tf.function(self._paso)
        fx, fy = np.meshgrid(np.arange(ctx.topo.x_min + 50.0, ctx.topo.x_max, 100.0),
                             np.arange(ctx.topo.y_min + 50.0, ctx.topo.y_max, 100.0))
        self._FX, self._FY, self._FR = fx.ravel(), fy.ravel(), np.hypot(fx, fy).ravel()

    # ------------------------------------------------------------------ pérdida
    def terminos(self):
        """Cada término SIN lambda (orden de TERMS) y extras: w_i, L(t_i), EDP por punto, vel_mojado."""
        ctx, c = self.ctx, self.cfg
        T = ctx.T_cur
        xb, yb, tb = ctx.muestreo.lote()
        (fm, fmx, fmy, fC, fp), h = ctx.fis.residuos(ctx.red.campos, xb, yb, tb)
        sc = ctx.fis.SC_PDE
        h_p = tf.nn.relu(h)
        w = tf.stop_gradient(c.PDE_DRY_W + (1.0 - c.PDE_DRY_W) * h_p / (h_p + c.H_WET))     # 1 mojado, PDE_DRY_W seco
        R2 = tf.concat([tf.square(fm / sc[0]), w * tf.square(fmx / sc[1]), w * tf.square(fmy / sc[2]),
                        w * tf.square(fC / sc[3]), w * tf.square(fp / sc[4])], axis=1)          # (N, 5)
        plano = tf.reduce_mean(R2, axis=0)
        win = tf.searchsorted(self.CAUSAL_S * T, tf.reshape(tb, [-1]), side="right")
        cnt = tf.math.unsorted_segment_sum(tf.ones_like(tb[:, 0]), win, c.CAUSAL_NT)
        L_win = tf.math.unsorted_segment_sum(R2, win, c.CAUSAL_NT) / tf.maximum(cnt, 1.0)[:, None]
        L_sum = tf.reduce_sum(L_win * self.W_PDE[None, :], axis=1)
        w_c = tf.stop_gradient(tf.exp(-self.EPS * tf.cumsum(L_sum, exclusive=True)))
        has = tf.cast(cnt > 0, tf.float32)
        pde = tf.reduce_sum((w_c * has)[:, None] * L_win, axis=0) / tf.maximum(tf.reduce_sum(has), 1.0)
        Lr, ex = R.evaluar(self.activas, ctx.red.campos, T)
        parts, k = [pde], 0
        for r in self.todas:
            n = len(r.nombres)
            if r in self.activas:
                parts.append(Lr[k:k + n])
                k += n
            else:
                parts.append(tf.zeros((n,)))
        return tf.concat(parts, axis=0), dict(w_c=w_c, L_sum=L_sum, plano=plano,
                                              vel_mojado=ex.get("vel_mojado", tf.constant(0.0)))

    def _paso(self):
        vars_ = self.ctx.red.model.trainable_variables
        with tf.GradientTape() as tape:
            terms, ex = self.terminos()
            L = tf.reduce_sum(self.W * terms)
        self.opt.apply_gradients(zip(tape.gradient(L, vars_), vars_))
        return L, terms, ex

    # ------------------------------------------------------------------ calendario
    def horizonte(self, ep):
        c = self.cfg
        if ep <= self.n_hold:
            return c.T_curr0 + (c.T_HOLD - c.T_curr0) * ep / self.n_hold
        return c.T_HOLD + (c.Tmax - c.T_HOLD) * min(1.0, (ep - self.n_hold) / (self.n_full - self.n_hold))

    def frente(self, t):
        h = self.ctx.red.evaluar_np(self._FX, self._FY, t)[0]
        return float(self._FR[h > 0.04].max()) if (h > 0.04).any() else float("nan")

    def frente_causal(self, w_c, T):
        k = int(np.argmax(w_c < 0.5)) if (w_c < 0.5).any() else len(w_c)
        return float(self.CS[k] * T)

    def reporte(self, ep):
        ctx, c = self.ctx, self.cfg
        print(f"    [{ep}] frente (h > 0.04 m) a t = {float(ctx.T_cur):.0f} s: {self.frente(float(ctx.T_cur)):.0f} m del cráter")
        for rio, s in ctx.restr["velocidad"].validacion(ctx.red).items():
            print(f"    [{ep}] vel {rio}: mojado {100 * s['mojado']:.1f} %, u_s mediana {s['us_mediana']:.1f} m/s, "
                  f"en rango {100 * s['en_rango']:.0f} %")
        S = ctx.restr["secciones"]
        if S.activa:
            _, Q, V = S.hidrograma(ctx.red, c.Tmax, 361)
            for k, g in enumerate(S.gates):
                print(f"    [{ep}] vol {g['name']}: V(Tmax) {V[-1, k]:.2e} m3 [{R._fmt_V(g['vmin'])}, {R._fmt_V(g['vmax'])}], "
                      f"Q máx {Q[:, k].max():.0f} m3/s")
        A = ctx.restr["alcance"]
        if A.activa:
            _, _, V = A.hidrograma(ctx.red, c.Tmax, 361)
            for k, (m, tr) in enumerate(zip(A.marcas, A.traza(ctx.red, c.Tmax, 61))):
                print(f"    [{ep}] alcance {m['id']}: traza {100 * tr['frac']:.0f} % de estaciones, continua hasta "
                      f"{tr['lfd_ok'] / 1e3:.1f} km de {m['lfd_mod'] / 1e3:.1f} km"
                      + (f" | V(Tmax) {V[-1, k]:.2e} vs {m['V']:.1e} m3" if m["has_q"] else ""))

    # ------------------------------------------------------------------ bucle
    def correr(self, sobrescribir=False):
        ctx, c = self.ctx, self.cfg
        d = c.dir
        if os.path.exists(os.path.join(d, "perdidas.csv")) and not sobrescribir:
            raise FileExistsError(f"{d} ya tiene una corrida: cambia RUN_NAME o usa entrenar(ctx, sobrescribir=True)")
        os.makedirs(d, exist_ok=True)
        guardar_config(c, os.path.join(d, "config.json"))
        with open(os.path.join(d, "derivados.json"), "w") as f:
            json.dump(dict(ctx.derivados(), TERMS=self.TERMS, pesos=self.pesos, n_hold=self.n_hold, n_full=self.n_full,
                           activas=[n for r in self.activas for n in r.nombres]), f, indent=2, ensure_ascii=False)
        cols = (["epoca", "T_cur", "lr", "total", "vel_mojado", "eps_causal", "w_min", "t_causal", "seg"]
                + self.TERMS + [f"{n}_plano" for n in PDE_TERMS])
        print(f"Corrida '{c.RUN_NAME}' ({c.CAMBIO}) | {c.N_EPOCHS} épocas | "
              + ", ".join(f"{t} (λ={self.pesos[t]:g})" for t in self.TERMS)
              + ("" if len(self.activas) == len(self.todas) else
                 " | sin calcular (λ = 0): " + ", ".join(n for r in self.todas if r not in self.activas for n in r.nombres)))
        rows, clog = [], {"epoca": [], "T_cur": [], "w": [], "L_win": []}
        eps_k, wmin_hist = 0, []
        self.EPS.assign(c.CAUSAL_EPS_LIST[0])
        ctx.T_cur.assign(self.horizonte(1))
        wet = ctx.muestreo.refrescar_mojado(self.horizonte(1))
        print(f"Estrato mojado inicial: {100 * wet:.1f} % de los candidatos con h > {c.WET_H:.2f} m")
        t0 = time.time()
        try:
            for ep in range(1, c.N_EPOCHS + 1):
                T = self.horizonte(ep)
                ctx.T_cur.assign(T)
                if ep % c.WET_EVERY == 0:
                    wet = ctx.muestreo.refrescar_mojado(T)
                ctx.cota_inf.assign(1.0 if ep >= self.n_full else 0.0)
                L, terms, ex = self.paso()
                t = terms.numpy()
                if not np.isfinite(t).all():
                    raise FloatingPointError(f"Pérdida no finita en la época {ep}: " + str(dict(zip(self.TERMS, t))))
                wc = ex["w_c"].numpy()
                eps = float(self.EPS.numpy())
                tc = self.frente_causal(wc, T)
                rows.append([ep, T, float(self.lr(ep - 1)), float(L), float(ex["vel_mojado"]), eps, float(wc.min()), tc,
                             time.time() - t0, *t, *ex["plano"].numpy()])
                if ep % c.CAUSAL_LOG_EVERY == 0 or ep == 1:
                    clog["epoca"].append(ep); clog["T_cur"].append(T)
                    clog["w"].append(wc); clog["L_win"].append(ex["L_sum"].numpy())
                if eps_k < len(c.CAUSAL_EPS_LIST) - 1:
                    wmin_hist.append(float(wc.min()))
                    if len(wmin_hist) >= c.CAUSAL_AVG and np.mean(wmin_hist[-c.CAUSAL_AVG:]) > c.CAUSAL_DELTA:
                        eps_k += 1
                        self.EPS.assign(c.CAUSAL_EPS_LIST[eps_k])
                        print(f"    [{ep}] eps {eps:.0e} -> {c.CAUSAL_EPS_LIST[eps_k]:.0e} (frente causal {tc:.0f} s)")
                        wmin_hist = []
                if ep % c.PRINT_EVERY == 0:
                    print(f"[{ep:5d}] T {T:5.0f} | {(time.time() - t0) / ep:.2f} s/época | total {float(L):.2e} | "
                          + " ".join(f"{n} {v:.1e}" for n, v in zip(self.TERMS, t))
                          + f" | eps {eps:.0e} w_min {wc.min():.2f} frente causal {tc:.0f} s")
                if ep % c.REPORT_EVERY == 0:
                    self.reporte(ep)
                    Ls = ex["L_sum"].numpy()
                    print(f"    [{ep}] mojado {100 * wet:.1f} % | L(t_i): primera {Ls[0]:.2e}, mediana {np.median(Ls):.2e}, "
                          f"última {Ls[-1]:.2e}")
                    ctx.red.guardar(os.path.join(d, "pesos.npz"))
                if ep == self.n_hold:
                    rf = self.frente(c.T_HOLD)
                    print(f"    [fin del arranque, {ep}] frente a t = {c.T_HOLD:.0f} s: {rf:.0f} m (la fuente llega a "
                          f"{c.SRC_R_OUT:.0f} m)" + ("" if rf > c.SRC_R_OUT + 500.0 else "   <- el lahar no arrancó"))
        finally:
            pd.DataFrame(rows, columns=cols).to_csv(os.path.join(d, "perdidas.csv"), index=False)
            if clog["epoca"]:
                np.savez(os.path.join(d, "causal.npz"), epoca=np.array(clog["epoca"]), T_cur=np.array(clog["T_cur"]),
                         w=np.array(clog["w"]), L_win=np.array(clog["L_win"]), edges_frac=self.CS)
            ctx.red.guardar(os.path.join(d, "pesos.npz"))
            print(f"Guardado en {d}/: {len(rows)} épocas en {(time.time() - t0) / 60:.1f} min")
        return pd.DataFrame(rows, columns=cols)
