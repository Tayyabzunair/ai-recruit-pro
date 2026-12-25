"""
Gemini AI service wrapper.
"""
import json
import requests
from flask import current_app
from loguru import logger


class AIService:
    """Wrapper for Gemini AI interactions."""
    
    @classmethod
    def generate(cls, prompt, json_mode=False, fallback=None):
        key = current_app.config['GENAI_API_KEY']
        if key:
            model = current_app.config['GEMINI_MODEL']
            try:
                response = requests.post(
                    f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                    headers={'x-goog-api-key': key}, timeout=(4, 35), allow_redirects=False,
                    json={'contents': [{'parts': [{'text': prompt}]}],
                          'generationConfig': {'temperature': 0.2, 'maxOutputTokens': 4096,
                              'responseMimeType': 'application/json' if json_mode else 'text/plain'}})
                response.raise_for_status()
                text = response.json()['candidates'][0]['content']['parts'][0]['text'].strip()
                return cls._extract_json(text) if json_mode else text
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError):
                logger.warning('AI response unavailable')
        return {} if json_mode else (fallback or 'AI service unavailable. You can still review candidate records.')

    @staticmethod
    def _extract_json(text):
        """Extract JSON from text, handling markdown code blocks."""
        try:
            # Remove markdown code fences
            text = text.replace('```json', '').replace('```', '').strip()
            
            # Try to find JSON object
            start = text.find('{')
            end = text.rfind('}')
            if start != -1 and end != -1:
                text = text[start:end + 1]
            
            return json.loads(text)
        except (json.JSONDecodeError, ValueError) as e:
            logger.warning('Invalid model JSON')
            return {}
