// Draws the charts on the analytics page. The numbers come from adminpanel/analytics.py.
// Every chart also has a table under it, so nothing is lost without this file.
(function () {
  const styles = getComputedStyle(document.documentElement);
  const colour = (name) => styles.getPropertyValue("--lg-" + name).trim();

  // White stripes on red, so this part is also clear without seeing the colour.
  function stripes(base) {
    const tile = document.createElement("canvas");
    tile.width = tile.height = 8;
    const pen = tile.getContext("2d");
    pen.fillStyle = base;
    pen.fillRect(0, 0, 8, 8);
    pen.strokeStyle = colour("surface");
    pen.lineWidth = 2;
    pen.beginPath();
    for (const x of [-4, 4]) {
      pen.moveTo(x, 8);
      pen.lineTo(x + 8, 0);
    }
    pen.stroke();
    return pen.createPattern(tile, "repeat");
  }

  function fill(name) {
    return name === "due" ? stripes(colour(name)) : colour(name);
  }

  function draw(canvas) {
    const chart = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
    const line = chart.line;
    const numberAxis = {
      beginAtZero: true,
      stacked: Boolean(chart.stacked),
      title: { display: true, text: chart.unit },
      grid: { color: colour("rule") },
      ticks: { precision: 0, maxTicksLimit: 6 },
    };
    const nameAxis = {
      stacked: Boolean(chart.stacked),
      title: { display: !chart.horizontal, text: chart.axis },
      grid: { display: false },
      ticks: { autoSkip: !chart.horizontal, maxRotation: 0 },
    };
    const datasets = chart.bars.map((bar) => ({
      label: bar.label,
      data: bar.data,
      backgroundColor: fill(bar.colour),
      borderColor: colour("surface"), // a thin gap between the parts of a stacked bar
      borderWidth: chart.stacked ? { top: 1 } : 0,
      maxBarThickness: chart.horizontal ? 16 : 40,
      pointStyle: "rect", // for the legend
      order: 1,
    }));
    const scales = chart.horizontal ? { x: numberAxis, y: nameAxis } : { x: nameAxis, y: numberAxis };
    if (line) {
      datasets.push({
        type: "line",
        label: line.label,
        data: line.data,
        yAxisID: "right",
        borderColor: colour("soon"),
        backgroundColor: colour("soon"),
        borderWidth: 2,
        pointRadius: 3,
        clip: false, // the points at 100% lie on the edge
        order: 0, // over the bars
      });
      scales.right = {
        position: "right",
        beginAtZero: true,
        max: line.sign === "%" ? 100 : undefined,
        title: { display: true, text: line.label },
        grid: { display: false },
        ticks: { precision: 0, maxTicksLimit: 6, callback: (value) => value + line.sign },
      };
    }
    new Chart(canvas, {
      type: "bar",
      data: { labels: chart.labels, datasets },
      options: {
        indexAxis: chart.horizontal ? "y" : "x",
        animation: false,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false, axis: chart.horizontal ? "y" : "x" },
        plugins: {
          legend: {
            display: datasets.length > 1,
            position: "bottom",
            align: "start",
            labels: { usePointStyle: true, boxHeight: 10 },
          },
          tooltip: {
            callbacks: {
              label: (item) =>
                item.dataset.label + ": " + item.raw + (item.dataset.yAxisID ? line.sign : ""),
            },
          },
        },
        scales,
      },
    });
  }

  // Text on a canvas does not change when the font arrives, so wait for it.
  document.fonts.ready.then(function () {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 14;
    Chart.defaults.color = colour("ink");
    document.querySelectorAll("canvas[data-chart]").forEach(draw);
  });
})();
