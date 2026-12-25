document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.flash-close').forEach(button => button.addEventListener('click', () => button.parentElement.remove()));

  const search = document.getElementById('table-search');
  const table = document.getElementById('submissions-table');
  if (search && table) {
    search.addEventListener('input', () => {
      const query = search.value.toLowerCase();
      table.querySelectorAll('tbody tr').forEach(row => {
        row.hidden = !row.innerText.toLowerCase().includes(query);
      });
    });
  }

  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const reviewForm = document.getElementById('review-form');
  if (reviewForm) {
    const reason = document.getElementById('rejection-reason');
    const syncReason = () => {
      const selected = reviewForm.querySelector('input[name="action"]:checked');
      const reject = selected && selected.value === 'reject';
      reason.required = Boolean(reject);
      reason.closest('label').style.opacity = reject ? '1' : '.65';
    };
    reviewForm.querySelectorAll('input[name="action"]').forEach(radio => radio.addEventListener('change', syncReason));
    syncReason();
    reviewForm.addEventListener('submit', event => {
      const selected = reviewForm.querySelector('input[name="action"]:checked');
      if (selected && selected.value === 'reject' && !reason.value.trim()) {
        event.preventDefault();
        reason.focus();
        alert('Please enter a rejection reason so the student knows what to correct.');
      }
    });
  }

  const performanceForm = document.getElementById('performance-form');
  if (performanceForm) {
    performanceForm.addEventListener('submit', event => {
      if (!performanceForm.reportValidity()) event.preventDefault();
    });
  }
});
