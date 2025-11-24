import sys
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTextEdit, QPushButton, QLabel, QFileDialog, QMessageBox,
    QLineEdit, QDialog, QDialogButtonBox, QComboBox, QFormLayout,
    QInputDialog
)
from PySide6.QtCore import Qt
import os
import json
import threading
from worker import Worker

class RetryDialog(QDialog):
    """
    Dialog to prompt the user to Retry or Skip.
    """
    def __init__(self, message, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI Processing Error")
        self.setModal(True)
        self.result_choice = "skip" # Default

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(message))

        button_box = QDialogButtonBox()
        retry_btn = button_box.addButton("Retry", QDialogButtonBox.AcceptRole)
        skip_btn = button_box.addButton("Skip", QDialogButtonBox.RejectRole)

        button_box.accepted.connect(self.on_retry)
        button_box.rejected.connect(self.on_skip)

        layout.addWidget(button_box)

    def on_retry(self):
        self.result_choice = "retry"
        self.accept()

    def on_skip(self):
        self.result_choice = "skip"
        self.accept()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QCleaner - Question Rectifier")
        self.setGeometry(100, 100, 800, 750)

        # Config Data
        self.config_file = "qcleaner_configs.json"
        self.configs = {}
        self.load_all_configs()

        # Worker
        self.worker = None
        self.worker_thread = None

        # Central Widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # --- Section 1: Source Selection ---
        source_layout = QHBoxLayout()
        source_layout.addWidget(QLabel("Source Folder:"))
        self.source_path_edit = QLineEdit()
        self.source_path_edit.setPlaceholderText("Select the folder containing 'questions.json'...")
        self.source_path_edit.textChanged.connect(self.scan_for_questions)
        source_layout.addWidget(self.source_path_edit)

        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self.browse_source)
        source_layout.addWidget(browse_btn)
        main_layout.addLayout(source_layout)

        # --- Section 2: Module/Question Info ---
        self.info_label = QLabel("Available Questions: 0")
        self.info_label.setStyleSheet("color: blue; font-weight: bold; margin: 10px 0;")
        main_layout.addWidget(self.info_label)

        # --- Section 3: Main Processing View ---
        processing_view = self._create_processing_view()
        main_layout.addWidget(processing_view)

        # --- Section 5: Config Management ---
        config_layout = QHBoxLayout()
        config_layout.addWidget(QLabel("Config:"))
        self.config_combo = QComboBox()
        self.config_combo.setPlaceholderText("Select a config...")
        self.config_combo.activated.connect(self.load_configuration)
        config_layout.addWidget(self.config_combo)

        self.save_config_btn = QPushButton("Save Config")
        self.save_config_btn.clicked.connect(self.save_configuration)
        config_layout.addWidget(self.save_config_btn)

        self.delete_config_btn = QPushButton("Delete Config")
        self.delete_config_btn.clicked.connect(self.delete_configuration)
        config_layout.addWidget(self.delete_config_btn)
        main_layout.addLayout(config_layout)

        self.populate_config_combo()

        # --- Section 6: Buttons ---
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.start_btn = QPushButton("Start Cleaning")
        self.start_btn.clicked.connect(self.start_processing)
        self.start_btn.setFixedHeight(40)
        self.start_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        btn_layout.addWidget(self.start_btn)

        main_layout.addLayout(btn_layout)
    
    def _create_processing_view(self):
        """Creates the central view with question pools and processing slots."""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(15)

        # --- Question Pool ---
        self.question_pool_label = QLabel("Question Pool: [Q8, Q9, Q10, Q11, Q12, Q13, Q14, Q15...]")
        self.question_pool_label.setAlignment(Qt.AlignCenter)
        self.question_pool_label.setStyleSheet("font-weight: bold; border: 1px solid black; padding: 10px;")
        layout.addWidget(self.question_pool_label)

        # --- Processing Slots ---
        slots_layout = QHBoxLayout()
        slots_layout.setSpacing(20)
        self.processing_slots = []
        for i in range(5):
            slot = self._create_single_slot(i + 1)
            self.processing_slots.append(slot)
            slots_layout.addWidget(slot['frame'])
        layout.addLayout(slots_layout)

        # --- Processed Questions ---
        self.processed_questions_label = QLabel("Processed Questions: [Q1, Q2]")
        self.processed_questions_label.setAlignment(Qt.AlignCenter)
        self.processed_questions_label.setStyleSheet("font-weight: bold; border: 1px solid black; padding: 10px;")
        layout.addWidget(self.processed_questions_label)

        return container

    def _create_single_slot(self, number):
        """Creates one visual slot for processing a question."""
        frame = QWidget()
        frame.setStyleSheet("border: 1px solid #cccccc; border-radius: 5px;")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 10, 10, 10)
        
        # Circle for Question Number
        question_num_label = QLabel("...")
        question_num_label.setAlignment(Qt.AlignCenter)
        question_num_label.setFixedSize(40, 40)
        question_num_label.setStyleSheet(
            "border: 2px solid #4CAF50;"
            "border-radius: 20px;" # height / 2
            "background-color: #f0f0f0;"
            "font-weight: bold;"
            "font-size: 14px;"
        )
        
        # Log Area
        log_area = QTextEdit()
        log_area.setReadOnly(True)
        log_area.setPlaceholderText(f"Logs for Slot {number}...")
        log_area.setStyleSheet("background-color: #2b2b2b; color: #ffffff; font-family: Consolas;")
        
        # Layout Assembly
        layout.addWidget(question_num_label, alignment=Qt.AlignCenter)
        # Simple line separator
        line = QWidget()
        line.setFixedHeight(10)
        line.setStyleSheet("border-top: 1px solid #cccccc; margin: 5px 0;")
        layout.addWidget(line)
        layout.addWidget(log_area)
        
        return {"frame": frame, "num_label": question_num_label, "log_area": log_area}

    # --- UI Logic Methods ---
    def browse_source(self):
        directory = QFileDialog.getExistingDirectory(self, "Select Source Directory", self.source_path_edit.text())
        if directory:
            self.source_path_edit.setText(directory)

    def scan_for_questions(self):
        path = self.source_path_edit.text()
        questions_file = os.path.join(path, 'questions.json')
        
        if not path or not os.path.isdir(path):
            self.info_label.setText("Available Questions: Invalid Path")
            return
        
        if not os.path.exists(questions_file):
            self.info_label.setText("Available Questions: 'questions.json' not found in this folder.")
            return
            
        try:
            with open(questions_file, 'r', encoding='utf-8') as f:
                questions = json.load(f)
            self.info_label.setText(f"Available Questions: {len(questions)}")
        except (json.JSONDecodeError, IOError) as e:
            self.info_label.setText(f"Error reading questions.json: {e}")

    # --- Config Methods (Reused from original project) ---
    def load_all_configs(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    self.configs = json.load(f)
            except (json.JSONDecodeError, IOError):
                self.configs = {}

    def save_all_configs(self):
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.configs, f, indent=4)
        except IOError as e:
            QMessageBox.critical(self, "Error", f"Could not save configs to file: {e}")

    def populate_config_combo(self):
        self.config_combo.clear()
        self.config_combo.addItem("Select a config...")
        self.config_combo.addItems(sorted(self.configs.keys()))

    def save_configuration(self):
        config_name, ok = QInputDialog.getText(self, "Save Configuration", "Enter a name for this configuration:")
        if ok and config_name:
            self.configs[config_name] = {
                "source_path": self.source_path_edit.text(),
            }
            self.save_all_configs()
            self.populate_config_combo()
            self.config_combo.setCurrentText(config_name)
            QMessageBox.information(self, "Success", f"Configuration '{config_name}' saved.")

    def load_configuration(self):
        config_name = self.config_combo.currentText()
        if config_name and config_name != "Select a config...":
            config_data = self.configs.get(config_name)
            if config_data:
                self.source_path_edit.setText(config_data.get("source_path", ""))

    def delete_configuration(self):
        config_name = self.config_combo.currentText()
        if config_name and config_name != "Select a config...":
            reply = QMessageBox.question(self, "Delete Configuration",
                                       f"Are you sure you want to delete '{config_name}'?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.Yes:
                if config_name in self.configs:
                    del self.configs[config_name]
                    self.save_all_configs()
                    self.populate_config_combo()
                    QMessageBox.information(self, "Success", f"Configuration '{config_name}' deleted.")

    # --- Worker Methods ---
    def start_processing(self):
        source_path = self.source_path_edit.text()
        questions_file = os.path.join(source_path, 'questions.json')

        if not source_path or not os.path.isdir(source_path) or not os.path.exists(questions_file):
            QMessageBox.warning(self, "Input Error", "Please select a valid folder containing 'questions.json'.")
            return

        # UI State
        self.start_btn.setEnabled(False)
        self.source_path_edit.setEnabled(False)
        
        # Setup and run worker
        self.worker = Worker(questions_file)
        self.worker_thread = threading.Thread(target=self.worker.run, daemon=True)

        # Connect signals
        self.worker.signals.progress.connect(self.update_log)
        self.worker.signals.question_started.connect(self.on_question_started)
        self.worker.signals.question_finished.connect(self.on_question_finished)
        self.worker.signals.update_ui.connect(self.update_ui_lists)
        self.worker.signals.request_retry.connect(self.show_retry_dialog)
        self.worker.signals.finished.connect(self.on_process_finished)

        self.worker_thread.start()

    def show_retry_dialog(self, message, retry_event):
        dialog = RetryDialog(message, self)
        if dialog.exec() == QDialog.Accepted and dialog.result_choice == "retry":
            self.worker.user_retry_decision = "retry"
        else:
            self.worker.user_retry_decision = "skip"
        retry_event.set()

    def update_log(self, thread_id, message):
        """Updates the log area for a specific processing slot."""
        if 0 <= thread_id < len(self.processing_slots):
            slot = self.processing_slots[thread_id]
            slot['log_area'].append(message)
            # Auto-scroll
            scrollbar = slot['log_area'].verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def on_question_started(self, thread_id, question_number):
        if 0 <= thread_id < len(self.processing_slots):
            slot = self.processing_slots[thread_id]
            slot['num_label'].setText(f"Q{question_number}")
            slot['log_area'].clear()

    def on_question_finished(self, thread_id, question_number):
        if 0 <= thread_id < len(self.processing_slots):
            slot = self.processing_slots[thread_id]
            slot['num_label'].setText("...") # Reset for the next one
            
    def update_ui_lists(self, remaining_pool, processed_list):
        # Keep it brief if the list is too long
        pool_str = ', '.join(map(str, remaining_pool[:20]))
        if len(remaining_pool) > 20:
            pool_str += "..."
        self.question_pool_label.setText(f"Question Pool: [{pool_str}]")

        processed_str = ', '.join(map(str, processed_list[-20:])) # Show last 20
        if len(processed_list) > 20:
            processed_str = "..." + processed_str
        self.processed_questions_label.setText(f"Processed Questions: [{processed_str}]")

    def on_process_finished(self):
        self.start_btn.setEnabled(True)
        self.source_path_edit.setEnabled(True)
        QMessageBox.information(self, "Done", "Processing finished!")

    def closeEvent(self, event):
        if self.worker:
            self.worker.stop()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())