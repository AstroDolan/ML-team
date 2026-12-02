"""Entrenamiento: pérdida total = sum_k lambda_k L_k, currículo en el horizonte T_cur y pesos causales.

Pesos causales (Wang, Sankaran y Perdikaris, CMAME 2024): [0, T_cur] se parte en CAUSAL_NT ventanas
(estiradas con CAUSAL_GAMMA: la primera ~10 s, la última ~1300 s) y la pérdida de las EDP es
    L_EDP = (1/N_t) sum_i w_i L(t_i),     w_i = exp(-eps sum_{k<i} L(t_k))   (sin gradiente)
con L(t_i) la suma lambda-ponderada de los 5 residuos en la ventana i. eps sube por CAUSAL_EPS_LIST solo cuando
min_i w_i > CAUSAL_DELTA (media de CAUSAL_AVG épocas): avanza mientras la red pueda pagar el endurecimiento.
Currículo: T_cur crece de T_curr0 a T_HOLD en CURRICULUM_HOLD_FRAC de las épocas y luego hasta Tmax en
CURRICULUM_FRAC; desde ahí (n_full) se exigen las cotas inferiores de volumen y alcance (cota_inf = 1).

lambda adaptativos (LRA, paso 10): learning rate annealing de Wang, Teng y Perdikaris, "Understanding and
mitigating gradient flow pathologies in physics-informed neural networks", SIAM J. Sci. Comput. 43(5), A3055
(2021), arXiv:2001.04536, algoritmo 1. Cada LRA_EVERY épocas, para cada restricción i de LRA_GRUPOS:
    lambda_i^ = REF_theta |grad L_EDP| / media_theta |grad L_i|          L_EDP = sum_k lambda_k L_k de las 5 EDP
    lambda_i <- LRA_MEMORIA lambda_i + (1 - LRA_MEMORIA) lambda_i^         (promedio móvil)
REF = max en el paper (LRA_REF = "max"); LRA_REF = "media" (por defecto) usa la media: el gradiente medio de cada
restricción iguala al de las EDP. Por qué: con la red de paso8_logtime max/media del gradiente de las EDP es
550-750, y con "max" todas las restricciones piden lambda ~1e5 (100-1000 veces los actuales; las EDP quedan en ~1 % de
la pérdida). El paper tenía 1-2 restricciones; aquí son 12. Con "media" la conservación pide 150-1200 (≈ LAMBDAS).
Los lambda de las EDP no cambian (son la referencia, como el residuo en el paper). Agregados nuestros: se parte de
LAMBDAS; un término en 0 o sin gradiente (cauce seco en la sección, cota inferior aún apagada) no se actualiza;
lambda queda en [lambda0 / LRA_CAP, lambda0 LRA_CAP]. El CSV guarda lambda de cada término por época (lam_<término>).
LRA_DESDE (paso 10b): con la red sin entrenar las restricciones casi se cumplen solas y su gradiente es diminuto, así que
lambda^ sale 1e4-1e5 (paso10_lra: la conservación llegó al tope x100 en la época ~800 y el lahar no salió de la
fuente). Con LRA_DESDE = "n_full" lambda = LAMBDAS hasta que T_cur llega a Tmax y recién ahí empieza a adaptarse.
Memoria: los gradientes de _estadisticas se calculan uno tras otro (control_dependencies). Sueltos, en una
tf.function TF los corre en paralelo y cada uno guarda sus temporales: paso10_lra se cayó ahí con 16.4 GiB, contra
6 GiB de un paso normal.

Cada corrida guarda en DIR_CORRIDAS/RUN_NAME/: config.json, derivados.json, perdidas.csv (una fila por época),
causal.npz (w_i y L(t_i) cada CAUSAL_LOG_EVERY épocas) y pesos.npz (cada REPORT_EVERY épocas y al final).
Con BASE_TRANSPORTE (paso 18) también base_transporte.npz: la tabla D_k(t) de la base, que cargar_corrida reutiliza.
perdidas.csv también guarda la memoria de la GPU (MemoriaGPU): gpu_uso_MiB y gpu_pico_MiB (lo que usa TF) en
cada época, y gpu_tarjeta_MiB (nvidia-smi: incluye lo que el asignador reservó y no devolvió) cada PRINT_EVERY.
"""
import json
import os
import subprocess
import time

import numpy as np
import pandas as pd
import tensorflow as tf

from . import restricciones as R
from .config import guardar_config

PDE_TERMS = ["masa", "mom_x", "mom_y", "C", "p"]


def grupo_de(term):
    """Clave de LAMBDAS que fija el peso de un término (vel_Correntoso -> vel, vol_Turbio -> vol_rio, ...)."""
    if term.startswith("vel_"):
        return "vel"
    if term.startswith("vol_") and term != "vol_total":
        return "vol_rio"
    if term.startswith("alc_"):
        return "alcance"
    return term


def lambda_de(term, L):
    return L[grupo_de(term)]


class MemoriaGPU:
    """Memoria de la GPU 0 en MiB (NaN sin GPU).
    leer():    (en uso, pico desde la lectura anterior) según el asignador de TF: lo que de verdad ocupan los tensores.
    tarjeta(): lo que ocupa la tarjeta según nvidia-smi (todos los procesos). Incluye lo que el asignador reservó y
               no devolvió: si crece época a época mientras el pico de TF no crece, la memoria se está fragmentando."""
    def __init__(self):
        self.hay = bool(tf.config.list_physical_devices("GPU"))
        self.reinicia = self.hay

    def leer(self):
        if not self.hay:
            return float("nan"), float("nan")
        m = tf.config.experimental.get_memory_info("GPU:0")
        if self.reinicia:
            try:
                tf.config.experimental.reset_memory_stats("GPU:0")
            except Exception:       # asignador sin reinicio: el pico queda acumulado desde el inicio
                self.reinicia = False
        return m["current"] / 2**20, m["peak"] / 2**20

    def tarjeta(self):
        if not self.hay:
            return float("nan")
        try:
            out = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                          timeout=10)
            return float(out.split()[0])
        except Exception:
            return float("nan")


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
        self.LAM0 = np.array([self.pesos[t] for t in self.TERMS], np.float32)
        self.lra = bool(c.LRA)
        if self.lra:
            desconocidos = set(c.LRA_GRUPOS) - set(c.LAMBDAS) - set(PDE_TERMS)
            if desconocidos:
                raise KeyError(f"LRA_GRUPOS sin estos grupos de LAMBDAS: {sorted(desconocidos)}")
            if set(c.LRA_GRUPOS) & set(PDE_TERMS):
                raise ValueError("LRA_GRUPOS no puede incluir EDP: son la referencia del algoritmo")
            if c.LRA_REF not in ("max", "media"):
                raise ValueError(f"LRA_REF = {c.LRA_REF!r}: tiene que ser 'max' (paper) o 'media'")
            if c.LRA_DESDE == "n_full":
                self.lra_desde = self.n_full
            elif isinstance(c.LRA_DESDE, int) and not isinstance(c.LRA_DESDE, bool) and c.LRA_DESDE >= 0:
                self.lra_desde = c.LRA_DESDE
            else:
                raise ValueError(f"LRA_DESDE = {c.LRA_DESDE!r}: tiene que ser una época (entero >= 0) o 'n_full'")
            self.I_LRA = [i for i, t in enumerate(self.TERMS)
                          if t not in PDE_TERMS and grupo_de(t) in c.LRA_GRUPOS and self.pesos[t] > 0]
            self.estadisticas = tf.function(self._estadisticas)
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

    # ------------------------------------------------------------------ lambda adaptativos (LRA)
    def _estadisticas(self):
        """(max o media |grad L_EDP| según LRA_REF, media |grad L_i| de cada término de I_LRA, términos) en un lote
        nuevo, sin paso de Adam. Un gradiente a la vez: cada uno espera al resultado del anterior (control_dependencies),
        así los temporales del anterior ya se liberaron. Sin eso TF corre los 1 + len(I_LRA) en paralelo."""
        vars_ = self.ctx.red.model.trainable_variables
        n = float(sum(int(np.prod(v.shape)) for v in vars_))
        with tf.GradientTape(persistent=True) as tape:
            terms, _ = self.terminos()
            L_edp = tf.reduce_sum(self.W_PDE * terms[:len(PDE_TERMS)])
            L_i = [terms[i] for i in self.I_LRA]          # dentro de la cinta: un corte hecho afuera no tiene gradiente
        ZERO = tf.UnconnectedGradients.ZERO
        g = [tf.abs(x) for x in tape.gradient(L_edp, vars_, unconnected_gradients=ZERO)]
        if self.cfg.LRA_REF == "max":
            ref = tf.reduce_max(tf.stack([tf.reduce_max(x) for x in g]))
        else:
            ref = tf.add_n([tf.reduce_sum(x) for x in g]) / n
        medias, anterior = [], ref
        for Li in L_i:
            with tf.control_dependencies([anterior]):
                gi = tape.gradient(Li, vars_, unconnected_gradients=ZERO)
                anterior = tf.add_n([tf.reduce_sum(tf.abs(x)) for x in gi]) / n
            medias.append(anterior)
        del tape
        return ref, tf.stack(medias), terms

    def actualizar_lambdas(self):
        """Un paso del algoritmo 1 (LRA). Devuelve {término: lambda^} de los que se actualizaron."""
        c = self.cfg
        ref, medias, terms = self.estadisticas()
        ref, medias, t = float(ref), medias.numpy(), terms.numpy()
        W = self.W.numpy()
        hat = {}
        for j, i in enumerate(self.I_LRA):
            if not (t[i] > 0.0 and np.isfinite(medias[j]) and medias[j] > 0.0 and np.isfinite(ref)):
                continue                                  # apagado o sin gradiente: lambda^ sería infinito
            lh = ref / medias[j]
            hat[self.TERMS[i]] = lh
            W[i] = np.clip(c.LRA_MEMORIA * W[i] + (1.0 - c.LRA_MEMORIA) * lh, self.LAM0[i] / c.LRA_CAP, self.LAM0[i] * c.LRA_CAP)
        self.W.assign(W)
        return hat

    def texto_lambdas(self):
        W = self.W.numpy()
        return " ".join(f"{self.TERMS[i]} {W[i]:.2g} (x{W[i] / self.LAM0[i]:.2g})" for i in self.I_LRA)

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
        if ctx.base is not None:                       # paso 18: D_k(t) de la base, para reconstruirla igual al cargar
            ctx.base.guardar(os.path.join(d, "base_transporte.npz"))
        with open(os.path.join(d, "derivados.json"), "w", encoding="utf-8") as f:
            json.dump(dict(ctx.derivados(), TERMS=self.TERMS, pesos=self.pesos, n_hold=self.n_hold, n_full=self.n_full,
                           activas=[n for r in self.activas for n in r.nombres],
                           lra=[self.TERMS[i] for i in self.I_LRA] if self.lra else [],
                           lra_desde=self.lra_desde if self.lra else None), f, indent=2, ensure_ascii=False)
        cols = (["epoca", "T_cur", "lr", "total", "vel_mojado", "eps_causal", "w_min", "t_causal", "seg"]
                + self.TERMS + [f"{n}_plano" for n in PDE_TERMS] + [f"lam_{n}" for n in self.TERMS]
                + ["gpu_uso_MiB", "gpu_pico_MiB", "gpu_tarjeta_MiB"])
        mem = MemoriaGPU()
        print(f"Corrida '{c.RUN_NAME}' ({c.CAMBIO}) | {c.N_EPOCHS} épocas | "
              + ", ".join(f"{t} (λ={self.pesos[t]:g})" for t in self.TERMS)
              + ("" if len(self.activas) == len(self.todas) else
                 " | sin calcular (λ = 0): " + ", ".join(n for r in self.todas if r not in self.activas for n in r.nombres)))
        if self.lra:
            print(f"λ adaptativos (LRA, referencia '{c.LRA_REF}') cada {c.LRA_EVERY} épocas desde la {self.lra_desde}"
                  + (" (T_cur = Tmax)" if c.LRA_DESDE == "n_full" else "")
                  + f", memoria {c.LRA_MEMORIA}, tope x{c.LRA_CAP:g}: " + ", ".join(self.TERMS[i] for i in self.I_LRA))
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
                W_ep = self.W.numpy()             # los lambda con que se dio este paso (LRA puede cambiarlos abajo)
                t = terms.numpy()
                if not np.isfinite(t).all():
                    raise FloatingPointError(f"Pérdida no finita en la época {ep}: " + str(dict(zip(self.TERMS, t))))
                wc = ex["w_c"].numpy()
                eps = float(self.EPS.numpy())
                tc = self.frente_causal(wc, T)
                if self.lra and ep >= self.lra_desde and ep % c.LRA_EVERY == 0:
                    self.actualizar_lambdas()     # antes de leer la memoria: el pico de la época incluye las estadísticas
                g_uso, g_pico = mem.leer()
                g_tarj = mem.tarjeta() if ep % c.PRINT_EVERY == 0 or ep == 1 else float("nan")
                rows.append([ep, T, float(self.lr(ep - 1)), float(L), float(ex["vel_mojado"]), eps, float(wc.min()), tc,
                             time.time() - t0, *t, *ex["plano"].numpy(), *W_ep, g_uso, g_pico, g_tarj])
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
                          + f" | eps {eps:.0e} w_min {wc.min():.2f} frente causal {tc:.0f} s"
                          + ("" if np.isnan(g_uso) else f" | GPU {g_pico / 1024:.1f} GiB pico, tarjeta {g_tarj / 1024:.1f} GiB"))
                if ep % c.REPORT_EVERY == 0:
                    self.reporte(ep)
                    Ls = ex["L_sum"].numpy()
                    print(f"    [{ep}] mojado {100 * wet:.1f} % | L(t_i): primera {Ls[0]:.2e}, mediana {np.median(Ls):.2e}, "
                          f"última {Ls[-1]:.2e}")
                    if self.lra:
                        print(f"    [{ep}] λ (LRA): {self.texto_lambdas()}")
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
