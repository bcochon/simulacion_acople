from dataclasses import replace
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import yaml

from sim.model import CANALES, Parametros, simular

C = {k: i for i, k in enumerate(CANALES)}
SALIDA = Path(__file__).with_name("figuras")


def figura_completa(D, titulo, archivo, nota=None):
    fig, ax = plt.subplots(4, 1, figsize=(10, 9), sharex=True)
    t = D[:, C["t"]]
    ax[0].plot(t, D[:, C["theta_i"]], "--", color="#555", label="θi referencia")
    ax[0].plot(t, D[:, C["theta_o"]], color="#1f5fbf", lw=2, label="θo respuesta")
    ax[0].plot(t, D[:, C["f"]], color="#e08000", label="f medición")
    ax[0].set_ylabel("Nivel [dB]")
    ax[1].plot(t, D[:, C["e"]], color="#7b2cbf", lw=2, label="e error")
    ax[1].axhline(0, color="#999", lw=0.8)
    ax[1].set_ylabel("Error [dB]")
    ax[2].plot(t, D[:, C["P"]], color="#5aa9e6", lw=1, label="P = Kc·e")
    ax[2].plot(t, D[:, C["I"]], color="#d1495b", lw=1, label="I = Ki·∫e")
    ax[2].plot(t, D[:, C["u"]], color="#1b7f3b", lw=2, label="u salida PI")
    ax[2].set_ylabel("Filtro [dB]")
    ax[3].plot(t, D[:, C["gamma"]], color="#222", lw=2, label="Γ = Γ0 + d + u")
    ax[3].plot(t, D[:, C["d"]], color="#f28c28", label="d perturbación")
    if abs(D[:, C["n"]]).max() > 0:
        ax[3].plot(t, D[:, C["n"]], "--", color="#e75480", label="n (medición) [dB]")
    ax[3].axhline(0, color="#b3261e", lw=0.8, ls=":")
    ax[3].set_ylabel("Γ [dB/vuelta]")
    ax[3].set_xlabel("tiempo [s]")
    for a in ax:
        a.grid(alpha=0.3)
        a.legend(loc="upper right", fontsize=8)
    fig.suptitle(titulo)
    if nota:
        fig.text(0.01, 0.005, nota, fontsize=8, color="#444")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(SALIDA / archivo, dpi=150)
    plt.close(fig)


def figura_comparacion(casos, titulo, archivo):
    """casos = [(etiqueta, D), ...] -> compara θo y u."""
    fig, ax = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for etiqueta, D in casos:
        t = D[:, C["t"]]
        ax[0].plot(t, D[:, C["theta_o"]], lw=1.8, label=etiqueta)
        ax[1].plot(t, D[:, C["u"]], lw=1.8, label=etiqueta)
    ax[0].axhline(casos[0][1][0, C["theta_i"]], ls="--", color="#555", lw=1, label="θi")
    ax[0].set_ylabel("θo [dB]")
    ax[1].set_ylabel("u [dB]")
    ax[1].set_xlabel("tiempo [s]")
    for a in ax:
        a.grid(alpha=0.3)
        a.legend(fontsize=8, loc="upper right")
    fig.suptitle(titulo)
    fig.tight_layout()
    fig.savefig(SALIDA / archivo, dpi=150)
    plt.close(fig)


def main():
    SALIDA.mkdir(exist_ok=True)
    cfg = yaml.safe_load(open(Path(__file__).with_name("config.yaml"), encoding="utf-8"))
    p = Parametros.desde_config(cfg)

    # 1. Falla: subida de volumen +3 dB (Γ0 = −2 → +1), sin y con control
    falla = [(1.0, "escalon", "proceso", 3.0, 0.0)]
    figura_comparacion(
        [("BYPASS (sin control)", simular(p, falla, 5, modo="bypass")),
         ("Automático (PI)", simular(p, falla, 5))],
        "Falla: subida permanente de volumen de +3 dB", "01_falla_sin_y_con_control.png")
    figura_completa(simular(p, falla, 6), "Falla +3 dB/vuelta con control PI",
                    "02_falla_con_control.png")

    # 2. Puerta: pulso
    figura_completa(simular(p, [(1.0, "pulso", "proceso", 3.0, 1.0)], 5),
                    "Perturbación pulso: puerta (+3 dB/vuelta durante 1 s)",
                    "03_pulso_puerta.png",
                    nota="Con +2 dB/vuelta (valor de la Tabla 9) y Γ0 = −2, Γ queda en 0: "
                         "el nivel no crece y el controlador no llega a actuar.")

    # 3. Cantante: rampa (verifica e_ss = −a/Ki)
    a = 1.0
    D = simular(p, [(1.0, "rampa", "proceso", a, 6.0)], 10)
    figura_completa(D, f"Perturbación rampa: cantante que se acerca ({a:g} dB/vuelta por s)",
                    "04_rampa_cantante.png",
                    nota=f"Error esperado durante la rampa: −a/Ki = {-a / p.Ki:.2f} dB")

    # 4. Falsa detección (perturbación sobre la medición)
    figura_completa(simular(p, [(1.0, "pulso", "medicion", 15.0, 0.5)], 4),
                    "Falsa detección: nota sostenida (+15 dB en la medición durante 0,5 s)",
                    "05_falsa_deteccion.png")

    # 5. Variación de Kc ante el pulso
    puerta = [(1.0, "pulso", "proceso", 3.0, 1.0)]
    figura_comparacion(
        [(f"Kc = {kc:g}", simular(replace(p, Kc=kc), puerta, 4))
         for kc in (0.15, 0.3, 0.6, 1.0)],
        "Efecto de Kc (Ki = 0,6 1/s) ante el pulso", "06_variacion_Kc.png")

    # 6. Variación de Ki ante la falla (límite de Routh: Ki < Kc/Tm = 6)
    figura_comparacion(
        [(f"Ki = {ki:g}", simular(replace(p, Ki=ki), falla, 6))
         for ki in (0.3, 0.6, 1.2, 4.0, 7.0)],
        "Efecto de Ki (Kc = 0,3) ante la falla +3 dB — Routh: estable si Ki < Kc/Tm = 6 1/s",
        "07_variacion_Ki.png")

    # 7. Falla severa: el actuador satura en −36 dB
    figura_completa(simular(p, [(1.0, "escalon", "proceso", 40.0, 0.0)], 30),
                    "Falla severa (+40 dB/vuelta): el filtro satura en −36 dB",
                    "08_falla_saturacion.png")
    print(f"Figuras guardadas en {SALIDA}")


if __name__ == "__main__":
    main()
