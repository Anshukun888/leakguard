// Draws the charts on the overview and fetches the numbers of another period.
// The numbers come from adminpanel/analytics.py. Every chart also has a table under it.
(() => {
  const page = document.querySelector(".lg-overview");
  const styles = getComputedStyle(document.documentElement);
  const colour = (name) => styles.getPropertyValue("--" + name).trim();
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const count = new Intl.NumberFormat("en");
  let first = true; // only the first drawing is animated

  const withSign = (value, sign) => (value === null ? "None" : count.format(value) + (sign || ""));

  // --- The details next to the mouse ---
  function tooltip({ chart, tooltip: tip }) {
    const box = chart.canvas.parentElement;
    let pop = box.querySelector(".lg-tip");
    if (!pop) {
      pop = document.createElement("div");
      pop.className = "lg-tip";
      pop.setAttribute("aria-hidden", "true"); // the table has the same numbers
      box.append(pop);
    }
    pop.classList.toggle("lg-tip-on", tip.opacity > 0);
    if (!tip.opacity) return;
    const title = document.createElement("strong");
    title.textContent = chart.titles[tip.dataPoints[0].dataIndex];
    pop.replaceChildren(
      title,
      ...tip.dataPoints.map((point) => {
        const row = document.createElement("span");
        const value = document.createElement("b");
        row.style.setProperty("--part", point.dataset.borderColor);
        row.append(point.dataset.label, value);
        value.textContent = withSign(point.raw, point.dataset.sign);
        return row;
      }),
    );
    // Next to the bar, and on its other side in the right half of the chart
    const right = tip.caretX > chart.width / 2;
    pop.style.left = `${tip.caretX + (right ? -14 : 14)}px`;
    pop.classList.toggle("lg-tip-left", right);
  }

  // --- The legend: buttons that hide a part ---
  function legend(chart, box) {
    box.replaceChildren(
      ...chart.data.datasets.map((set, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "lg-chart-key" + (set.type === "line" ? " lg-chart-key-line" : "");
        button.style.setProperty("--part", set.borderColor);
        button.setAttribute("aria-pressed", "true");
        button.textContent = set.label;
        button.addEventListener("click", () => {
          const on = !chart.isDatasetVisible(index);
          chart.setDatasetVisibility(index, on);
          if (set.type === "line") chart.options.scales.line.display = on;
          chart.update();
          button.setAttribute("aria-pressed", on);
        });
        return button;
      }),
    );
  }

  // A thin line under the mouse, through the bars and the line above them
  const crosshair = {
    id: "crosshair",
    beforeDatasetsDraw(chart) {
      const [point] = chart.getActiveElements();
      if (!point) return;
      const pen = chart.ctx;
      pen.save();
      pen.strokeStyle = colour("grey-300");
      pen.beginPath();
      pen.moveTo(point.element.x, chart.chartArea.top);
      pen.lineTo(point.element.x, chart.chartArea.bottom);
      pen.stroke();
      pen.restore();
    },
  };

  function draw(canvas) {
    const data = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
    const { line } = data;
    const bars = data.bars.map((bar, index) => {
      const fill = colour(canvas.dataset.chart === "chart-reminders" && index ? "due-mark" : `chart-${index + 1}`);
      return {
        label: bar.label,
        data: bar.data,
        backgroundColor: fill,
        hoverBackgroundColor: fill,
        borderColor: fill,
        borderWidth: 0,
        borderRadius: 4, // only the top, because borderSkipped is the bottom
        borderSkipped: "bottom",
        maxBarThickness: 28,
        categoryPercentage: 0.72,
        barPercentage: 0.9,
        stack: "all",
      };
    });
    // The line has its own strip above the bars. Two scales over each other would
    // make the bars and the line look related when they are not.
    const ink = colour("petrol-800");
    const strip = {
      type: "line",
      label: line.label,
      data: line.data,
      sign: line.sign,
      yAxisID: "line",
      borderColor: ink,
      backgroundColor: colour("grey-0"),
      borderWidth: 2,
      pointRadius: data.labels.length > 30 ? 0 : 2.5,
      pointHoverRadius: 5,
      pointBorderWidth: 2,
      spanGaps: true,
      clip: false,
    };
    const ticks = { color: colour("text-muted") || colour("grey-500"), padding: 8 };
    const grid = { color: colour("grey-100"), drawTicks: false };
    const chart = new Chart(canvas, {
      type: "bar",
      data: { labels: data.labels, datasets: [...bars, strip] },
      plugins: [crosshair],
      options: {
        animation: first && !calm ? { duration: 600, easing: "easeOutQuart" } : false,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        layout: { padding: { top: 6, right: 6 } },
        plugins: { legend: { display: false }, tooltip: { enabled: false, external: tooltip } },
        scales: {
          x: {
            stacked: true,
            grid: { display: false },
            border: { color: colour("grey-300") },
            ticks: { ...ticks, maxRotation: 0, autoSkipPadding: 16 },
          },
          y: {
            stacked: true,
            stack: "all",
            stackWeight: 3,
            beginAtZero: true,
            grid,
            border: { display: false },
            title: { display: true, text: data.unit, color: colour("grey-500") },
            ticks: { ...ticks, precision: 0, maxTicksLimit: 5, callback: (value) => count.format(value) },
          },
          line: {
            stack: "all",
            stackWeight: 1.2,
            offset: true,
            min: line.sign === "%" ? 0 : undefined,
            max: line.sign === "%" ? 100 : undefined,
            grid,
            border: { display: false },
            title: { display: true, text: line.label, color: colour("grey-500") },
            ticks: {
              ...ticks,
              precision: 0,
              maxTicksLimit: 3,
              callback: (value) => withSign(value, line.sign),
            },
          },
        },
      },
    });
    chart.titles = data.titles;
    legend(chart, canvas.closest(".lg-panel-body").querySelector("[data-legend]"));
  }

  function drawAll() {
    document.querySelectorAll("canvas[data-chart]").forEach(draw);
    first = false;
  }

  // --- Another period, without loading the page again ---
  let asked = 0;
  async function show(query, remember = true) {
    const mine = ++asked;
    const focus = document.activeElement.closest("[data-period], [data-dates]");
    const place = focus && [focus.closest("[id]").id, focus.textContent.trim()];
    page.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(`${page.dataset.source}?${query}`);
      if (!response.ok || response.redirected) throw new Error(response.status);
      const { parts } = await response.json();
      if (mine !== asked) return; // a newer click is on its way
      const open = [...page.querySelectorAll("#numbers details[open]")].map((item) => item.id);
      page.querySelectorAll("canvas[data-chart]").forEach((item) => Chart.getChart(item)?.destroy());
      for (const [id, html] of Object.entries(parts)) {
        const part = document.getElementById(id);
        part.innerHTML = html;
        LeakGuard.setup(part);
      }
      open.forEach((id) => document.getElementById(id)?.setAttribute("open", ""));
      drawAll();
      updated();
      if (remember) history.pushState({}, "", `${location.pathname}?${query}`);
      if (place) {
        const links = [...document.getElementById(place[0]).querySelectorAll("[data-period]")];
        (links.find((link) => link.textContent.trim() === place[1]) ||
          document.querySelector("[popovertarget=dates]")).focus({ preventScroll: true });
      }
    } catch {
      location.href = `${location.pathname}?${query}`;
    } finally {
      if (mine === asked) page.removeAttribute("aria-busy");
    }
  }
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-period]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    show(link.dataset.period);
  });
  document.addEventListener("submit", (event) => {
    if (!event.target.matches("[data-dates]")) return;
    event.preventDefault();
    show(new URLSearchParams(new FormData(event.target)).toString());
  });
  addEventListener("popstate", () => show(location.search.slice(1), false));

  // --- "Updated 2 min ago" ---
  function updated() {
    const item = document.querySelector("[data-updated]");
    const minutes = Math.floor((Date.now() - new Date(item.dataset.updated)) / 60000);
    item.textContent = minutes < 1 ? "Updated just now" : `Last updated ${minutes} min ago`;
  }
  setInterval(updated, 30000);

  // Text on a canvas does not change when the font arrives, so wait for it.
  document.fonts.ready.then(() => {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 12;
    drawAll();
  });
})();
