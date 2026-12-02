/* Questionnaire behaviour: live value labels, JSON calculation. */
(function () {
  "use strict";

  const form = document.getElementById("questionnaireForm");
  if (!form) return;

  const errorBox = document.getElementById("questionnaireError");
  const submitButton = document.getElementById("calculateButton");
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = meta ? meta.getAttribute("content") : "";

  function showError(message) {
    if (!errorBox) return;
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function clearError() {
    if (!errorBox) return;
    errorBox.hidden = true;
    errorBox.textContent = "";
  }

  function updateOutput(input) {
    const row = input.closest(".weight-row");
    const output = row && row.querySelector(".weight-value");
    if (output) output.textContent = input.value;
    const policyRow = input.closest(".policy-row");
    const policyOutput = policyRow && policyRow.querySelector(".policy-weight output");
    if (policyOutput) policyOutput.textContent = input.value;
  }

  form.querySelectorAll('input[type="range"]').forEach(function (input) {
    updateOutput(input);
    input.addEventListener("input", function () { updateOutput(input); });
  });

  function collectAnswers() {
    const criteria_weights = {};
    const policies = {};

    form.querySelectorAll("[name^='criteria_weight__']").forEach(function (input) {
      criteria_weights[input.name.slice("criteria_weight__".length)] = Number(input.value);
    });

    form.querySelectorAll("[data-policy]").forEach(function (row) {
      const name = row.getAttribute("data-policy");
      const preference = row.querySelector("[data-policy-preference]");
      const weight = row.querySelector("[data-policy-weight]");
      const value = preference ? preference.value : "";
      policies[name] = {
        preference: value === "" ? null : Number(value),
        weight: weight ? Number(weight.value) : 5
      };
    });

    return {
      criteria_weights: criteria_weights,
      policies: policies,
      include_unverified: Boolean(form.querySelector("[name='include_unverified']:checked"))
    };
  }

  form.addEventListener("submit", function (event) {
    if (typeof window.fetch !== "function") return; // normal form submission fallback
    event.preventDefault();
    clearError();
    if (submitButton) {
      submitButton.disabled = true;
      submitButton.textContent = "Calculating…";
    }

    fetch(form.action, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CSRF-Token": csrfToken
      },
      body: JSON.stringify(collectAnswers())
    })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "We could not calculate a match. Please check your answers.");
          }
          return data;
        });
      })
      .then(function (data) {
        window.location.href = data.redirect || "/recommendations";
      })
      .catch(function (err) {
        showError(err.message || "Something went wrong. Please try again.");
        if (submitButton) {
          submitButton.disabled = false;
          submitButton.textContent = "Calculate my matches";
        }
      });
  });
})();
