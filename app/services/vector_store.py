"""Owner-scoped retrieval for small installations. SQL is the source of truth."""
import math
import re
from heapq import nlargest
from flask import current_app
from sqlalchemy.orm import undefer, joinedload
from app.models import Application, Job
from app.extensions import db
from app.services.embeddings import EmbeddingService


def normalize(values):
    norm = math.hypot(*values)
    return [x / norm for x in values] if norm else []


class VectorStore:
    @staticmethod
    def _rows(owner_id):
        return Application.query.join(Job).filter(Job.posted_by_id == owner_id)

    @classmethod
    def index_application(cls, application):
        if not current_app.config['SEMANTIC_SEARCH']:
            return False
        vector = normalize(EmbeddingService.encode(cls._build_document_text(application)))
        if vector:
            application.embedding = vector
            application.is_indexed = True
        return bool(vector)

    @classmethod
    def get_owner_stats(cls, owner_id):
        return cls._rows(owner_id).count()

    @classmethod
    def reindex_all(cls, owner_id):
        if not current_app.config['SEMANTIC_SEARCH']:
            return 0
        count = 0
        for row in cls._rows(owner_id).yield_per(32):
            count += int(cls.index_application(row))
            if count and count % 32 == 0:
                db.session.flush()
        db.session.commit()
        return count

    @classmethod
    def search(cls, query, owner_id, top_k=5):
        terms = set(re.findall(r'[\w+#]+', query.casefold()))
        vector = []
        if current_app.config['SEMANTIC_SEARCH']:
            try:
                vector = normalize(EmbeddingService.encode(query))
            except Exception:
                current_app.logger.warning('Using keyword search')
        rows = cls._rows(owner_id)
        if db.engine.dialect.name == 'postgresql':
            from sqlalchemy import text
            import json
            # Restrict both candidate sets before ranking, including when the
            # same recruiter belongs to several organizations.
            base = ' FROM applications a JOIN jobs j ON j.id=a.job_id WHERE j.posted_by_id=:owner '
            params = dict(owner=owner_id, q=query, take=max(50, top_k*10))
            doc = "to_tsvector('simple', concat_ws(' ',a.full_name,j.title,a.skills,a.education,a.ai_summary,left(a.resume_text,2000)))"
            params['q'] = ' OR '.join(sorted(terms)[:60])
            ts = "websearch_to_tsquery('simple', :q)"
            ids = set(db.session.execute(text('SELECT a.id' + base +
                f'AND {doc} @@ {ts} ORDER BY ts_rank({doc},{ts}) DESC, a.id LIMIT :take'), params).scalars())
            if vector and len(vector)==384 and db.session.scalar(text(
                    "SELECT EXISTS (SELECT FROM pg_extension WHERE extname='vector')")):
                params['v'] = json.dumps(vector)
                ids.update(db.session.execute(text('SELECT a.id' + base +
                    "AND a.embedding IS NOT NULL AND a.embedding::text <> 'null' "
                    "ORDER BY a.embedding::text::vector(384) <=> CAST(:v AS vector) LIMIT :take"), params).scalars())
            elif vector:
                ids = None
            if ids is not None:
                rows = rows.filter(Application.id.in_(ids))
        rows = rows.options(undefer(Application.embedding),
                                           joinedload(Application.job)).yield_per(64)

        def matches():
            for row in rows:
                document = cls._build_document_text(row)
                words = set(re.findall(r'[\w+#]+', document.casefold()))
                score = len(terms & words) / max(1, len(terms))
                if vector and row.embedding and len(row.embedding) == len(vector):
                    cosine = max(0, min(1, sum(a*b for a, b in zip(vector, row.embedding))))
                    score = cosine + 0.4 * score * (1 - cosine)
                if score > 0:
                    yield dict(document=document, similarity=score, metadata=dict(
                        application_id=row.id, candidate_name=row.full_name,
                        ai_allowed=row.ai_consent_at is not None,
                        candidate_email=row.email, job_title=row.job.title,
                        match_score=row.match_score or 0, status=row.status,
                        experience_years=row.experience_years, skills=row.skills))
        return nlargest(top_k, matches(), key=lambda hit: hit['similarity'])

    @staticmethod
    def _build_document_text(application):
        """Build searchable text representation of an application."""
        parts = [
            f"Candidate: {application.full_name or 'Unknown'}",
            f"Applied for: {application.job.title}",
            f"Experience: {application.experience_years} years",
            f"Skills: {application.skills or 'Not specified'}",
        ]
        
        if application.education:
            parts.append(f"Education: {application.education}")
        
        if application.ai_summary:
            parts.append(f"Summary: {application.ai_summary}")
        
        if application.resume_text:
            # Add first part of raw resume text
            parts.append(f"Resume content: {application.resume_text[:2000]}")
        
        return '\n'.join(parts)
