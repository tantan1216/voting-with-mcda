// Administrator voting results dashboard: filters, rankings and the vertical bar chart.
(function () {
  "use strict";

  var initialScript = document.getElementById("initialResultsData");
  var canvas = document.getElementById("resultsChart");
  var form = document.getElementById("resultsFilterForm");
  if (!initialScript || !canvas || !form) return;

  var initialData;
  try {
    initialData = JSON.parse(initialScript.textContent);
  } catch (error) {
    return;
  }

  var endpoint = form.getAttribute("data-endpoint") || "/admin/results/data";
  var REFRESH_MS = 30000;
  var refreshTimer = null;
  var fetchSequence = 0;
  var chart = null;
  var currentData = initialData;

  var els = {
    position: document.getElementById("filterPosition"),
    candidate: document.getElementById("filterCandidate"),
    party: document.getElementById("filterParty"),
    status: document.getElementById("filterStatus"),
    sort: document.getElementById("filterSort"),
    refresh: document.getElementById("refreshResults"),
    reset: document.getElementById("resetFilters"),
    error: document.getElementById("resultsError"),
    lastUpdated: document.getElementById("lastUpdated"),
    electionStatusBadge: document.getElementById("electionStatusBadge"),
    electionStatusText: document.getElementById("electionStatusText"),
    chartPanel: document.getElementById("chartPanel"),
    chartHeading: document.getElementById("chartHeading"),
    chartSubtitle: document.getElementById("chartSubtitle"),
    chartSummary: document.getElementById("chartSummary"),
    chartStage: document.getElementById("chartStage"),
    chartEmpty: document.getElementById("chartEmpty"),
    rankingsBody: document.getElementById("rankingsBody"),
    rankingSummary: document.getElementById("rankingSummary"),
    filteredVotesBadge: document.getElementById("filteredVotesBadge"),
    statRegistered: document.getElementById("statRegistered"),
    statBallots: document.getElementById("statBallots"),
    statVotes: document.getElementById("statVotes"),
    statTurnout: document.getElementById("statTurnout"),
    statTurnoutBase: document.getElementById("statTurnoutBase"),
    statTurnoutMeter: document.getElementById("statTurnoutMeter"),
    statNotVoted: document.getElementById("statNotVoted"),
    activeFilters: document.getElementById("activeFilters"),
    activeFilterChips: document.getElementById("activeFilterChips"),
    turnoutNotice: document.getElementById("turnoutNotice"),
    unregisteredBallots: document.getElementById("unregisteredBallots"),
    unregisteredBallotsPlural: document.getElementById("unregisteredBallotsPlural")
  };

  var NON_LEADER_COLORS = [
    "#A9E900", "#4ADE80", "#86EFAC", "#34D399", "#D9F99D", "#22C55E",
    "#BEF264", "#6EE7B7", "#BBF7D0", "#65A30D"
  ];
  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;

  function fmt(value) {
    var number = Number(value);
    if (!isFinite(number)) return "0";
    return number.toLocaleString(undefined, { maximumFractionDigits: 1 });
  }

  function fmtPercent(value) {
    var number = Number(value);
    if (!isFinite(number)) return "0.0";
    return number.toFixed(1);
  }

  function setText(element, value) {
    if (element) element.textContent = String(value);
  }

  function candidateColor(row, index) {
    if (row.is_leader) return "#FFE500";
    return NON_LEADER_COLORS[index % NON_LEADER_COLORS.length];
  }

  function candidateLabels(data) {
    var includePosition = !data.filters.position;
    return data.candidates.map(function (row) {
      return includePosition ? row.name + " · " + row.position : row.name;
    });
  }

  function fillSelect(select, options, selectedValue) {
    if (!select) return;
    select.innerHTML = "";
    options.forEach(function (option) {
      var node = document.createElement("option");
      node.value = option.value;
      node.textContent = option.label;
      select.appendChild(node);
    });
    if (selectedValue !== undefined && selectedValue !== null) {
      select.value = String(selectedValue);
      if (select.value !== String(selectedValue)) select.value = "";
    }
  }

  function candidateOptionsFor(data, position) {
    var options = [{ value: "", label: "All candidates" }];
    data.candidate_options.forEach(function (candidate) {
      if (position && candidate.position !== position) return;
      options.push({
        value: String(candidate.id),
        label: candidate.name + (candidate.party ? " · " + candidate.party : "")
      });
    });
    return options;
  }

  function updateFilterOptions(data) {
    var filters = data.filters || {};
    var position = filters.position || "";
    fillSelect(
      els.position,
      [{ value: "", label: "All positions" }].concat(
        data.positions.map(function (item) {
          return { value: item.name, label: item.name + " (" + item.candidate_count + ")" };
        })
      ),
      position
    );
    fillSelect(
      els.candidate,
      candidateOptionsFor(data, position),
      filters.candidate_id === null || filters.candidate_id === undefined
        ? ""
        : String(filters.candidate_id)
    );
    fillSelect(
      els.party,
      [{ value: "", label: "All parties" }].concat(
        data.parties.map(function (party) {
          return { value: party, label: party };
        })
      ).concat([{ value: "__none__", label: "Independent / no party" }]),
      filters.party || ""
    );
    if (els.status) els.status.value = filters.vote_status || "all";
    if (els.sort) els.sort.value = filters.sort || "votes_desc";
  }

  function updateStats(data) {
    var stats = data.stats;
    setText(els.statRegistered, fmt(stats.registered_students));
    setText(els.statBallots, fmt(stats.ballots));
    setText(els.statVotes, fmt(stats.votes));
    setText(els.statTurnout, fmtPercent(stats.turnout_percent));
    setText(els.statTurnoutBase, fmt(stats.turnout_base));
    setText(els.statNotVoted, fmt(stats.not_voted));
    if (els.statTurnoutMeter) {
      var turnout = Math.max(0, Math.min(100, Number(stats.turnout_percent) || 0));
      els.statTurnoutMeter.style.width = turnout + "%";
    }

    var hasUnregistered = stats.unregistered_ballots > 0;
    if (els.turnoutNotice) els.turnoutNotice.hidden = !hasUnregistered;
    setText(els.unregisteredBallots, fmt(stats.unregistered_ballots));
    setText(els.unregisteredBallotsPlural, stats.unregistered_ballots === 1 ? "" : "s");
  }

  var SORT_LABELS = {
    votes_asc: "Lowest votes first",
    name_asc: "Name A–Z",
    name_desc: "Name Z–A"
  };

  function activeFilterItems(data) {
    var filters = data.filters || {};
    var items = [];
    if (filters.position) items.push({ key: "position", label: filters.position });
    if (filters.candidate_id !== null && filters.candidate_id !== undefined) {
      var candidate = null;
      (data.candidate_options || []).forEach(function (option) {
        if (option.id === filters.candidate_id) candidate = option;
      });
      items.push({ key: "candidate", label: candidate ? candidate.name : "Selected candidate" });
    }
    if (filters.party) {
      items.push({
        key: "party",
        label: filters.party === "__none__" ? "Independent / no party" : filters.party
      });
    }
    if (filters.vote_status && filters.vote_status !== "all") {
      items.push({
        key: "status",
        label: filters.vote_status === "with_votes" ? "Candidates with votes" : "Candidates without votes"
      });
    }
    if (filters.sort && filters.sort !== "votes_desc") {
      items.push({ key: "sort", label: SORT_LABELS[filters.sort] || filters.sort });
    }
    return items;
  }

  function renderActiveFilters(data) {
    if (!els.activeFilterChips) return;
    var items = activeFilterItems(data);
    els.activeFilterChips.innerHTML = "";
    items.forEach(function (item) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "filter-chip";
      chip.setAttribute("data-filter", item.key);
      chip.setAttribute("aria-label", "Remove filter: " + item.label);

      var label = document.createElement("span");
      label.textContent = item.label;
      chip.appendChild(label);

      var close = document.createElement("span");
      close.className = "filter-chip-x";
      close.setAttribute("aria-hidden", "true");
      close.textContent = "×";
      chip.appendChild(close);

      els.activeFilterChips.appendChild(chip);
    });
    if (els.activeFilters) els.activeFilters.hidden = items.length === 0;
  }

  function removeFilter(key) {
    if (key === "position") {
      if (els.position) els.position.value = "";
      fillSelect(els.candidate, candidateOptionsFor(currentData, ""), "");
    } else if (key === "candidate") {
      if (els.candidate) els.candidate.value = "";
    } else if (key === "party") {
      if (els.party) els.party.value = "";
    } else if (key === "status") {
      if (els.status) els.status.value = "all";
    } else if (key === "sort") {
      if (els.sort) els.sort.value = "votes_desc";
    } else {
      return;
    }
    fetchData({ silent: false });
  }

  function makeCell(text, className) {
    var cell = document.createElement("td");
    if (className) cell.className = className;
    cell.textContent = text;
    return cell;
  }

  function renderRankings(data) {
    var body = els.rankingsBody;
    if (!body) return;
    body.innerHTML = "";
    var rows = data.candidates;

    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      if (row.is_leader) tr.className = "is-leader";

      var rankCell = document.createElement("td");
      var rank = document.createElement("span");
      rank.className = "rank-badge" + (row.is_leader ? " leader" : "") +
        (row.rank <= 3 ? " rank-" + row.rank : "");
      rank.textContent = "#" + row.rank;
      rankCell.appendChild(rank);
      tr.appendChild(rankCell);

      var nameCell = document.createElement("td");
      var name = document.createElement("strong");
      name.textContent = row.name;
      nameCell.appendChild(name);
      if (row.is_leader) {
        var leaderBadge = document.createElement("span");
        leaderBadge.className = "badge ok";
        leaderBadge.textContent = "Leading";
        nameCell.appendChild(document.createTextNode(" "));
        nameCell.appendChild(leaderBadge);
      }
      tr.appendChild(nameCell);

      tr.appendChild(makeCell(row.position));

      var partyCell = document.createElement("td");
      if (row.party) {
        var party = document.createElement("span");
        party.className = "party-pill";
        party.textContent = row.party;
        partyCell.appendChild(party);
      } else {
        var none = document.createElement("span");
        none.className = "muted";
        none.textContent = "Independent / none";
        partyCell.appendChild(none);
      }
      tr.appendChild(partyCell);

      tr.appendChild(makeCell(fmt(row.votes), "num"));
      tr.appendChild(makeCell(fmtPercent(row.percent_position) + "%", "num"));

      var shareCell = document.createElement("td");
      shareCell.className = "share-cell";
      var meter = document.createElement("div");
      meter.className = "meter share-meter";
      var fill = document.createElement("i");
      fill.style.width = Math.max(0, Math.min(100, Number(row.percent_position) || 0)) + "%";
      meter.appendChild(fill);
      shareCell.appendChild(meter);
      tr.appendChild(shareCell);

      body.appendChild(tr);
    });

    setText(
      els.rankingSummary,
      "Showing " + rows.length + " candidate" + (rows.length === 1 ? "" : "s") +
        " · " + fmt(data.filtered_total_votes) + " vote" +
        (data.filtered_total_votes === 1 ? "" : "s") + " in this filter."
    );
    setText(
      els.filteredVotesBadge,
      fmt(data.filtered_total_votes) + " vote" + (data.filtered_total_votes === 1 ? "" : "s") + " in view"
    );
  }

  function leaderSummary(data) {
    var rows = data.candidates;
    if (!rows.length) return "";
    var max = Math.max.apply(null, rows.map(function (row) { return row.votes; }));
    if (max <= 0) return "No votes recorded yet.";
    var leaders = rows.filter(function (row) { return row.votes === max; });
    if (!data.filters.position) {
      if (leaders.length === 1) {
        return "Highest total: " + leaders[0].name + " (" + leaders[0].position + ") with " +
          fmt(max) + " vote" + (max === 1 ? "" : "s") + ".";
      }
      return "Highest totals: " + leaders.map(function (row) {
        return row.name + " (" + row.position + ")";
      }).join(", ") + " with " + fmt(max) + " votes each.";
    }
    if (leaders.length === 1) {
      return leaders[0].name + " leads with " + fmt(max) + " vote" + (max === 1 ? "" : "s") +
        " (" + fmtPercent(leaders[0].percent_position) + "% of " + leaders[0].position + " votes).";
    }
    return "Tied leaders: " + leaders.map(function (row) { return row.name; }).join(", ") +
      " with " + fmt(max) + " votes each.";
  }

  function updateChartCopy(data) {
    var summary = data.candidates.length + " candidate" +
      (data.candidates.length === 1 ? "" : "s") + " · " +
      fmt(data.filtered_total_votes) + " vote" +
      (data.filtered_total_votes === 1 ? "" : "s") + " in view.";
    var leaders = leaderSummary(data);
    if (leaders) summary += " " + leaders;
    setText(els.chartHeading, "Candidate vote totals");
    setText(els.chartSubtitle, "Votes received by each candidate in the current filter.");
    setText(els.chartSummary, summary);
    canvas.setAttribute("aria-label", "Candidate vote totals. " + summary);
  }

  function tooltipOptions(rows) {
    return {
      backgroundColor: "rgba(6, 61, 32, .96)",
      titleColor: "#FFE500",
      bodyColor: "#FFFFFF",
      borderColor: "rgba(169, 233, 0, .55)",
      borderWidth: 1,
      padding: 10,
      cornerRadius: 10,
      displayColors: true,
      callbacks: {
        title: function (items) {
          var row = rows[items[0].dataIndex];
          if (!row) return "";
          return row.name + (currentData.filters.position ? "" : " · " + row.position);
        },
        label: function (context) {
          var row = rows[context.dataIndex];
          if (!row) return "";
          return fmt(row.votes) + " votes · " + fmtPercent(row.percent_position) +
            "% of " + row.position + " votes";
        },
        afterLabel: function (context) {
          var row = rows[context.dataIndex];
          if (!row) return "";
          return row.party || "Independent / no party";
        }
      }
    };
  }

  function commonBarOptions(rows) {
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: reduceMotion ? 0 : 350 },
      layout: { padding: { top: 8 } },
      plugins: {
        legend: { display: false },
        tooltip: tooltipOptions(rows)
      }
    };
  }

  function verticalConfig(data) {
    var rows = data.candidates;
    var labels = candidateLabels(data);
    var values = rows.map(function (row) { return row.votes; });
    var colors = rows.map(candidateColor);
    var options = commonBarOptions(rows);
    options.scales = {
      x: {
        grid: { display: false },
        ticks: {
          color: "rgba(255,255,255,.78)", autoSkip: labels.length > 14,
          maxRotation: 55, minRotation: 0, font: { size: 11 }
        }
      },
      y: {
        beginAtZero: true,
        ticks: { precision: 0, color: "rgba(255,255,255,.7)" },
        grid: { color: "rgba(255,255,255,.1)" }
      }
    };
    return {
      type: "bar",
      data: {
        labels: labels,
        datasets: [{
          label: "Votes", data: values, backgroundColor: colors,
          borderColor: colors, borderWidth: 1, borderRadius: 8, maxBarThickness: 54
        }]
      },
      options: options
    };
  }

  function destroyChart() {
    if (chart) {
      chart.destroy();
      chart = null;
    }
  }

  function renderChart() {
    var data = currentData;
    var hasData = data.candidates.length > 0;

    updateChartCopy(data);

    if (!window.Chart) {
      destroyChart();
      if (els.chartStage) els.chartStage.classList.add("is-empty");
      if (els.chartEmpty) {
        els.chartEmpty.hidden = false;
        els.chartEmpty.textContent = "The chart library did not load. The ranking table still shows the current totals.";
      }
      return;
    }

    if (!hasData) {
      destroyChart();
      if (els.chartStage) els.chartStage.classList.add("is-empty");
      if (els.chartEmpty) els.chartEmpty.hidden = true;
      return;
    }

    destroyChart();
    if (els.chartStage) els.chartStage.classList.remove("is-empty");
    if (els.chartEmpty) els.chartEmpty.hidden = true;
    chart = new window.Chart(canvas, verticalConfig(data));
  }

  function readFilters() {
    return {
      position: els.position ? els.position.value : "",
      candidate: els.candidate ? els.candidate.value : "",
      party: els.party ? els.party.value : "",
      status: els.status ? els.status.value : "all",
      sort: els.sort ? els.sort.value : "votes_desc"
    };
  }

  function queryString(filters) {
    var params = new URLSearchParams();
    if (filters.position) params.set("position", filters.position);
    if (filters.candidate) params.set("candidate", filters.candidate);
    if (filters.party) params.set("party", filters.party);
    if (filters.status && filters.status !== "all") params.set("status", filters.status);
    if (filters.sort && filters.sort !== "votes_desc") params.set("sort", filters.sort);
    var query = params.toString();
    return query ? "?" + query : "";
  }

  function readUrlFilters() {
    var params = new URLSearchParams(window.location.search);
    return {
      position: params.get("position") || "",
      candidate: params.get("candidate") || "",
      party: params.get("party") || "",
      status: params.get("status") || "all",
      sort: params.get("sort") || "votes_desc"
    };
  }

  function hasActiveFilters(filters) {
    return Boolean(
      filters.position || filters.candidate || filters.party ||
      filters.status !== "all" || filters.sort !== "votes_desc"
    );
  }

  function syncUrl(filters) {
    if (!window.history || !window.history.replaceState) return;
    window.history.replaceState(
      null, "", window.location.pathname + queryString(filters)
    );
  }

  function showError(message) {
    if (!els.error) return;
    els.error.textContent = message;
    els.error.hidden = false;
  }

  function clearError() {
    if (!els.error) return;
    els.error.textContent = "";
    els.error.hidden = true;
  }

  function setLoading(loading, silent) {
    if (silent) return;
    if (els.chartStage) els.chartStage.classList.toggle("is-loading", loading);
    if (els.chartPanel) els.chartPanel.setAttribute("aria-busy", loading ? "true" : "false");
    if (els.refresh) els.refresh.disabled = loading;
  }

  function updateLastUpdated(value) {
    var date = new Date(value);
    if (isNaN(date.getTime())) {
      setText(els.lastUpdated, "Updated just now");
      return;
    }
    setText(
      els.lastUpdated,
      "Updated " + date.toLocaleTimeString([], {
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      })
    );
  }

  function updateElectionStatus(data) {
    if (!els.electionStatusBadge || !els.electionStatusText || !data.election) return;
    var isOpen = Boolean(data.election.is_open);
    els.electionStatusBadge.classList.toggle("warn", isOpen);
    els.electionStatusBadge.classList.toggle("ok", !isOpen);
    els.electionStatusText.textContent = isOpen
      ? "Live results — voting is open"
      : "Final results — voting is closed";
  }

  function applyData(data) {
    currentData = data;
    updateElectionStatus(data);
    updateFilterOptions(data);
    updateStats(data);
    renderActiveFilters(data);
    renderRankings(data);
    renderChart();
    updateLastUpdated(data.generated_at);
  }

  function fetchData(options) {
    var silent = Boolean(options && options.silent);
    var sequence = ++fetchSequence;
    var filters = readFilters();
    if (!silent) setLoading(true, false);

    fetch(endpoint + queryString(filters), {
      headers: { "Accept": "application/json" },
      cache: "no-store"
    }).then(function (response) {
      var contentType = response.headers.get("Content-Type") || "";
      if (!response.ok || response.redirected || contentType.indexOf("application/json") === -1) {
        throw new Error("Your session may have expired. Reload the page and sign in again.");
      }
      return response.json();
    }).then(function (data) {
      if (sequence !== fetchSequence) return;  // a newer filter request won
      applyData(data);
      syncUrl(filters);
      clearError();
    }).catch(function (error) {
      if (sequence !== fetchSequence) return;
      showError(error && error.message ? error.message : "Could not refresh the results. Please try again.");
    }).finally(function () {
      if (sequence !== fetchSequence) return;
      setLoading(false, false);
    });
  }

  function startPolling() {
    stopPolling();
    if (document.visibilityState === "visible") {
      refreshTimer = window.setInterval(function () {
        fetchData({ silent: true });
      }, REFRESH_MS);
    }
  }

  function stopPolling() {
    if (refreshTimer) {
      window.clearInterval(refreshTimer);
      refreshTimer = null;
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    fetchData({ silent: false });
  });

  form.addEventListener("change", function (event) {
    if (event.target === els.position) {
      fillSelect(els.candidate, candidateOptionsFor(currentData, els.position.value), "");
    }
    fetchData({ silent: false });
  });

  if (els.refresh) {
    els.refresh.addEventListener("click", function () {
      fetchData({ silent: false });
    });
  }

  if (els.reset) {
    els.reset.addEventListener("click", function () {
      if (els.position) els.position.value = "";
      fillSelect(els.candidate, candidateOptionsFor(currentData, ""), "");
      if (els.party) els.party.value = "";
      if (els.status) els.status.value = "all";
      if (els.sort) els.sort.value = "votes_desc";
      fetchData({ silent: false });
    });
  }

  if (els.activeFilterChips) {
    els.activeFilterChips.addEventListener("click", function (event) {
      var chip = event.target.closest ? event.target.closest(".filter-chip") : null;
      if (!chip) return;
      removeFilter(chip.getAttribute("data-filter"));
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      fetchData({ silent: true });
      startPolling();
    } else {
      stopPolling();
    }
  });

  window.addEventListener("beforeunload", stopPolling);

  if (window.Chart) {
    window.Chart.defaults.color = "rgba(255, 255, 255, .78)";
    window.Chart.defaults.font.family = 'Poppins, system-ui, sans-serif';
    window.Chart.defaults.borderColor = "rgba(255, 255, 255, .12)";
  }

  var urlFilters = readUrlFilters();
  updateFilterOptions(initialData);
  if (hasActiveFilters(urlFilters)) {
    if (els.position) els.position.value = urlFilters.position;
    fillSelect(els.candidate, candidateOptionsFor(initialData, urlFilters.position), urlFilters.candidate);
    if (els.party) els.party.value = urlFilters.party;
    if (els.status) els.status.value = urlFilters.status;
    if (els.sort) els.sort.value = urlFilters.sort;
    fetchData({ silent: false });
  } else {
    applyData(initialData);
  }
  startPolling();
})();
