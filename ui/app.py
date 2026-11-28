from __future__ import annotations

import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from sim.model import CANALES, Parametros, Simulador

INDICES_CANALES = {nombre: indice for indice, nombre in enumerate(CANALES)}

VERDE, NARANJA, ROJO = "#1b7f3b", "#c26a00", "#b3261e"


# --------------------------------------------------------------- utilidades
class Buffer:
    """Buffer circular de muestras (filas = instantes, columnas = CANALES)."""

    def __init__(self, capacidad: int, canales: int):
        self.datos = np.zeros((capacidad, canales))
        self.capacidad, self.indice_actual, self.esta_lleno = capacidad, 0, False

    def agregar(self, filas: np.ndarray) -> None:
        for fila in filas[-self.capacidad:]:
            self.datos[self.indice_actual] = fila
            self.indice_actual = (self.indice_actual + 1) % self.capacidad
            if self.indice_actual == 0:
                self.esta_lleno = True

    def vista(self) -> np.ndarray:
        if not self.esta_lleno:
            return self.datos[: self.indice_actual]
        return np.vstack((self.datos[self.indice_actual:], self.datos[: self.indice_actual]))

    def limpiar(self) -> None:
        self.indice_actual, self.esta_lleno = 0, False


class ControlParametro(QtWidgets.QWidget):
    """Slider + campo numérico sincronizados, con rango nominal opcional."""

    cambiado = QtCore.Signal(float)
    PASOS = 1000

    def __init__(self, nombre: str, unidad: str, minimo: float, maximo: float,
                 valor: float, decimales: int = 2, nominal: tuple | None = None):
        super().__init__()
        self.minimo, self.maximo, self.nominal = minimo, maximo, nominal
        distribucion = QtWidgets.QGridLayout(self)
        distribucion.setContentsMargins(0, 2, 0, 2)
        distribucion.addWidget(QtWidgets.QLabel(f"<b>{nombre}</b>"), 0, 0)
        self.campo_numerico = QtWidgets.QDoubleSpinBox()
        self.campo_numerico.setRange(minimo, maximo)
        self.campo_numerico.setDecimals(decimales)
        self.campo_numerico.setSingleStep(10 ** -decimales * (5 if decimales > 1 else 1))
        self.campo_numerico.setSuffix(f" {unidad}" if unidad else "")
        self.campo_numerico.setValue(valor)
        distribucion.addWidget(self.campo_numerico, 0, 1)
        self.control_deslizante = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.control_deslizante.setRange(0, self.PASOS)
        self.control_deslizante.setValue(self._valor_a_posicion_deslizante(valor))
        distribucion.addWidget(self.control_deslizante, 1, 0, 1, 2)
        self.estado_rango = QtWidgets.QLabel()
        self.estado_rango.setStyleSheet("font-size: 11px;")
        if nominal:
            distribucion.addWidget(self.estado_rango, 2, 0, 1, 2)
        self.control_deslizante.valueChanged.connect(self._desde_deslizante)
        self.campo_numerico.valueChanged.connect(self._desde_campo_numerico)
        self._actualizar_estado(valor)

    def _valor_a_posicion_deslizante(self, valor):
        return int(round((valor - self.minimo) / (self.maximo - self.minimo) * self.PASOS))

    def _desde_deslizante(self, posicion):
        valor = self.minimo + posicion / self.PASOS * (self.maximo - self.minimo)
        self.campo_numerico.blockSignals(True)
        self.campo_numerico.setValue(valor)
        self.campo_numerico.blockSignals(False)
        self._emitir(self.campo_numerico.value())

    def _desde_campo_numerico(self, valor):
        self.control_deslizante.blockSignals(True)
        self.control_deslizante.setValue(self._valor_a_posicion_deslizante(valor))
        self.control_deslizante.blockSignals(False)
        self._emitir(valor)

    def _emitir(self, valor):
        self._actualizar_estado(valor)
        self.cambiado.emit(valor)

    def _actualizar_estado(self, valor):
        if not self.nominal:
            return
        limite_inferior, limite_superior = self.nominal
        dentro = limite_inferior <= valor <= limite_superior
        color = VERDE if dentro else NARANJA
        texto = "dentro del" if dentro else "FUERA del"
        self.estado_rango.setText(
            f"<span style='color:{color}'>● {texto} rango asumido "
            f"[{limite_inferior:g} – {limite_superior:g}]</span>")

    def valor(self) -> float:
        return self.campo_numerico.value()

    def fijar(self, valor: float) -> None:
        self.campo_numerico.setValue(valor)


# ------------------------------------------------------------- ventana
class VentanaSimulacion(QtWidgets.QMainWindow):
    def __init__(self, configuracion: dict):
        super().__init__()
        self.configuracion = configuracion
        self.setWindowTitle("Simulación – Control de acople FBQ2496 (TFI)")
        self.resize(1500, 900)

        self.parametros = Parametros.desde_config(configuracion)
        self.simulador = Simulador(self.parametros)
        configuracion_simulacion = configuracion["simulacion"]
        self.ventana = configuracion_simulacion["ventana"]
        self.velocidad = configuracion_simulacion["velocidad"]
        capacidad_buffer = int(60.0 / self.parametros.dt_registro)
        self.buffer = Buffer(capacidad_buffer, len(CANALES))
        self.historial: list[np.ndarray] = []              # para exportar CSV
        self._deuda = 0.0
        self.corriendo = False

        central = QtWidgets.QWidget()
        distribucion = QtWidgets.QHBoxLayout(central)
        distribucion.addWidget(self._panel_controles(), 0)
        distribucion.addWidget(self._panel_graficos(), 1)
        self.setCentralWidget(central)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(int(1000 / configuracion_simulacion["fps"]))
        self.timer.timeout.connect(self._tick)
        self._reloj = time.perf_counter()

        QtGui.QShortcut(QtGui.QKeySequence("Space"), self, self._alternar)
        QtGui.QShortcut(QtGui.QKeySequence("P"), self, self._aplicar_perturbacion)
        QtGui.QShortcut(QtGui.QKeySequence("R"), self, self._reiniciar)

        self._registrar(np.asarray([self.simulador.muestra()]))
        self._alternar()   # arranca corriendo

    # ----------------------------------------------------------- panel izq.
    def _panel_controles(self) -> QtWidgets.QWidget:
        configuracion_controlador = self.configuracion["controlador"]
        parametros = self.parametros
        contenedor = QtWidgets.QWidget()
        distribucion_vertical = QtWidgets.QVBoxLayout(contenedor)

        # Simulación
        grupo = QtWidgets.QGroupBox("Simulación")
        distribucion = QtWidgets.QGridLayout(grupo)
        self.btn_play = QtWidgets.QPushButton("⏸ Pausar  [Espacio]")
        self.btn_play.clicked.connect(self._alternar)
        boton_reiniciar = QtWidgets.QPushButton("⟲ Reiniciar  [R]")
        boton_reiniciar.clicked.connect(self._reiniciar)
        distribucion.addWidget(self.btn_play, 0, 0)
        distribucion.addWidget(boton_reiniciar, 0, 1)
        distribucion.addWidget(QtWidgets.QLabel("Velocidad"), 1, 0)
        self.selector_velocidad = QtWidgets.QComboBox()
        for factor_velocidad in (0.1, 0.25, 0.5, 1.0, 2.0):
            self.selector_velocidad.addItem(
                f"{factor_velocidad:g}× tiempo real", factor_velocidad)
        self.selector_velocidad.setCurrentIndex(
            [0.1, 0.25, 0.5, 1.0, 2.0].index(self.velocidad) if self.velocidad in
            (0.1, 0.25, 0.5, 1.0, 2.0) else 2)
        self.selector_velocidad.currentIndexChanged.connect(
            lambda: setattr(self, "velocidad", self.selector_velocidad.currentData()))
        distribucion.addWidget(self.selector_velocidad, 1, 1)
        distribucion.addWidget(QtWidgets.QLabel("Ventana visible"), 2, 0)
        self.campo_ventana = QtWidgets.QDoubleSpinBox()
        self.campo_ventana.setRange(2, 60)
        self.campo_ventana.setSuffix(" s")
        self.campo_ventana.setValue(self.ventana)
        self.campo_ventana.valueChanged.connect(
            lambda nuevo_valor: setattr(self, "ventana", nuevo_valor))
        distribucion.addWidget(self.campo_ventana, 2, 1)
        distribucion.addWidget(QtWidgets.QLabel("Modo del equipo"), 3, 0)
        self.selector_modo = QtWidgets.QComboBox()
        self.selector_modo.addItem("Automático (lazo cerrado)", "automatico")
        self.selector_modo.addItem("FREEZE (lazo abierto)", "freeze")
        self.selector_modo.addItem("BYPASS (sin control)", "bypass")
        self.selector_modo.currentIndexChanged.connect(
            lambda: setattr(self.simulador, "modo", self.selector_modo.currentData()))
        distribucion.addWidget(self.selector_modo, 3, 1)
        distribucion_vertical.addWidget(grupo)

        # Referencia y proceso
        grupo = QtWidgets.QGroupBox("Referencia y proceso")
        distribucion = QtWidgets.QVBoxLayout(grupo)
        self.control_referencia = ControlParametro(
            "Referencia θi (umbral)", "dB", 0, 20, parametros.theta_i, 1)
        self.control_referencia.cambiado.connect(
            lambda nuevo_valor: setattr(self.parametros, "theta_i", nuevo_valor))
        distribucion.addWidget(self.control_referencia)
        self.control_ganancia_natural = ControlParametro(
            "Ganancia natural de la vuelta Γ0", "dB/vuelta",
            -10, 5, parametros.gamma0, 1)
        self.control_ganancia_natural.cambiado.connect(
            lambda nuevo_valor: setattr(self.parametros, "gamma0", nuevo_valor))
        distribucion.addWidget(self.control_ganancia_natural)
        self.control_tiempo_medicion = ControlParametro(
            "Constante de medición Tm", "s", 0.005, 0.3, parametros.Tm, 3)
        self.control_tiempo_medicion.cambiado.connect(self._cambio_tiempo_medicion)
        distribucion.addWidget(self.control_tiempo_medicion)
        self.casilla_techo = QtWidgets.QCheckBox(
            f"Techo de saturación ({parametros.techo:g} dB)")
        self.casilla_techo.setChecked(parametros.usar_techo)
        self.casilla_techo.toggled.connect(
            lambda nuevo_valor: setattr(self.parametros, "usar_techo", nuevo_valor))
        distribucion.addWidget(self.casilla_techo)
        distribucion.addWidget(
            QtWidgets.QLabel(f"τ = L/c = {parametros.tau * 1000:.1f} ms"))
        distribucion_vertical.addWidget(grupo)

        # Controlador PI
        grupo = QtWidgets.QGroupBox("Controlador PI")
        distribucion = QtWidgets.QVBoxLayout(grupo)
        self.control_kc = ControlParametro(
            "Kc (proporcional)", "", *configuracion_controlador["Kc_slider"],
            parametros.Kc, 3, tuple(configuracion_controlador["Kc_rango"]))
        self.control_kc.cambiado.connect(self._cambio_kc)
        distribucion.addWidget(self.control_kc)
        self.control_ki = ControlParametro(
            "Ki (integral)", "1/s", *configuracion_controlador["Ki_slider"],
            parametros.Ki, 3, tuple(configuracion_controlador["Ki_rango"]))
        self.control_ki.cambiado.connect(self._cambio_ki)
        distribucion.addWidget(self.control_ki)
        boton_restaurar = QtWidgets.QPushButton("Restaurar valores nominales")
        boton_restaurar.clicked.connect(self._restaurar_pi)
        distribucion.addWidget(boton_restaurar)
        distribucion_vertical.addWidget(grupo)

        # Perturbación
        configuracion_perturbacion = self.configuracion["perturbacion"]
        grupo = QtWidgets.QGroupBox("Perturbación")
        distribucion = QtWidgets.QGridLayout(grupo)
        distribucion.addWidget(QtWidgets.QLabel("Forma"), 0, 0)
        self.selector_tipo_perturbacion = QtWidgets.QComboBox()
        self.selector_tipo_perturbacion.addItem("Pulso (p. ej. puerta)", "pulso")
        self.selector_tipo_perturbacion.addItem("Rampa (cantante que se acerca)", "rampa")
        self.selector_tipo_perturbacion.addItem(
            "Escalón permanente (falla)", "escalon")
        self.selector_tipo_perturbacion.setCurrentIndex(
            ["pulso", "rampa", "escalon"].index(configuracion_perturbacion["tipo"]))
        distribucion.addWidget(self.selector_tipo_perturbacion, 0, 1)
        distribucion.addWidget(QtWidgets.QLabel("Actúa sobre"), 1, 0)
        self.selector_punto_perturbacion = QtWidgets.QComboBox()
        self.selector_punto_perturbacion.addItem("Proceso (d)", "proceso")
        self.selector_punto_perturbacion.addItem(
            "Medición (n) – falsa detección", "medicion")
        self.selector_punto_perturbacion.setCurrentIndex(
            ["proceso", "medicion"].index(configuracion_perturbacion["punto"]))
        distribucion.addWidget(self.selector_punto_perturbacion, 1, 1)
        self.etiqueta_amplitud = QtWidgets.QLabel("Amplitud")
        distribucion.addWidget(self.etiqueta_amplitud, 2, 0)
        self.campo_amplitud = QtWidgets.QDoubleSpinBox()
        self.campo_amplitud.setRange(-50, 50)
        self.campo_amplitud.setDecimals(2)
        self.campo_amplitud.setSingleStep(0.5)
        self.campo_amplitud.setValue(configuracion_perturbacion["amplitud"])
        distribucion.addWidget(self.campo_amplitud, 2, 1)
        distribucion.addWidget(QtWidgets.QLabel("Duración"), 3, 0)
        self.campo_duracion = QtWidgets.QDoubleSpinBox()
        self.campo_duracion.setRange(0.01, 60)
        self.campo_duracion.setSuffix(" s")
        self.campo_duracion.setSingleStep(0.1)
        self.campo_duracion.setValue(configuracion_perturbacion["duracion"])
        distribucion.addWidget(self.campo_duracion, 3, 1)
        self.boton_aplicar_perturbacion = QtWidgets.QPushButton(
            "⚡ Aplicar perturbación  [P]")
        self.boton_aplicar_perturbacion.setStyleSheet(
            "font-weight: bold; padding: 6px;")
        self.boton_aplicar_perturbacion.clicked.connect(self._aplicar_perturbacion)
        distribucion.addWidget(self.boton_aplicar_perturbacion, 4, 0, 1, 2)
        boton_quitar_fallas = QtWidgets.QPushButton("Quitar fallas (escalones)")
        boton_quitar_fallas.clicked.connect(self.simulador.quitar_fallas)
        distribucion.addWidget(boton_quitar_fallas, 5, 0, 1, 2)
        self.etiqueta_perturbaciones_activas = QtWidgets.QLabel()
        distribucion.addWidget(self.etiqueta_perturbaciones_activas, 6, 0, 1, 2)
        self.selector_tipo_perturbacion.currentIndexChanged.connect(
            self._unidades_perturbacion)
        self.selector_punto_perturbacion.currentIndexChanged.connect(
            self._unidades_perturbacion)
        self._unidades_perturbacion()
        distribucion_vertical.addWidget(grupo)

        # Métricas
        grupo = QtWidgets.QGroupBox("Métricas (desde la última perturbación)")
        distribucion = QtWidgets.QVBoxLayout(grupo)
        self.etiqueta_metricas = QtWidgets.QLabel()
        self.etiqueta_metricas.setTextFormat(QtCore.Qt.RichText)
        distribucion.addWidget(self.etiqueta_metricas)
        distribucion_vertical.addWidget(grupo)

        # Exportar
        distribucion_botones = QtWidgets.QHBoxLayout()
        boton_exportar_csv = QtWidgets.QPushButton("Exportar CSV")
        boton_exportar_csv.clicked.connect(self._exportar_csv)
        boton_guardar_png = QtWidgets.QPushButton("Guardar captura PNG")
        boton_guardar_png.clicked.connect(self._guardar_png)
        distribucion_botones.addWidget(boton_exportar_csv)
        distribucion_botones.addWidget(boton_guardar_png)
        distribucion_vertical.addLayout(distribucion_botones)
        distribucion_vertical.addStretch(1)

        area_desplazable = QtWidgets.QScrollArea()
        area_desplazable.setWidget(contenedor)
        area_desplazable.setWidgetResizable(True)
        area_desplazable.setMinimumWidth(400)
        area_desplazable.setMaximumWidth(460)
        return area_desplazable

    # ---------------------------------------------------------- gráficos
    def _panel_graficos(self) -> QtWidgets.QWidget:
        pg.setConfigOptions(antialias=True, background="w", foreground="k")
        self.layout_graficos = pg.GraphicsLayoutWidget()
        self.curvas = {}
        self.graficos = []

        def nuevo_grafico(titulo, unidad, fila):
            grafico = self.layout_graficos.addPlot(row=fila, col=0)
            grafico.setTitle(titulo, size="10pt")
            grafico.setLabel("left", unidad)
            grafico.showGrid(x=True, y=True, alpha=0.25)
            leyenda = grafico.addLegend(offset=(5, 5), labelTextSize="9pt")
            leyenda.setBrush(pg.mkBrush(255, 255, 255, 210))
            if self.graficos:
                grafico.setXLink(self.graficos[0])
            self.graficos.append(grafico)
            return grafico

        def agregar_curva(grafico, clave, nombre, color, ancho=2,
                          estilo=QtCore.Qt.SolidLine):
            self.curvas[clave] = grafico.plot(
                [], [], name=nombre,
                pen=pg.mkPen(color, width=ancho, style=estilo))

        def agregar_linea(grafico, valor, color, texto=None):
            # ignoreBounds: la línea no fuerza la escala automática del eje
            linea = pg.InfiniteLine(
                pos=valor, angle=0,
                pen=pg.mkPen(color, width=1, style=QtCore.Qt.DotLine),
                label=texto,
                labelOpts={"position": 0.93, "color": color})
            grafico.addItem(linea, ignoreBounds=True)

        grafico_nivel = nuevo_grafico("Nivel de la frecuencia analizada", "dB", 0)
        agregar_curva(grafico_nivel, "theta_i", "θi referencia (umbral)",
                      "#555", 2, QtCore.Qt.DashLine)
        agregar_curva(grafico_nivel, "theta_o", "θo respuesta (nivel real)",
                      "#1f5fbf", 2.5)
        agregar_curva(grafico_nivel, "f", "f medición", "#e08000", 2)

        grafico_error = nuevo_grafico("Señal de error  e = θi − f", "dB", 1)
        agregar_linea(grafico_error, 0, "#999")
        agregar_curva(grafico_error, "e", "e error", "#7b2cbf", 2.5)

        grafico_controlador = nuevo_grafico(
            "Salida del controlador (profundidad del filtro notch)", "dB", 2)
        agregar_linea(grafico_controlador, self.parametros.u_min, ROJO,
                      "−36 dB (límite del filtro)")
        agregar_curva(grafico_controlador, "P", "P = Kc·e", "#5aa9e6", 1.5)
        agregar_curva(grafico_controlador, "I", "I = Ki·∫e", "#d1495b", 1.5)
        agregar_curva(grafico_controlador, "u", "u salida PI (saturada)",
                      "#1b7f3b", 2.5)

        grafico_ganancia = nuevo_grafico(
            "Ganancia de la vuelta y perturbaciones", "dB/vuelta", 3)
        agregar_linea(grafico_ganancia, 0, ROJO, "Γ > 0 ⇒ acople")
        agregar_curva(grafico_ganancia, "gamma", "Γ = Γ0 + d + u", "#222", 2.5)
        agregar_curva(grafico_ganancia, "d", "d perturbación (proceso)",
                      "#f28c28", 2)
        agregar_curva(grafico_ganancia, "n",
                      "n perturbación (medición) [dB]",
                      "#e75480", 1.5, QtCore.Qt.DashLine)
        grafico_ganancia.setLabel("bottom", "tiempo", "s")
        return self.layout_graficos

    # ----------------------------------------------------------- callbacks
    def _cambio_kc(self, nuevo_valor):
        self.parametros.Kc = nuevo_valor

    def _cambio_ki(self, nuevo_valor):
        self.parametros.Ki = nuevo_valor

    def _cambio_tiempo_medicion(self, nuevo_valor):
        self.parametros.Tm = nuevo_valor

    def _restaurar_pi(self):
        configuracion_controlador = self.configuracion["controlador"]
        self.control_kc.fijar(configuracion_controlador["Kc"])
        self.control_ki.fijar(configuracion_controlador["Ki"])

    def _unidades_perturbacion(self):
        tipo = self.selector_tipo_perturbacion.currentData()
        punto = self.selector_punto_perturbacion.currentData()
        if punto == "medicion":
            unidad = "dB" if tipo != "rampa" else "dB/s"
        else:
            unidad = "dB/vuelta" if tipo != "rampa" else "dB/vuelta por s"
        self.etiqueta_amplitud.setText(
            "Pendiente" if tipo == "rampa" else "Amplitud")
        self.campo_amplitud.setSuffix(f" {unidad}")
        self.campo_duracion.setEnabled(tipo != "escalon")

    def _aplicar_perturbacion(self):
        self.simulador.aplicar(
            self.selector_tipo_perturbacion.currentData(),
            self.selector_punto_perturbacion.currentData(),
            self.campo_amplitud.value(),
            self.campo_duracion.value())

    def _alternar(self):
        self.corriendo = not self.corriendo
        if self.corriendo:
            self._reloj = time.perf_counter()
            self.timer.start()
            self.btn_play.setText("⏸ Pausar  [Espacio]")
        else:
            self.timer.stop()
            self.btn_play.setText("▶ Continuar  [Espacio]")

    def _reiniciar(self):
        self.simulador.reiniciar()
        self.buffer.limpiar()
        self.historial.clear()
        self._deuda = 0.0
        self._registrar(np.asarray([self.simulador.muestra()]))
        self._redibujar()

    # ------------------------------------------------------------ bucle
    def _tick(self):
        instante_actual = time.perf_counter()
        tiempo_real = min(instante_actual - self._reloj, 0.1)
        self._reloj = instante_actual
        self._deuda += tiempo_real * self.velocidad
        cantidad_pasos = int(self._deuda / self.parametros.dt)
        if cantidad_pasos > 0:
            self._deuda -= cantidad_pasos * self.parametros.dt
            self._registrar(
                self.simulador.avanzar(cantidad_pasos * self.parametros.dt))
        self._redibujar()

    def _registrar(self, filas):
        if len(filas):
            self.buffer.agregar(filas)
            self.historial.append(filas)
            # conserva como máximo ~10 minutos de historial
            limite_muestras = int(600 / self.parametros.dt_registro)
            while (sum(len(muestras) for muestras in self.historial)
                   > limite_muestras and len(self.historial) > 1):
                self.historial.pop(0)

    def _redibujar(self):
        datos = self.buffer.vista()
        if not len(datos):
            return
        tiempos = datos[:, INDICES_CANALES["t"]]
        tiempo_final = max(tiempos[-1], self.ventana)
        mascara_visible = tiempos >= tiempo_final - self.ventana
        for clave, curva in self.curvas.items():
            curva.setData(
                tiempos[mascara_visible],
                datos[mascara_visible, INDICES_CANALES[clave]])
        self.graficos[0].setXRange(
            tiempo_final - self.ventana, tiempo_final, padding=0)

        simulador = self.simulador
        cantidad_activas = len(simulador.perturbaciones)
        cantidad_fallas = sum(
            1 for perturbacion in simulador.perturbaciones
            if perturbacion.tipo == "escalon")
        self.etiqueta_perturbaciones_activas.setText(
            f"Activas: {cantidad_activas}"
            + (f"  (fallas: {cantidad_fallas})" if cantidad_fallas else ""))
        actuador_saturado = (
            simulador.u <= self.parametros.u_min + 1e-9)
        self.etiqueta_metricas.setText(
            f"t = {simulador.t:.2f} s<br>"
            f"Sobrepico sobre el umbral: "
            f"<b>{max(simulador.m_sobrepico, 0):.2f} dB</b><br>"
            f"Tiempo con θo &gt; θi: "
            f"<b>{simulador.m_t_sobre_umbral:.2f} s</b><br>"
            f"Filtro más profundo: "
            f"<b>{simulador.m_u_min:.2f} dB</b><br>"
            f"Tiempo saturado en −36 dB: "
            f"{simulador.m_t_saturado:.2f} s<br>"
            f"<hr>Ahora: e = {simulador.e:.2f} dB · "
            f"u = {simulador.u:.2f} dB · "
            f"Γ = {simulador.gamma:.2f} dB/vuelta"
            + (f"<br><span style='color:{ROJO}'><b>ACTUADOR SATURADO</b></span>"
               if actuador_saturado else "")
            + (f"<br><span style='color:{ROJO}'><b>ACOPLE: Γ &gt; 0</b></span>"
               if simulador.gamma > 0 else ""))

    # ----------------------------------------------------------- exportar
    def _exportar_csv(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Exportar datos", "simulacion_acople.csv", "CSV (*.csv)")
        if ruta:
            datos = np.vstack(self.historial)
            np.savetxt(ruta, datos, delimiter=",", header=",".join(CANALES),
                       comments="", fmt="%.6g")

    def _guardar_png(self):
        ruta, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Guardar captura", "simulacion_acople.png", "PNG (*.png)")
        if ruta:
            self.grab().save(ruta)
