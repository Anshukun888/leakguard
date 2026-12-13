// Bar chart of what each regular subscription costs per month.
// The same prices are in the list on the page, so nothing is lost without it.
(function () {
  const data = JSON.parse(document.getElementById("chart-data").textContent);
  const canvas = document.getElementById("regular-chart");
  const styles = getComputedStyle(document.documentElement);
  const colour = (name) => styles.getPropertyValue(name).trim();

  function draw() {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 14;
    Chart.defaults.color = colour("--lg-ink");
    new Chart(canvas, {
      type: "bar",
      data: {
        labels: data.names,
        datasets: [{ data: data.amounts, backgroundColor: colour("--lg-ink"), borderRadius: 4, maxBarThickness: 16 }],
      },
      options: {
        indexAxis: "y",
        animation: false,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (bar) => data.labels[bar.dataIndex] + " per month" } },
        },
        scales: {
          x: {
            beginAtZero: true,
            title: { display: true, text: data.currency + " per month" },
            grid: { color: colour("--lg-rule") },
            ticks: { maxTicksLimit: 4 },
          },
          y: { grid: { display: false } },
        },
      },
    });
  }
  // Text on a canvas does not change when the font arrives, so wait for it.
  document.fonts.ready.then(draw);
})();
