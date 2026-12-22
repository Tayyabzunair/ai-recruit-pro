"""
Chatbot blueprint - RAG-powered AI assistant for owners.
"""
from flask import render_template, request, jsonify, session, current_app
from flask_login import current_user
from loguru import logger

from app.blueprints.chatbot import chatbot_bp
from app.utils.decorators import owner_required
from app.services.rag_service import RAGService
from app.services.vector_store import VectorStore


@chatbot_bp.route('/')
@owner_required
def chat_page():
    """Render chatbot UI."""
    indexed_count = VectorStore.get_owner_stats(current_user.id)
    session.pop('chat_history', None)
    return render_template('chatbot/chat.html', indexed_count=indexed_count)


@chatbot_bp.route('/query', methods=['POST'])
@owner_required
def query():
    """Process a chatbot query and return AI response."""
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('message'), str):
            return jsonify(error='Invalid message'), 400
        user_message = (data.get('message') or '').strip()
        
        if not user_message:
            return jsonify({'error': 'Empty message'}), 400
        
        if len(user_message) > 500:
            return jsonify({'error': 'Message too long (max 500 chars)'}), 400
        
        history = data.get('history', [])
        if not isinstance(history, list):
            return jsonify(error='Invalid history'), 400
        history = [m for m in history[-4:] if isinstance(m, dict)
                   and m.get('role') in ('assistant', 'user')
                   and isinstance(m.get('content'), str) and len(m['content']) <= 4000]
        result = RAGService.answer_query(user_message, current_user.id, history)

        logger.info(f'Chatbot reply generated for owner {current_user.id}')
        
        return jsonify({
            'reply': result['answer'],
            'sources': result.get('sources', []),
            'query_type': result.get('query_type', 'unknown'),
        })
    
    except Exception as e:
        logger.error(f'Chatbot query failed: {type(e).__name__}', exc_info=True)
        return jsonify({
            'reply': 'Assistant unavailable',
            'sources': [],
        }), 500


@chatbot_bp.route('/reset', methods=['POST'])
@owner_required
def reset():
    """Clear chat history."""
    session.pop('chat_history', None)
    return jsonify({'status': 'ok'})


@chatbot_bp.route('/reindex', methods=['POST'])
@owner_required
def reindex():
    """Reindex all applications (admin tool)."""
    if current_app.config['WORKER_ENABLED']:
        from app.extensions import db
        from app.worker import enqueue
        from app.operations import audit
        if not current_app.config['SEMANTIC_SEARCH']:
            return jsonify(error='Semantic search disabled'), 409
        from app.models import Application
        rows = VectorStore._rows(current_user.id).with_entities(
            Application.id).all()
        for (uid,) in rows:
            enqueue('index', application_id=uid)
        audit('reindex_requested')
        db.session.commit()
        return jsonify(status='queued', indexed=len(rows))
    count = VectorStore.reindex_all(owner_id=current_user.id)
    return jsonify({'status': 'ok', 'indexed': count})
