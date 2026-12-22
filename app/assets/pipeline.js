const board = document.getElementById('board');
const jump = document.getElementById('jump-stage');
const lanes = Array.from(board.querySelectorAll('.lane'));
const editor = document.getElementById('editor');
function goToLane(lane) {
    if (!lane) return;
    board.scrollLeft = lane.offsetLeft - lanes[0].offsetLeft;
    jump.value = lane.dataset.stage;
}
jump.addEventListener('change', () => goToLane(lanes[jump.selectedIndex]));
document.querySelectorAll('[data-step]').forEach(button => {
    button.addEventListener('click', () => {
        board.scrollBy({left: Number(button.dataset.step) * (lanes[1].offsetLeft - lanes[0].offsetLeft)});
    });
});
board.addEventListener('scroll', () => {
    const spacing = lanes[1].offsetLeft - lanes[0].offsetLeft;
    const max = board.scrollWidth - board.clientWidth;
    jump.selectedIndex = max > 0 && board.scrollLeft >= max - 2
        ? lanes.length - 1 : Math.round(board.scrollLeft / spacing);
});
if (location.hash) goToLane(lanes.find(lane => '#' + lane.id === location.hash));

if (editor) {
    const moveForm = document.getElementById('move-form');
    const stage = moveForm.elements.status;
    const due = moveForm.elements.follow_up;
    const action = moveForm.elements.next_action;
    const save = moveForm.querySelector('[type=submit]');
    const errorBox = document.getElementById('board-error');
    let dragged;
    let original;
    let saving = false;

    function stageNotice() {
        const terminal = ['Hired','Rejected'].includes(stage.value);
        const changing = original !== stage.value;
        document.getElementById('follow-fields').hidden = terminal;
        document.getElementById('stage-warning').textContent = changing
            ? 'The applicant will see this change. Email is sent when configured.' +
              (terminal ? ' This clears any follow-up.' : '')
            : 'Follow-ups stay private and do not send email.';
    }
    function editCard(card, target) {
        original = card.closest('.lane').dataset.stage;
        const data = card.dataset;
        moveForm.action = '/owner/pipeline/' + data.id;
        moveForm.elements.revision.value = data.revision;
        document.getElementById('editor-title').textContent = card.querySelector('strong').textContent;
        document.getElementById('editor-job').textContent = card.querySelector('.cardjob').textContent;
        document.getElementById('profile').href = '/owner/candidates/' + data.id;
        stage.value = target || original;
        due.value = data.date;
        action.value = data.action;
        errorBox.textContent = '';
        stageNotice();
        editor.showModal();
        stage.focus();
    }
    stage.addEventListener('change', stageNotice);
    document.getElementById('done-action').addEventListener('click', () => {
        due.value = '';
        action.value = '';
    });
    editor.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => {
        if (!saving) editor.close();
    }));
    editor.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
    moveForm.addEventListener('submit', async event => {
        event.preventDefault();
        if (saving) return;
        saving = save.disabled = true;
        errorBox.textContent = '';
        try {
            const response = await fetch(moveForm.action, {method:'POST', body:new FormData(moveForm)});
            const result = await response.json();
            if (!response.ok || !result.saved) {
                errorBox.textContent = result.error || 'Refresh and try again.';
                return;
            }
            const url = new URL(location.href);
            url.hash = 'lane-' + stage.value;
            history.replaceState(null, '', url);
            location.reload();
        } catch {
            errorBox.textContent = 'Could not confirm the update. Refresh to check the application.';
        } finally {
            saving = save.disabled = false;
        }
    });
    board.addEventListener('click', event => {
        const card = event.target.closest('.appcard');
        if (card) editCard(card);
    });
    board.addEventListener('dragstart', event => {
        dragged = event.target.closest('.appcard');
        if (!dragged) return;
        event.dataTransfer.setData('text/plain', dragged.dataset.id);
        event.dataTransfer.effectAllowed = 'move';
        dragged.classList.add('dragging');
    });
    function clearDrag() {
        dragged?.classList.remove('dragging');
        dragged = null;
        lanes.forEach(lane => lane.classList.remove('dropping'));
    }
    board.addEventListener('dragend', clearDrag);
    lanes.forEach(lane => {
        lane.addEventListener('dragover', event => {
            if (!dragged || lane.contains(dragged)) return;
            event.preventDefault();
            lane.classList.add('dropping');
        });
        lane.addEventListener('dragleave', event => {
            if (!lane.contains(event.relatedTarget)) lane.classList.remove('dropping');
        });
        lane.addEventListener('drop', event => {
            event.preventDefault();
            if (dragged && !lane.contains(dragged)) editCard(dragged, lane.dataset.stage);
            clearDrag();
        });
    });
}
