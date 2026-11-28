from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

# Canales registrados en cada punto (orden de las columnas del CSV)
CANALES = ["t", "theta_i", "theta_o", "f", "e", "u", "P", "I", "gamma", "d", "n"]


@dataclass
class Parametros:
    tau: float = 5.0 / 343.0      # s/vuelta
    gamma0: float = -2.0          # dB/vuelta
    theta_m: float = 0.0          # dB (piso)
    techo: float = 16.0           # dB (techo de saturación de la cadena)
    usar_techo: bool = True
    Tm: float = 0.05              # s
    theta_i: float = 10.0         # dB
    Kc: float = 0.3
    Ki: float = 0.6               # 1/s
    T: float = 0.005              # s, período del controlador
    u_min: float = -36.0
    u_max: float = 0.0
    dt: float = 0.0005            # s, paso de integración
    dt_registro: float = 0.002    # s

    @classmethod
    def desde_config(cls, cfg: dict) -> "Parametros":
        p, m, r, c, s = (cfg["proceso"], cfg["medicion"], cfg["referencia"],
                         cfg["controlador"], cfg["simulacion"])
        return cls(
            tau=p["L"] / p["c"], gamma0=p["gamma0"], theta_m=p["theta_m"],
            techo=p["techo"], usar_techo=p["usar_techo"], Tm=m["Tm"],
            theta_i=r["theta_i"], Kc=c["Kc"], Ki=c["Ki"], T=c["T"],
            u_min=c["u_min"], u_max=c["u_max"], dt=s["dt"],
            dt_registro=s["dt_registro"],
        )


@dataclass
class Perturbacion:
    """Señal de prueba aplicada sobre el proceso (d) o sobre la medición (n).

    tipo:
      - "pulso":   amplitud constante durante `duracion` (p. ej. puerta que se abre)
      - "rampa":   crece con pendiente `amplitud` por segundo durante `duracion`
                   y luego desaparece (p. ej. cantante que se acerca y vuelve)
      - "escalon": amplitud constante sin fin -> según el TFI es una FALLA
    """
    tipo: str
    punto: str            # "proceso" | "medicion"
    amplitud: float
    duracion: float
    t0: float

    def valor(self, t: float) -> float:
        if t < self.t0:
            return 0.0
        dt = t - self.t0
        if self.tipo == "escalon":
            return self.amplitud
        if dt >= self.duracion:
            return 0.0
        if self.tipo == "pulso":
            return self.amplitud
        if self.tipo == "rampa":
            return self.amplitud * dt
        raise ValueError(f"tipo de perturbación desconocido: {self.tipo}")

    def terminada(self, t: float) -> bool:
        return self.tipo != "escalon" and t >= self.t0 + self.duracion


class Simulador:
    """Integra el lazo cerrado paso a paso (Euler con paso fijo dt)."""

    MODOS = ("automatico", "freeze", "bypass")

    def __init__(self, params: Parametros):
        self.p = params
        self.modo = "automatico"
        self.reiniciar()

    # ------------------------------------------------------------------ estado
    def reiniciar(self) -> None:
        p = self.p
        self.t = 0.0
        self.theta_o = p.theta_m       # condición normal: la frecuencia en el promedio
        self.f = p.theta_m             # medición en régimen
        self.I = 0.0                   # estado del integrador del PI
        self.u = 0.0                   # filtro sin actuar
        self.P = 0.0
        self.e = p.theta_i - self.f
        self.gamma = p.gamma0
        self.d = 0.0
        self.n = 0.0
        self.perturbaciones: list[Perturbacion] = []
        self._pasos = 0
        self._acum_ctrl = 0.0
        self._acum_reg = 0.0
        self.reiniciar_metricas()

    def reiniciar_metricas(self) -> None:
        self.m_sobrepico = 0.0          # máx(θo − θi) desde el último reinicio
        self.m_t_sobre_umbral = 0.0     # tiempo con θo > θi
        self.m_u_min = 0.0              # filtro más profundo alcanzado
        self.m_t_saturado = 0.0         # tiempo con u en −36 dB

    def aplicar(self, tipo: str, punto: str, amplitud: float, duracion: float) -> None:
        self.perturbaciones.append(
            Perturbacion(tipo, punto, amplitud, duracion, t0=self.t))
        self.reiniciar_metricas()

    def quitar_fallas(self) -> None:
        self.perturbaciones = [x for x in self.perturbaciones if x.tipo != "escalon"]

    # --------------------------------------------------------------- dinámica
    def _controlador(self) -> None:
        """Ley PI discreta (período T) con saturación y anti-windup."""
        p = self.p
        if self.modo == "bypass":
            self.P, self.I, self.u = 0.0, 0.0, 0.0
            return
        if self.modo == "freeze":          # lazo abierto: el filtro queda fijo
            return

        self.e = p.theta_i - (self.f + self.n)
        self.P = p.Kc * self.e
        u_sin_limite = self.P + self.I
        # Anti-windup:
        #  - si el filtro está a fondo (−36 dB) y el error pide más recorte,
        #    la integral se detiene;
        #  - además, el integrador nunca sale del rango físico del filtro
        #    [−36, 0] dB. Así, cuando termina la perturbación (e > 0), la
        #    integral "libera" el filtro hasta 0 dB y no queda carga residual.
        saturado_abajo = u_sin_limite <= p.u_min and self.e < 0
        if not saturado_abajo:
            self.I += p.Ki * p.T * self.e
        self.I = min(max(self.I, p.u_min), p.u_max)
        self.u = min(max(self.P + self.I, p.u_min), p.u_max)

    def paso(self) -> None:
        p, dt = self.p, self.p.dt

        # Perturbaciones activas (se descartan las ya terminadas)
        self.d = sum(x.valor(self.t) for x in self.perturbaciones if x.punto == "proceso")
        self.n = sum(x.valor(self.t) for x in self.perturbaciones if x.punto == "medicion")
        self.perturbaciones = [x for x in self.perturbaciones if not x.terminada(self.t)]

        # Controlador: se ejecuta cada T segundos (DSP)
        self._acum_ctrl += dt
        if self._acum_ctrl >= p.T - 1e-12:
            self._acum_ctrl -= p.T
            self._controlador()
        self.e = p.theta_i - (self.f + self.n)

        # Proceso: integrador en dB con piso (música) y techo (saturación)
        self.gamma = p.gamma0 + self.d + self.u
        self.theta_o += self.gamma / p.tau * dt
        self.theta_o = max(self.theta_o, p.theta_m)
        if p.usar_techo:
            self.theta_o = min(self.theta_o, p.techo)

        # Medición: primer orden (discretización exacta)
        alfa = 1.0 - math.exp(-dt / p.Tm)
        self.f += alfa * (self.theta_o - self.f)

        self.t += dt
        self._pasos += 1

        # Métricas
        exceso = self.theta_o - p.theta_i
        self.m_sobrepico = max(self.m_sobrepico, exceso)
        if exceso > 0:
            self.m_t_sobre_umbral += dt
        self.m_u_min = min(self.m_u_min, self.u)
        if self.u <= p.u_min + 1e-9:
            self.m_t_saturado += dt

    def muestra(self) -> tuple:
        return (self.t, self.p.theta_i, self.theta_o, self.f + self.n, self.e,
                self.u, self.P, self.I, self.gamma, self.d, self.n)

    def avanzar(self, duracion: float) -> np.ndarray:
        """Avanza `duracion` segundos y devuelve las muestras registradas
        (una fila por cada dt_registro, columnas = CANALES)."""
        p = self.p
        n_pasos = int(round(duracion / p.dt))
        filas = []
        for _ in range(n_pasos):
            self.paso()
            self._acum_reg += p.dt
            if self._acum_reg >= p.dt_registro - 1e-12:
                self._acum_reg -= p.dt_registro
                filas.append(self.muestra())
        if not filas:
            return np.empty((0, len(CANALES)))
        return np.asarray(filas)


def simular(p: Parametros, eventos: list[tuple[float, str, str, float, float]],
            t_fin: float, modo: str = "automatico") -> np.ndarray:
    """Simulación por lotes. eventos = [(t, tipo, punto, amplitud, duracion), ...]"""
    sim = Simulador(p)
    sim.modo = modo
    eventos = sorted(eventos)
    datos = []
    for (t_ev, tipo, punto, amp, dur) in eventos:
        if t_ev > sim.t:
            datos.append(sim.avanzar(t_ev - sim.t))
        sim.aplicar(tipo, punto, amp, dur)
    datos.append(sim.avanzar(t_fin - sim.t))
    return np.vstack([x for x in datos if len(x)])

if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Simulación por consola (sin interfaz)")
    ap.add_argument("--kc", type=float, default=0.3, help="ganancia proporcional")
    ap.add_argument("--ki", type=float, default=0.6, help="ganancia integral [1/s]")
    ap.add_argument("--ref", type=float, default=10.0, help="referencia θi [dB]")
    ap.add_argument("--tipo", choices=["pulso", "rampa", "escalon"], default="pulso")
    ap.add_argument("--punto", choices=["proceso", "medicion"], default="proceso")
    ap.add_argument("--amp", type=float, default=3.0, help="amplitud de la perturbación")
    ap.add_argument("--dur", type=float, default=1.0, help="duración [s]")
    ap.add_argument("--t0", type=float, default=1.0, help="instante de la perturbación [s]")
    ap.add_argument("--tfin", type=float, default=5.0, help="tiempo total [s]")
    ap.add_argument("--cada", type=float, default=0.1, help="intervalo de impresión [s]")
    ap.add_argument("--modo", choices=Simulador.MODOS, default="automatico")
    args = ap.parse_args()

    p = Parametros(Kc=args.kc, Ki=args.ki, theta_i=args.ref)
    D = simular(p, [(args.t0, args.tipo, args.punto, args.amp, args.dur)],
                args.tfin, modo=args.modo)

    col = {k: i for i, k in enumerate(CANALES)}
    print(f"{'t[s]':>6} {'θi':>7} {'θo':>7} {'f':>7} {'e':>7} {'u':>7} "
          f"{'P':>7} {'I':>7} {'Γ':>7} {'d':>6} {'n':>6}")
    paso = max(1, int(round(args.cada / p.dt_registro)))
    for fila in D[::paso]:
        print(" ".join(f"{fila[col[k]]:7.2f}" if k not in ("t", "d", "n")
                       else f"{fila[col[k]]:6.2f}" for k in CANALES))