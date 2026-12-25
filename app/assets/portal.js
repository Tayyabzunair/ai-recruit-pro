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

const toggle = document.querySelector('.menu-toggle');
if (toggle) {
    const rail = toggle.closest('.sidebar');
    const setMenu = open => {
        rail.classList.toggle('expanded', open);
        toggle.setAttribute('aria-expanded', String(open));
    };
    toggle.addEventListener('click', () => setMenu(!rail.classList.contains('expanded')));
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && rail.classList.contains('expanded')) {
            setMenu(false);
            toggle.focus();
        }
    });
    document.addEventListener('click', event => {
        if (!rail.contains(event.target)) setMenu(false);
    });
}
const tour = document.querySelectorAll('[data-tour]');
tour.forEach(button => button.addEventListener('click', () => {
    tour.forEach(tab => {
        tab.setAttribute('aria-pressed', String(button === tab));
        document.getElementById(tab.getAttribute('aria-controls')).hidden = tab !== button;
    });
}));
