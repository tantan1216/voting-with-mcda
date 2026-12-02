/* Live countdown to the voting close time.
 *
 * Any element marked with `data-countdown` and `data-closes="YYYY-MM-DDTHH:MM"`
 * gets:
 *   - its `[data-countdown-text]` child updated with the remaining time;
 *   - one of the state classes `is-upcoming` / `is-soon` / `is-passed`.
 * The server renders a static fallback first, so this is a progressive
 * enhancement only.
 */
(function () {
  function format(diff) {
    var secs = Math.floor(diff / 1000);
    var days = Math.floor(secs / 86400);
    var hours = Math.floor((secs % 86400) / 3600);
    var mins = Math.floor((secs % 3600) / 60);
    var rest = secs % 60;
    if (days > 0) return days + "d " + hours + "h " + mins + "m";
    if (hours > 0) return hours + "h " + mins + "m " + rest + "s";
    return mins + "m " + rest + "s";
  }

  function start(root) {
    var text = root.querySelector("[data-countdown-text]");
    var target = new Date(root.getAttribute("data-closes"));
    if (!text || isNaN(target.getTime())) return;

    function tick() {
      var diff = target.getTime() - Date.now();
      var next = 1000;
      root.classList.remove("is-upcoming", "is-soon", "is-passed");
      if (diff <= 0) {
        root.classList.add("is-passed");
        text.textContent = "Voting closed";
        next = 30000;
      } else {
        root.classList.add(diff <= 3600000 ? "is-soon" : "is-upcoming");
        text.textContent = "Closes in " + format(diff);
        if (diff > 86400000) next = 30000;
      }
      window.setTimeout(tick, next);
    }
    tick();
  }

  document.querySelectorAll("[data-countdown][data-closes]").forEach(start);
})();
