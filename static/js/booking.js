/* booking.js – tester booking page interactions */

function initBooking(testId, slotsUrl) {
  const dateSelect   = document.getElementById('date-select');
  const slotsCard    = document.getElementById('slots-card');
  const slotsLoading = document.getElementById('slots-loading');
  const slotsContainer = document.getElementById('slots-container');
  const slotsEmpty   = document.getElementById('slots-empty');
  const confirmCard  = document.getElementById('confirm-card');
  const selectedSlotInput = document.getElementById('selected-slot-id');
  const summaryDateTime = document.getElementById('summary-date-time');
  const summaryRoom     = document.getElementById('summary-room');

  let currentDate = null;

  // Helpers to show/hide Bootstrap cards (they use `display:none!important` via inline style)
  function showCard(el) {
    el.style.removeProperty('display');
    el.style.cssText = el.style.cssText.replace('display:none!important', '');
    el.style.display = '';  // let Bootstrap handle it
    el.removeAttribute('style');
  }
  function hideCard(el) {
    el.style.setProperty('display', 'none', 'important');
  }

  // Reset slots panel
  function resetSlots() {
    slotsContainer.innerHTML = '';
    hideCard(slotsEmpty);
    selectedSlotInput.value = '';
    hideCard(confirmCard);
  }

  // Render slot tiles
  function renderSlots(slots, dateStr) {
    slotsContainer.innerHTML = '';

    if (!slots || slots.length === 0) {
      showCard(slotsEmpty);
      return;
    }

    hideCard(slotsEmpty);

    slots.forEach(slot => {
      const col = document.createElement('div');
      col.className = 'col-6 col-sm-4 col-md-3';

      const tile = document.createElement('div');
      tile.className = 'slot-tile p-3 text-center';
      tile.dataset.slotId   = slot.slot_id;
      tile.dataset.startTime = slot.start_time;
      tile.dataset.endTime   = slot.end_time;
      tile.dataset.room      = slot.room;
      tile.dataset.duration  = slot.duration;
      tile.dataset.date      = dateStr;

      tile.innerHTML = `
        <div class="fw-bold fs-5">${slot.start_time}</div>
        <div class="small text-muted">– ${slot.end_time}</div>
        <div class="small text-muted mt-1"><i class="bi bi-door-open"></i> ${slot.room}</div>
      `;

      tile.addEventListener('click', () => selectSlot(tile, dateStr));
      col.appendChild(tile);
      slotsContainer.appendChild(col);
    });
  }

  // Select a slot tile
  function selectSlot(tile, dateStr) {
    // Deselect all
    document.querySelectorAll('.slot-tile').forEach(t => t.classList.remove('selected'));
    tile.classList.add('selected');

    selectedSlotInput.value = tile.dataset.slotId;

    // Build human-readable date string
    const dateObj = new Date(dateStr + 'T00:00:00');
    const dateFormatted = dateObj.toLocaleDateString('en-GB', {
      weekday: 'long', day: '2-digit', month: 'long', year: 'numeric'
    });

    summaryDateTime.textContent =
      `${dateFormatted}, ${tile.dataset.startTime} – ${tile.dataset.endTime} (${tile.dataset.duration} min)`;
    summaryRoom.innerHTML =
      `<i class="bi bi-door-open me-1"></i>Room: ${tile.dataset.room}`;

    showCard(confirmCard);
    // Smooth scroll to confirm card
    confirmCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // Load slots via AJAX
  async function loadSlots(dateStr) {
    resetSlots();
    showCard(slotsCard);
    slotsLoading.style.display = 'block';

    try {
      const url = `${slotsUrl}?date=${encodeURIComponent(dateStr)}`;
      const response = await fetch(url);
      if (!response.ok) throw new Error('Network error');
      const data = await response.json();
      slotsLoading.style.display = 'none';
      renderSlots(data.slots, dateStr);
    } catch (err) {
      slotsLoading.style.display = 'none';
      slotsContainer.innerHTML =
        '<p class="text-danger small"><i class="bi bi-exclamation-circle me-1"></i>Failed to load slots. Please refresh.</p>';
    }
  }

  // Date dropdown change handler
  dateSelect.addEventListener('change', () => {
    const val = dateSelect.value;
    if (!val) {
      hideCard(slotsCard);
      hideCard(confirmCard);
      resetSlots();
      return;
    }
    currentDate = val;
    loadSlots(val);
  });

  // Guard against double-submit
  const bookingForm = document.getElementById('booking-form');
  if (bookingForm) {
    bookingForm.addEventListener('submit', function (e) {
      if (!selectedSlotInput.value) {
        e.preventDefault();
        alert('Please select a time slot first.');
      }
    });
  }
}
