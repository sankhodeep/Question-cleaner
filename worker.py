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

class Worker(QObject):
    """
    Worker thread for processing questions concurrently.
    """
    def __init__(self, questions_file_path):
        super().__init__()
        self.questions_file_path = questions_file_path
        self.signals = WorkerSignals()
        self.is_running = True
        self.questions_data = []
        self.question_queue = queue.Queue()
        self.processed_questions = []
        self.file_lock = threading.Lock()
        self.user_retry_decision = "skip" # Default

    def _load_questions(self):
        """Loads questions from the source file."""
        try:
            with open(self.questions_file_path, 'r', encoding='utf-8') as f:
                self.questions_data = json.load(f)
            # Put questions into the queue with their original index
            for index, question in enumerate(self.questions_data):
                self.question_queue.put((index, question))
            return True
        except (IOError, json.JSONDecodeError) as e:
            # We need a signal for critical errors
            print(f"Failed to load questions: {e}")
            return False

    def run(self):
        """Main execution loop for the worker."""
        if not self._load_questions():
            self.signals.finished.emit()
            return

        initial_pool = [q['question_number'] for q in self.questions_data]
        self.signals.update_ui.emit(initial_pool, [])

        with ThreadPoolExecutor(max_workers=5) as executor:
            # Submit worker threads
            for i in range(5):
                if not self.is_running: break
                executor.submit(self._process_queue, i)
        
        # This part is reached after all threads are done
        self.signals.progress.emit(0, "All questions processed. Finalizing...")
        self.signals.finished.emit()

    def _process_queue(self, thread_id):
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
                        with open(self.questions_file_path, 'w', encoding='utf-8') as f:
                            json.dump(self.questions_data, f, indent=2)
                    self.signals.progress.emit(thread_id, f"Q{q_num}: File updated.")
                    self.processed_questions.append(q_num)

            except Exception as e:
                 self.signals.progress.emit(thread_id, f"A critical error occurred with Q{q_num}: {e}")

            # Update UI
            remaining_pool = [q['question_number'] for i, q in self.questions_data if q['question_number'] not in self.processed_questions]
            self.signals.update_ui.emit(remaining_pool, self.processed_questions)
            self.signals.question_finished.emit(thread_id, q_num)

    def stop(self):
        self.is_running = False