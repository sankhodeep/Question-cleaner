import os
import time
import json
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QObject, Signal
import ai_helper

class WorkerSignals(QObject):
    """
    Defines the signals available from a running worker thread.
    """
    finished = Signal()
    progress = Signal(int, str)  # thread_id, message
    question_started = Signal(int, int) # thread_id, question_number
    question_finished = Signal(int, int) # thread_id, question_number
    update_ui = Signal(list, list) # remaining_pool, processed_list
    request_retry = Signal(str, object) # message, event
    module_started = Signal(str) # module_name

class Worker(QObject):
    """
    Worker thread for processing questions concurrently.
    """
    def __init__(self, repo_path, module_numbers):
        super().__init__()
        self.repo_path = repo_path
        self.module_numbers = module_numbers
        self.signals = WorkerSignals()
        self.is_running = True
        self.questions_data = []
        self.question_queue = queue.Queue()
        self.processed_questions = []
        self.file_lock = threading.Lock()
        self.user_retry_decision = "skip" # Default

    def scan_modules(self):
        """
        Scans the repo path for output directories and calculates gaps.
        Returns a tuple: (list_of_valid_paths, display_string)
        """
        existing_modules = []

        if not os.path.exists(self.repo_path):
            return [], "Repository path does not exist."

        # Find all output_X directories
        for item in os.listdir(self.repo_path):
            if item.startswith("output_") and os.path.isdir(os.path.join(self.repo_path, item)):
                try:
                    num = int(item.split('_')[-1])
                    existing_modules.append(num)
                except ValueError:
                    continue

        existing_modules.sort()

        if not existing_modules:
            return [], "No 'output_X' modules found in this directory."

        # Calculate gaps
        min_mod = existing_modules[0]
        max_mod = existing_modules[-1]
        all_in_range = set(range(min_mod, max_mod + 1))
        existing_set = set(existing_modules)
        missing_set = all_in_range - existing_set
        missing_modules = sorted(list(missing_set))

        # Format the display string
        display_str = f"Available: {min_mod}-{max_mod}"
        if missing_modules:
            # Group missing modules for cleaner display (e.g., "56, 57, 60-64")
            missing_str_parts = []
            if missing_modules:
                start = missing_modules[0]
                prev = start
                for num in missing_modules[1:]:
                    if num == prev + 1:
                        prev = num
                    else:
                        if start == prev:
                            missing_str_parts.append(str(start))
                        else:
                            missing_str_parts.append(f"{start}-{prev}")
                        start = num
                        prev = num
                # Handle last group
                if start == prev:
                    missing_str_parts.append(str(start))
                else:
                    missing_str_parts.append(f"{start}-{prev}")

            display_str += f", excluding {', '.join(missing_str_parts)}"
        else:
            display_str += " (Complete)"

        return existing_modules, display_str

    def run(self):
        """Main execution loop for the worker."""
        for module_number in self.module_numbers:
            if not self.is_running:
                break

            module_name = f"output_{module_number}"
            module_path = os.path.join(self.repo_path, module_name)
            questions_file_path = os.path.join(module_path, 'questions.json')

            self.signals.module_started.emit(module_name)

            if not os.path.exists(questions_file_path):
                # Using thread_id 0 for module-level messages
                self.signals.progress.emit(0, f"Skipping module {module_name}: 'questions.json' not found.")
                continue

            try:
                with open(questions_file_path, 'r', encoding='utf-8') as f:
                    self.questions_data = json.load(f)

                # Clear and repopulate the queue for the new module
                self.question_queue = queue.Queue()
                for index, question in enumerate(self.questions_data):
                    self.question_queue.put((index, question))

                self.processed_questions = []
                initial_pool = [q.get('question_number', i+1) for i, q in enumerate(self.questions_data)]
                self.signals.update_ui.emit(initial_pool, [])

                with ThreadPoolExecutor(max_workers=5) as executor:
                    # Each module's questions are processed concurrently
                    futures = [executor.submit(self._process_queue, i, questions_file_path) for i in range(5)]
                    for future in futures:
                        future.result() # Wait for all threads to complete for this module

            except (IOError, json.JSONDecodeError) as e:
                self.signals.progress.emit(0, f"Error processing module {module_name}: {e}")
                continue
        
        self.signals.progress.emit(0, "All selected modules processed. Finalizing...")
        self.signals.finished.emit()

    def _process_queue(self, thread_id, questions_file_path):
        """The target function for each thread in the pool."""
        while not self.question_queue.empty() and self.is_running:
            try:
                index, question = self.question_queue.get_nowait()
            except queue.Empty:
                break # Queue is empty

            q_num = question.get("question_number", index + 1)
            self.signals.question_started.emit(thread_id, q_num)
            self.signals.progress.emit(thread_id, f"Processing Q{q_num}...")

            try:
                # This whole block is now a loop to handle retries
                while self.is_running:
                    try:
                        original_text = question.get('text', '')
                        corrected_text = ai_helper.correct_question_with_ai(original_text)
                        
                        self.signals.progress.emit(thread_id, f"Q{q_num}: Correction received.")
                        self.questions_data[index]['text'] = corrected_text
                        
                        # Break the loop on success
                        break
                    
                    except ai_helper.AIProcessingError as e:
                        self.signals.progress.emit(thread_id, f"Error processing Q{q_num}: {e}")
                        
                        retry_event = threading.Event()
                        self.signals.request_retry.emit(f"Failed to process Q{q_num}.\n\nError: {e}", retry_event)
                        retry_event.wait() # Wait for user input from the dialog

                        if self.user_retry_decision == "skip":
                            self.signals.progress.emit(thread_id, f"User skipped Q{q_num}.")
                            corrected_text = None # Mark as failed
                            break # Exit the retry loop
                        else: # User chose retry
                            self.signals.progress.emit(thread_id, f"User chose to retry Q{q_num}.")
                            continue # Go to the top of the while loop

                # Only write to file if the operation was successful
                if corrected_text:
                    with self.file_lock:
                        with open(questions_file_path, 'w', encoding='utf-8') as f:
                            json.dump(self.questions_data, f, indent=2)
                    self.signals.progress.emit(thread_id, f"Q{q_num}: File updated.")
                    self.processed_questions.append(q_num)

            except Exception as e:
                 self.signals.progress.emit(thread_id, f"A critical error occurred with Q{q_num}: {e}")

            # Update UI
            remaining_pool = [q['question_number'] for q in self.questions_data if q['question_number'] not in self.processed_questions]
            self.signals.update_ui.emit(remaining_pool, self.processed_questions)
            self.signals.question_finished.emit(thread_id, q_num)

    def stop(self):
        self.is_running = False