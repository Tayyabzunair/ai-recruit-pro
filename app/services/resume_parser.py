"""
Resume parsing service using PyMuPDF + Gemini AI.
"""
import pymupdf as fitz
from loguru import logger
from app.services.ai_service import AIService


class ResumeParser:
    """Extract structured data from resume PDFs."""
    
    @staticmethod
    def extract_text(pdf_path):
        """
        Extract raw text from PDF using PyMuPDF (faster + more accurate than PyPDF2).
        """
        try:
            with fitz.open(stream=pdf_path, filetype='pdf') as doc:
                if not doc.is_pdf or doc.needs_pass or not 1 <= len(doc) <= 30:
                    raise ValueError()
                text = ' '.join(page.get_text()[:10000] for page in doc)
            # Clean up
            text = ' '.join(text.split())  # Normalize whitespace
            logger.info(f'Extracted {len(text)} chars from PDF')
            return text
        except Exception as e:
            logger.error(f'PDF extraction failed: {type(e).__name__}')
            return ''
    
    @staticmethod
    def parse_with_ai(text):
        """
        Use Gemini to extract structured fields from resume text.
        """
        if not text or len(text) < 50:
            return ResumeParser._empty_data()
        
        # Truncate for API limits
        text_sample = text[:5000]
        
        prompt = f"""You are a professional resume parser. Extract information from this resume and return ONLY a valid JSON object (no markdown, no explanation).

Required JSON structure:
{{
    "full_name": "candidate's full name",
    "email": "email address",
    "phone": "phone number with country code if available",
    "skills": "comma-separated technical skills only (e.g., Python, React, AWS, SQL)",
    "experience_years": 0.0,
    "education": "highest degree and institution",
    "summary": "2-3 sentence professional summary"
}}

Rules:
- If any field is not found, use "Not Found" for strings, 0.0 for experience_years
- For skills, extract ONLY technical/professional skills, separated by commas
- experience_years should be a number (e.g., 2.5 for 2 years 6 months)
- summary should be concise and professional

Resume Text:
{text_sample}

Return ONLY the JSON object:"""
        
        result = AIService.generate(prompt, json_mode=True)
        
        if not result:
            return ResumeParser._empty_data()
        
        # Ensure all required keys exist
        return {
            'full_name': result.get('full_name', 'Not Found'),
            'email': result.get('email', 'Not Found'),
            'phone': result.get('phone', 'Not Found'),
            'skills': result.get('skills', ''),
            'experience_years': float(result.get('experience_years', 0) or 0),
            'education': result.get('education', 'Not Found'),
            'summary': result.get('summary', ''),
        }
    
    @staticmethod
    def _empty_data():
        return {
            'full_name': '',
            'email': '',
            'phone': '',
            'skills': '',
            'experience_years': 0.0,
            'education': '',
            'summary': '',
        }
    
    @classmethod
    def parse(cls, pdf_path):
        """Full parsing pipeline: PDF → text → AI → structured data."""
        text = cls.extract_text(pdf_path)
        if not text:
            raise ValueError('Invalid PDF')
        
        return cls.structured(text), text

    @classmethod
    def structured(cls, text):
        try:
            data = cls.parse_with_ai(text)
            for key, value in data.items():
                if key != 'experience_years' and not isinstance(value, str):
                    data[key] = ''
        except (ValueError, TypeError, AttributeError):
            data = cls._empty_data()
        return data


def filter_upload(raw):
    """Pass no environment credentials, DB handles or original filesystem path."""
    import subprocess
    import sys
    import tempfile
    from pathlib import Path
    worker = Path(__file__).resolve().parents[1] / 'pdf_filter.py'
    try:
        with tempfile.TemporaryDirectory() as folder:
            output = subprocess.run([sys.executable, '-I', str(worker)],
                input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, cwd=folder, env={}, timeout=18).stdout
        size = int.from_bytes(output[:4], 'big')
        if not 0 < size <= 40000 or output[4+size:9+size] != b'%PDF-':
            raise ValueError('Invalid output')
        return output[4:4+size].decode(), output[4+size:]
    except subprocess.SubprocessError as exc:
        raise ValueError('PDF rejected') from exc
