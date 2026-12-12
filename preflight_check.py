import os
import re

from qgis.PyQt.QtGui import QColor, QBrush, QIcon
from qgis.PyQt.QtXml import QDomDocument
from qgis.PyQt.QtWidgets import (
    QAction,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QHeaderView,
    QMessageBox,
    QFileDialog,
)
from qgis.core import (
    QgsProject,
    QgsApplication,
    QgsVectorLayer,
    QgsVectorFileWriter,
)


class PreFlightDialog(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self._secret_buffer = ""
        self._easter_egg_unlocked = False
        self.setWindowTitle("Pre-Flight Check - Controllo Progetto")
        self.resize(840, 480)
        self._setup_ui()
        self.run_checks()

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # Riepilogo stato generale del progetto
        self.project_status_label = QLabel()
        self.project_status_label.setWordWrap(True)
        self.project_status_label.setStyleSheet(
            "padding: 8px; border: 1px solid #888; border-radius: 4px;"
        )
        layout.addWidget(self.project_status_label)

        # Tabella diagnostica dei layer
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Nome Layer", "Provider", "SR (EPSG)", "Esito Controllo"]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        # Barra dei pulsanti
        btn_layout = QHBoxLayout()

        self.btn_refresh = QPushButton("Aggiorna")
        self.btn_refresh.clicked.connect(self.run_checks)
        btn_layout.addWidget(self.btn_refresh)

        self.btn_export_memory = QPushButton("Salva layer in memoria (.gpkg)")
        self.btn_export_memory.clicked.connect(self.export_memory_layers)
        btn_layout.addWidget(self.btn_export_memory)

        self.btn_clean_invalid = QPushButton("Rimuovi non validi")
        self.btn_clean_invalid.clicked.connect(self.remove_invalid_layers)
        btn_layout.addWidget(self.btn_clean_invalid)

        self.btn_rel_paths = QPushButton("Percorsi relativi")
        self.btn_rel_paths.clicked.connect(self.enable_relative_paths)
        btn_layout.addWidget(self.btn_rel_paths)

        btn_layout.addStretch()

        self.btn_close = QPushButton("Chiudi")
        self.btn_close.clicked.connect(self.close)
        btn_layout.addWidget(self.btn_close)

        layout.addLayout(btn_layout)

    def keyPressEvent(self, event):
        """Intercetta la digitazione segreta 'pluginussi' a finestra aperta."""
        char = event.text().lower()
        if char and char.isalpha():
            self._secret_buffer = (self._secret_buffer + char)[-15:]
            if "pluginussi" in self._secret_buffer:
                self._secret_buffer = ""
                self._trigger_pluginussi()
        super().keyPressEvent(event)

    def _trigger_pluginussi(self):
        self._easter_egg_unlocked = True
        self.setWindowTitle("Pre-Flight Check — MODALITÀ PLUGINUSSI (by Matteo Mussillon)")
        self.project_status_label.setStyleSheet(
            "padding: 8px; border: 2px solid #f59e0b; border-radius: 6px; "
            "background-color: rgba(245, 158, 11, 0.15);"
        )
        self.run_checks()
        QMessageBox.information(
            self,
            "Easter Egg Sbloccato!",
            "MODALITÀ PLUGINUSSI ATTIVATA!\n\n"
            "Progetto certificato a prova di errore.\n"
            "Sviluppato da Matteo Mussillon.",
        )

    def run_checks(self):
        project = QgsProject.instance()
        layers = list(project.mapLayers().values())

        # 1. Controllo impostazioni globali del progetto
        proj_file = project.fileName()
        proj_info = proj_file if proj_file else "Progetto non ancora salvato su disco"

        is_absolute, _ = project.readBoolEntry("Paths", "/Absolute", False)
        paths_info = (
            "ATTENZIONE: Percorsi assoluti attivi"
            if is_absolute
            else "OK: Percorsi relativi attivi"
        )

        # 2. Controllo dei singoli layer
        self.table.setRowCount(0)
        invalid_count = 0
        memory_count = 0

        for row_idx, layer in enumerate(layers):
            self.table.insertRow(row_idx)
            name = layer.name()
            provider = layer.providerType()
            crs_id = layer.crs().authid() if layer.crs().isValid() else "Nessun SR"

            if not layer.isValid():
                status = "ERRORE: Layer non valido (sorgente mancante o corrotta)"
                bg_color = QColor(255, 205, 210)
                invalid_count += 1
            elif provider == "memory":
                status = "ATTENZIONE: Layer temporaneo in memoria (andrà perso)"
                bg_color = QColor(255, 243, 205)
                memory_count += 1
            elif not layer.crs().isValid():
                status = "ATTENZIONE: Sistema di riferimento non definito"
                bg_color = QColor(255, 243, 205)
            else:
                status = "OK"
                bg_color = QColor(212, 237, 218)

            row_values = [name, provider, crs_id, status]
            for col_idx, val in enumerate(row_values):
                item = QTableWidgetItem(val)
                item.setBackground(QBrush(bg_color))
                item.setForeground(QBrush(QColor(25, 25, 25)))
                self.table.setItem(row_idx, col_idx, item)

        badge = " | <b>[PLUGINUSSI EDITION]</b>" if self._easter_egg_unlocked else ""
        self.project_status_label.setText(
            f"<b>File progetto:</b> {proj_info}<br>"
            f"<b>Modalità percorsi:</b> {paths_info}<br>"
            f"<b>Riepilogo layer ({len(layers)} totali):</b> "
            f"{invalid_count} non validi | {memory_count} temporanei in memoria{badge}"
        )

    def _sanitize_gpkg_layer_name(self, name, used_names):
        """Genera un nome tabella valido e univoco per il GeoPackage."""
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", name.strip())
        if not clean or clean[0].isdigit():
            clean = f"layer_{clean}"

        base_name = clean
        counter = 1
        while clean.lower() in used_names:
            clean = f"{base_name}_{counter}"
            counter += 1

        used_names.add(clean.lower())
        return clean

    def export_memory_layers(self):
        project = QgsProject.instance()
        memory_layers = [
            layer
            for layer in project.mapLayers().values()
            if isinstance(layer, QgsVectorLayer)
            and layer.isValid()
            and layer.providerType() == "memory"
        ]

        if not memory_layers:
            QMessageBox.information(
                self,
                "Pre-Flight Check",
                "Nessun layer temporaneo in memoria da salvare.",
            )
            return

        default_dir = (
            os.path.dirname(project.fileName())
            if project.fileName()
            else os.path.expanduser("~")
        )
        default_path = os.path.join(default_dir, "layer_temporanei.gpkg")

        gpkg_path, _ = QFileDialog.getSaveFileName(
            self,
            "Salva tutti i layer in memoria in un GeoPackage",
            default_path,
            "GeoPackage (*.gpkg)",
        )
        if not gpkg_path:
            return

        if not gpkg_path.lower().endswith(".gpkg"):
            gpkg_path += ".gpkg"

        if os.path.exists(gpkg_path):
            try:
                os.remove(gpkg_path)
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    "Errore",
                    f"Impossibile sovrascrivere il file esistente:\n{exc}",
                )
                return

        root = project.layerTreeRoot()
        used_names = set()
        converted_count = 0
        errors = []

        for old_layer in memory_layers:
            original_name = old_layer.name()
            gpkg_layer_name = self._sanitize_gpkg_layer_name(original_name, used_names)

            options = QgsVectorFileWriter.SaveVectorOptions()
            options.driverName = "GPKG"
            options.layerName = gpkg_layer_name
            options.fileEncoding = "UTF-8"
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer

            err_code, err_msg, _, _ = QgsVectorFileWriter.writeAsVectorFormatV3(
                old_layer, gpkg_path, project.transformContext(), options
            )

            if err_code != QgsVectorFileWriter.NoError:
                errors.append(f"{original_name}: {err_msg}")
                continue

            uri = f"{gpkg_path}|layername={gpkg_layer_name}"
            new_layer = QgsVectorLayer(uri, original_name, "ogr")
            if not new_layer.isValid():
                errors.append(f"{original_name}: salvato ma non ricaricabile dal GPKG")
                continue

            style_doc = QDomDocument()
            old_layer.exportNamedStyle(style_doc)
            new_layer.importNamedStyle(style_doc)

            tree_layer = root.findLayer(old_layer.id())
            parent_node = tree_layer.parent() if tree_layer else root
            insert_idx = (
                parent_node.children().index(tree_layer) if tree_layer else 0
            )
            was_visible = (
                tree_layer.itemVisibilityChecked() if tree_layer else True
            )

            project.addMapLayer(new_layer, False)
            new_tree_layer = parent_node.insertLayer(insert_idx, new_layer)
            if new_tree_layer:
                new_tree_layer.setItemVisibilityChecked(was_visible)

            project.removeMapLayer(old_layer.id())
            converted_count += 1

        self.run_checks()

        if errors:
            QMessageBox.warning(
                self,
                "Salvataggio completato con errori",
                f"Convertiti {converted_count} layer su {len(memory_layers)}.\n\n"
                "Errori riscontrati:\n- " + "\n- ".join(errors),
            )
        else:
            QMessageBox.information(
                self,
                "Pre-Flight Check",
                f"Salvati e sostituiti {converted_count} layer in:\n{gpkg_path}",
            )

    def remove_invalid_layers(self):
        project = QgsProject.instance()
        invalid_ids = [
            layer_id
            for layer_id, layer in project.mapLayers().items()
            if not layer.isValid()
        ]

        if not invalid_ids:
            QMessageBox.information(
                self, "Pre-Flight Check", "Nessun layer non valido da rimuovere."
            )
            return

        project.removeMapLayers(invalid_ids)
        self.run_checks()
        QMessageBox.information(
            self,
            "Pre-Flight Check",
            f"Rimossi {len(invalid_ids)} layer non validi dal progetto.",
        )

    def enable_relative_paths(self):
        project = QgsProject.instance()
        project.writeEntry("Paths", "/Absolute", False)
        self.run_checks()
        QMessageBox.information(
            self,
            "Pre-Flight Check",
            "Il progetto è ora configurato per salvare percorsi relativi. "
            "Ricorda di salvare il file di progetto.",
        )


class PreFlightCheckPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_menu = "&Pre-Flight Check"
        self.action = None
        self.dialog = None

    def _get_plugin_icon(self):
        plugin_dir = os.path.dirname(__file__)
        for filename in ("icon.png", "icon.svg"):
            icon_path = os.path.join(plugin_dir, filename)
            if os.path.exists(icon_path):
                return QIcon(icon_path)
        return QgsApplication.getThemeIcon("/mIconInfo.svg")

    def initGui(self):
        icon = self._get_plugin_icon()
        self.action = QAction(icon, "Pre-Flight Check Progetto", self.iface.mainWindow())
        self.action.triggered.connect(self.run)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.plugin_menu, self.action)

    def unload(self):
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None
        if self.action is not None:
            self.iface.removePluginMenu(self.plugin_menu, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

    def run(self):
        if self.dialog is None:
            self.dialog = PreFlightDialog(self.iface, self.iface.mainWindow())
        else:
            self.dialog.run_checks()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()