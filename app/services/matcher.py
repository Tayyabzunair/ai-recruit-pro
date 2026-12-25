"""Deterministic, normalized skill coverage."""
import re


class SkillMatcher:
    """Smart skill matching between candidate and job."""
    
    # Common skill synonyms / variations
    SYNONYMS = {
        'js': 'javascript',
        'ts': 'typescript',
        'py': 'python',
        'reactjs': 'react',
        'react.js': 'react',
        'nodejs': 'node',
        'node.js': 'node',
        'nextjs': 'next',
        'next.js': 'next',
        'ml': 'machine learning',
        'ai': 'artificial intelligence',
        'dl': 'deep learning',
        'nlp': 'natural language processing',
        'db': 'database',
        'postgres': 'postgresql',
        'mongo': 'mongodb',
        'k8s': 'kubernetes',
        'gcp': 'google cloud',
        'aws cloud': 'aws',
        'rest api': 'rest',
        'restful': 'rest',
        'css3': 'css',
        'html5': 'html',
    }
    
    @classmethod
    def normalize_skill(cls, skill):
        """Normalize a single skill - lowercase, strip, expand synonyms."""
        skill = skill.lower().strip()
        skill = re.sub(r'[^\w\s+#.]', '', skill)  # Keep alphanumeric, +, #, .
        skill = ' '.join(skill.split())  # Normalize whitespace
        return cls.SYNONYMS.get(skill, skill)
    
    @classmethod
    def parse_skills(cls, skills_str):
        """Parse comma/semicolon-separated skills into normalized set."""
        if not skills_str:
            return set()
        
        # Split on common separators
        raw_skills = re.split(r'[,;|\n/]', str(skills_str))
        normalized = set()
        for s in raw_skills:
            s = cls.normalize_skill(s)
            if s:
                normalized.add(s)
        return normalized
    
    @classmethod
    def calculate_match(cls, candidate_skills, job_skills):
        required = cls.parse_skills(job_skills)
        provided = cls.parse_skills(candidate_skills)
        return round(100 * len(provided & required) / len(required), 1) if required else 0.0

    @classmethod
    def get_matched_skills(cls, candidate_skills, job_skills):
        """Return list of matched and missing skills."""
        c_skills = cls.parse_skills(candidate_skills)
        j_skills = cls.parse_skills(job_skills)
        
        matched = sorted(c_skills.intersection(j_skills))
        missing = sorted(j_skills - c_skills)
        extra = sorted(c_skills - j_skills)
        
        return {
            'matched': matched,
            'missing': missing,
            'extra': extra[:10],  # Limit to 10
        }
