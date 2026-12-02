"""PINN de lahares (Villarrica, 3 de marzo de 2015). Uso:

    from lahar import nueva_config, construir, entrenar, cargar_corrida
    cfg = nueva_config(RUN_NAME="mi_corrida", CAMBIO="qué cambié", LOG_TIME=True)
    ctx = construir(cfg)        # topografía, fuente, red, física, restricciones y muestreo
    hist = entrenar(ctx)        # guarda todo en corridas/mi_corrida/
    ctx = cargar_corrida("corridas/mi_corrida")   # para volver a graficar sin entrenar

Módulos: config, topografia, fuente, transporte (base de transporte, paso 18), red, fisica, restricciones, muestreo,
entrenamiento, evaluacion
(métricas y scorecard), graficos, pruebas. Dónde está cada cosa: MAPA.md. Buscar un texto: lahar.buscar("...").
"""
import numpy as np
import tensorflow as tf

from .config import BASE, Config, cargar_config, diferencias, guardar_config, nueva_config
from .fisica import Fisica
from .fuente import Fuente
from .muestreo import Muestreo
from .red import Red
from .restricciones import Alcance, ControlAleatorio, Frontera, Secciones, Velocidad, Volumen
from .topografia import Topografia
from .transporte import BaseTransporte


class Contexto:
    """Todo lo que necesita una corrida. Se arma de nuevo con cada config: nada queda de una corrida anterior."""

    def __init__(self, cfg, dem=None, ll_to_utm=None, utm_to_ll=None, verbose=True, base_tabla=None):
        self.cfg = cfg
        tf.random.set_seed(cfg.SEMILLA)
        np.random.seed(cfg.SEMILLA)
        self.topo = Topografia(cfg, dem=dem, ll_to_utm=ll_to_utm, utm_to_ll=utm_to_ll, verbose=verbose)
        self.fuente = Fuente(self.topo, verbose=verbose)
        self.base = None
        if cfg.BASE_TRANSPORTE:                                    # paso 18: la fuente, la red y las restricciones la usan
            self.base = BaseTransporte(self.topo, self.fuente, verbose=verbose, tabla=base_tabla)
            self.fuente.base = self.base
        self.red = Red(self.topo, self.fuente, verbose=verbose)
        self.fis = Fisica(self.topo, self.fuente)
        self.T_cur = tf.Variable(float(cfg.T_curr0), trainable=False, name="T_cur")
        self.cota_inf = tf.Variable(0.0, trainable=False, name="cota_inf")
        L = cfg.LAMBDAS
        self.restr = dict(frontera=Frontera(self.topo),
                          volumen=Volumen(self.topo, self.fuente, L, verbose=verbose),
                          cv_aleatorio=ControlAleatorio(self.topo, self.fuente, L, verbose=verbose),
                          velocidad=Velocidad(self.topo, verbose=verbose),
                          secciones=Secciones(self.topo, self.cota_inf, verbose=verbose),
                          alcance=Alcance(self.topo, self.cota_inf, verbose=verbose))
        self.muestreo = Muestreo(self.topo, self.fuente, self.red, self.T_cur, verbose=verbose)
        self.restr["cv_aleatorio"].pool = self.muestreo.WET_POOL     # centra parte de los volúmenes donde hay lahar
        self.V0 = self.restr["volumen"].V0

    def derivados(self):
        """Valores calculados al construir (no son config): se guardan con la corrida."""
        t, f, r = self.topo, self.fuente, self.red
        return dict(S_ref=t.S_ref, E_cr=t.E_cr, N_cr=t.N_cr, z_cr=t.z_cr, H_SRC=f.H_SRC, SRC_VOLUME=f.VOLUMEN, V_PULSO=f.FP * f.VOLUMEN,
                    V0=self.V0, N_IN=r.N_IN, ZB_MEAN=r.ZB_MEAN, ZB_STD=r.ZB_STD, VALLE_MEAN=r.VALLE_MEAN, VALLE_STD=r.VALLE_STD,
                    SC_PDE=[float(s) for s in self.fis.SC_PDE],
                    sectores=f.SECTORES, cuencas={k: dict(sectores=B["sectors"], V=B["V"]) for k, B in f.BASINS.items()},
                    cabeceras=getattr(f, "CAB", None), base_transporte=self.base.resumen() if self.base is not None else None)


def construir(cfg, **kw):
    return Contexto(cfg, **kw)


def entrenar(ctx, sobrescribir=False):
    from .entrenamiento import Entrenamiento
    ctx.entrenamiento = Entrenamiento(ctx)
    return ctx.entrenamiento.correr(sobrescribir=sobrescribir)


def buscar(texto):
    """Dónde aparece un texto en el paquete: imprime archivo:línea. Ej.: buscar("volumen: reposo"), buscar("def perdida")."""
    import glob
    import os
    for f in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "*.py"))):
        with open(f, encoding="utf-8") as fh:
            for i, linea in enumerate(fh, 1):
                if texto in linea:
                    print(f"{os.path.basename(f)}:{i}:  {linea.strip()}")


def cargar_corrida(path, **kw):
    """Reconstruye una corrida guardada (config.json + pesos.npz) para graficar o evaluar sin entrenar."""
    import os
    cfg = cargar_config(path)
    tabla = os.path.join(path, "base_transporte.npz")          # paso 18: la misma base con que se entrenó
    if cfg.BASE_TRANSPORTE and os.path.exists(tabla):
        kw.setdefault("base_tabla", tabla)
    ctx = Contexto(cfg, verbose=False, **kw)
    ctx.red.cargar(os.path.join(path, "pesos.npz"))
    ctx.T_cur.assign(cfg.Tmax)
    ctx.cota_inf.assign(1.0)
    print(f"Corrida '{cfg.RUN_NAME}' cargada ({cfg.CAMBIO})")
    return ctx
