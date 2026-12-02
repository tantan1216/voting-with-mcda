/* Match-results selection feedback and administrator NLP suggestion tool. */
(function () {
  "use strict";

  /* ---------------------------------------------------- compare selection */
  const form = document.getElementById("compareForm");
  if (form) {
    const button = document.getElementById("compareButton");
    const boxes = Array.prototype.slice.call(form.querySelectorAll("input[name='candidate_ids']"));

    function updateCompare() {
      const selected = boxes.filter(function (box) { return box.checked; }).length;
      if (button) {
        button.disabled = selected < 2;
        button.textContent = selected < 2
          ? "Select at least 2"
          : "Compare " + selected + " selected";
      }
    }

    boxes.forEach(function (box) { box.addEventListener("change", updateCompare); });
    updateCompare();
  }

  /* ------------------------------------------ inline platform editor */
  const platformEditButtons = Array.prototype.slice.call(document.querySelectorAll(".platform-edit"));
  const platformEditor = document.getElementById("editPlatform");
  if (platformEditButtons.length && platformEditor) {
    const editorForm = document.getElementById("editPlatformForm");
    const editorLabel = document.getElementById("editPlatformLabel");
    const editorTitle = document.getElementById("edit-title");
    const editorCategory = document.getElementById("edit-category");
    const editorPosition = document.getElementById("edit-position");
    const editorDescription = document.getElementById("edit-description");
    const editorSource = document.getElementById("edit-source");
    const editorStatus = document.getElementById("edit-status");
    const editorSourceResult = document.getElementById("edit-source-result");

    function openPlatformEditor(button) {
      if (editorForm) editorForm.setAttribute("action", button.getAttribute("data-action") || "");
      if (editorTitle) editorTitle.value = button.getAttribute("data-title") || "";
      if (editorCategory) editorCategory.value = button.getAttribute("data-category") || "";
      if (editorPosition) editorPosition.value = button.getAttribute("data-position") || "";
      if (editorDescription) editorDescription.value = button.getAttribute("data-description") || "";
      if (editorSource) editorSource.value = button.getAttribute("data-source") || "";
      if (editorStatus) editorStatus.value = button.getAttribute("data-status") || "unverified";
      if (editorLabel) editorLabel.textContent = button.getAttribute("data-title") || "";
      if (editorSourceResult) {
        editorSourceResult.hidden = true;
        editorSourceResult.innerHTML = "";
      }

      platformEditor.hidden = false;
      platformEditor.open = true;
      platformEditor.scrollIntoView({ behavior: "smooth", block: "start" });
      if (editorTitle) editorTitle.focus({ preventScroll: true });
    }

    platformEditButtons.forEach(function (button) {
      button.addEventListener("click", function () { openPlatformEditor(button); });
    });

    const cancelPlatformEdit = document.getElementById("cancelPlatformEdit");
    if (cancelPlatformEdit) {
      cancelPlatformEdit.addEventListener("click", function () {
        platformEditor.open = false;
        platformEditor.hidden = true;
      });
    }
  }

  /* ----------------------------------- AI check for platform sources */
  const sourceButtons = Array.prototype.slice.call(document.querySelectorAll(".source-check"));
  if (sourceButtons.length) {
    const sourceMeta = document.querySelector('meta[name="csrf-token"]');
    const sourceToken = sourceMeta ? sourceMeta.getAttribute("content") : "";

    function escapeSource(value) {
      return String(value == null ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    function sourceFieldValue(id) {
      const field = id ? document.getElementById(id) : null;
      return field ? field.value : "";
    }

    function renderPlatformSourceCheck(box, data) {
      if (!box) return;
      box.hidden = false;
      const level = data.verdict_level || "bad";
      const signals = (data.signals || []).map(function (signal) {
        return "<li class='" + escapeSource(signal.level) + "'>" +
          "<span class='source-signal-label'>" + escapeSource(signal.label) + "</span> " +
          escapeSource(signal.detail) + "</li>";
      }).join("");
      const improvements = (data.improvements || []).map(function (item) {
        return "<li>" + escapeSource(item) + "</li>";
      }).join("");
      const meta = [];
      if (data.ai_used) {
        meta.push("AI review + offline rules");
        if (data.ai_model) meta.push(escapeSource(data.ai_model));
      } else {
        meta.push("Offline rule check only");
      }
      if (data.confidence) meta.push("confidence: " + escapeSource(data.confidence));
      box.innerHTML =
        "<div class='source-verdict " + escapeSource(level) + "'>" +
          "<strong>" + escapeSource(data.verdict) + "</strong>" +
          "<span>Source score " + escapeSource(data.score) + "/100</span>" +
        "</div>" +
        "<p class='source-meta small muted'>" + meta.join(" · ") + "</p>" +
        "<p class='small' style='margin:.45rem 0'>" + escapeSource(data.summary) + "</p>" +
        (data.ai_error
          ? "<p class='small source-error'>AI review failed: " +
            escapeSource(data.ai_error) + "</p>"
          : "") +
        (signals ? "<ul class='source-signals'>" + signals + "</ul>" : "") +
        (improvements
          ? "<div class='source-improvements'><strong>To strengthen this source</strong>" +
            "<ul>" + improvements + "</ul></div>"
          : "") +
        "<p class='small muted' style='margin:.45rem 0 0'>Suggested status: <strong>" +
          (data.suggested_status === "verified" ? "Verified" : "Unverified") +
        "</strong>. The matching dropdown was updated — review it before saving.</p>";
    }

    sourceButtons.forEach(function (button) {
      button.addEventListener("click", function () {
        const box = document.getElementById(button.getAttribute("data-result"));
        const source = sourceFieldValue(button.getAttribute("data-source")).trim();
        const claim = sourceFieldValue(button.getAttribute("data-claim")).trim();

        if (!source) {
          if (box) {
            box.hidden = false;
            box.innerHTML = "<strong>Enter a source first.</strong>" +
              "<p class='small muted' style='margin:.35rem 0 0'>A document title, office record, URL, or file reference is needed before it can be checked.</p>";
          }
          return;
        }

        button.disabled = true;
        button.textContent = "Checking…";
        fetch(button.getAttribute("data-endpoint"), {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRF-Token": sourceToken
          },
          body: JSON.stringify({ source: source, claim: claim })
        })
          .then(function (response) {
            return response.json().then(function (data) {
              if (!response.ok || !data.ok) {
                throw new Error(data.error || "Could not check that source.");
              }
              return data;
            });
          })
          .then(function (data) {
            renderPlatformSourceCheck(box, data);
            const status = document.getElementById(button.getAttribute("data-status"));
            if (status) status.value = data.suggested_status;
            const display = document.getElementById(button.getAttribute("data-status-display"));
            if (display) {
              const verified = data.suggested_status === "verified";
              const badge = display.querySelector(".badge");
              if (badge) {
                badge.textContent = verified ? "Verified" : "Unverified";
                badge.classList.toggle("ok", verified);
                badge.classList.toggle("warn", !verified);
              }
            }
          })
          .catch(function (err) {
            if (box) {
              box.hidden = false;
              box.innerHTML = "<strong>Could not check that source.</strong>" +
                "<p class='small muted' style='margin:.35rem 0 0'>" + escapeSource(err.message) + "</p>";
            }
          })
          .then(function () {
            button.disabled = false;
            button.textContent = "AI check";
          });
      });
    });
  }

  /* ------------------------------------------ auto score from evidence */
  const autoScoreInputs = Array.prototype.slice.call(document.querySelectorAll(".auto-score-input"));
  if (autoScoreInputs.length) {
    const scoreMeta = document.querySelector('meta[name="csrf-token"]');
    const scoreToken = scoreMeta ? scoreMeta.getAttribute("content") : "";
    const SCORE_DELAY = 450;

    function escapeScore(value) {
      return String(value == null ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    function scoreFieldValue(id) {
      const field = id ? document.getElementById(id) : null;
      return field ? field.value : "";
    }

    function renderScoreCheck(box, data) {
      if (!box) return;
      box.hidden = false;
      const level = data.label_level || "warn";
      const factors = (data.factors || []).map(function (factor) {
        return "<li>" +
          "<span class='score-factor-label'>" + escapeScore(factor.label) + "</span>" +
          "<strong>" + escapeScore(factor.value) + "/100</strong>" +
          "<span class='score-factor-detail'>" + escapeScore(factor.detail) + "</span>" +
        "</li>";
      }).join("");
      box.innerHTML =
        "<div class='score-verdict " + escapeScore(level) + "'>" +
          "<strong>Score " + escapeScore(data.score) + "/10</strong>" +
          "<span>" + escapeScore(data.label) + "</span>" +
        "</div>" +
        "<p class='small' style='margin:.45rem 0'>" + escapeScore(data.summary) + "</p>" +
        (factors ? "<ul class='score-factors'>" + factors + "</ul>" : "") +
        "<p class='small muted' style='margin:.45rem 0 0'>Confidence: " +
          escapeScore(data.confidence) + ".</p>";
    }

    function renderSourceCheck(box, data) {
      if (!box) return;
      box.hidden = false;
      const level = data.verdict_level || "bad";
      const signals = (data.signals || []).map(function (signal) {
        return "<li class='" + escapeScore(signal.level) + "'>" +
          "<span class='source-signal-label'>" + escapeScore(signal.label) + "</span> " +
          escapeScore(signal.detail) + "</li>";
      }).join("");
      const improvements = (data.improvements || []).map(function (item) {
        return "<li>" + escapeScore(item) + "</li>";
      }).join("");
      box.innerHTML =
        "<div class='source-verdict " + escapeScore(level) + "'>" +
          "<strong>" + escapeScore(data.verdict) + "</strong>" +
          "<span>Source check " + escapeScore(data.score) + "/100</span>" +
        "</div>" +
        "<p class='source-meta small muted'>Offline rule check as you type" +
          (data.confidence ? " · confidence: " + escapeScore(data.confidence) : "") +
        "</p>" +
        "<p class='small' style='margin:.45rem 0'>" + escapeScore(data.summary) + "</p>" +
        (signals ? "<ul class='source-signals'>" + signals + "</ul>" : "") +
        (improvements
          ? "<div class='source-improvements'><strong>To strengthen this source</strong>" +
            "<ul>" + improvements + "</ul></div>"
          : "");
    }

    function clearSourceCheck(box) {
      if (!box) return;
      box.hidden = true;
      box.innerHTML = "";
    }

    function setVerificationStatus(statusInput, statusDisplay, score) {
      const verified = Number(score) >= 4;
      if (statusInput) statusInput.value = verified ? "verified" : "unverified";
      if (!statusDisplay) return;
      const badge = statusDisplay.querySelector(".badge");
      if (badge) {
        badge.textContent = verified ? "Verified" : "Unverified";
        badge.classList.toggle("ok", verified);
        badge.classList.toggle("warn", !verified);
      }
      const card = statusDisplay.closest(".criterion-card");
      if (card) {
        card.classList.toggle("is-verified", verified);
        card.classList.toggle("is-unverified", !verified);
      }
    }

    function clearScore(scoreInput, box, statusInput, statusDisplay) {
      if (scoreInput) scoreInput.value = "";
      if (box) {
        box.hidden = true;
        box.innerHTML = "";
      }
      setVerificationStatus(statusInput, statusDisplay, 0);
    }

    autoScoreInputs.forEach(function (scoreInput) {
      const endpoint = scoreInput.getAttribute("data-endpoint");
      const criterion = scoreInput.getAttribute("data-criterion");
      const explanationField = document.getElementById(scoreInput.getAttribute("data-explanation"));
      const sourceField = document.getElementById(scoreInput.getAttribute("data-source"));
      const statusInput = document.getElementById(scoreInput.getAttribute("data-status"));
      const statusDisplay = document.getElementById(scoreInput.getAttribute("data-status-display"));
      const box = document.getElementById(scoreInput.getAttribute("data-result"));
      const sourceBox = document.getElementById(scoreInput.getAttribute("data-source-result"));

      let timer = null;
      let requestId = 0;

      function runAutoScore() {
        timer = null;
        const explanation = explanationField ? explanationField.value.trim() : "";
        const source = sourceField ? sourceField.value.trim() : "";

        if (!explanation && !source) {
          requestId += 1;
          clearScore(scoreInput, box, statusInput, statusDisplay);
          clearSourceCheck(sourceBox);
          return;
        }

        const current = ++requestId;
        fetch(endpoint, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRF-Token": scoreToken
          },
          body: JSON.stringify({
            criterion: criterion,
            explanation: explanation,
            source: source
          })
        })
          .then(function (response) {
            return response.json().then(function (data) {
              if (!response.ok || !data.ok) {
                throw new Error(data.error || "Could not score this evidence.");
              }
              return data;
            });
          })
          .then(function (data) {
            if (current !== requestId) return;
            scoreInput.value = data.score;
            setVerificationStatus(statusInput, statusDisplay, data.score);
            renderScoreCheck(box, data);
            if (source && data.source_check) {
              renderSourceCheck(sourceBox, data.source_check);
            } else {
              clearSourceCheck(sourceBox);
            }
          })
          .catch(function (err) {
            if (current !== requestId) return;
            if (box) {
              box.hidden = false;
              box.innerHTML = "<strong>Could not score this evidence.</strong>" +
                "<p class='small muted' style='margin:.35rem 0 0'>" + escapeScore(err.message) + "</p>";
            }
          });
      }

      function scheduleScore() {
        if (timer) clearTimeout(timer);
        timer = setTimeout(runAutoScore, SCORE_DELAY);
      }

      [explanationField, sourceField].forEach(function (field) {
        if (!field) return;
        field.addEventListener("input", scheduleScore);
        field.addEventListener("blur", function () {
          if (timer) {
            clearTimeout(timer);
            timer = null;
          }
          runAutoScore();
        });
      });
    });
  }

  /* ------------------------------------------------- administrator NLP tool */
  const suggestionForm = document.getElementById("suggestionForm");
  if (!suggestionForm) return;

  const resultsBox = document.getElementById("suggestionResults");
  const suggestButton = document.getElementById("suggestButton");
  const suggestButtonLabel = document.getElementById("suggestButtonLabel");
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = meta ? meta.getAttribute("content") : "";

  const statementField = document.getElementById("statement");
  const statementCount = document.getElementById("statementCount");
  if (statementField && statementCount) {
    const statementLimit = Number(statementField.getAttribute("maxlength")) || 4000;
    const limitLabel = statementLimit.toLocaleString("en-US");
    const updateStatementCount = function () {
      const length = statementField.value.length;
      statementCount.textContent = length.toLocaleString("en-US") + " / " + limitLabel;
      statementCount.classList.toggle("is-near-limit", length >= statementLimit * 0.9);
    };
    statementField.addEventListener("input", updateStatementCount);
    updateStatementCount();
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function renderSuggestion(data) {
    if (!resultsBox) return;
    resultsBox.hidden = false;
    if (!data.categories || !data.categories.length) {
      resultsBox.innerHTML =
        "<div class='suggestion-empty'>" +
          "<span class='suggestion-empty-icon' aria-hidden='true'>?</span>" +
          "<div><strong>No policy topics detected</strong>" +
          "<p class='small muted'>Try naming a specific student issue, service, or campus area.</p></div>" +
        "</div>";
      return;
    }

    const chips = data.categories.map(function (category) {
      return "<button type='button' class='chip suggestion-category' data-category='" +
        escapeHtml(category) + "'>" + escapeHtml(category) + "</button>";
    }).join("");

    const keywords = (data.keywords || []).map(function (word) {
      return "<span class='badge na'>" + escapeHtml(word) + "</span>";
    }).join("");

    resultsBox.innerHTML =
      "<div class='suggestion-results-head'>" +
        "<span class='suggestion-results-icon' aria-hidden='true'>✦</span>" +
        "<div><strong>Suggested policy topics</strong>" +
        "<p class='small muted'>Click a topic to prefill the “Add a platform” form.</p></div>" +
      "</div>" +
      "<div class='chips suggestion-chips'>" + chips + "</div>" +
      (keywords
        ? "<div class='suggestion-keywords'>" +
            "<span class='suggestion-keywords-label'>Keywords detected</span>" +
            "<div class='chips'>" + keywords + "</div>" +
          "</div>"
        : "") +
      "<p class='suggestion-footnote'>Suggestions are prompts only — nothing is saved until you add a platform.</p>";

    resultsBox.querySelectorAll(".suggestion-category").forEach(function (chip) {
      chip.addEventListener("click", function () {
        const name = chip.getAttribute("data-category");
        const select = document.getElementById("add-category");
        if (!select) return;
        Array.prototype.forEach.call(select.options, function (option) {
          if (option.getAttribute("data-name") === name) select.value = option.value;
        });
        const title = document.getElementById("add-title");
        if (title) {
          const panel = title.closest("details");
          if (panel) panel.open = true;
          title.focus();
          title.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      });
    });
  }

  suggestionForm.addEventListener("submit", function (event) {
    if (typeof window.fetch !== "function") return;
    event.preventDefault();
    if (suggestButton) {
      suggestButton.disabled = true;
    }
    if (suggestButtonLabel) {
      suggestButtonLabel.textContent = "Analysing…";
    }
    const statement = (suggestionForm.querySelector("[name='statement']") || {}).value || "";

    fetch(suggestionForm.action, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CSRF-Token": csrfToken
      },
      body: JSON.stringify({ statement: statement })
    })
      .then(function (response) {
        return response.json().then(function (data) {
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "Could not analyse that statement.");
          }
          return data;
        });
      })
      .then(renderSuggestion)
      .catch(function (err) {
        if (resultsBox) {
          resultsBox.hidden = false;
          resultsBox.innerHTML =
            "<div class='suggestion-empty'>" +
              "<span class='suggestion-empty-icon' aria-hidden='true'>!</span>" +
              "<div><strong>Could not analyse that statement</strong>" +
              "<p class='small muted'>" + escapeHtml(err.message) + "</p></div>" +
            "</div>";
        }
      })
      .then(function () {
        if (suggestButton) {
          suggestButton.disabled = false;
        }
        if (suggestButtonLabel) {
          suggestButtonLabel.textContent = "Suggest policy topics";
        }
      });
  });
})();
