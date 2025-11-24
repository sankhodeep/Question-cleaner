import os
import time
import json
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Load environment variables from .env file
load_dotenv()

# --- Configuration ---
API_KEYS = [key.strip() for key in os.getenv("GOOGLE_API_KEYS", "").split(',') if key.strip()]
MODEL_NAME = "gemini-2.5-flash"

class AIProcessingError(Exception):
    """Custom exception raised when AI processing fails after trying all keys."""
    pass

def correct_question_with_ai(question_text):
    """
    Sends the question text to the Gemini AI for correction.
    Rotates through API keys on failure.
    """
    if not API_KEYS:
        raise AIProcessingError("[ERROR: No API keys found. Please check your .env file.]")

    try:
        with open("prompt.txt", "r", encoding="utf-8") as f:
            prompt_template = f.read()
    except FileNotFoundError:
        raise AIProcessingError("[ERROR: prompt.txt not found.]")

    # The AI is expecting a JSON object, so we wrap the text
    input_json_str = json.dumps({"text": question_text})
    
    final_prompt = f"{prompt_template}\n\n{input_json_str}"

    max_retries = 4
    total_keys = len(API_KEYS)

    for attempt in range(max_retries):
        # Rotate through keys: attempt 0 uses key 0, attempt 1 uses key 1 (or 0 if len=1), etc.
        key_index = attempt % total_keys
        api_key = API_KEYS[key_index]
        
        try:
            client = genai.Client(api_key=api_key)
            
            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=final_prompt
            )
            
            corrected_text = response.text.strip()
            
            if corrected_text:
                return corrected_text
            else:
                print(f"Warning: AI returned an empty response with key ...{api_key[-4:]}.")
                
        except Exception as e:
            print(f"Error with API key ...{api_key[-4:]} (Attempt {attempt+1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                print("Retrying...")
                time.sleep(1)
            else:
                raise AIProcessingError(f"AI call failed after {max_retries} attempts. Last error: {e}")

    raise AIProcessingError(f"AI call failed after {max_retries} attempts, but no specific exception was caught.")
