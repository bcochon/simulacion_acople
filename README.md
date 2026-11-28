# Simulación – Control de acople del Behringer FBQ2496 (TFI)

Simulación en tiempo real del lazo de control descripto en el TFI (sección 3.11):
proceso integrador en dB, medición de primer orden y controlador PI con saturación
del filtro notch (−36 a 0 dB) y anti-windup.

## Cómo levantarla

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |   Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Requiere Python 3.10 o superior.

## Qué se puede hacer

| Control | Efecto |
|---|---|
| Referencia θi | Umbral de detección (10 dB por defecto) |
| Γ0 | Ganancia natural de la vuelta (−2 dB/vuelta = 2 dB de margen) |
| Tm | Constante de tiempo del elemento de medición |
| Kc, Ki | Ganancias del PI. Se marca si están dentro o fuera del rango asumido |
| Modo | Automático (lazo cerrado), FREEZE (lazo abierto) o BYPASS (sin control) |
| Perturbación | Pulso, rampa o escalón (falla), sobre el proceso (d) o la medición (n), con amplitud y duración configurables |

Atajos: **Espacio** pausa o continúa, **P** aplica la perturbación y **R** reinicia.

Los gráficos muestran:

1. θi, θo y f
2. El error e
3. La salida del controlador u y sus componentes P e I
4. La ganancia de la vuelta Γ y las perturbaciones d y n

El panel de estabilidad recalcula en vivo los polos de lazo cerrado y la condición
de Routh (Kc > Tm·Ki).

Botones **Exportar CSV** y **Guardar captura PNG** para el informe.

## Figuras para el informe

```bash
python escenarios.py
```

Guarda en `figuras/` los escenarios del TFI: la falla con y sin control, el pulso,
la rampa (verifica e = −a/Ki), la falsa detección, la variación de Kc y Ki y la
saturación del actuador.

## Archivos

- `config.yaml`: todos los parámetros del modelo (Tabla 8 del TFI). Se editan sin tocar código.
- `sim/model.py`: el motor de simulación, independiente de la interfaz.
- `ui/app.py`: la interfaz en tiempo real (PySide6 + PyQtGraph).
- `escenarios.py`: genera las figuras estáticas con matplotlib.

## Supuestos de la simulación

- Integración de Euler con dt = 0,5 ms; el PI se ejecuta cada T = 5 ms, como el DSP.
- Anti-windup: la integral se detiene si el filtro está a fondo y el error pide
  más recorte, y el integrador queda acotado a [−36, 0] dB. Así, cuando termina la
  perturbación, la integral libera el filtro.
- Piso θo ≥ θm = 0 dB (la música). El techo de 16 dB es opcional.
- El rango de Kc y Ki es provisorio: `[0,15 – 0,6]` y `[0,3 – 1,2]`, es decir, la
  mitad y el doble de los nominales. Se ajusta en `config.yaml`.
