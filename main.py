"""Punto de entrada: python main.py [--config otra_config.yaml]"""

import argparse
import sys
from pathlib import Path

import yaml
from PySide6 import QtWidgets

from ui.app import VentanaSimulacion


def main():
    parser = argparse.ArgumentParser(description="Simulación del control de acople FBQ2496")
    parser.add_argument("--config", default=Path(__file__).with_name("config.yaml"))
    argumentos = parser.parse_args()
    with open(argumentos.config, encoding="utf-8") as archivo_configuracion:
        configuracion = yaml.safe_load(archivo_configuracion)

    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    ventana = VentanaSimulacion(configuracion)
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
