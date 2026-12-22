const log = document.getElementById('chat-messages');
const start = log.querySelector('.starters');
const composer = document.querySelector('.compose');
const input = composer.querySelector('input');
const sendButton = composer.querySelector('button');
const clearButton = document.getElementById('clear-chat');
const reindex = document.getElementById('reindex');
const historyItems = [];
let busy = false;

async function post(path, body) {
    const response = await fetch('/chat/' + path, {
        method: 'POST',
        headers: {'X-CSRFToken': composer.dataset.token, 'Content-Type': 'application/json'},
        body: JSON.stringify(body)
    });
    if (!response.ok) throw new Error('Request failed');
    return response.json();
}

function append(role, content, sources = []) {
    const block = document.createElement('div');
    block.className = 'message ' + role;
    const label = document.createElement('strong');
    label.textContent = role === 'user' ? 'You' : 'Assistant';
    const message = document.createElement('p');
    message.textContent = content;
    block.append(label, message);
    for (const source of sources) {
        if (!Number.isInteger(source.id)) continue;
        const link = document.createElement('a');
        link.className = 'inline-link';
        link.href = '/owner/candidates/' + source.id;
        link.textContent = source.name + ' · ' + source.job + ' →';
        block.append(link);
    }
    log.append(block);
    log.scrollTop = log.scrollHeight;
    return block;
}

function update() {
    sendButton.disabled = busy || !input.value.trim();
    clearButton.disabled = busy || !historyItems.length;
}

async function send(message) {
    if (busy || !message) return;
    busy = true;
    input.value = '';
    update();
    start.hidden = true;
    append('user', message);
    const pending = append('assistant', 'Checking applications…');
    let reply;
    try {
        reply = await post('query', {message, history: []});
    } catch {
        reply = {reply: 'Could not complete the request. Refresh the page or try later.'};
    }
    pending.remove();
    append('assistant', reply.reply, reply.sources);
    historyItems.push({role:'user', content:message}, {role:'assistant', content:reply.reply});
    busy = false;
    update();
}
composer.addEventListener('submit', event => {
    event.preventDefault();
    send(input.value.trim());
});
input.addEventListener('input', update);
start.querySelectorAll('button').forEach(button => button.addEventListener('click', () => send(button.textContent)));
clearButton.addEventListener('click', () => {
    historyItems.length = 0;
    log.replaceChildren(start);
    start.hidden = false;
    update();
});
reindex?.addEventListener('click', async () => {
    reindex.disabled = true;
    try {
        const result = await post('reindex', {});
        alert((result.status === 'queued' ? 'Queued for indexing: ' : 'Indexed: ') + result.indexed);
    } catch {
        alert('Reindexing unavailable');
    } finally {
        reindex.disabled = false;
    }
});
update();
