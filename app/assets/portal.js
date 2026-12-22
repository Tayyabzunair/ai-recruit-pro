lucide.createIcons();
document.querySelectorAll('[data-reveal]').forEach(button => {
  button.addEventListener('click', () => {
    const input = button.previousElementSibling;
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(show));
    button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    button.innerHTML = show ? '<i data-lucide="eye-off"></i>' : '<i data-lucide="eye"></i>';
    lucide.createIcons();
  });
});
setTimeout(() => document.querySelectorAll('.toasts .success, .toasts .info').forEach(el => el.remove()), 5000);
document.querySelectorAll('[data-dismiss]').forEach(button =>
    button.addEventListener('click', () => button.parentElement.remove()));
document.querySelectorAll('form[data-confirm]').forEach(form =>
    form.addEventListener('submit', event => {
        if (!confirm(form.dataset.confirm)) event.preventDefault();
    }));
