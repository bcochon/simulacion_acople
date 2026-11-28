# Simulación – Control de acople del Behringer FBQ2496

Trabajo Final Integrador de **Tecnologías de Automatización** (UTN FRBA – DISI), comisión **K4521**, 2026.

**Integrantes:** Cochon, Bruno · Minaya Gutiérrez, Yair César

Simulación en tiempo real del lazo de control descripto en el TFI (sección 3.11): proceso
integrador en dB, medición de primer orden y controlador PI con saturación del filtro notch
(−36 a 0 dB) y anti-windup.

---

## 1. Link al código

Repositorio: **https://github.com/bcochon/simulacion_acople**

---

## 2. Recursos necesarios

| Recurso | Detalle |
|---|---|
| Python | 3.10 o superior ([python.org/downloads](https://www.python.org/downloads/)) con `pip` |
| Bibliotecas | PySide6 ≥ 6.5 (interfaz), pyqtgraph ≥ 0.13 (gráficos en tiempo real), NumPy ≥ 1.24, PyYAML ≥ 6.0, matplotlib ≥ 3.7 (figuras estáticas). Se instalan todas con `requirements.txt` |
| Espacio en disco | Unos 500 MB, sobre todo por PySide6 |
| Conexión a internet | Solo para descargar el código y las bibliotecas. La simulación funciona sin conexión |
| Git (opcional) | Para clonar el repositorio. Sin Git, el código se descarga como ZIP |

---

## 3. Instrucciones de acceso

### 3.1 Descargar el código

Con Git:

```bash
git clone https://github.com/bcochon/simulacion_acople.git
cd simulacion_acople
```

Sin Git: en la [página del repositorio](https://github.com/bcochon/simulacion_acople), elegir
**Code → Download ZIP**, descomprimir el archivo y abrir una terminal dentro de la carpeta.

### 3.2 Instalar las dependencias

Se recomienda usar un entorno virtual, para que las bibliotecas queden instaladas solo para este proyecto:

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
```

En Windows, si el comando `python` no funciona, probar con `py`. En macOS o Linux, probar con `python3`.

### 3.3 Ejecutar

| Comando | Qué hace |
|---|---|
| `python main.py` | Abre la simulación en tiempo real, con interfaz gráfica |
| `python sim/model.py` | Corre la simulación por consola, sin interfaz, y muestra una tabla con la evolución de las señales (`python sim/model.py -h` lista las opciones) |
| `python escenarios.py` | Genera en `figuras/` las figuras de los escenarios del TFI |

### 3.4 Uso de la interfaz

| Control | Efecto |
|---|---|
| Referencia θi | Umbral de detección (10 dB por defecto) |
| Γ0 | Ganancia natural de la vuelta (−2 dB/vuelta, es decir, 2 dB de margen) |
| Tm | Constante de tiempo del elemento de medición |
| Kc, Ki | Ganancias del PI. Un indicador marca si están dentro o fuera del rango de funcionamiento |
| Modo | Automático (lazo cerrado), FREEZE (lazo abierto) o BYPASS (sin control) |
| Perturbación | Pulso, rampa o escalón (falla), sobre el proceso (d) o la medición (n), con amplitud y duración configurables |

Atajos de teclado: **Espacio** pausa o continúa, **P** aplica la perturbación y **R** reinicia.

Los gráficos muestran:

1. θi, θo y f
2. El error e
3. La salida del controlador u y sus componentes P e I
4. La ganancia de la vuelta Γ y las perturbaciones d y n

El panel de métricas muestra el sobrepico, el tiempo sobre el umbral y la profundidad del
filtro. Los botones **Exportar CSV** y **Guardar captura PNG** guardan los datos y la pantalla.

---

## Estructura del proyecto

- `config.yaml`: todos los parámetros del modelo (Tabla 8 del TFI) y el rango de Kc y Ki. Se editan sin tocar el código.
- `sim/model.py`: el motor de simulación, independiente de la interfaz.
- `ui/app.py`: la interfaz en tiempo real (PySide6 + PyQtGraph).
- `escenarios.py`: genera las figuras estáticas con matplotlib.
- `main.py`: punto de entrada de la interfaz.

## Supuestos de la simulación

- El proceso y la medición se integran con un paso de 0,5 ms. El PI se ejecuta cada T = 5 ms, como el DSP.
- Anti-windup: la integral se detiene si el filtro está a fondo y el error pide más recorte, y su
  valor queda acotado a [−36, 0] dB. Así, cuando termina la perturbación, la integral libera el filtro.
- El nivel tiene un piso θo ≥ θm = 0 dB (la música). El techo de saturación de 16 dB es opcional.
- Rango de funcionamiento de Kc y Ki (sección 4.4 del TFI): 0,25 ≤ Kc ≤ 0,5 y 0,5 ≤ Ki ≤ 1,0 s⁻¹.