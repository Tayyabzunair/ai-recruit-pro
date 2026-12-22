
const fileInput = document.getElementById('resume');
const fileInfo = document.getElementById('file-info');
const fileName = document.getElementById('file-name');
const submitBtn = document.getElementById('submit-btn');
const form = document.getElementById('apply-form');
const btnText = document.getElementById('btn-text');
const btnIcon = document.getElementById('btn-icon');

fileInput.addEventListener('change', function() {
    if (this.files[0]) {
        fileName.textContent = this.files[0].name;
        fileInfo.classList.remove('hidden');
        submitBtn.disabled = false;
        lucide.createIcons();
    }
});

function clearFile() {
    fileInput.value = '';
    fileInfo.classList.add('hidden');
    submitBtn.disabled = true;
}

form.addEventListener('submit', function() {
    submitBtn.disabled = true;
    // Replace sparkles icon with animated SVG spinner
    btnIcon.innerHTML = `
        <svg class="animate-spin h-5 w-5 text-white" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
        </svg>
    `;
    btnText.textContent = 'Reading your résumé…';
});

document.getElementById('clear-file').addEventListener('click', clearFile);
