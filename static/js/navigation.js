// Mobile menu toggle (shared by every page).
(function () {
  var btn = document.getElementById("navToggle");
  var nav = document.getElementById("mainNav");
  if (!btn || !nav) return;
  btn.addEventListener("click", function () {
    var open = nav.classList.toggle("open");
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  });
})();

// Logout confirmation (shared by every page).
(function () {
  var form = document.getElementById("logoutForm");
  var dialog = document.getElementById("logoutDialog");
  var confirmBtn = document.getElementById("logoutConfirm");
  var cancelBtn = document.getElementById("logoutCancel");
  if (!form || !dialog || !confirmBtn || !cancelBtn) return;

  var confirmed = false;

  function closeDialog() {
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  }

  form.addEventListener("submit", function (event) {
    if (confirmed) return;
    event.preventDefault();
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
    } else if (window.confirm("Are you sure you want to log out?")) {
      confirmed = true;
      form.submit();
    }
  });

  confirmBtn.addEventListener("click", function () {
    confirmed = true;
    closeDialog();
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  });

  cancelBtn.addEventListener("click", closeDialog);

  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) closeDialog();
  });
})();
