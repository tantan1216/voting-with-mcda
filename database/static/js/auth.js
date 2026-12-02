// Client-side validation and OTP helpers for registration/verification.
(function () {
  "use strict";

  function digitsOnly(value) {
    return (value || "").replace(/\D+/g, "");
  }

  /* ------------------------------------------------------- registration */
  var form = document.getElementById("registerForm");
  if (form) {
    var domain = (form.getAttribute("data-email-domain") || "plmun.edu.ph").toLowerCase();
    var emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    var studentPattern = /^\d{8}$/;
    var passwordInput = form.querySelector("#password");
    var confirmInput = form.querySelector("#confirm_password");
    var minPassword = parseInt(passwordInput ? passwordInput.getAttribute("minlength") : "8", 10) || 8;

    function field(name) {
      return form.querySelector('[name="' + name + '"]');
    }

    function errorNode(name) {
      return form.querySelector('[data-error-for="' + name + '"]');
    }

    function setError(name, message) {
      var input = field(name);
      var node = errorNode(name);
      if (input) {
        input.classList.toggle("invalid", Boolean(message));
        if (message) input.setAttribute("aria-invalid", "true");
        else input.removeAttribute("aria-invalid");
      }
      if (node) {
        node.textContent = message || "";
        node.hidden = !message;
      }
      return !message;
    }

    function checkFullName() {
      var value = (field("full_name").value || "").trim().replace(/\s+/g, " ");
      if (!value) return setError("full_name", "Enter your full name.");
      if (value.length < 2) return setError("full_name", "Your full name must be at least 2 characters.");
      if (value.length > 120) return setError("full_name", "Your full name must be 120 characters or fewer.");
      return setError("full_name", "");
    }

    function checkStudentId() {
      var value = (field("student_id").value || "").trim();
      if (!value) return setError("student_id", "Enter your Student ID Number.");
      if (!studentPattern.test(value)) {
        return setError("student_id", "Enter exactly 8 digits for your Student ID Number.");
      }
      return setError("student_id", "");
    }

    function checkEmail() {
      var value = (field("email").value || "").trim().toLowerCase();
      if (!value) return setError("email", "Enter your institutional email address.");
      if (!emailPattern.test(value) || value.indexOf("@") !== value.lastIndexOf("@")) {
        return setError("email", "Enter a valid email address.");
      }
      var at = value.lastIndexOf("@");
      var emailDomain = value.slice(at + 1);
      if (emailDomain !== domain) {
        return setError(
          "email",
          "Only official @" + domain + " addresses are allowed. Gmail, Yahoo, Outlook and other personal addresses cannot be used."
        );
      }
      return setError("email", "");
    }

    function checkPassword() {
      var value = passwordInput ? passwordInput.value : "";
      if (!value) return setError("password", "Enter a password.");
      if (value.length < minPassword) {
        return setError("password", "Your password must be at least " + minPassword + " characters.");
      }
      if (value.length > 128) return setError("password", "Your password must be 128 characters or fewer.");
      return setError("password", "");
    }

    function checkConfirm() {
      var value = confirmInput ? confirmInput.value : "";
      if (!value) return setError("confirm_password", "Re-enter your password to confirm it.");
      if (passwordInput && value !== passwordInput.value) {
        return setError("confirm_password", "The passwords do not match.");
      }
      return setError("confirm_password", "");
    }

    ["full_name", "student_id", "email", "password", "confirm_password"].forEach(function (name) {
      var input = field(name);
      if (!input) return;
      input.addEventListener("blur", function () {
        if (name === "full_name") checkFullName();
        if (name === "student_id") {
          input.value = input.value.toUpperCase();
          checkStudentId();
        }
        if (name === "email") checkEmail();
        if (name === "password") checkPassword();
        if (name === "confirm_password") checkConfirm();
      });
      input.addEventListener("input", function () {
        // Clear the previous error as soon as the student edits the field.
        if (input.classList.contains("invalid")) {
          input.classList.remove("invalid");
          input.removeAttribute("aria-invalid");
          var node = errorNode(name);
          if (node) { node.textContent = ""; node.hidden = true; }
        }
        if (name === "password" && confirmInput && confirmInput.value) checkConfirm();
      });
    });

    form.addEventListener("submit", function (event) {
      var checks = [checkFullName(), checkStudentId(), checkEmail(), checkPassword(), checkConfirm()];
      if (checks.indexOf(false) !== -1) {
        event.preventDefault();
        var firstInvalid = form.querySelector(".invalid");
        if (firstInvalid) firstInvalid.focus();
      }
    });
  }

  /* --------------------------------------------------------------- OTP */
  var otpForm = document.getElementById("otpForm");
  if (otpForm) {
    var boxes = Array.prototype.slice.call(otpForm.querySelectorAll(".otp-digit"));
    var status = document.getElementById("otpStatus");

    function joinedCode() {
      return boxes.map(function (box) { return box.value; }).join("");
    }

    function paintBoxes() {
      boxes.forEach(function (box) {
        box.classList.toggle("filled", Boolean(box.value));
      });
    }

    boxes.forEach(function (box, index) {
      box.addEventListener("input", function () {
        var value = digitsOnly(box.value);
        box.value = value.slice(-1);
        paintBoxes();
        if (box.value && index < boxes.length - 1) boxes[index + 1].focus();
      });
      box.addEventListener("keydown", function (event) {
        if (event.key === "Backspace" && !box.value && index > 0) {
          boxes[index - 1].focus();
          boxes[index - 1].value = "";
          paintBoxes();
          event.preventDefault();
        }
        if (event.key === "ArrowLeft" && index > 0) boxes[index - 1].focus();
        if (event.key === "ArrowRight" && index < boxes.length - 1) boxes[index + 1].focus();
      });
      box.addEventListener("paste", function (event) {
        var pasted = digitsOnly((event.clipboardData || window.clipboardData).getData("text"));
        if (!pasted) return;
        event.preventDefault();
        var start = index;
        for (var i = 0; i < boxes.length - start && i < pasted.length; i += 1) {
          boxes[start + i].value = pasted[i];
        }
        paintBoxes();
        var next = Math.min(start + pasted.length, boxes.length - 1);
        boxes[next].focus();
      });
      box.addEventListener("focus", function () { box.select(); });
    });

    otpForm.addEventListener("submit", function (event) {
      if (joinedCode().length !== 6) {
        event.preventDefault();
        if (status) {
          status.textContent = "Enter all six digits of the verification code.";
          status.hidden = false;
        }
        var firstEmpty = boxes.filter(function (box) { return !box.value; })[0];
        if (firstEmpty) firstEmpty.focus();
      }
    });
  }

  /* --------------------------------------------------- expiry countdown */
  var expiry = document.getElementById("otpExpiry");
  if (expiry) {
    var remaining = parseInt(expiry.getAttribute("data-expires-in"), 10);
    var hasCode = expiry.getAttribute("data-has-code") === "1";
    if (isNaN(remaining)) remaining = 0;

    function renderExpiry() {
      if (!hasCode || remaining <= 0) {
        expiry.textContent = "Code expired — request a new code.";
        expiry.classList.add("expired");
        return;
      }
      var minutes = Math.floor(remaining / 60);
      var seconds = remaining % 60;
      expiry.textContent = "Code expires in " + minutes + ":" + (seconds < 10 ? "0" : "") + seconds;
    }

    renderExpiry();
    if (hasCode && remaining > 0) {
      var expiryTimer = setInterval(function () {
        remaining -= 1;
        renderExpiry();
        if (remaining <= 0) clearInterval(expiryTimer);
      }, 1000);
    }
  }

  /* --------------------------------------------------- resend countdown */
  var resendBtn = document.getElementById("resendBtn");
  var resendHint = document.getElementById("resendHint");
  if (resendBtn) {
    var cooldown = parseInt(resendBtn.getAttribute("data-cooldown"), 10);
    if (isNaN(cooldown)) cooldown = 0;

    function renderResend() {
      if (cooldown > 0) {
        resendBtn.disabled = true;
        resendBtn.textContent = "Resend available in " + cooldown + "s";
        if (resendHint) resendHint.textContent = "Please wait before requesting another code.";
      } else {
        resendBtn.disabled = false;
        resendBtn.textContent = "Resend verification code";
        if (resendHint) resendHint.textContent = "Didn't receive it? Check your spam folder or resend the code.";
      }
    }

    renderResend();
    if (cooldown > 0) {
      var resendTimer = setInterval(function () {
        cooldown -= 1;
        renderResend();
        if (cooldown <= 0) clearInterval(resendTimer);
      }, 1000);
    }

    var resendForm = document.getElementById("resendForm");
    if (resendForm) {
      resendForm.addEventListener("submit", function () {
        if (cooldown > 0) return;
        resendBtn.disabled = true;
        resendBtn.textContent = "Sending new code…";
      });
    }
  }

  /* ------------------------------------------- password visibility toggle */
  var toggles = Array.prototype.slice.call(document.querySelectorAll(".password-toggle"));
  toggles.forEach(function (toggle) {
    var targetId = toggle.getAttribute("aria-controls");
    var input = targetId ? document.getElementById(targetId) : toggle.parentNode.querySelector("input");
    if (!input) return;

    function setVisible(visible) {
      input.type = visible ? "text" : "password";
      toggle.classList.toggle("is-visible", visible);
      toggle.setAttribute("aria-pressed", visible ? "true" : "false");
      toggle.setAttribute("aria-label", visible ? "Hide password" : "Show password");
      toggle.setAttribute("title", visible ? "Hide password" : "Show password");
    }

    toggle.addEventListener("mousedown", function (event) {
      // Keep the caret in the password field when the user is mid-typing.
      if (document.activeElement === input) event.preventDefault();
    });

    toggle.addEventListener("click", function () {
      setVisible(input.type === "password");
    });
  });
})();
